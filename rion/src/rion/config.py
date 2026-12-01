import json
import os
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .errors import ConfigError


LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def rion_home() -> Path:
    return Path(os.getenv("RION_HOME") or Path.home() / ".local" / "share" / "rion")


def check_transport(server: str, allow_insecure: bool) -> None:
    parts = urlsplit(server)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise ConfigError(f"Invalid server URL: {server!r}")
    if parts.scheme == "http" and parts.hostname not in LOCAL_HOSTS and not allow_insecure:
        raise ConfigError(
            "Refusing to send credentials over plain HTTP. Use an https:// URL, or run "
            "'rion config allow-insecure on' for a trusted network."
        )


class Config:
    def __init__(self, path: Path | None = None) -> None:
        if path is not None:
            self.path = path
        elif os.getenv("RION_CONFIG"):
            self.path = Path(os.environ["RION_CONFIG"])
        elif os.getenv("RION_HOME"):
            self.path = Path(os.environ["RION_HOME"]) / "config.json"
        else:
            self.path = Path.home() / ".config" / "rion" / "config.json"

    def load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {}
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ConfigError(f"Cannot read configuration {self.path}: {exc}") from exc
        return value if isinstance(value, dict) else {}

    def save(self, value: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(dir=self.path.parent, prefix=".config-")
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(value, handle, sort_keys=True, indent=2)
            os.chmod(temporary, 0o600)
            os.replace(temporary, self.path)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise

    def update(self, **changes: Any) -> None:
        value = self.load()
        for key, item in changes.items():
            if item is None:
                value.pop(key, None)
            else:
                value[key] = item
        self.save(value)

    def set_server(self, server: str) -> None:
        check_transport(server, True)
        self.update(server=server.rstrip("/"))

    def set_token(self, token: str | None) -> None:
        self.update(token=token)

    def install_root(self) -> Path:
        configured = self.load().get("install_root")
        return Path(configured) if configured else rion_home() / "packages"

    def database_path(self) -> Path:
        return rion_home() / "rion.db"
