import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator


MIGRATIONS: tuple[tuple[str, ...], ...] = (
    (
        """CREATE TABLE IF NOT EXISTS installed (
            name TEXT NOT NULL,
            version TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            install_path TEXT NOT NULL,
            requested INTEGER NOT NULL DEFAULT 0,
            installed_at TEXT NOT NULL,
            PRIMARY KEY(name, version)
        )""",
        """CREATE TABLE IF NOT EXISTS links (
            name TEXT NOT NULL,
            version TEXT NOT NULL,
            dep_name TEXT NOT NULL,
            dep_version TEXT NOT NULL,
            specifier TEXT NOT NULL,
            PRIMARY KEY(name, version, dep_name),
            FOREIGN KEY(name, version) REFERENCES installed(name, version) ON DELETE CASCADE
        )""",
        """CREATE TABLE IF NOT EXISTS index_cache (
            name TEXT PRIMARY KEY,
            latest TEXT NOT NULL,
            checked_at TEXT NOT NULL
        )""",
    ),
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class LocalDatabase:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        connection = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        try:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute("PRAGMA user_version").fetchone()[0]
            if current > len(MIGRATIONS):
                raise RuntimeError("Local database was created by a newer RION version")
            for number, statements in enumerate(MIGRATIONS, start=1):
                if number > current:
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

    def installed(self) -> list[sqlite3.Row]:
        with self.connect() as connection:
            return connection.execute("SELECT * FROM installed ORDER BY name, version").fetchall()

    def get(self, name: str, version: str) -> sqlite3.Row | None:
        with self.connect() as connection:
            return connection.execute(
                "SELECT * FROM installed WHERE name = ? AND version = ?", (name, version)
            ).fetchone()

    def links(self, name: str, version: str) -> dict[str, str]:
        with self.connect() as connection:
            return {row["dep_name"]: row["dep_version"] for row in connection.execute(
                "SELECT dep_name, dep_version FROM links WHERE name = ? AND version = ?",
                (name, version))}

    def dependents(self, name: str, version: str) -> list[tuple[str, str]]:
        with self.connect() as connection:
            return [(row["name"], row["version"]) for row in connection.execute(
                "SELECT name, version FROM links WHERE dep_name = ? AND dep_version = ? "
                "ORDER BY name, version", (name, version))]
