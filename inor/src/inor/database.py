from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Iterator


class DatabaseError(Exception):
    pass


# Each entry is one schema migration. The index (starting at 1) is stored in
# PRAGMA user_version. Never edit an existing entry, only append new ones.
MIGRATIONS: tuple[tuple[str, ...], ...] = (
    (
        """CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('admin','maintainer','user')),
            disabled INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS tokens (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id),
            token_hash TEXT NOT NULL UNIQUE,
            expires_at TEXT NOT NULL,
            revoked_at TEXT,
            created_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS packages (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            description TEXT NOT NULL DEFAULT '',
            withdrawn INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS versions (
            id INTEGER PRIMARY KEY,
            package_id INTEGER NOT NULL REFERENCES packages(id),
            version TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            size INTEGER NOT NULL,
            manifest_json TEXT NOT NULL,
            withdrawn INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            UNIQUE(package_id, version)
        )""",
        """CREATE TABLE IF NOT EXISTS dependencies (
            id INTEGER PRIMARY KEY,
            version_id INTEGER NOT NULL REFERENCES versions(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            specifier TEXT NOT NULL,
            UNIQUE(version_id, name)
        )""",
        """CREATE TABLE IF NOT EXISTS permissions (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id),
            package_id INTEGER NOT NULL REFERENCES packages(id),
            permission TEXT NOT NULL CHECK(permission IN ('read','publish')),
            UNIQUE(user_id, package_id, permission)
        )""",
        """CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY,
            actor_id INTEGER,
            action TEXT NOT NULL,
            target TEXT NOT NULL,
            details TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX IF NOT EXISTS idx_versions_package ON versions(package_id)",
        "CREATE INDEX IF NOT EXISTS idx_dependencies_version ON dependencies(version_id)",
        "CREATE INDEX IF NOT EXISTS idx_permissions_user ON permissions(user_id)",
    ),
    (
        "ALTER TABLE versions ADD COLUMN withdrawn_at TEXT",
        "CREATE INDEX IF NOT EXISTS idx_tokens_user ON tokens(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_log(created_at)",
    ),
)

SCHEMA_VERSION = len(MIGRATIONS)


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def initialize(self) -> None:
        connection = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        try:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute("PRAGMA user_version").fetchone()[0]
            if current > SCHEMA_VERSION:
                raise DatabaseError(
                    f"Database schema version {current} is newer than this software "
                    f"supports ({SCHEMA_VERSION})"
                )
            for number, statements in enumerate(MIGRATIONS, start=1):
                if number <= current:
                    continue
                for statement in statements:
                    connection.execute(statement)
                connection.execute(f"PRAGMA user_version = {number}")
            connection.execute("COMMIT")
        except BaseException:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
            raise
        finally:
            connection.close()
        self.path.chmod(0o600)

    def schema_version(self) -> int:
        with self.connect() as connection:
            return int(connection.execute("PRAGMA user_version").fetchone()[0])

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 30000")
        try:
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()


def write_audit(connection: sqlite3.Connection, actor_id: int | None, action: str,
                target: str, created_at: str, details: str = "") -> None:
    connection.execute(
        "INSERT INTO audit_log(actor_id,action,target,details,created_at) VALUES(?,?,?,?,?)",
        (actor_id, action, target, details, created_at),
    )
