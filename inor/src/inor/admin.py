"""Administrative operations shared by the REST API and the inor CLI.

All functions take an open connection and leave transaction handling to
the caller.
"""
import sqlite3

from .auth import hash_password, utc_now, validate_password, validate_username
from .database import write_audit


ROLES = ("admin", "maintainer", "user")
PERMISSIONS = ("read", "publish")


class AdminError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def find_user(connection: sqlite3.Connection, *, user_id: int | None = None,
              username: str | None = None) -> sqlite3.Row:
    if user_id is not None:
        row = connection.execute(
            "SELECT id, username, role, disabled FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    else:
        row = connection.execute(
            "SELECT id, username, role, disabled FROM users WHERE username = ?", (username,)
        ).fetchone()
    if row is None:
        raise AdminError(404, "not_found", "User not found")
    return row


def create_user(connection: sqlite3.Connection, username: str, password: str, role: str,
                actor_id: int | None) -> int:
    if role not in ROLES:
        raise AdminError(400, "invalid_role", "Invalid role")
    try:
        validate_username(username)
        validate_password(password)
    except ValueError as exc:
        raise AdminError(400, "invalid_request", str(exc)) from exc
    now = utc_now()
    try:
        cursor = connection.execute(
            "INSERT INTO users(username,password_hash,role,disabled,created_at) VALUES(?,?,?,?,?)",
            (username, hash_password(password), role, 0, now),
        )
    except sqlite3.IntegrityError as exc:
        raise AdminError(409, "user_exists", "Username already exists") from exc
    write_audit(connection, actor_id, "user.create", username, now, f"role={role}")
    if cursor.lastrowid is None:
        raise AdminError(500, "internal_error", "User was not created")
    return cursor.lastrowid


def count_other_active_admins(connection: sqlite3.Connection, user_id: int) -> int:
    return int(connection.execute(
        "SELECT COUNT(*) FROM users WHERE role = 'admin' AND disabled = 0 AND id != ?",
        (user_id,),
    ).fetchone()[0])


def update_user(connection: sqlite3.Connection, user_id: int, role: str | None,
                disabled: bool | None, actor_id: int | None) -> None:
    if role is None and disabled is None:
        raise AdminError(400, "invalid_request", "No supported fields supplied")
    if role is not None and role not in ROLES:
        raise AdminError(400, "invalid_role", "Invalid role")
    target = find_user(connection, user_id=user_id)
    new_role = role if role is not None else target["role"]
    new_disabled = int(disabled) if disabled is not None else target["disabled"]
    was_active_admin = target["role"] == "admin" and not target["disabled"]
    if was_active_admin and (new_role != "admin" or new_disabled):
        if count_other_active_admins(connection, user_id) == 0:
            raise AdminError(409, "last_admin", "The last active administrator cannot be "
                             "demoted or disabled")
    now = utc_now()
    connection.execute("UPDATE users SET role = ?, disabled = ? WHERE id = ?",
                       (new_role, new_disabled, user_id))
    if new_disabled:
        connection.execute(
            "UPDATE tokens SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL",
            (now, user_id),
        )
    write_audit(connection, actor_id, "user.update", target["username"], now,
                f"role={new_role} disabled={new_disabled}")


def list_users(connection: sqlite3.Connection) -> list[dict]:
    rows = connection.execute(
        "SELECT id, username, role, disabled, created_at FROM users ORDER BY id"
    ).fetchall()
    return [dict(row) for row in rows]


def list_tokens(connection: sqlite3.Connection) -> list[dict]:
    rows = connection.execute(
        """SELECT t.id, t.user_id, u.username, t.expires_at, t.revoked_at, t.created_at
           FROM tokens t JOIN users u ON u.id = t.user_id ORDER BY t.id DESC"""
    ).fetchall()
    return [dict(row) for row in rows]


def revoke_token(connection: sqlite3.Connection, token_id: int, actor_id: int | None) -> None:
    now = utc_now()
    cursor = connection.execute(
        "UPDATE tokens SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL", (now, token_id)
    )
    if cursor.rowcount == 0:
        raise AdminError(404, "not_found", "Token not found or already revoked")
    write_audit(connection, actor_id, "token.revoke", str(token_id), now)


def _permission_targets(connection: sqlite3.Connection, username: str,
                        package: str) -> tuple[int, int]:
    target = connection.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
    found = connection.execute("SELECT id FROM packages WHERE name = ?", (package,)).fetchone()
    if target is None or found is None:
        raise AdminError(404, "not_found", "User or package not found")
    return int(target["id"]), int(found["id"])


def grant_permission(connection: sqlite3.Connection, username: str, package: str,
                     permission: str, actor_id: int | None) -> None:
    if permission not in PERMISSIONS:
        raise AdminError(400, "invalid_permission", "Invalid package permission")
    user_id, package_id = _permission_targets(connection, username, package)
    connection.execute(
        "INSERT OR IGNORE INTO permissions(user_id,package_id,permission) VALUES(?,?,?)",
        (user_id, package_id, permission),
    )
    write_audit(connection, actor_id, "permission.grant", f"{username}:{package}", utc_now(),
                permission)


def revoke_permission(connection: sqlite3.Connection, username: str, package: str,
                      permission: str, actor_id: int | None) -> None:
    if permission not in PERMISSIONS:
        raise AdminError(400, "invalid_permission", "Invalid package permission")
    user_id, package_id = _permission_targets(connection, username, package)
    cursor = connection.execute(
        "DELETE FROM permissions WHERE user_id = ? AND package_id = ? AND permission = ?",
        (user_id, package_id, permission),
    )
    if cursor.rowcount == 0:
        raise AdminError(404, "not_found", "Permission not found")
    write_audit(connection, actor_id, "permission.revoke", f"{username}:{package}", utc_now(),
                permission)


def list_permissions(connection: sqlite3.Connection, username: str | None = None,
                     package: str | None = None) -> list[dict]:
    rows = connection.execute(
        """SELECT u.username, p.name AS package, pr.permission
           FROM permissions pr
           JOIN users u ON u.id = pr.user_id
           JOIN packages p ON p.id = pr.package_id
           WHERE (? IS NULL OR u.username = ?) AND (? IS NULL OR p.name = ?)
           ORDER BY u.username, p.name, pr.permission""",
        (username, username, package, package),
    ).fetchall()
    return [dict(row) for row in rows]


def list_audit(connection: sqlite3.Connection, limit: int = 100, offset: int = 0) -> list[dict]:
    rows = connection.execute(
        "SELECT id, actor_id, action, target, details, created_at "
        "FROM audit_log ORDER BY id DESC LIMIT ? OFFSET ?",
        (max(1, min(limit, 1000)), max(0, offset)),
    ).fetchall()
    return [dict(row) for row in rows]
