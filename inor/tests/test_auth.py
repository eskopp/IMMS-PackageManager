import tempfile
import unittest
from pathlib import Path

from inor.auth import (create_token, hash_password, hash_token, validate_password,
                       validate_username, verify_password)
from inor.database import Database


class HashingTests(unittest.TestCase):
    def test_password_and_token_hashing(self) -> None:
        password_hash = hash_password("A-long-test-password")
        self.assertTrue(verify_password("A-long-test-password", password_hash))
        self.assertFalse(verify_password("wrong-password", password_hash))
        self.assertFalse(verify_password("anything", "not-a-hash"))
        token = create_token()
        self.assertNotEqual(token, hash_token(token))
        self.assertEqual(hash_token(token), hash_token(token))

    def test_argon2id_is_used(self) -> None:
        self.assertTrue(hash_password("A-long-test-password").startswith("$argon2id$"))

    def test_input_validation(self) -> None:
        with self.assertRaises(ValueError):
            validate_password("short")
        with self.assertRaises(ValueError):
            validate_username("has space")
        validate_username("erik.skopp@example-1")


class DatabaseTests(unittest.TestCase):
    def test_schema_initializes_and_is_versioned(self) -> None:
        from inor.database import SCHEMA_VERSION
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "test.db")
            self.assertEqual(database.schema_version(), SCHEMA_VERSION)
            with database.connect() as connection:
                tables = {row[0] for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertTrue({"users", "tokens", "packages", "versions", "dependencies",
                             "permissions", "audit_log"} <= tables)
            Database(Path(directory) / "test.db")

    def test_migration_from_version_one(self) -> None:
        import sqlite3
        from inor.database import MIGRATIONS
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "old.db"
            connection = sqlite3.connect(path)
            for statement in MIGRATIONS[0]:
                connection.execute(statement)
            connection.execute("PRAGMA user_version = 1")
            connection.commit()
            connection.close()
            database = Database(path)
            self.assertEqual(database.schema_version(), len(MIGRATIONS))
            with database.connect() as conn:
                columns = {row[1] for row in conn.execute("PRAGMA table_info(versions)")}
            self.assertIn("withdrawn_at", columns)

    def test_database_newer_than_software_is_refused(self) -> None:
        import sqlite3
        from inor.database import DatabaseError
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "future.db"
            connection = sqlite3.connect(path)
            connection.execute("PRAGMA user_version = 999")
            connection.close()
            with self.assertRaises(DatabaseError):
                Database(path)

    def test_foreign_keys_are_enforced(self) -> None:
        import sqlite3
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "fk.db")
            with self.assertRaises(sqlite3.IntegrityError):
                with database.connect() as connection:
                    connection.execute(
                        "INSERT INTO tokens(user_id,token_hash,expires_at,created_at) "
                        "VALUES(999,'h','x','x')")
