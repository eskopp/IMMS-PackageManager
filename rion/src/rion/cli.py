import argparse
import getpass
import logging
import sys
from pathlib import Path
from typing import Sequence

from .api import ApiClient
from .config import Config, check_transport
from .database import LocalDatabase
from .errors import ApiError, RionError
from .installer import PackageManager


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rion", description="RION package manager")
    parser.add_argument("-v", "--verbose", action="store_true", help="show progress messages")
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

    config = commands.add_parser("config", help="show or change the configuration")
    config.add_argument("action", choices=["show", "set-server", "set-install-root", "allow-insecure"])
    config.add_argument("value", nargs="?")

    commands.add_parser("publish", help="upload a package archive").add_argument("archive", type=Path)
    return parser


def read_password(from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.readline().rstrip("\n")
    return getpass.getpass("Password: ")


def handle_config(parser: argparse.ArgumentParser, args: argparse.Namespace,
                  store: Config) -> None:
    if args.action == "show":
        shown = dict(store.load())
        if "token" in shown:
            shown["token"] = "<redacted>"
        shown.setdefault("install_root", str(store.install_root()))
        for key in sorted(shown):
            print(f"{key}: {shown[key]}")
        return
    if not args.value:
        parser.error(f"{args.action} needs a value")
    if args.action == "set-server":
        store.set_server(args.value)
    elif args.action == "set-install-root":
        store.update(install_root=str(Path(args.value).expanduser().resolve()))
    else:
        if args.value not in {"on", "off"}:
            parser.error("allow-insecure takes 'on' or 'off'")
        store.update(allow_insecure=True if args.value == "on" else None)
    print("Configuration saved")


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(message)s")
    try:
        return run(parser, args)
    except ApiError as exc:
        print(f"rion: error: {exc.message}", file=sys.stderr)
    except RionError as exc:
        print(f"rion: error: {exc}", file=sys.stderr)
    except OSError as exc:
        print(f"rion: error: {exc}", file=sys.stderr)
    return 1


def run(parser: argparse.ArgumentParser, args: argparse.Namespace) -> int:
    store = Config()
    if args.command == "config":
        handle_config(parser, args, store)
        return 0
    values = store.load()
    server = values.get("server")
    if not server:
        parser.error("No server configured; use 'rion config set-server <url>'")
    check_transport(str(server), bool(values.get("allow_insecure")))
    client = ApiClient(str(server), values.get("token"), bool(values.get("allow_insecure")))

    if args.command == "login":
        username = args.username or input("Username: ").strip()
        response = client.request("POST", "/auth/login",
                                  {"username": username, "password": read_password(args.password_stdin)})
        store.set_token(response["access_token"])
        print("Login successful")
        return 0
    if args.command == "logout":
        try:
            client.request("POST", "/auth/logout")
        except ApiError as exc:
            print(f"rion: warning: could not revoke the token on the server: {exc.message}",
                  file=sys.stderr)
        store.set_token(None)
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
    if args.command == "publish":
        manager = PackageManager(client, LocalDatabase(store.database_path()), store.install_root())
        result = manager.publish(args.archive)
        print(f"Published {result['name']} {result['version']} (sha256 {result['sha256']})")
        return 0

    database = LocalDatabase(store.database_path())
    manager = PackageManager(client, database, store.install_root())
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
        rows = manager.update()
        for name, current, latest in rows:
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
