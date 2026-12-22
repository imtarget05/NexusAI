"""Run frozen paraphrase holdout retrieval checks without tuning the threshold."""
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
    fixture = root / 'eval' / 'nexusai-rag-holdout-v2.json'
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
    refusal_results = []
    for case in refusal_cases:
        answer = answer_question(case['query'], {**config,
            'ollama_url': os.getenv('NEXUSAI_OLLAMA_URL', 'http://127.0.0.1:11434'),
            'ollama_model': os.getenv('NEXUSAI_OLLAMA_MODEL', 'qwen2.5:1.5b-instruct')})
        refusal_results.append({'query': case['query'], 'refused': not answer.get('citations') and (
                                'do not verify' in answer.get('answer', '').lower() or
                                answer.get('answer') == 'No relevant source was found; no answer was generated.')})
    result['dataset_version'] = dataset['dataset_version']
    result['dataset_sha256'] = hashlib.sha256(raw).hexdigest()
    result['threshold'] = config['similarity_threshold']
    result['expected_document_count'] = len({case['expected_document'] for case in dataset['cases'] if case.get('expected_document')})
    result['total_holdout_cases'] = len(dataset['cases'])
    result['answer_refusal_cases'] = refusal_results
    result['answer_abstain_accuracy'] = sum(item['refused'] for item in refusal_results) / len(refusal_results) if refusal_results else None
    result['result'] = 'PASS' if (result['total_cases'] == 18 and result['passed_cases'] == 18 and
                                  result['recall_at_5'] == 1.0 and result['answer_abstain_accuracy'] == 1.0 and
                                  result['expected_document_count'] == 9) else 'FAIL'
    output = os.getenv('NEXUSAI_HOLDOUT_ARTIFACT')
    if output:
        Path(output).write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({key: value for key, value in result.items() if key != 'cases'}))
    return 0 if result['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
