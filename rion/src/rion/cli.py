import argparse
import getpass
import logging
import sys
from pathlib import Path
from typing import Sequence

from .api import ApiClient
from .config import (BY_NAME, SETTINGS, check_transport, config_file_path,
                     credentials_file_path, init_config, load_settings, read_token,
                     set_setting, write_token)
from .database import LocalDatabase
from .errors import ApiError, RionError
from .installer import PackageManager

CONFIG_ACTIONS = ["show", "path", "init", "get", "set", "set-server", "set-install-root",
                  "allow-insecure"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rion", description="RION package manager")
    parser.add_argument("-v", "--verbose", action="store_true", help="show progress messages")
    parser.add_argument("--config", type=Path, metavar="FILE",
                        help="use this configuration file instead of the default one")
    commands = parser.add_subparsers(dest="command", required=True)

    login = commands.add_parser("login", help="authenticate against the configured server")
    login.add_argument("--username")
    login.add_argument("--password-stdin", action="store_true",
                       help="read the password from the first line of stdin")
    commands.add_parser("logout", help="revoke the token and forget it locally")
    commands.add_parser("whoami", help="show the logged-in user")

    search = commands.add_parser("search", help="search packages")
    search.add_argument("query", nargs="?", default="")
    commands.add_parser("info", help="show package details").add_argument("name")

    install = commands.add_parser("install", help="install packages with their dependencies")
    install.add_argument("requirements", nargs="*", metavar="requirement",
                         help="for example 'demo-pdk>=1,<2'")
    install.add_argument("--write-lock", type=Path, metavar="FILE",
                         help="write the resolved plan to a lockfile")
    install.add_argument("--from-lock", type=Path, metavar="FILE",
                         help="install exactly what a lockfile lists")
    install.add_argument("--dry-run", action="store_true", help="resolve and print, install nothing")

    remove = commands.add_parser("remove", help="remove an installed package version")
    remove.add_argument("name")
    remove.add_argument("version", nargs="?")
    remove.add_argument("--force", action="store_true",
                        help="remove even if other packages depend on it")

    commands.add_parser("update", help="check the server for newer versions")
    commands.add_parser("upgrade", help="install newer versions of requested packages")
    commands.add_parser("list", help="list installed packages")
    commands.add_parser("freeze", help="print installed versions as name==version")
    commands.add_parser("check", help="verify installed packages and their dependencies")

    config = commands.add_parser("config", help="show, create or change the configuration file")
    config.add_argument("action", choices=CONFIG_ACTIONS, metavar="action",
                        help="show | path | init | get KEY | set KEY VALUE | "
                             "set-server URL | set-install-root DIR | allow-insecure on|off")
    config.add_argument("values", nargs="*", metavar="value")
    config.add_argument("--force", action="store_true", help="init: overwrite an existing file")

    commands.add_parser("publish", help="upload a package archive").add_argument("archive", type=Path)
    return parser


def read_password(from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.readline().rstrip("\n")
    return getpass.getpass("Password: ")


def need(parser: argparse.ArgumentParser, args: argparse.Namespace, count: int, usage: str) -> list[str]:
    if len(args.values) != count:
        parser.error(f"config {args.action} needs {usage}")
    return list(args.values)


def handle_config(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    path = config_file_path(args.config)
    action = args.action
    if action == "path":
        print(f"configuration file: {path}" + ("" if path.exists() else "  (does not exist yet)"))
        credentials = credentials_file_path(path)
        print(f"credentials file:   {credentials}" + ("" if credentials.exists() else "  (no login yet)"))
        return
    if action == "init":
        init_config(path, args.force)
        print(f"Wrote {path}. Remove the '#' in front of a line to change a setting.")
        return
    if action in {"show", "get"}:
        settings = load_settings(args.config)
        if action == "get":
            (name,) = need(parser, args, 1, "a setting name such as server.url")
            if name not in BY_NAME:
                parser.error(f"unknown setting {name!r}; known settings: {', '.join(BY_NAME)}")
            print(settings.display(name))
            return
        print(f"configuration file: {path}" + ("" if path.exists() else "  (not found, defaults apply)"))
        width = max(len(setting.name) for setting in SETTINGS)
        for setting in SETTINGS:
            print(f"{setting.name:<{width}} = {settings.display(setting.name)}"
                  f"   [{settings.sources[setting.name]}]")
        stored = "a token is stored" if read_token(settings.credentials_file) else "no token stored"
        print(f"credentials file:   {settings.credentials_file}  ({stored})")
        return
    if action == "set":
        name, value = need(parser, args, 2, "a setting name and a value")
        set_setting(path, name, value)
    elif action == "set-server":
        (value,) = need(parser, args, 1, "a server URL")
        set_setting(path, "server.url", value)
    elif action == "set-install-root":
        (value,) = need(parser, args, 1, "a directory")
        set_setting(path, "paths.install_root", str(Path(value).expanduser().resolve()))
    else:
        (value,) = need(parser, args, 1, "'on' or 'off'")
        if value not in {"on", "off"}:
            parser.error("allow-insecure takes 'on' or 'off'")
        set_setting(path, "server.allow_insecure", "true" if value == "on" else "false")
    print(f"Saved to {path}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return run(parser, args)
    except ApiError as exc:
        print(f"rion: error: {exc.message}", file=sys.stderr)
    except RionError as exc:
        print(f"rion: error: {exc}", file=sys.stderr)
    except OSError as exc:
        print(f"rion: error: {exc}", file=sys.stderr)
    except KeyboardInterrupt:
        print("rion: interrupted", file=sys.stderr)
        return 130
    return 1


def run(parser: argparse.ArgumentParser, args: argparse.Namespace) -> int:
    if args.command == "config" and args.action in {"path", "init", "set", "set-server",
                                                    "set-install-root", "allow-insecure"}:
        handle_config(parser, args)
        return 0
    settings = load_settings(args.config, overrides={"output.verbose": True} if args.verbose else None)
    logging.basicConfig(level=logging.INFO if settings.verbose else logging.WARNING,
                        format="%(message)s")
    if args.command == "config":
        handle_config(parser, args)
        return 0
    if not settings.server_url:
        parser.error("No server configured; use 'rion config set server.url <url>'")
    check_transport(settings.server_url, settings.allow_insecure)
    client = ApiClient(settings.server_url, read_token(settings.credentials_file),
                       settings.allow_insecure, timeout=settings.timeout)

    if args.command == "login":
        username = args.username or input("Username: ").strip()
        response = client.request("POST", "/auth/login",
                                  {"username": username, "password": read_password(args.password_stdin)})
        write_token(settings.credentials_file, response["access_token"])
        print("Login successful")
        return 0
    if args.command == "logout":
        try:
            client.request("POST", "/auth/logout")
        except ApiError as exc:
            print(f"rion: warning: could not revoke the token on the server: {exc.message}",
                  file=sys.stderr)
        write_token(settings.credentials_file, None)
        print("Logged out")
        return 0
    if args.command == "whoami":
        me = client.request("GET", "/auth/me")
        print(f"{me['username']} ({me['role']})")
        return 0
    if args.command == "search":
        for package in client.request("GET", "/packages" + client.query(query=args.query)):
            print(f"{package['name']}\t{package['description']}")
        return 0
    if args.command == "info":
        quoted = client.quote(args.name)
        package = client.request("GET", f"/packages/{quoted}")
        print(f"{package['name']}: {package['description']}")
        for version in client.request("GET", f"/packages/{quoted}/versions"):
            dependencies = ", ".join(f"{k}{v}" for k, v in version["dependencies"].items()) or "-"
            print(f"  {version['version']}  depends on: {dependencies}")
        return 0

    database = LocalDatabase(settings.database_path)
    manager = PackageManager(client, database, settings.install_root, settings.limits)
    if args.command == "publish":
        result = manager.publish(args.archive)
        print(f"Published {result['name']} {result['version']} (sha256 {result['sha256']})")
        return 0
    if args.command == "install":
        if args.from_lock:
            installed = manager.install_locked(args.from_lock)
        elif args.requirements:
            installed = manager.install(args.requirements, args.write_lock, args.dry_run)
        else:
            parser.error("install needs at least one requirement or --from-lock")
        verb = "Would install" if args.dry_run else "Installed"
        for item in installed:
            print(f"{verb} {item.name} {item.version}")
        if not installed:
            print("Nothing to do, everything is already installed")
        return 0
    if args.command == "remove":
        name, version = manager.remove(args.name, args.version, args.force)
        print(f"Removed {name} {version}")
        return 0
    if args.command == "update":
        for name, current, latest in manager.update():
            note = "up to date" if current == latest else f"newer version {latest} available"
            print(f"{name} {current}: {note}")
        return 0
    if args.command == "upgrade":
        installed = manager.upgrade()
        for item in installed:
            print(f"Installed {item.name} {item.version} (older versions are kept; "
                  "use 'rion remove' to delete them)")
        if not installed:
            print("Everything is up to date")
        return 0
    if args.command == "list":
        for row in database.installed():
            marker = "*" if row["requested"] else " "
            print(f"{marker} {row['name']} {row['version']}  {row['install_path']}")
        return 0
    if args.command == "freeze":
        for row in database.installed():
            print(f"{row['name']}=={row['version']}")
        return 0
    if args.command == "check":
        problems = manager.check()
        for problem in problems:
            print(problem)
        if not problems:
            print("All installed packages are consistent")
        return 1 if problems else 0
    parser.error(f"Unknown command {args.command}")
    return 2
