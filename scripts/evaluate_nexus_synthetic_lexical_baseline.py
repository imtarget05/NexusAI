"""Measure a small local lexical baseline against the frozen synthetic eval set.

This uses the production evaluation scorer but not RAGFlow, embeddings, a model,
network, or a database. Results are diagnostic baseline metrics only.
"""
import hashlib
import json
import math
import re
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nexusai_gateway import run_evaluation

DATASET_PATH = ROOT / 'eval' / 'nexusai-rag-expansion-v1.json'
FIXTURE_DIR = ROOT / 'fixtures'


def tokens(value: str) -> Counter:
    return Counter(re.findall(r'[^\W_]+', value.casefold(), flags=re.UNICODE))


def summarize_cases(cases: list[dict]) -> dict:
    answerable = [case for case in cases if case['expected_documents']]
    ood = [case for case in cases if case['expect_empty']]
    citation_values = [case['citation_correct'] for case in answerable]
    abstain_values = [case['abstain_correct'] for case in ood]
    denominator = len(cases)
    return {
        'case_count': denominator,
        'answerable_count': len(answerable),
        'ood_count': len(ood),
        'passed_cases': sum(case['passed'] for case in cases),
        'retrieval_hit_rate': round(sum(case['passed'] for case in cases) / denominator, 4) if denominator else None,
        **{f'recall_at_{k}': round(sum(
            any(document in case['retrieved_documents'][:k] for document in case['expected_documents'])
            for case in answerable) / len(answerable), 4) if answerable else None for k in (1, 3, 5, 10)},
        'mrr': round(sum(case['document_reciprocal_rank'] for case in answerable) / len(answerable), 4) if answerable else None,
        'citation_accuracy': round(sum(citation_values) / len(citation_values), 4) if citation_values else None,
        'abstain_accuracy': round(sum(abstain_values) / len(abstain_values), 4) if abstain_values else None,
        'max_similarity': similarity_summary([case['max_similarity'] for case in cases]),
    }


def similarity_summary(values: list[float]) -> dict:
    if not values:
        return {'count': 0, 'min': None, 'median': None, 'max': None}
    return {'count': len(values), 'min': round(min(values), 4),
            'median': round(median(values), 4), 'max': round(max(values), 4)}


def main(dataset_path: Path = DATASET_PATH) -> int:
    dataset = json.loads(dataset_path.read_text(encoding='utf-8'))
    cases = dataset['cases']
    documents = []
    for path in sorted(FIXTURE_DIR.glob('*.txt')):
        content = path.read_text(encoding='utf-8')
        documents.append((path.name, content, tokens(content)))

    def retrieve(query: str, _config: dict) -> list[dict]:
        query_terms = tokens(query)
        query_norm = math.sqrt(sum(count * count for count in query_terms.values()))
        ranked = []
        for name, content, document_terms in documents:
            dot = sum(count * document_terms.get(term, 0) for term, count in query_terms.items())
            document_norm = math.sqrt(sum(count * count for count in document_terms.values()))
            score = dot / (query_norm * document_norm) if dot and query_norm and document_norm else 0.0
            if score > 0:
                ranked.append({'id': name, 'document_keyword': name, 'content': content, 'similarity': score})
        return sorted(ranked, key=lambda item: (-item['similarity'], item['document_keyword']))[:10]

    # `language` is dataset metadata, not an evaluation endpoint field.
    scorer_cases = [{key: value for key, value in case.items() if key != 'language'} for case in cases]
    with patch('nexusai_gateway.search_knowledge', side_effect=retrieve):
        result = run_evaluation(scorer_cases, {})

    answerable = [case for case in result['cases'] if not case['expect_empty']]
    ood = [case for case in result['cases'] if case['expect_empty']]
    by_language = {}
    for language in ('en', 'vi'):
        by_language[language] = summarize_cases([
            {**scored, 'expect_empty': source.get('expect_empty', False)}
            for source, scored in zip(cases, result['cases']) if source['language'] == language
        ])
    report = {
        'observed_at_utc': datetime.now(UTC).isoformat(timespec='seconds').replace('+00:00', 'Z'),
        'baseline': 'unicode-token TF cosine over checked-in .txt fixtures, top 10',
        'dataset_version': dataset['dataset_version'],
        'dataset_sha256': hashlib.sha256(dataset_path.read_bytes()).hexdigest(),
        'fixture_count': len(documents),
        'fixture_sha256': {name: hashlib.sha256((FIXTURE_DIR / name).read_bytes()).hexdigest()
                           for name, _, _ in documents},
        'case_count': result['total_cases'],
        'answerable_count': len(answerable),
        'ood_count': len(ood),
        'metrics': {key: result[key] for key in (
            'passed_cases', 'retrieval_hit_rate', 'recall_at_1', 'recall_at_3',
            'recall_at_5', 'recall_at_10', 'mrr', 'citation_accuracy', 'abstain_accuracy')},
        'metrics_by_language': by_language,
        'max_similarity_by_class': {
            'answerable': similarity_summary([case['max_similarity'] for case in answerable]),
            'out_of_domain': similarity_summary([case['max_similarity'] for case in ood]),
        },
        'case_max_similarity': [
            {'language': source['language'], 'query': scored['query'],
             'expected_documents': scored['expected_documents'],
             'expect_empty': scored['expect_empty'], 'max_similarity': scored['max_similarity']}
            for source, scored in zip(cases, result['cases'])
        ],
        'failed_cases': [{'query': case['query'], 'expected_documents': case['expected_documents'],
                          'retrieved_documents': case['retrieved_documents'],
                          'terms_correct': case['terms_correct'], 'abstain_correct': case['abstain_correct']}
                         for case in result['cases'] if not case['passed']],
        'scope': 'offline in-process fixture baseline; no RAGFlow, embedding, model, network, DB or shared service',
        'limits': [
            'This lexical baseline is not the configured RAGFlow retrieval implementation.',
            'The cases and source documents are synthetic; no human review or production quality is established.',
            'The scorer checks expected document and literal answer terms; it does not grade generated answers.',
            'Lexical max-similarity scores are diagnostic and are not comparable to RAGFlow similarity scores or thresholds.',
            'No timing metric is reported because the in-process mock is not a retrieval latency measurement.',
        ],
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='Score synthetic RAG fixtures with an offline lexical baseline.')
    parser.add_argument('--dataset', type=Path, default=DATASET_PATH,
                        help='evaluation JSON (defaults to the frozen expansion-v1 dataset)')
    raise SystemExit(main(parser.parse_args().dataset))
