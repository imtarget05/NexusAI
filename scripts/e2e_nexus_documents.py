"""Verify tenant-scoped document upload, parse status, replay and cleanup with live RAGFlow."""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
import zipfile
from io import BytesIO
from http.server import ThreadingHTTPServer
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import nexusai_gateway
from nexusai_gateway import Handler, get_document_acl_filter


def minimal_pdf(text: str) -> bytes:
    escaped = text.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
    objects = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>',
        f'<< /Length {len(f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode())} >>\nstream\nBT /F1 12 Tf 72 720 Td ({escaped}) Tj ET\nendstream'.encode(),
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    ]
    output = bytearray(b'%PDF-1.4\n')
    offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(output))
        output.extend(f'{index} 0 obj\n'.encode() + obj + b'\nendobj\n')
    xref = len(output)
    output.extend(f'xref\n0 {len(objects)+1}\n0000000000 65535 f \n'.encode())
    for offset in offsets[1:]:
        output.extend(f'{offset:010d} 00000 n \n'.encode())
    output.extend(f'trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode())
    return bytes(output)


def minimal_docx(text: str) -> bytes:
    safe = (text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;'))
    document = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>{safe}</w:t></w:r></w:p><w:sectPr/></w:body></w:document>'''
    content_types = '''<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'''
    relationships = '''<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'''
    output = BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('[Content_Types].xml', content_types)
        archive.writestr('_rels/.rels', relationships)
        archive.writestr('word/document.xml', document)
    return output.getvalue()


def multipart(fields: dict, filename: str, content: bytes) -> tuple[str, bytes]:
    boundary = f'nexus-e2e-{uuid.uuid4().hex}'
    parts = []
    for name, value in fields.items():
        encoded = json.dumps(value) if name == 'acl_principals' else str(value)
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{encoded}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode())
    parts.extend([content, f'\r\n--{boundary}--\r\n'.encode()])
    return f'multipart/form-data; boundary={boundary}', b''.join(parts)


def gateway_request(base: str, path: str, token: str | None, body: dict | None = None, key: str | None = None,
                    content_type: str = 'application/json'):
    headers = {'Content-Type': content_type}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    if key:
        headers['Idempotency-Key'] = key
    data = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else None
    try:
        with urlopen(Request(base + path, data=data, headers=headers), timeout=30) as response:
            return response.status, json.loads(response.read())
    except HTTPError as error:
        raw = error.read()
        return error.code, json.loads(raw) if raw else {}


def ragflow_delete(base: str, token: str, dataset_id: str, document_id: str) -> None:
    request = Request(f'{base}/api/v1/datasets/{dataset_id}/documents',
                      data=json.dumps({'ids': [document_id]}).encode(), method='DELETE', headers={
                          'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'})
    with urlopen(request, timeout=30) as response:
        result = json.loads(response.read())
    if result.get('code') != 0:
        raise RuntimeError('RAGFlow E2E document cleanup failed')


def main() -> int:
    ragflow_token = os.environ['NEXUSAI_RAGFLOW_TOKEN']
    dataset_a = os.environ['NEXUSAI_DATASET_ID']
    dataset_b = os.environ['NEXUSAI_OTHER_TENANT_DATASET_ID']
    ragflow_url = os.getenv('NEXUSAI_RAGFLOW_URL', 'http://127.0.0.1:9388').rstrip('/')
    token_a, token_b = 'document-e2e-tenant-a', 'document-e2e-tenant-b'
    document_ids = []
    with TemporaryDirectory() as directory:
        config = {'tenant_tokens': {token_a: [dataset_a], token_b: [dataset_b, dataset_a]}, 'reviewer_tokens': {},
                  'acl_admin_tokens': {}, 'principal_tokens': {'reader-a': token_a}, 'ragflow_token': ragflow_token,
                  'ragflow_url': ragflow_url, 'similarity_threshold': 0.3,
                  'malware_scan_required': True,
                  'clamd_host': os.getenv('NEXUSAI_CLAMD_HOST', '127.0.0.1'),
                  'clamd_port': int(os.getenv('NEXUSAI_CLAMD_PORT', '13310')),
                  'evaluation_db_path': f'{directory}/documents.sqlite3'}
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        server.config = config
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.server_port}'
        try:
            name = f'nexusai-ingestion-e2e-{uuid.uuid4().hex[:8]}.txt'
            invalid_name = name.replace('.txt', '.exe')
            content = f'Ingestion verification fact: sample code {uuid.uuid4().hex[:10]} requires Finance review.'.encode()
            fields = {'dataset_id': dataset_a, 'classification': 'confidential', 'acl_principals': ['reader-a']}
            multipart_type, body = multipart(fields, name, content)
            invalid_type, invalid_body = multipart(fields, invalid_name, content)
            unauthenticated, _ = gateway_request(base, '/v1/documents', None, body, 'unauthenticated-key')
            cross_type, _ = gateway_request(base, '/v1/documents', token_a, invalid_body, 'invalid-type-key', invalid_type)
            cross_fields, cross_body = multipart({**fields, 'dataset_id': dataset_b}, name, content)
            cross_scope, _ = gateway_request(base, '/v1/documents', token_a, cross_body, 'cross-scope-key', cross_fields)
            eicar = b'X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*'
            eicar_name = f'nexusai-eicar-{uuid.uuid4().hex[:8]}.txt'
            eicar_type, eicar_body = multipart(fields, eicar_name, eicar)
            eicar_status, eicar_result = gateway_request(base, '/v1/documents', token_a, eicar_body,
                                                         'document-eicar-key', eicar_type)
            with nexusai_gateway._evaluation_database(config) as db:
                eicar_ledger_rows = db.execute('SELECT COUNT(*) FROM document_ingestion_requests '
                                                'WHERE idempotency_key=?', ('document-eicar-key',)).fetchone()[0]
            invalid_document_exists = bool(__import__('nexusai_gateway')._ragflow_dataset_documents(
                dataset_a, config, name=invalid_name))
            uploaded, result = gateway_request(base, '/v1/documents', token_a, body, 'document-e2e-key', multipart_type)
            replay_status, replay = gateway_request(base, '/v1/documents', token_a, body, 'document-e2e-key', multipart_type)
            conflict_type, conflict_body = multipart(fields, name, content + b' changed')
            conflict_status, _ = gateway_request(base, '/v1/documents', token_a, conflict_body, 'document-e2e-key', conflict_type)
            document_id = result.get('document_id')
            if document_id:
                document_ids.append(document_id)

            def wait_for_chunks(identifier: str):
                deadline = time.monotonic() + 90
                code, metadata = 0, {}
                while time.monotonic() < deadline:
                    code, metadata = gateway_request(base, f'/v1/documents/{identifier}', token_a)
                    if code == 200 and metadata.get('chunk_count', 0) > 0:
                        return code, metadata
                    time.sleep(1)
                return code, metadata

            status_code, status = wait_for_chunks(document_id) if document_id else (0, {})
            duplicate_status, duplicate_result = gateway_request(base, '/v1/documents', token_a, body,
                                                                  'document-content-dedup-key', multipart_type)
            duplicate_replay_status, duplicate_replay = gateway_request(base, '/v1/documents', token_a, body,
                                                                         'document-content-dedup-key', multipart_type)
            retry_name = f'nexusai-ingestion-retry-e2e-{uuid.uuid4().hex[:8]}.txt'
            retry_content = f'Parse retry verification fact {uuid.uuid4().hex[:10]} requires review.'.encode()
            retry_type, retry_body = multipart(fields, retry_name, retry_content)
            original_post = nexusai_gateway._post_json
            injected = {'failed': False}

            def fail_one_parse(url, payload, *args, **kwargs):
                if url.endswith('/chunks') and not injected['failed']:
                    injected['failed'] = True
                    return {'code': 1}
                return original_post(url, payload, *args, **kwargs)

            with patch('nexusai_gateway._post_json', side_effect=fail_one_parse):
                retry_first_status, retry_first = gateway_request(base, '/v1/documents', token_a, retry_body,
                                                                  'document-retry-e2e-key', retry_type)
                with nexusai_gateway._evaluation_database(config) as db:
                    failed_row = db.execute('SELECT document_id FROM document_ingestion_requests '
                                            'WHERE idempotency_key=?', ('document-retry-e2e-key',)).fetchone()
                retry_again_status, retry_again = gateway_request(base, '/v1/documents', token_a, retry_body,
                                                                  'document-retry-e2e-key', retry_type)
            retry_id = retry_again.get('document_id')
            if retry_id:
                document_ids.append(retry_id)
                retry_ready_status, retry_metadata = wait_for_chunks(retry_id)
            else:
                retry_ready_status, retry_metadata = 0, {}
            binary_results = {}
            for extension, binary in (('pdf', minimal_pdf(f'PDF verification fact {uuid.uuid4().hex[:10]}')),
                                      ('docx', minimal_docx(f'DOCX verification fact {uuid.uuid4().hex[:10]}'))):
                binary_name = f'nexusai-ingestion-e2e-{uuid.uuid4().hex[:8]}.{extension}'
                binary_type, binary_body = multipart(fields, binary_name, binary)
                binary_status, binary_result = gateway_request(base, '/v1/documents', token_a, binary_body,
                                                               f'document-{extension}-e2e', binary_type)
                binary_id = binary_result.get('document_id')
                if binary_id:
                    document_ids.append(binary_id)
                    file_status, file_metadata = wait_for_chunks(binary_id)
                else:
                    file_status, file_metadata = 0, {}
                binary_results[extension] = {'upload_status': binary_status, 'status_get': file_status,
                                             'document_status': file_metadata.get('status'),
                                             'chunk_count': file_metadata.get('chunk_count', 0),
                                             'job_id_present': bool(binary_result.get('job_id')),
                                             'version_id_present': bool(binary_result.get('version_id'))}
            other_status, _ = gateway_request(base, f'/v1/documents/{document_id}', token_b) if document_id else (0, {})
            acl_filter_a = get_document_acl_filter([dataset_a], token_a, config).get(dataset_a)
            acl_filter_b = get_document_acl_filter([dataset_a], token_b, config).get(dataset_a)
            outcome = {
                'result': 'PASS', 'unauthenticated_status': unauthenticated,
                'cross_scope_status': cross_scope, 'upload_status': uploaded,
                'invalid_file_type_status': cross_type,
                'eicar_status': eicar_status, 'eicar_error': eicar_result.get('error'),
                'eicar_ledger_rows': eicar_ledger_rows,
                'rejected_file_indexed': invalid_document_exists,
                'upload_error': result.get('error'),
                'replay_status': replay_status, 'same_document_id': bool(document_id) and result.get('document_id') == replay.get('document_id'),
                'checksum_duplicate_status': duplicate_status,
                'checksum_duplicate_reused': duplicate_result.get('reused') is True and duplicate_result.get('document_id') == document_id,
                'checksum_duplicate_replay_status': duplicate_replay_status,
                'checksum_duplicate_replay_stable': duplicate_replay.get('replayed') is True and
                    duplicate_replay.get('reused') is True and duplicate_replay.get('document_id') == document_id,
                'parse_failure_status': retry_first_status,
                'parse_retry_status': retry_again_status,
                'parse_retry_same_document': bool(retry_id and failed_row and failed_row[0] == retry_id),
                'parse_retry_ready': retry_ready_status == 200 and retry_metadata.get('status') == 'ready',
                'replay_error': replay.get('error'),
                'payload_conflict_status': conflict_status, 'status_get': status_code,
                'document_status': status.get('status'),
                'job_id_present': bool(result.get('job_id')), 'version_id_present': bool(result.get('version_id')),
                'classification': result.get('classification'),
                'checksum_matches_upload': status.get('checksum_sha256') == __import__('hashlib').sha256(content).hexdigest(),
                'binary_formats': binary_results,
                'upload_acl_applied': bool(document_id) and document_id in (acl_filter_a or []),
                'ungranted_shared_dataset_hidden': acl_filter_b == [],
                'chunk_count': status.get('chunk_count', 0), 'cross_tenant_document_status': other_status,
            }
            if not (unauthenticated == 401 and cross_scope == 403 and cross_type == 422 and eicar_status == 422 and
                    eicar_result.get('error') == 'malware_detected' and eicar_ledger_rows == 0 and not invalid_document_exists and
                    uploaded == 202 and replay_status == 200 and
                    duplicate_status == 202 and outcome['checksum_duplicate_reused'] and
                    duplicate_replay_status == 200 and outcome['checksum_duplicate_replay_stable'] and
                    retry_first_status == 502 and retry_again_status == 202 and
                    outcome['parse_retry_same_document'] and outcome['parse_retry_ready'] and
                    outcome['same_document_id'] and conflict_status == 409 and status_code == 200 and
                    status.get('status') == 'ready' and
                    outcome['job_id_present'] and outcome['version_id_present'] and outcome['classification'] == 'confidential' and
                    all(item['upload_status'] == 202 and item['status_get'] == 200 and item['document_status'] == 'ready'
                        and item['chunk_count'] > 0
                        and item['job_id_present'] and item['version_id_present'] for item in binary_results.values()) and
                    outcome['checksum_matches_upload'] and outcome['upload_acl_applied'] and outcome['ungranted_shared_dataset_hidden'] and
                    status.get('chunk_count', 0) > 0 and other_status == 404):
                outcome['result'] = 'FAIL'
            print(json.dumps(outcome))
            return 0 if outcome['result'] == 'PASS' else 1
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)
            for identifier in document_ids:
                ragflow_delete(ragflow_url, ragflow_token, dataset_a, identifier)


if __name__ == '__main__':
    raise SystemExit(main())
