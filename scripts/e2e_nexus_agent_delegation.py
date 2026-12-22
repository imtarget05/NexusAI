"""Evaluate bounded multi-part retrieval delegation against the live local RAGFlow/Ollama stack."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import nexusai_gateway  # noqa: E402
from nexusai_gateway import Handler  # noqa: E402


def request(base: str, path: str, body: dict, token: str) -> tuple[int, dict]:
    data = json.dumps(body).encode()
    call = Request(base + path, data=data, headers={
        'Content-Type': 'application/json', 'Authorization': f'Bearer {token}'})
    try:
        with urlopen(call, timeout=180) as response:
            return response.status, json.loads(response.read())
    except HTTPError as error:
        return error.code, json.loads(error.read())


def main() -> int:
    token = os.environ['NEXUSAI_GATEWAY_TOKEN']
    dataset = os.environ['NEXUSAI_DATASET_ID']
    questions = [
        'What is the fare for TR-9001 and what is that price in Vietnamese?',
        'What is the TR-9001 fare? What currency is the fare quoted in?',
        'How much does TR-9001 cost and how is that fare written in Vietnamese?',
        'What is the TR-9001 fare and what refund percentage applies when cancelling at least 48 hours early?',
    ]
    with tempfile.TemporaryDirectory(prefix='nexusai-agent-delegation-') as temporary:
        db_path = str(Path(temporary) / 'workflow.sqlite3')
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        server.config = {
            'tenant_tokens': {token: [dataset]}, 'reviewer_tokens': {}, 'acl_admin_tokens': {},
            'ragflow_token': os.environ['NEXUSAI_RAGFLOW_TOKEN'],
            'ragflow_url': os.getenv('NEXUSAI_RAGFLOW_URL', 'http://127.0.0.1:9388'),
            'ollama_url': os.getenv('NEXUSAI_OLLAMA_URL', 'http://127.0.0.1:11434'),
            'ollama_model': os.getenv('NEXUSAI_OLLAMA_MODEL', 'qwen2.5:1.5b-instruct'),
            'similarity_threshold': float(os.getenv('NEXUSAI_SIMILARITY_THRESHOLD', '0.15')),
            'evaluation_db_path': db_path, 'model_pricing': {},
        }
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        comparisons = []
        base = f'http://127.0.0.1:{server.server_port}'
        try:
            for question in questions:
                started = time.perf_counter()
                baseline_status, baseline = request(base, '/v1/chat', {'question': question}, token)
                baseline_ms = round((time.perf_counter() - started) * 1000, 2)
                started = time.perf_counter()
                with patch('nexusai_gateway.search_knowledge', wraps=nexusai_gateway.search_knowledge) as retrieval_spy:
                    delegated_status, delegated = request(base, '/v1/agent-runs', {'question': question}, token)
                    delegated_ms = round((time.perf_counter() - started) * 1000, 2)
                    replay_status, replay = request(base, '/v1/agent-runs', {'question': question}, token)
                    retrieval_calls_including_replay = retrieval_spy.call_count
                with sqlite3.connect(db_path) as db:
                    trace_rows = db.execute('''SELECT agent,task_index,status,evidence_count
                        FROM agent_run_steps WHERE run_id=? ORDER BY sequence''', (delegated['id'],)).fetchall()
                retrieval_steps = [step for step in delegated.get('steps', []) if step.get('agent') == 'retrieval']
                answer_text = delegated.get('answer', '').casefold()
                fare_supported = ('4,500,000' in answer_text or '4.500.000' in answer_text)
                refund_supported = ('80 percent' in answer_text or '80%' in answer_text)
                multi_document = 'refund percentage' in question.casefold()
                citations = delegated.get('citations', [])
                cited_documents = {str(citation.get('document', '')).casefold() for citation in citations}
                expected_documents_cited = (any('policy' in name for name in cited_documents)
                                            and any('changes' in name for name in cited_documents))
                answer_supported = fare_supported and (not multi_document or refund_supported)
                passed = (baseline_status == 200 and delegated_status == 200 and replay_status == 200
                          and bool(baseline.get('citations')) and bool(delegated.get('citations')) and answer_supported
                          and (not multi_document or expected_documents_cited)
                          and delegated.get('replayed') is False and replay.get('replayed') is True
                          and replay.get('id') == delegated.get('id') and len(retrieval_steps) == 2
                          and retrieval_calls_including_replay == 2
                          and delegated.get('steps', [{}])[0].get('decision') == 'split_retrieval'
                          and len(trace_rows) == len(delegated.get('steps', [])))
                comparisons.append({
                    'passed': passed, 'question': question,
                    'single_agent_latency_ms': baseline_ms, 'delegated_latency_ms': delegated_ms,
                    'single_agent_citations': len(baseline.get('citations', [])),
                    'delegated_citations': len(delegated.get('citations', [])),
                    'fare_supported': fare_supported, 'refund_supported': refund_supported if multi_document else None,
                    'multi_document': multi_document, 'cited_documents': sorted(cited_documents),
                    'expected_documents_cited': expected_documents_cited if multi_document else None,
                    'supervisor_decision': delegated.get('steps', [{}])[0].get('decision'),
                    'retrieval_tasks': len(retrieval_steps), 'unique_evidence': delegated.get('retrieved_evidence_count'),
                    'retrieval_calls_including_replay': retrieval_calls_including_replay,
                    'durable_agent_steps': len(trace_rows), 'replay_same_id': replay.get('id') == delegated.get('id'),
                })
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
    result = {'result': 'PASS' if all(case['passed'] for case in comparisons) else 'FAIL',
              'case_count': len(comparisons), 'passed_cases': sum(case['passed'] for case in comparisons),
              'scope': 'three synthetic bilingual fare cases plus one cross-document fare/refund case over policy and changes fixtures',
              'cases': comparisons}
    output_path = Path(os.getenv('NEXUSAI_AGENT_EVAL_OUTPUT', 'evaluation/agent-delegation-evaluation.json'))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result))
    return 0 if result['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
