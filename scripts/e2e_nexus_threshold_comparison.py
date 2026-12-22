"""Compare a fixed bilingual RAG baseline and candidate on identical query sets."""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nexusai_gateway import run_evaluation

VIETNAMESE_MARKS = set(
    'ăâđêôơưáàảãạấầẩẫậắằẳẵặéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ'
    'ĂÂĐÊÔƠƯÁÀẢÃẠẤẦẨẪẬẮẰẲẴẶÉÈẺẼẸẾỀỂỄỆÍÌỈĨỊÓÒỎÕỌỐỒỔỖỘỚỜỞỠỢÚÙỦŨỤỨỪỬỮỰÝỲỶỸỴ'
)
THRESHOLDS = {'baseline': 0.30, 'candidate': 0.15}
DATASETS = (
    ROOT / 'eval/nexusai-rag-calibration-v3.json',
    ROOT / 'eval/nexusai-rag-holdout-v2.json',
    ROOT / 'eval/nexusai-rag-expansion-v2.json',
)


def language(query: str) -> str:
    return 'vi' if any(character in VIETNAMESE_MARKS for character in query) else 'en'


def summarize(cases: list[dict], config: dict) -> dict:
    result = run_evaluation(cases, config)
    return {
        'query_count': len(cases),
        'passed_cases': result.get('passed_cases'),
        'recall_at_1': result.get('recall_at_1'),
        'recall_at_5': result.get('recall_at_5'),
        'mrr': result.get('mrr'),
        'citation_accuracy': result.get('citation_accuracy'),
        'abstain_accuracy': result.get('abstain_accuracy'),
        'mean_latency_ms': result.get('mean_latency_ms'),
    }


def main() -> int:
    token = os.environ.get('NEXUSAI_RAGFLOW_TOKEN')
    dataset_id = os.environ.get('NEXUSAI_DATASET_ID')
    if not token or not dataset_id:
        raise SystemExit('Set NEXUSAI_RAGFLOW_TOKEN and NEXUSAI_DATASET_ID')

    reports = []
    for fixture in DATASETS:
        raw = fixture.read_bytes()
        data = json.loads(raw)
        cases = data['cases']
        groups = {
            'all': cases,
            'en': [case for case in cases if language(case['query']) == 'en'],
            'vi': [case for case in cases if language(case['query']) == 'vi'],
        }
        for variant, threshold in THRESHOLDS.items():
            config = {
                'ragflow_url': os.getenv('NEXUSAI_RAGFLOW_URL', 'http://127.0.0.1:9388'),
                'ragflow_token': token,
                'dataset_ids': [dataset_id],
                'similarity_threshold': threshold,
            }
            reports.append({
                'dataset_version': data['dataset_version'],
                'dataset_sha256': hashlib.sha256(raw).hexdigest(),
                'variant': variant,
                'threshold': threshold,
                'groups': {name: summarize(group, config) for name, group in groups.items()},
            })

    passed = all(
        report['groups']['all']['query_count'] > 0
        and report['groups']['en']['query_count'] > 0
        and report['groups']['vi']['query_count'] > 0
        for report in reports
    )
    output = {
        'result': 'PASS' if passed else 'FAIL',
        'corpus_scope': 'synthetic bilingual RAGFlow calibration, holdout, and expansion datasets',
        'reports': reports,
    }
    artifact_path = os.getenv('NEXUSAI_THRESHOLD_COMPARISON_ARTIFACT')
    if artifact_path:
        path = Path(artifact_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(output, ensure_ascii=False, sort_keys=True))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
