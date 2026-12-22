import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = (ROOT / 'fixtures').resolve()


def read_fixture(name):
    if not isinstance(name, str) or not name.strip():
        raise ValueError('fixture path must be a non-empty string')
    path = (FIXTURES / name).resolve()
    if not path.is_relative_to(FIXTURES):
        raise ValueError('fixture path escapes fixture directory')
    return path.read_text()


class ExpandedCorpusContractTests(unittest.TestCase):
    def test_expansion_cases_are_bilingual_grounded_and_out_of_domain_balanced(self):
        dataset = json.loads((ROOT / 'eval/nexusai-rag-expansion-v1.json').read_text())
        cases = dataset['cases']
        answerable = [case for case in cases if not case.get('expect_empty')]
        out_of_domain = [case for case in cases if case.get('expect_empty')]
        self.assertIsInstance(cases, list)
        self.assertEqual(dataset['dataset_version'], 'nexusai-synthetic-expansion-v1')
        self.assertEqual(len(answerable), 14)
        self.assertEqual(len(out_of_domain), 4)
        self.assertEqual([sum(case['language'] == language for case in answerable)
                          for language in ('en', 'vi')], [7, 7])
        self.assertEqual([sum(case['language'] == language for case in out_of_domain)
                          for language in ('en', 'vi')], [2, 2])

        seen_queries = set()
        for case in cases:
            self.assertIn(case.get('language'), {'en', 'vi'})
            query = case.get('query')
            self.assertIsInstance(query, str)
            self.assertTrue(query.strip())
            normalized_query = query.strip().casefold()
            self.assertNotIn((case['language'], normalized_query), seen_queries)
            seen_queries.add((case['language'], normalized_query))

        for case in answerable:
            document = case.get('expected_document')
            self.assertIsInstance(document, str)
            source_path = (FIXTURES / document).resolve()
            self.assertTrue(source_path.is_relative_to(FIXTURES), case['query'])
            self.assertTrue(source_path.is_file(), case['query'])
            source = read_fixture(document).casefold()
            expected_terms = case.get('expected_terms', [])
            term_groups = case.get('expected_term_groups', [])
            self.assertIsInstance(expected_terms, list, case['query'])
            self.assertIsInstance(term_groups, list, case['query'])
            self.assertTrue(expected_terms or term_groups, case['query'])
            self.assertTrue(all(isinstance(term, str) and term.strip() for term in expected_terms), case['query'])
            self.assertTrue(all(isinstance(group, list) and group for group in term_groups), case['query'])
            for term in expected_terms:
                self.assertIn(term.casefold(), source, case['query'])
            for group in term_groups:
                self.assertTrue(all(isinstance(term, str) and term.strip() for term in group), case['query'])
                self.assertTrue(any(term.casefold() in source for term in group), case['query'])

        for case in out_of_domain:
            self.assertNotIn('expected_document', case, case['query'])
            self.assertFalse(case.get('expected_terms'), case['query'])
            self.assertFalse(case.get('expected_term_groups'), case['query'])

        self.assertEqual(
            {case['expected_document'] for case in answerable},
            {
                'nexusai_synthetic_accessibility.txt',
                'nexusai_synthetic_accessibility_vi.txt',
                'nexusai_synthetic_disruption.txt',
                'nexusai_synthetic_disruption_vi.txt',
                'nexusai_synthetic_luggage.txt',
                'nexusai_synthetic_support.txt',
                'nexusai_synthetic_support_vi.txt',
                'nexusai_synthetic_changes_vi.txt',
            },
        )

    def test_expansion_v2_adds_bilingual_document_coverage_and_boundary_abstentions(self):
        v1 = json.loads((ROOT / 'eval/nexusai-rag-expansion-v1.json').read_text())
        dataset = json.loads((ROOT / 'eval/nexusai-rag-expansion-v2.json').read_text())
        cases = dataset['cases']
        answerable = [case for case in cases if not case.get('expect_empty')]
        abstentions = [case for case in cases if case.get('expect_empty')]

        self.assertEqual(dataset['dataset_version'], 'nexusai-synthetic-expansion-v2')
        self.assertEqual((len(answerable), len(abstentions)), (18, 8))
        self.assertEqual([sum(case['language'] == language for case in answerable)
                          for language in ('en', 'vi')], [9, 9])
        self.assertEqual([sum(case['language'] == language for case in abstentions)
                          for language in ('en', 'vi')], [4, 4])
        identities = {(case['language'], case['query'].strip().casefold()) for case in cases}
        self.assertEqual(len(identities), len(cases))
        self.assertTrue(
            {(case['language'], case['query'].strip().casefold()) for case in v1['cases']}
            <= identities
        )
        self.assertEqual(
            {case['expected_document'] for case in answerable},
            {
                'nexusai_synthetic_accessibility.txt',
                'nexusai_synthetic_accessibility_vi.txt',
                'nexusai_synthetic_changes.txt',
                'nexusai_synthetic_changes_vi.txt',
                'nexusai_synthetic_disruption.txt',
                'nexusai_synthetic_disruption_vi.txt',
                'nexusai_synthetic_luggage.txt',
                'nexusai_synthetic_luggage_vi.txt',
                'nexusai_synthetic_schedule.txt',
                'nexusai_synthetic_schedule_vi.txt',
                'nexusai_synthetic_support.txt',
                'nexusai_synthetic_support_vi.txt',
            },
        )

        for case in answerable:
            with self.subTest(query=case['query']):
                document = case.get('expected_document')
                self.assertIsInstance(document, str)
                source_path = (FIXTURES / document).resolve()
                self.assertTrue(source_path.is_relative_to(FIXTURES))
                source = read_fixture(document).casefold()
                terms = case.get('expected_terms', [])
                groups = case.get('expected_term_groups', [])
                self.assertTrue(terms or groups)
                self.assertTrue(all(term.casefold() in source for term in terms))
                self.assertTrue(all(any(term.casefold() in source for term in group) for group in groups))

        for case in abstentions:
            with self.subTest(query=case['query']):
                self.assertNotIn('expected_document', case)
                self.assertFalse(case.get('expected_terms'))
                self.assertFalse(case.get('expected_term_groups'))

    def test_bootstrap_verifies_every_expansion_v2_source_fixture(self):
        from scripts.e2e_nexus_ingestion import REQUIRED_CONTENT_MARKERS

        dataset = json.loads((ROOT / 'eval/nexusai-rag-expansion-v2.json').read_text())
        expected_documents = {case['expected_document'] for case in dataset['cases']
                              if not case.get('expect_empty')}
        bootstrap_documents = {path.name for path in FIXTURES.glob('nexusai_synthetic_*.txt')}

        self.assertTrue(expected_documents <= set(REQUIRED_CONTENT_MARKERS))
        self.assertEqual(bootstrap_documents, set(REQUIRED_CONTENT_MARKERS))

    def test_fixture_reference_rejects_paths_outside_the_corpus(self):
        with self.assertRaisesRegex(ValueError, 'escapes fixture directory'):
            read_fixture('../README.md')


if __name__ == '__main__':
    unittest.main()
