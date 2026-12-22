"""Upload, parse and verify the checked-in multi-document RAGFlow corpus."""
import json
import os
import sys
import time
import uuid
from pathlib import Path
from urllib.request import Request, urlopen

REQUIRED_CONTENT_MARKERS = {
    'nexusai_synthetic_policy.txt': ['4,500,000 VND', '4.500.000 đồng'],
    'nexusai_synthetic_schedule.txt': ['08:30 Indochina Time', '12:15 Indochina Time'],
    'nexusai_synthetic_luggage.txt': ['20 kilograms', '7 kilograms'],
    'nexusai_synthetic_changes.txt': ['100,000 VND change fee', '80 percent fare refund'],
    'nexusai_synthetic_support.txt': ['06:00 to 22:00 Indochina Time', 'no overnight support'],
    'nexusai_synthetic_luggage_vi.txt': ['20 kg', '7 kg'],
    'nexusai_synthetic_changes_vi.txt': ['100.000 đồng', '80 phần trăm giá vé'],
    'nexusai_synthetic_support_vi.txt': ['06:00 đến 22:00 giờ Đông Dương', 'mỗi ngày'],
    'nexusai_synthetic_schedule_vi.txt': ['08:30 giờ Đông Dương', '3 giờ 45 phút'],
    'nexusai_synthetic_accessibility.txt': ['at least 24 hours before departure', 'no extra charge'],
    'nexusai_synthetic_accessibility_vi.txt': ['ít nhất 24 giờ trước giờ khởi hành', 'vận chuyển miễn phí'],
    'nexusai_synthetic_disruption.txt': ['full fare refund', 'more than 60 minutes'],
    'nexusai_synthetic_disruption_vi.txt': ['hoàn toàn bộ giá vé', 'chậm hơn 60 phút'],
}


def request_json(url: str, token: str, method: str = 'GET', body: bytes | None = None,
                 content_type: str = 'application/json') -> dict:
    request = Request(url, data=body, method=method, headers={
        'Authorization': f'Bearer {token}', 'Accept': 'application/json', 'Content-Type': content_type,
    })
    with urlopen(request, timeout=30) as response:
        result = json.loads(response.read())
    if result.get('code') != 0:
        raise RuntimeError('RAGFlow API returned a non-zero status')
    return result


def main() -> int:
    token = os.environ['NEXUSAI_RAGFLOW_TOKEN']
    base = os.getenv('NEXUSAI_RAGFLOW_URL', 'http://127.0.0.1:9388').rstrip('/')
    fixtures = sorted((Path(__file__).resolve().parents[1] / 'fixtures').glob('nexusai_synthetic_*.txt'))
    if len(fixtures) < 5:
        raise RuntimeError('The frozen evaluation corpus requires at least five documents')
    dataset_id = os.getenv('NEXUSAI_DATASET_ID')
    created_dataset = False
    if not dataset_id:
        payload = json.dumps({
            'name': f"{os.getenv('NEXUSAI_DATASET_NAME', 'nexusai-synthetic')}-{uuid.uuid4().hex[:8]}",
            'language': 'English', 'parse_type': 1, 'parser_id': 'general',
            'embedding_model': os.getenv('NEXUSAI_EMBEDDING_MODEL', 'BAAI/bge-small-en-v1.5@Builtin'),
            'permission': 'me',
        }).encode()
        created = request_json(f'{base}/api/v1/datasets', token, 'POST', payload)
        dataset_id = (created.get('data') or {}).get('id')
        if not dataset_id:
            raise RuntimeError('RAGFlow did not return a newly created dataset ID')
        created_dataset = True
    listing_url = f'{base}/api/v1/datasets/{dataset_id}/documents?page=1&page_size=100'
    docs = (request_json(listing_url, token).get('data') or {}).get('docs') or []
    uploaded, started, document_ids = [], [], {}
    for fixture in fixtures:
        document = next((item for item in docs if item.get('name') == fixture.name), None)
        if document is None:
            boundary = f'----nexusai-{uuid.uuid4().hex}'
            multipart = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{fixture.name}"\r\n'
                         'Content-Type: text/plain; charset=utf-8\r\n\r\n').encode() + fixture.read_bytes() + f'\r\n--{boundary}--\r\n'.encode()
            upload = request_json(f'{base}/api/v1/datasets/{dataset_id}/documents', token, 'POST', multipart,
                                  f'multipart/form-data; boundary={boundary}')
            rows = upload.get('data') or []
            document = next((item for item in rows if item.get('name') == fixture.name), rows[0] if rows else None)
            if not document or not document.get('id'):
                raise RuntimeError(f'RAGFlow did not return an ID for {fixture.name}')
            uploaded.append(fixture.name)
        document_ids[fixture.name] = document['id']
        chunks_url = f'{base}/api/v1/datasets/{dataset_id}/documents/{document["id"]}/chunks?page=1&page_size=100'
        chunks = (request_json(chunks_url, token).get('data') or {}).get('chunks') or []
        if not chunks:
            body = json.dumps({'document_ids': [document['id']]}).encode()
            request_json(f'{base}/api/v1/datasets/{dataset_id}/chunks', token, 'POST', body)
            started.append(fixture.name)

    deadline = time.monotonic() + 180
    verified = {}
    while time.monotonic() < deadline:
        for fixture in fixtures:
            chunks_url = f'{base}/api/v1/datasets/{dataset_id}/documents/{document_ids[fixture.name]}/chunks?page=1&page_size=100'
            chunks = (request_json(chunks_url, token).get('data') or {}).get('chunks') or []
            combined = '\n'.join(chunk.get('content', '') for chunk in chunks).casefold()
            verified[fixture.name] = bool(chunks) and all(
                marker.casefold() in combined for marker in REQUIRED_CONTENT_MARKERS[fixture.name])
        if all(verified.values()):
            break
        time.sleep(2)
    result = {'result': 'PASS' if all(verified.values()) else 'FAIL', 'dataset_id': dataset_id,
              'created_dataset': created_dataset, 'expected_documents': len(fixtures),
              'uploaded_document_names': uploaded, 'parse_started_document_names': started,
              'verified_document_names': sorted(name for name, passed in verified.items() if passed),
              'all_bilingual_and_domain_facts_verified': all(verified.values())}
    print(json.dumps(result))
    return 0 if result['result'] == 'PASS' else 1


if __name__ == '__main__':
    sys.exit(main())
