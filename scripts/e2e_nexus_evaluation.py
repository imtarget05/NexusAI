"""Exercise tenant-scoped evaluation persistence against live RAGFlow retrieval."""
import json
import hashlib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nexusai_gateway import create_evaluation, get_evaluation


def main() -> int:
    token = os.environ['NEXUSAI_GATEWAY_TOKEN']
    config = {
        'ragflow_url': os.getenv('NEXUSAI_RAGFLOW_URL', 'http://127.0.0.1:9388'),
        'ragflow_token': os.environ['NEXUSAI_RAGFLOW_TOKEN'],
        'dataset_ids': [os.environ['NEXUSAI_DATASET_ID']],
        'similarity_threshold': float(os.getenv('NEXUSAI_SIMILARITY_THRESHOLD', '0.15')),
        'evaluation_db_path': os.getenv('NEXUSAI_EVALUATION_DB', '.codex-local/nexusai-evaluations.sqlite3'),
    }
    fixture = Path(__file__).resolve().parents[1] / 'eval' / 'nexusai-rag-v1.json'
    raw_fixture = fixture.read_bytes()
    dataset = json.loads(raw_fixture)
    cases = dataset['cases']
    expected_documents = sorted({case['expected_document'] for case in cases if case.get('expected_document')})
    created = create_evaluation(cases, config, token)
    persisted = get_evaluation(created['id'], config, token)
    cross_tenant = get_evaluation(created['id'], config, os.getenv('NEXUSAI_OTHER_TENANT_TOKEN', 'other-tenant-token'))
    manifest = {'dataset_version': dataset['dataset_version'], 'dataset_sha256': hashlib.sha256(raw_fixture).hexdigest(),
                'config': {'dataset_ids': config['dataset_ids'], 'similarity_threshold': config['similarity_threshold'], 'top_k': 10},
                'run_id': created['id']}
    artifact = {'manifest': manifest, 'evaluation': created}
    output = Path(os.getenv('NEXUSAI_EVALUATION_ARTIFACT', '.codex-local/nexusai-evaluation-latest.json'))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + '\n')
    result = {'result': 'PASS', 'total_cases': created['total_cases'], 'eligible_retrieval_cases': created['eligible_retrieval_cases'],
              'passed_cases': created['passed_cases'], 'recall_at_1': created.get('recall_at_1'),
              'recall_at_5': created.get('recall_at_5'), 'mrr': created['mrr'],
              'citation_accuracy': created['citation_accuracy'], 'abstain_accuracy': created['abstain_accuracy'],
              'mean_latency_ms': created['mean_latency_ms'], 'dataset_sha256': manifest['dataset_sha256'],
              'expected_document_count': len(expected_documents),
              'artifact': str(output), 'persisted': persisted == created,
              'cross_tenant_hidden': cross_tenant is None}
    if (created['passed_cases'] != len(cases) or created['total_cases'] != len(cases)
            or len(expected_documents) != 9 or created.get('recall_at_1', 0) < 0.90 or created.get('recall_at_5') != 1.0
            or created.get('mrr', 0) < 0.93 or created.get('citation_accuracy') != 1.0
            or created.get('abstain_accuracy') != 1.0 or not result['persisted'] or not result['cross_tenant_hidden']):
        result['result'] = 'FAIL'
        print(json.dumps(result))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    sys.exit(main())
