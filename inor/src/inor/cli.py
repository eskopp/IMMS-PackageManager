import argparse
import getpass
import sqlite3
import sys
from typing import Sequence

from . import admin
from .config import Settings
from .database import Database


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="inor", description="INOR administration")
    commands = parser.add_subparsers(dest="command", required=True)

    user = commands.add_parser("user", help="manage user accounts").add_subparsers(
        dest="action", required=True)
    create = user.add_parser("create", help="create a user (the first user becomes admin)")
    create.add_argument("--username")
    create.add_argument("--role", choices=admin.ROLES, default="user")
    create.add_argument("--password-stdin", action="store_true",
                        help="read the password from the first line of stdin")
    user.add_parser("list")
    for name in ("disable", "enable"):
        user.add_parser(name).add_argument("username")
    role = user.add_parser("role")
    role.add_argument("username")
    role.add_argument("role", choices=admin.ROLES)

    token = commands.add_parser("token", help="manage access tokens").add_subparsers(
        dest="action", required=True)
    token.add_parser("list")
    token.add_parser("revoke").add_argument("token_id", type=int)

    permission = commands.add_parser("permission", help="manage package permissions").add_subparsers(
        dest="action", required=True)
    for name in ("grant", "revoke"):
        item = permission.add_parser(name)
        item.add_argument("username")
        item.add_argument("package")
        item.add_argument("permission", choices=admin.PERMISSIONS)
    listing = permission.add_parser("list")
    listing.add_argument("--username")
    listing.add_argument("--package")

    audit = commands.add_parser("audit", help="show the audit log").add_subparsers(
        dest="action", required=True)
    audit_list = audit.add_parser("list")
    audit_list.add_argument("--limit", type=int, default=100)
    audit_list.add_argument("--offset", type=int, default=0)
    return parser


def read_password(parser: argparse.ArgumentParser, from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.readline().rstrip("\n")
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Confirm password: "):
        parser.error("Passwords do not match")
    return password


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    database = Database(Settings.from_env().database_path)
    try:
        with database.connect() as connection:
            run(parser, args, connection)
    except admin.AdminError as exc:
        print(f"inor: error: {exc.message}", file=sys.stderr)
        return 1
    return 0


def run(parser: argparse.ArgumentParser, args: argparse.Namespace,
        connection: sqlite3.Connection) -> None:
    if args.command == "user":
        if args.action == "create":
            username = args.username or input("Username: ").strip()
            first = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
            role = "admin" if first else args.role
            password = read_password(parser, args.password_stdin)
            admin.create_user(connection, username, password, role, None)
            print(f"Created {role} user {username}")
        elif args.action == "list":
            for row in admin.list_users(connection):
                print(row["id"], row["username"], row["role"],
                      "disabled" if row["disabled"] else "enabled")
        elif args.action in {"disable", "enable"}:
            target = admin.find_user(connection, username=args.username)
            admin.update_user(connection, target["id"], None, args.action == "disable", None)
            print(f"{args.username}: {args.action}d")
        elif args.action == "role":
            target = admin.find_user(connection, username=args.username)
            admin.update_user(connection, target["id"], args.role, None, None)
            print(f"{args.username}: role {args.role}")
    elif args.command == "token":
        if args.action == "list":
            for row in admin.list_tokens(connection):
                state = "revoked" if row["revoked_at"] else "active"
                print(row["id"], row["username"], state, "expires", row["expires_at"])
        else:
            admin.revoke_token(connection, args.token_id, None)
            print(f"Token {args.token_id} revoked")
    elif args.command == "permission":
        if args.action == "grant":
            admin.grant_permission(connection, args.username, args.package, args.permission, None)
            print(f"Granted {args.permission} on {args.package} to {args.username}")
        elif args.action == "revoke":
            admin.revoke_permission(connection, args.username, args.package, args.permission, None)
            print(f"Revoked {args.permission} on {args.package} from {args.username}")
        else:
            for row in admin.list_permissions(connection, args.username, args.package):
                print(row["username"], row["package"], row["permission"])
    elif args.command == "audit":
        for row in admin.list_audit(connection, args.limit, args.offset):
            print(row["id"], row["created_at"], row["actor_id"] or "-", row["action"],
                  row["target"], row["details"])
