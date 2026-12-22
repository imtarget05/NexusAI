"""Focused integrity checks for the local SQLite restore rehearsal."""
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from nexusai_gateway import _evaluation_database
from scripts.e2e_nexus_restore import database_fingerprint, main, table_counts
from scripts.e2e_nexus_restore_fixture import main as populated_fixture_main


class RestoreFingerprintTests(unittest.TestCase):
    def test_fingerprint_detects_value_change_with_unchanged_row_count(self):
        with tempfile.TemporaryDirectory(prefix='nexusai-restore-fingerprint-') as directory:
            database = Path(directory) / 'fixture.sqlite3'
            with sqlite3.connect(database) as db:
                db.execute('CREATE TABLE fixture (id INTEGER PRIMARY KEY, value TEXT NOT NULL)')
                db.execute('INSERT INTO fixture VALUES (1, "before")')
            before = database_fingerprint(database)

            with sqlite3.connect(database) as db:
                db.execute('UPDATE fixture SET value=? WHERE id=1', ('after',))
            after = database_fingerprint(database)

            self.assertNotEqual(before, after)
            with sqlite3.connect(database) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM fixture').fetchone()[0], 1)

    def test_fingerprint_is_stable_for_unchanged_database(self):
        with tempfile.TemporaryDirectory(prefix='nexusai-restore-fingerprint-') as directory:
            database = Path(directory) / 'fixture.sqlite3'
            with sqlite3.connect(database) as db:
                db.execute('CREATE TABLE fixture (id INTEGER PRIMARY KEY, payload BLOB)')
                db.execute('INSERT INTO fixture VALUES (1, ?)', (b'\x00synthetic\xff',))

            self.assertEqual(database_fingerprint(database), database_fingerprint(database))

    def test_quoted_schema_identifiers_cannot_escape_restore_queries(self):
        with tempfile.TemporaryDirectory(prefix='nexusai-restore-identifiers-') as directory:
            database = Path(directory) / 'fixture.sqlite3'
            with sqlite3.connect(database) as db:
                db.execute('CREATE TABLE victim (id INTEGER PRIMARY KEY)')
                db.execute('INSERT INTO victim VALUES (1)')
                db.execute('CREATE TABLE "strange""; DROP TABLE victim; --" (value TEXT)')
                db.execute('INSERT INTO "strange""; DROP TABLE victim; --" VALUES (?)', ('synthetic',))

            counts = table_counts(database)
            fingerprint = database_fingerprint(database)

            self.assertEqual(counts['victim'], 1)
            self.assertEqual(counts['strange"; DROP TABLE victim; --'], 1)
            self.assertEqual(len(fingerprint), 64)
            with sqlite3.connect(database) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM victim').fetchone()[0], 1)


class RestoreCliSafetyTests(unittest.TestCase):
    def test_missing_source_path_fails_before_any_database_read(self):
        with patch('scripts.e2e_nexus_restore.database_fingerprint') as fingerprint, \
             patch('sys.stderr', new_callable=io.StringIO), self.assertRaises(SystemExit) as raised:
            main([])

        self.assertEqual(raised.exception.code, 2)
        fingerprint.assert_not_called()

    def test_nonexistent_source_path_fails_before_database_read(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch('scripts.e2e_nexus_restore.database_fingerprint') as fingerprint, \
             patch('sys.stderr', new_callable=io.StringIO):
            missing = Path(directory) / 'does-not-exist.sqlite3'
            with self.assertRaises(SystemExit) as raised:
                main(['--source-db', str(missing)])

        self.assertEqual(raised.exception.code, 2)
        fingerprint.assert_not_called()


class PopulatedRestoreFixtureTests(unittest.TestCase):
    def test_populated_synthetic_source_restores_without_persistent_state(self):
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(populated_fixture_main(), 0)

        result = json.loads(output.getvalue())
        restore = result['restore_rehearsal']
        self.assertEqual(result['result'], 'PASS')
        self.assertTrue(result['temporary_source_removed'])
        self.assertFalse(result['network_model_or_shared_service_calls'])
        self.assertEqual(restore['source_tables']['evaluations'], 1)
        self.assertEqual(restore['source_tables']['model_usage'], 1)
        self.assertEqual(restore['source_tables']['document_acls'], 1)
        self.assertEqual(restore['source_tables']['model_circuit_breakers'], 1)
        self.assertEqual(restore['source_tables'], restore['restored_tables'])
        self.assertTrue(restore['open_model_breaker_restored'])
        self.assertTrue(restore['source_logically_unchanged'])
        self.assertTrue(restore['source_matches_staged_snapshot'])
        self.assertTrue(restore['restored_snapshot_matches_staged'])
        self.assertTrue(restore['sqlite_integrity_checks_passed'])


class ExplicitSourcePreservationTests(unittest.TestCase):
    def test_explicit_source_is_unchanged_when_fixture_rows_are_staged(self):
        with tempfile.TemporaryDirectory(prefix='nexusai-restore-source-preservation-') as directory:
            source = Path(directory) / 'gateway.sqlite3'
            with _evaluation_database({'evaluation_db_path': str(source)}):
                pass
            before = database_fingerprint(source)
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(main(['--source-db', str(source)]), 0)

            result = json.loads(output.getvalue())
            self.assertEqual(result['result'], 'PASS')
            self.assertEqual(result['source_tables']['evaluations'], 0)
            self.assertEqual(result['staged_tables']['evaluations'], 1)
            self.assertTrue(result['source_logically_unchanged'])
            self.assertFalse(result['source_matches_staged_snapshot'])
            self.assertTrue(result['restored_snapshot_matches_staged'])
            self.assertEqual(database_fingerprint(source), before)

if __name__ == '__main__':
    unittest.main()
