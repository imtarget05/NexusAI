"""Run the frozen 29-query calibration set and three out-of-domain refusals."""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nexusai_gateway import answer_question, run_evaluation


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    fixture = root / 'eval' / 'nexusai-rag-calibration-v3.json'
    raw = fixture.read_bytes()
    dataset = json.loads(raw)
    config = {
        'ragflow_url': os.getenv('NEXUSAI_RAGFLOW_URL', 'http://127.0.0.1:9388'),
        'ragflow_token': os.environ['NEXUSAI_RAGFLOW_TOKEN'],
        'dataset_ids': [os.environ['NEXUSAI_DATASET_ID']],
        'similarity_threshold': float(os.getenv('NEXUSAI_SIMILARITY_THRESHOLD', '0.15')),
    }
    retrieval_cases = [case for case in dataset['cases'] if not case.get('expect_empty')]
    refusal_cases = [case for case in dataset['cases'] if case.get('expect_empty')]
    result = run_evaluation(retrieval_cases, config)
    refusals = []
    for case in refusal_cases:
        answer = answer_question(case['query'], {**config,
            'ollama_url': os.getenv('NEXUSAI_OLLAMA_URL', 'http://127.0.0.1:11434'),
            'ollama_model': os.getenv('NEXUSAI_OLLAMA_MODEL', 'qwen2.5:1.5b-instruct')})
        refusals.append({'query': case['query'], 'refused': not answer.get('citations') and
                         ('do not verify' in answer.get('answer', '').lower() or
                          answer.get('answer') == 'No relevant source was found; no answer was generated.')})
    result.update({'dataset_version': dataset['dataset_version'], 'dataset_sha256': hashlib.sha256(raw).hexdigest(),
                   'threshold': config['similarity_threshold'], 'answer_refusal_cases': refusals,
                   'answer_abstain_accuracy': sum(item['refused'] for item in refusals) / len(refusals) if refusals else None})
    result['result'] = 'PASS' if (result['total_cases'] == 29 and result['recall_at_5'] >= 0.85 and
                                  result['citation_accuracy'] >= 0.90 and result['answer_abstain_accuracy'] == 1.0) else 'FAIL'
    output = os.getenv('NEXUSAI_CALIBRATION_ARTIFACT')
    if output:
        Path(output).write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({key: value for key, value in result.items() if key != 'cases'}))
    return 0 if result['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
