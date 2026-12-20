from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from packages.memory.store import APPLICATION_ID, SCHEMA_VERSION, StoreError, _migrate, open_store


class StoreTest(unittest.TestCase):
    def test_default_memory_fts5_smoke(self):
        with closing(open_store()) as connection:
            self.assertEqual(connection.execute("PRAGMA application_id").fetchone()[0], APPLICATION_ID)
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
            connection.execute("INSERT INTO memory_search(rowid, text) VALUES(?, ?)", (17, "synthetic sample"))
            self.assertEqual(
                connection.execute("SELECT rowid FROM memory_search WHERE memory_search MATCH ?", ("sample",)).fetchall(),
                [(17,)],
            )
        with closing(open_store()) as fresh:
            self.assertEqual(fresh.execute("SELECT rowid FROM memory_search").fetchall(), [])

    def test_file_reopen_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "local-test.sqlite3"
            with closing(open_store(path)) as connection:
                schema = connection.execute("SELECT name, sql FROM sqlite_schema ORDER BY name").fetchall()
            with closing(open_store(path)) as connection:
                self.assertEqual(schema, connection.execute("SELECT name, sql FROM sqlite_schema ORDER BY name").fetchall())
                self.assertEqual(connection.execute("SELECT rowid FROM memory_search").fetchall(), [])

    def test_transaction_rolls_back_and_retries_after_ddl_failure(self):
        with closing(sqlite3.connect(":memory:")) as connection:
            def fail_version_write(action, name, value, *_):
                return sqlite3.SQLITE_DENY if (
                    action == sqlite3.SQLITE_PRAGMA and name == "user_version" and value is not None
                ) else sqlite3.SQLITE_OK

            connection.set_authorizer(fail_version_write)
            with self.assertRaises(sqlite3.DatabaseError):
                _migrate(connection)
            connection.set_authorizer(None)
            self.assertFalse(connection.in_transaction)
            self.assertEqual(connection.execute("PRAGMA application_id").fetchone()[0], 0)
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT name FROM sqlite_schema").fetchall(), [])
            _migrate(connection)
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)

    def test_refuses_to_modify_unrelated_or_newer_database(self):
        with tempfile.TemporaryDirectory() as directory:
            unrelated = Path(directory) / "unrelated.sqlite3"
            with closing(sqlite3.connect(unrelated)) as connection:
                connection.execute("CREATE TABLE sqliteX(n INTEGER)")
            with self.assertRaises(StoreError):
                open_store(unrelated)
            with closing(sqlite3.connect(unrelated)) as connection:
                self.assertEqual(connection.execute("SELECT name FROM sqlite_schema").fetchall(), [("sqliteX",)])
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 0)
            newer = Path(directory) / "newer.sqlite3"
            with closing(open_store(newer)) as connection:
                connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
            with self.assertRaises(StoreError):
                open_store(newer)
            with closing(sqlite3.connect(newer)) as connection:
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION + 1)
