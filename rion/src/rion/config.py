"""RION settings.

All user settings live in one documented INI file (``config.ini``). The login token is kept
apart in ``credentials.ini`` next to it, readable only by the owner. The effective value of a
setting is taken from, in this order: the command line, environment variables, the
configuration file, the built-in default.
"""
import configparser
import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlsplit

from .archive import Limits, MAX_ARCHIVE_SIZE, MAX_MEMBER_SIZE, MAX_MEMBERS, MAX_TOTAL_SIZE
from .errors import ConfigError


LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
MIB = 1024 * 1024
CONFIG_NAME = "config.ini"
CREDENTIALS_NAME = "credentials.ini"
LEGACY_NAME = "config.json"


@dataclass(frozen=True)
class Setting:
    section: str
    key: str
    kind: str  # "str", "bool", "int" or "path"
    default: Any
    description: str
    minimum: int | None = None
    maximum: int | None = None

    @property
    def name(self) -> str:
        return f"{self.section}.{self.key}"


SETTINGS: tuple[Setting, ...] = (
    Setting("server", "url", "str", "",
            "Address of the INOR server, for example https://packages.example.org"),
    Setting("server", "allow_insecure", "bool", False,
            "Allow plain http:// to hosts other than localhost. Passwords and tokens then\n"
            "travel unencrypted, so use this only on a network you trust."),
    Setting("server", "timeout", "int", 30,
            "Seconds to wait for the server before giving up.", 1, 3600),
    Setting("paths", "data_dir", "path", "",
            "Directory for the local state (rion.db) and the default install root.\n"
            "Empty means ~/.local/share/rion. The environment variable RION_HOME overrides it."),
    Setting("paths", "install_root", "path", "",
            "Directory that receives the installed packages, one folder per version.\n"
            "Empty means the folder 'packages' inside data_dir."),
    Setting("limits", "max_archive_mb", "int", MAX_ARCHIVE_SIZE // MIB,
            "Largest package archive RION accepts, in MiB.", 1, None),
    Setting("limits", "max_file_mb", "int", MAX_MEMBER_SIZE // MIB,
            "Largest single file inside an archive, in MiB.", 1, None),
    Setting("limits", "max_unpacked_mb", "int", MAX_TOTAL_SIZE // MIB,
            "Largest total size of an archive's contents after unpacking, in MiB.", 1, None),
    Setting("limits", "max_members", "int", MAX_MEMBERS,
            "Largest number of files and folders inside one archive.", 1, None),
    Setting("output", "verbose", "bool", False,
            "Print progress messages. The command line option -v does the same."),
)
BY_NAME: dict[str, Setting] = {setting.name: setting for setting in SETTINGS}
SECTIONS: tuple[str, ...] = tuple(dict.fromkeys(setting.section for setting in SETTINGS))

TEMPLATE_HEADER = """\
# RION configuration
#
# Every setting is optional. To change one, remove the "#" in front of its line and edit
# the value. Settings given on the command line or in environment variables win over this
# file. The login token is NOT stored here. It lives in credentials.ini next to this file
# and is readable only by you.
#
# Show the values RION really uses:   rion config show
# Show where the files are:           rion config path
"""


def check_transport(server: str, allow_insecure: bool) -> None:
    parts = urlsplit(server)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise ConfigError(f"Invalid server URL: {server!r}")
    if parts.scheme == "http" and parts.hostname not in LOCAL_HOSTS and not allow_insecure:
        raise ConfigError(
            "Refusing to send credentials over plain HTTP. Use an https:// URL, or set "
            "'allow_insecure = true' in the [server] section of the configuration file "
            "('rion config set server.allow_insecure true') for a trusted network."
        )


def parse_value(setting: Setting, raw: str, where: str) -> Any:
    text = raw.strip()
    try:
        if setting.kind == "bool":
            lowered = text.lower()
            if lowered in {"1", "true", "yes", "on"}:
                return True
            if lowered in {"0", "false", "no", "off"}:
                return False
            raise ValueError("expected true or false")
        if setting.kind == "int":
            try:
                number = int(text)
            except ValueError:
                raise ValueError("expected a whole number") from None
            if setting.minimum is not None and number < setting.minimum:
                raise ValueError(f"must be at least {setting.minimum}")
            if setting.maximum is not None and number > setting.maximum:
                raise ValueError(f"must be at most {setting.maximum}")
            return number
        if setting.kind == "path":
            return Path(text).expanduser() if text else None
        return text
    except ValueError as exc:
        raise ConfigError(f"{where}: invalid value {raw!r} for {setting.name}: {exc}") from exc


def config_file_path(explicit: Path | None = None,
                     environment: Mapping[str, str] | None = None) -> Path:
    env = os.environ if environment is None else environment
    if explicit is not None:
        return explicit.expanduser()
    if env.get("RION_CONFIG"):
        return Path(env["RION_CONFIG"]).expanduser()
    if env.get("RION_HOME"):
        return Path(env["RION_HOME"]).expanduser() / CONFIG_NAME
    return Path.home() / ".config" / "rion" / CONFIG_NAME


def credentials_file_path(config_file: Path) -> Path:
    return config_file.with_name(CREDENTIALS_NAME)


@dataclass(frozen=True)
class Settings:
    values: dict[str, Any]
    sources: dict[str, str]
    data_dir: Path
    install_root: Path
    config_file: Path
    credentials_file: Path

    @property
    def server_url(self) -> str:
        return str(self.values["server.url"]).rstrip("/")

    @property
    def allow_insecure(self) -> bool:
        return bool(self.values["server.allow_insecure"])

    @property
    def timeout(self) -> int:
        return int(self.values["server.timeout"])

    @property
    def verbose(self) -> bool:
        return bool(self.values["output.verbose"])

    @property
    def database_path(self) -> Path:
        return self.data_dir / "rion.db"

    @property
    def limits(self) -> Limits:
        return Limits(
            max_archive_size=int(self.values["limits.max_archive_mb"]) * MIB,
            max_member_size=int(self.values["limits.max_file_mb"]) * MIB,
            max_total_size=int(self.values["limits.max_unpacked_mb"]) * MIB,
            max_members=int(self.values["limits.max_members"]),
        )

    def display(self, name: str) -> str:
        if name == "paths.data_dir":
            return str(self.data_dir)
        if name == "paths.install_root":
            return str(self.install_root)
        value = self.values[name]
        if isinstance(value, bool):
            return "true" if value else "false"
        return str(value) if value != "" else "(not set)"


def _read_file(path: Path) -> dict[str, str]:
    """Read and strictly validate the INI file. Returns {"section.key": raw value}."""
    if not path.exists():
        return {}
    parser = configparser.ConfigParser(interpolation=None, strict=True)
    try:
        parser.read_string(path.read_text(encoding="utf-8"), source=str(path))
    except (OSError, UnicodeDecodeError, configparser.Error) as exc:
        raise ConfigError(f"Cannot read configuration {path}: {exc}") from exc
    found: dict[str, str] = {}
    for section in parser.sections():
        if section not in SECTIONS:
            raise ConfigError(f"{path}: unknown section [{section}] "
                              f"(known sections: {', '.join(SECTIONS)})")
        for key, raw in parser.items(section):
            name = f"{section}.{key}"
            if name not in BY_NAME:
                known = ", ".join(s.key for s in SETTINGS if s.section == section)
                raise ConfigError(f"{path}: unknown setting '{key}' in [{section}] "
                                  f"(known settings there: {known})")
            found[name] = raw
    return found


def load_settings(config_file: Path | None = None,
                  environment: Mapping[str, str] | None = None,
                  overrides: Mapping[str, Any] | None = None) -> Settings:
    env = os.environ if environment is None else environment
    path = config_file_path(config_file, env)
    migrate_legacy(path)
    raw_values = _read_file(path)
    values: dict[str, Any] = {}
    sources: dict[str, str] = {}
    for setting in SETTINGS:
        if setting.name in raw_values:
            values[setting.name] = parse_value(setting, raw_values[setting.name], str(path))
            sources[setting.name] = "file"
        else:
            values[setting.name] = setting.default
            sources[setting.name] = "default"
    if env.get("RION_HOME"):
        values["paths.data_dir"] = Path(env["RION_HOME"]).expanduser()
        sources["paths.data_dir"] = "env"
    for name, value in (overrides or {}).items():
        if name not in BY_NAME:
            raise ConfigError(f"Unknown setting {name}")
        values[name] = value
        sources[name] = "cli"
    data_dir = values["paths.data_dir"] or Path.home() / ".local" / "share" / "rion"
    install_root = values["paths.install_root"] or data_dir / "packages"
    return Settings(values=values, sources=sources, data_dir=Path(data_dir),
                    install_root=Path(install_root), config_file=path,
                    credentials_file=credentials_file_path(path))


def render_template() -> str:
    """A commented configuration file that lists every setting with its default."""
    lines = [TEMPLATE_HEADER.rstrip("\n")]
    for section in SECTIONS:
        lines.append(f"\n[{section}]")
        for setting in (s for s in SETTINGS if s.section == section):
            lines.append("")
            lines.extend(f"# {text}" if text else "#" for text in setting.description.split("\n"))
            default = setting.default
            shown = ("true" if default else "false") if isinstance(default, bool) else str(default)
            lines.append(f"# {setting.key} = {shown}".rstrip())
    return "\n".join(lines) + "\n"


def set_in_text(text: str, section: str, key: str, value: str) -> str:
    """Set ``key = value`` in the given section, keeping all comments and other lines.

    An existing active line is replaced, otherwise the commented default line is activated,
    otherwise a new line is added at the end of the section (the section is created if needed).
    """
    if "\n" in value or "\r" in value:
        raise ConfigError("A value must not contain a line break")
    lines = text.splitlines()
    heading = re.compile(rf"^\[{re.escape(section)}\]\s*$")
    any_heading = re.compile(r"^\[.+\]\s*$")
    start = next((i for i, line in enumerate(lines) if heading.match(line.strip())), None)
    new_line = f"{key} = {value}"
    if start is None:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ["", f"[{section}]", new_line]
        return "\n".join(lines) + "\n"
    end = next((i for i in range(start + 1, len(lines)) if any_heading.match(lines[i].strip())),
               len(lines))
    active = re.compile(rf"^\s*{re.escape(key)}\s*[=:]")
    commented = re.compile(rf"^\s*[#;]\s*{re.escape(key)}\s*[=:]")
    for pattern in (active, commented):
        for i in range(start + 1, end):
            if pattern.match(lines[i]):
                lines[i] = new_line
                return "\n".join(lines) + "\n"
    insert_at = end
    while insert_at > start + 1 and not lines[insert_at - 1].strip():
        insert_at -= 1
    lines.insert(insert_at, new_line)
    return "\n".join(lines) + "\n"


def _atomic_write(path: Path, text: str, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".rion-")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def init_config(path: Path, force: bool = False) -> None:
    if path.exists() and not force:
        raise ConfigError(f"{path} already exists; use --force to overwrite it")
    _atomic_write(path, render_template(), 0o644)


def set_setting(path: Path, name: str, raw: str) -> Any:
    """Validate and write one setting. Returns the typed value."""
    if name not in BY_NAME:
        raise ConfigError(f"Unknown setting {name!r}. Known settings: {', '.join(BY_NAME)}")
    setting = BY_NAME[name]
    value = parse_value(setting, raw, "command line")
    if name == "server.url" and raw.strip():
        check_transport(raw.strip(), True)
    text = path.read_text(encoding="utf-8") if path.exists() else render_template()
    _atomic_write(path, set_in_text(text, setting.section, setting.key, raw.strip()), 0o644)
    _read_file(path)
    return value


def read_token(credentials_file: Path) -> str | None:
    if not credentials_file.exists():
        return None
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(credentials_file.read_text(encoding="utf-8"),
                           source=str(credentials_file))
    except (OSError, UnicodeDecodeError, configparser.Error) as exc:
        raise ConfigError(f"Cannot read {credentials_file}: {exc}") from exc
    token = parser.get("credentials", "token", fallback="").strip()
    return token or None


def write_token(credentials_file: Path, token: str | None) -> None:
    """Store the token (readable only by the owner) or remove it when ``token`` is None."""
    if token is None:
        credentials_file.unlink(missing_ok=True)
        return
    text = ("# Login token written by 'rion login'. Keep this file private.\n"
            f"[credentials]\ntoken = {token}\n")
    _atomic_write(credentials_file, text, 0o600)


def migrate_legacy(config_file: Path) -> bool:
    """Move an old config.json (settings and token in one file) to the new files, once."""
    legacy = config_file.with_name(LEGACY_NAME)
    if config_file.name != CONFIG_NAME or config_file.exists() or not legacy.is_file():
        return False
    try:
        data = json.loads(legacy.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"Cannot migrate {legacy}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"Cannot migrate {legacy}: not a JSON object")
    text = render_template()
    mapping = {"server": "server.url", "install_root": "paths.install_root"}
    for old, name in mapping.items():
        if isinstance(data.get(old), str) and data[old]:
            setting = BY_NAME[name]
            text = set_in_text(text, setting.section, setting.key, data[old])
    if data.get("allow_insecure") is True:
        text = set_in_text(text, "server", "allow_insecure", "true")
    _atomic_write(config_file, text, 0o644)
    if isinstance(data.get("token"), str) and data["token"]:
        write_token(credentials_file_path(config_file), data["token"])
    legacy.rename(legacy.with_name(LEGACY_NAME + ".migrated"))
    return True
