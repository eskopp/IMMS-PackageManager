from dataclasses import dataclass
from pathlib import Path
import os


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    database_path: Path
    archive_dir: Path
    token_ttl_hours: int
    require_https: bool = False
    max_archive_bytes: int = 2 * 1024 * 1024 * 1024

    @classmethod
    def from_env(cls) -> "Settings":
        data_dir = Path(os.getenv("INOR_DATA_DIR", "/var/lib/inor"))
        token_ttl_hours = int(os.getenv("INOR_TOKEN_TTL_HOURS", "24"))
        if token_ttl_hours < 1:
            raise ValueError("INOR_TOKEN_TTL_HOURS must be at least 1")
        return cls(
            database_path=Path(os.getenv("INOR_DATABASE", data_dir / "inor.db")),
            archive_dir=Path(os.getenv("INOR_ARCHIVE_DIR", data_dir / "archives")),
            token_ttl_hours=token_ttl_hours,
            require_https=_env_bool("INOR_REQUIRE_HTTPS", False),
            max_archive_bytes=int(os.getenv("INOR_MAX_ARCHIVE_MB", "2048")) * 1024 * 1024,
        )
