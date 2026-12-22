"""In-process checks for the supported, tenant-scoped chat API subset."""
import io
import json
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from nexusai_gateway import Handler


def chat_handler(payload, token='tenant-a'):
    body = json.dumps(payload).encode()
    handler = Handler.__new__(Handler)
    handler.path = '/v1/chat'
    handler.headers = {
        'Authorization': f'Bearer {token}',
        'Content-Length': str(len(body)),
        'X-Request-ID': 'synthetic-chat-request',
    }
    handler.rfile = io.BytesIO(body)
    handler.wfile = io.BytesIO()
    handler.server = SimpleNamespace(config={
        'tenant_tokens': {'tenant-a': ['dataset-a', 'dataset-b'], 'tenant-b': ['dataset-c']},
        'reviewer_tokens': {},
    })
    handler.send_response = Mock()
    handler.send_header = Mock()
    handler.end_headers = Mock()
    return handler


class ChatContractTests(unittest.TestCase):
    def test_missing_or_invalid_bearer_is_denied_before_chat_execution(self):
        for authorization in ('', 'Bearer unknown-token', 'bearer tenant-a'):
            with self.subTest(authorization=authorization):
                handler = chat_handler({'question': 'Fare?'})
                handler.headers['Authorization'] = authorization
                with patch('nexusai_gateway.answer_question') as answer:
                    Handler.do_POST(handler)

                handler.send_response.assert_called_once_with(401)
                self.assertEqual(json.loads(handler.wfile.getvalue()), {'error': 'unauthorized'})
                answer.assert_not_called()

    def test_kb_selection_is_forwarded_only_within_authenticated_scope(self):
        handler = chat_handler({'question': 'Fare?', 'kb_ids': ['dataset-b'], 'stream': False})
        citation = {'index': 1, 'document': 'synthetic-policy.txt', 'chunk_id': 'chunk-1',
                    'dataset_id': 'dataset-b'}
        with patch('nexusai_gateway.answer_question', return_value={
                'answer': 'Synthetic answer [1]', 'citations': [citation], 'model': 'synthetic-model',
        }) as answer, patch('nexusai_gateway.record_model_usage') as record_usage:
            Handler.do_POST(handler)

        handler.send_response.assert_called_once_with(200)
        self.assertEqual(answer.call_args.args[1]['dataset_ids'], ['dataset-b'])
        response = json.loads(handler.wfile.getvalue())
        self.assertEqual(response['trace_id'], 'synthetic-chat-request')
        self.assertFalse(response['abstained'])
        record_usage.assert_called_once()

    def test_no_evidence_response_exposes_contract_abstention_and_trace(self):
        handler = chat_handler({'question': 'Synthetic OOD question?'})
        with patch('nexusai_gateway.answer_question', return_value={
                'answer': 'No relevant source was found; no answer was generated.', 'citations': [],
        }):
            Handler.do_POST(handler)

        handler.send_response.assert_called_once_with(200)
        response = json.loads(handler.wfile.getvalue())
        self.assertEqual(response['trace_id'], 'synthetic-chat-request')
        self.assertTrue(response['abstained'])

    def test_cross_tenant_kb_selection_is_denied_before_chat_execution(self):
        handler = chat_handler({'question': 'Fare?', 'kb_ids': ['dataset-c']})
        with patch('nexusai_gateway.answer_question') as answer:
            Handler.do_POST(handler)

        handler.send_response.assert_called_once_with(403)
        self.assertEqual(json.loads(handler.wfile.getvalue()), {'error': 'dataset_scope_denied'})
        answer.assert_not_called()

    def test_streaming_request_is_rejected_without_claiming_success(self):
        handler = chat_handler({'question': 'Fare?', 'stream': True})
        with patch('nexusai_gateway.answer_question') as answer:
            Handler.do_POST(handler)

        handler.send_response.assert_called_once_with(422)
        self.assertEqual(json.loads(handler.wfile.getvalue()), {'error': 'streaming_not_supported'})
        answer.assert_not_called()

    def test_conversation_id_is_rejected_without_invented_semantics(self):
        handler = chat_handler({'question': 'Fare?', 'conversation_id': 'synthetic-conversation'})
        with patch('nexusai_gateway.answer_question') as answer:
            Handler.do_POST(handler)

        handler.send_response.assert_called_once_with(422)
        self.assertEqual(json.loads(handler.wfile.getvalue()), {'error': 'conversation_id_not_supported'})
        answer.assert_not_called()

    def test_unknown_field_is_rejected_before_chat_execution(self):
        handler = chat_handler({'question': 'Fare?', 'tenant_id': 'tenant-b'})
        with patch('nexusai_gateway.answer_question') as answer:
            Handler.do_POST(handler)

        handler.send_response.assert_called_once_with(422)
        self.assertEqual(json.loads(handler.wfile.getvalue()), {'error': 'unsupported_chat_fields'})
        answer.assert_not_called()

    def test_malformed_or_duplicate_kb_selection_is_rejected_before_chat_execution(self):
        for kb_ids in ([], 'dataset-a', ['dataset-a', 'dataset-a'], ['']):
            with self.subTest(kb_ids=kb_ids):
                handler = chat_handler({'question': 'Fare?', 'kb_ids': kb_ids})
                with patch('nexusai_gateway.answer_question') as answer:
                    Handler.do_POST(handler)

                handler.send_response.assert_called_once_with(422)
                self.assertEqual(json.loads(handler.wfile.getvalue()), {
                    'error': 'kb_ids_must_be_nonempty_unique_array',
                })
                answer.assert_not_called()

    def test_upstream_exception_details_are_not_returned_to_the_client(self):
        handler = chat_handler({'question': 'Synthetic question?'})
        sentinel = 'synthetic-secret-upstream-detail'
        with patch('nexusai_gateway.answer_question', side_effect=RuntimeError(sentinel)), \
             patch('nexusai_gateway.sys.stderr', new_callable=io.StringIO) as stderr:
            Handler.do_POST(handler)

        self.assertEqual(handler.send_response.call_args.args, (502,))
        body = handler.wfile.getvalue().decode()
        self.assertEqual(json.loads(body), {'error': 'upstream_unavailable'})
        self.assertNotIn(sentinel, body)
        self.assertEqual(stderr.getvalue(), 'RuntimeError\n')

    def test_acl_database_failure_fails_closed_before_retrieval_without_details(self):
        handler = chat_handler({'question': 'Synthetic question?'})
        handler.server.config.update({
            'evaluation_db_path': '/synthetic/unavailable.sqlite3',
            'similarity_threshold': 0.15,
        })
        sentinel = 'synthetic-sqlite-path-and-query-detail'
        with patch('nexusai_gateway._evaluation_database', side_effect=sqlite3.OperationalError(sentinel)), \
             patch('nexusai_gateway._post_json') as retrieval, \
             patch('nexusai_gateway.sys.stderr', new_callable=io.StringIO) as stderr:
            Handler.do_POST(handler)

        self.assertEqual(handler.send_response.call_args.args, (502,))
        body = handler.wfile.getvalue().decode()
        self.assertEqual(json.loads(body), {'error': 'upstream_unavailable'})
        self.assertNotIn(sentinel, body)
        self.assertEqual(stderr.getvalue(), 'retrieval request started\nOperationalError\n')
        retrieval.assert_not_called()

    def test_acl_storage_permission_failure_fails_closed_before_retrieval(self):
        handler = chat_handler({'question': 'Synthetic question?'})
        handler.server.config.update({'evaluation_db_path': '/synthetic/denied/path.sqlite3'})
        with patch('nexusai_gateway._evaluation_database', side_effect=PermissionError('synthetic path detail')), \
             patch('nexusai_gateway._post_json') as retrieval, \
             patch('nexusai_gateway.sys.stderr', new_callable=io.StringIO) as stderr:
            Handler.do_POST(handler)

        self.assertEqual(handler.send_response.call_args.args, (502,))
        self.assertEqual(json.loads(handler.wfile.getvalue()), {'error': 'upstream_unavailable'})
        self.assertNotIn('synthetic path detail', handler.wfile.getvalue().decode())
        self.assertEqual(stderr.getvalue(), 'retrieval request started\nPermissionError\n')
        retrieval.assert_not_called()


if __name__ == '__main__':
    unittest.main()
