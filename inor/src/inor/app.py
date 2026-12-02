import hashlib
import json
import logging
import secrets
import sqlite3
import threading
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from typing import Annotated, Any, Literal, TypeVar

from fastapi import APIRouter, Depends, FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from packaging.version import Version
from pydantic import BaseModel, Field, StrictBool

from . import admin
from .auth import (create_token, hash_password, hash_token, token_expiry, utc_now,
                   verify_password)
from .config import Settings
from .database import Database, write_audit
from .manifest import ManifestError, inspect_archive, validate_name

logger = logging.getLogger("inor")

T = TypeVar("T")
MAX_MEMBER_SIZE = 512 * 1024 * 1024
UPLOAD_OVERHEAD = 1024 * 1024
Role = Literal["admin", "maintainer", "user"]


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=1, max_length=1024)


class CreatePackageRequest(BaseModel):
    name: str
    description: str = Field(default="", max_length=2000)


class CreateUserRequest(BaseModel):
    username: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=1, max_length=1024)
    role: Role = "user"


class UpdateUserRequest(BaseModel):
    role: Role | None = None
    disabled: StrictBool | None = None


class PermissionRequest(BaseModel):
    username: str
    package: str
    permission: Literal["read", "publish"]


def error(status: int, code: str, message: str,
          headers: dict[str, str] | None = None) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message},
                         headers=headers)


def bearer_token(authorization: str | None) -> str:
    unauthorized = {"WWW-Authenticate": "Bearer"}
    if not authorization:
        raise error(401, "unauthorized", "Authentication required", unauthorized)
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise error(401, "unauthorized", "Authentication required", unauthorized)
    return token.strip()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.archive_dir.mkdir(parents=True, exist_ok=True)
    database = Database(settings.database_path)
    dummy_hash = hash_password("not-a-real-password-for-timing")
    hash_slots = threading.BoundedSemaphore(settings.max_concurrent_hashes)

    @contextmanager
    def hash_slot() -> Iterator[None]:
        """Argon2 needs about 64 MiB per check, so only a few checks may run at the same time.

        Everybody else waits a short while and then gets a clear 503, instead of the server
        running out of memory under a flood of login attempts.
        """
        if not hash_slots.acquire(timeout=settings.hash_wait_seconds):
            raise error(503, "busy", "The server is busy, try again shortly", {"Retry-After": "5"})
        try:
            yield
        finally:
            hash_slots.release()

    app = FastAPI(title="INOR Package Server", version="0.1.0")
    router = APIRouter(prefix="/api/v1")

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        location = ".".join(str(item) for item in first.get("loc", ()) if item != "body")
        message = f"{location}: {first.get('msg', 'invalid request')}" if location else "Invalid request"
        return JSONResponse(status_code=400,
                            content={"detail": {"code": "invalid_request", "message": message}})

    @app.middleware("http")
    async def transport_and_size_guard(
            request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        if request.url.path != "/health":
            if settings.require_https:
                proto = request.headers.get("x-forwarded-proto", request.url.scheme)
                if proto.split(",")[0].strip().lower() != "https":
                    return JSONResponse(status_code=400, content={"detail": {
                        "code": "https_required", "message": "HTTPS is required"}})
            length = request.headers.get("content-length")
            if (request.method == "POST" and length and length.isdigit()
                    and int(length) > settings.max_archive_bytes + UPLOAD_OVERHEAD):
                return JSONResponse(status_code=413, content={"detail": {
                    "code": "archive_too_large", "message": "Request exceeds size limit"}})
        return await call_next(request)

    def current_user(authorization: Annotated[str | None, Header()] = None) -> sqlite3.Row:
        token = bearer_token(authorization)
        unauthorized = {"WWW-Authenticate": "Bearer"}
        with database.connect() as connection:
            row = connection.execute(
                """SELECT u.id, u.username, u.role, u.disabled, t.id AS token_id
                   FROM tokens t JOIN users u ON u.id = t.user_id
                   WHERE t.token_hash = ? AND t.revoked_at IS NULL AND t.expires_at > ?""",
                (hash_token(token), utc_now()),
            ).fetchone()
        if row is None:
            raise error(401, "unauthorized", "Invalid, expired or revoked token", unauthorized)
        if row["disabled"]:
            raise error(403, "disabled", "User account is disabled")
        return row

    def require_role(*roles: str) -> Callable[..., sqlite3.Row]:
        def dependency(user: sqlite3.Row = Depends(current_user)) -> sqlite3.Row:
            if user["role"] not in roles:
                raise error(403, "forbidden", "Insufficient role")
            return user
        return dependency

    def load_package(connection: sqlite3.Connection, user: sqlite3.Row, name: str,
                     need: str = "read") -> sqlite3.Row:
        package = connection.execute(
            "SELECT id, name, description FROM packages WHERE name = ? AND withdrawn = 0",
            (name,),
        ).fetchone()
        if package is None:
            raise error(404, "not_found", "Package not found")
        if user["role"] == "admin":
            return package
        granted = {row["permission"] for row in connection.execute(
            "SELECT permission FROM permissions WHERE user_id = ? AND package_id = ?",
            (user["id"], package["id"]))}
        if not granted:
            raise error(404, "not_found", "Package not found")
        if need == "publish" and "publish" not in granted:
            raise error(403, "forbidden", "Publish permission required for this package")
        return package

    def version_rows(connection: sqlite3.Connection, package_id: int) -> list[sqlite3.Row]:
        rows = connection.execute(
            """SELECT id, version, sha256, size, created_at FROM versions
               WHERE package_id = ? AND withdrawn = 0""",
            (package_id,),
        ).fetchall()
        return sorted(rows, key=lambda row: Version(row["version"]), reverse=True)

    def dependencies_of(connection: sqlite3.Connection, version_id: int) -> dict[str, str]:
        return {row["name"]: row["specifier"] for row in connection.execute(
            "SELECT name, specifier FROM dependencies WHERE version_id = ? ORDER BY name",
            (version_id,))}

    def admin_call(function: Callable[..., T], *args: Any, **kwargs: Any) -> T:
        try:
            with database.connect() as connection:
                return function(connection, *args, **kwargs)
        except admin.AdminError as exc:
            raise error(exc.status, exc.code, exc.message) from exc

    @app.get("/health")
    def health() -> dict:
        with database.connect() as connection:
            connection.execute("SELECT 1").fetchone()
        return {"status": "ok"}

    @router.post("/auth/login")
    def login(body: LoginRequest) -> dict:
        with database.connect() as connection:
            user = connection.execute(
                "SELECT id, password_hash, disabled FROM users WHERE username = ?",
                (body.username,),
            ).fetchone()
            with hash_slot():
                valid = verify_password(body.password, user["password_hash"] if user else dummy_hash)
            now = utc_now()
            if user is None or not valid:
                write_audit(connection, None, "auth.login_failed", body.username[:64], now)
                connection.commit()
                raise error(401, "invalid_credentials", "Invalid credentials")
            if user["disabled"]:
                write_audit(connection, user["id"], "auth.login_denied", body.username[:64], now)
                connection.commit()
                raise error(403, "disabled", "User account is disabled")
            token = create_token()
            connection.execute(
                "INSERT INTO tokens(user_id, token_hash, expires_at, created_at) VALUES(?,?,?,?)",
                (user["id"], hash_token(token), token_expiry(settings.token_ttl_hours), now),
            )
            write_audit(connection, user["id"], "auth.login", body.username[:64], now)
        return {"access_token": token, "token_type": "bearer"}

    @router.post("/auth/logout")
    def logout(user: sqlite3.Row = Depends(current_user)) -> dict:
        with database.connect() as connection:
            connection.execute("UPDATE tokens SET revoked_at = ? WHERE id = ?",
                               (utc_now(), user["token_id"]))
        return {"ok": True}

    @router.get("/auth/me")
    def me(user: sqlite3.Row = Depends(current_user)) -> dict:
        return {"id": user["id"], "username": user["username"], "role": user["role"]}

    @router.get("/packages")
    def search_packages(query: str = "", user: sqlite3.Row = Depends(current_user)) -> list:
        escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        with database.connect() as connection:
            if user["role"] == "admin":
                rows = connection.execute(
                    """SELECT name, description FROM packages
                       WHERE withdrawn = 0 AND name LIKE ? ESCAPE '\\' ORDER BY name""",
                    (pattern,),
                ).fetchall()
            else:
                rows = connection.execute(
                    """SELECT DISTINCT p.name, p.description FROM packages p
                       JOIN permissions pr ON pr.package_id = p.id AND pr.user_id = ?
                       WHERE p.withdrawn = 0 AND p.name LIKE ? ESCAPE '\\' ORDER BY p.name""",
                    (user["id"], pattern),
                ).fetchall()
        return [dict(row) for row in rows]

    @router.post("/packages", status_code=201)
    def create_package(body: CreatePackageRequest,
                       user: sqlite3.Row = Depends(require_role("admin", "maintainer"))) -> dict:
        try:
            validate_name(body.name)
        except ManifestError as exc:
            raise error(400, "invalid_name", str(exc)) from exc
        with database.connect() as connection:
            now = utc_now()
            try:
                cursor = connection.execute(
                    "INSERT INTO packages(name, description, created_at) VALUES(?,?,?)",
                    (body.name, body.description, now),
                )
            except sqlite3.IntegrityError as exc:
                raise error(409, "package_exists", "Package already exists") from exc
            connection.execute(
                "INSERT OR IGNORE INTO permissions(user_id, package_id, permission) VALUES(?,?,?)",
                (user["id"], cursor.lastrowid, "publish"),
            )
            write_audit(connection, user["id"], "package.create", body.name, now)
        return {"name": body.name, "description": body.description}

    @router.get("/packages/{name}")
    def package_info(name: str, user: sqlite3.Row = Depends(current_user)) -> dict:
        with database.connect() as connection:
            package = load_package(connection, user, name)
            versions = version_rows(connection, package["id"])
        return {"name": package["name"], "description": package["description"],
                "latest_version": versions[0]["version"] if versions else None,
                "version_count": len(versions)}

    @router.get("/packages/{name}/versions")
    def package_versions(name: str, user: sqlite3.Row = Depends(current_user)) -> list:
        with database.connect() as connection:
            package = load_package(connection, user, name)
            return [{"version": row["version"], "sha256": row["sha256"], "size": row["size"],
                     "created_at": row["created_at"],
                     "dependencies": dependencies_of(connection, row["id"])}
                    for row in version_rows(connection, package["id"])]

    @router.get("/packages/{name}/{version}")
    def version_info(name: str, version: str, user: sqlite3.Row = Depends(current_user)) -> dict:
        with database.connect() as connection:
            package = load_package(connection, user, name)
            row = connection.execute(
                """SELECT id, version, sha256, size, manifest_json, created_at FROM versions
                   WHERE package_id = ? AND version = ? AND withdrawn = 0""",
                (package["id"], version),
            ).fetchone()
            if row is None:
                raise error(404, "not_found", "Package version not found")
            return {"name": name, "version": row["version"], "sha256": row["sha256"],
                    "size": row["size"], "created_at": row["created_at"],
                    "dependencies": dependencies_of(connection, row["id"]),
                    "manifest": json.loads(row["manifest_json"])}

    @router.get("/packages/{name}/{version}/download")
    def download(name: str, version: str,
                 user: sqlite3.Row = Depends(current_user)) -> FileResponse:
        with database.connect() as connection:
            package = load_package(connection, user, name)
            row = connection.execute(
                """SELECT sha256 FROM versions
                   WHERE package_id = ? AND version = ? AND withdrawn = 0""",
                (package["id"], version),
            ).fetchone()
        if row is None:
            raise error(404, "not_found", "Package version not found")
        archive = settings.archive_dir / f"{name}-{version}.tar.gz"
        if not archive.is_file():
            raise error(404, "archive_missing", "Package archive is missing")
        return FileResponse(archive, media_type="application/gzip",
                            filename=f"{name}-{version}.tar.gz",
                            headers={"X-Content-SHA256": row["sha256"]})

    @router.delete("/packages/{name}/{version}")
    def withdraw_version(name: str, version: str,
                         user: sqlite3.Row = Depends(require_role("admin", "maintainer"))) -> dict:
        with database.connect() as connection:
            package = load_package(connection, user, name, need="publish")
            now = utc_now()
            cursor = connection.execute(
                """UPDATE versions SET withdrawn = 1, withdrawn_at = ?
                   WHERE package_id = ? AND version = ? AND withdrawn = 0""",
                (now, package["id"], version),
            )
            if cursor.rowcount == 0:
                raise error(404, "not_found", "Package version not found")
            write_audit(connection, user["id"], "version.withdraw", f"{name}=={version}", now)
        return {"name": name, "version": version, "withdrawn": True}

    @router.post("/packages/{name}/versions", status_code=201)
    def upload_version(name: str, file: UploadFile = File(...),
                       user: sqlite3.Row = Depends(require_role("admin", "maintainer"))) -> dict:
        if not file.filename or not file.filename.endswith(".tar.gz"):
            raise error(400, "invalid_archive", "A .tar.gz archive is required")
        with database.connect() as connection:
            load_package(connection, user, name, need="publish")
        temporary = settings.archive_dir / f".upload-{secrets.token_hex(16)}"
        digest = hashlib.sha256()
        size = 0
        try:
            with temporary.open("xb") as output:
                while chunk := file.file.read(1024 * 1024):
                    size += len(chunk)
                    if size > settings.max_archive_bytes:
                        raise error(413, "archive_too_large", "Archive exceeds size limit")
                    digest.update(chunk)
                    output.write(chunk)
            try:
                manifest = inspect_archive(temporary, MAX_MEMBER_SIZE)
            except ManifestError as exc:
                raise error(400, "invalid_archive", str(exc)) from exc
            if manifest["name"] != name:
                raise error(400, "name_mismatch", "Manifest name does not match package name")
            version = manifest["version"]
            destination = settings.archive_dir / f"{name}-{version}.tar.gz"
            with database.connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                package = connection.execute(
                    "SELECT id FROM packages WHERE name = ? AND withdrawn = 0", (name,)
                ).fetchone()
                if package is None:
                    raise error(404, "not_found", "Package not found")
                existing = [row["version"] for row in connection.execute(
                    "SELECT version FROM versions WHERE package_id = ?", (package["id"],))]
                if any(Version(item) == Version(version) for item in existing):
                    raise error(409, "version_exists",
                                "Package version is immutable and already exists")
                now = utc_now()
                cursor = connection.execute(
                    """INSERT INTO versions(package_id,version,sha256,size,manifest_json,
                                            withdrawn,created_at) VALUES(?,?,?,?,?,0,?)""",
                    (package["id"], version, digest.hexdigest(), size,
                     json.dumps(manifest, sort_keys=True), now),
                )
                for dependency, specifier in manifest["dependencies"].items():
                    connection.execute(
                        "INSERT INTO dependencies(version_id,name,specifier) VALUES(?,?,?)",
                        (cursor.lastrowid, dependency, specifier),
                    )
                write_audit(connection, user["id"], "version.publish", f"{name}=={version}", now,
                            f"sha256={digest.hexdigest()}")
                temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)
        logger.info("published %s==%s", name, version)
        return {"name": name, "version": version, "sha256": digest.hexdigest(), "size": size}

    @router.post("/admin/users", status_code=201)
    def admin_create_user(body: CreateUserRequest,
                          user: sqlite3.Row = Depends(require_role("admin"))) -> dict:
        with hash_slot():
            user_id = admin_call(admin.create_user, body.username, body.password, body.role,
                                 user["id"])
        return {"id": user_id, "username": body.username, "role": body.role}

    @router.get("/admin/users")
    def admin_list_users(user: sqlite3.Row = Depends(require_role("admin"))) -> list:
        return admin_call(admin.list_users)

    @router.patch("/admin/users/{user_id}")
    def admin_update_user(user_id: int, body: UpdateUserRequest,
                          user: sqlite3.Row = Depends(require_role("admin"))) -> dict:
        admin_call(admin.update_user, user_id, body.role, body.disabled, user["id"])
        return {"id": user_id, "ok": True}

    @router.get("/admin/tokens")
    def admin_list_tokens(user: sqlite3.Row = Depends(require_role("admin"))) -> list:
        return admin_call(admin.list_tokens)

    @router.delete("/admin/tokens/{token_id}")
    def admin_revoke_token(token_id: int,
                           user: sqlite3.Row = Depends(require_role("admin"))) -> dict:
        admin_call(admin.revoke_token, token_id, user["id"])
        return {"id": token_id, "revoked": True}

    @router.get("/admin/audit")
    def admin_audit(limit: int = 100, offset: int = 0,
                    user: sqlite3.Row = Depends(require_role("admin"))) -> list:
        return admin_call(admin.list_audit, limit, offset)

    @router.get("/admin/permissions")
    def admin_list_permissions(username: str | None = None, package: str | None = None,
                               user: sqlite3.Row = Depends(require_role("admin"))) -> list:
        return admin_call(admin.list_permissions, username, package)

    @router.post("/admin/permissions", status_code=201)
    def admin_grant_permission(body: PermissionRequest,
                               user: sqlite3.Row = Depends(require_role("admin"))) -> dict:
        admin_call(admin.grant_permission, body.username, body.package, body.permission,
                   user["id"])
        return body.model_dump()

    @router.delete("/admin/permissions")
    def admin_revoke_permission(username: str, package: str, permission: Literal["read", "publish"],
                                user: sqlite3.Row = Depends(require_role("admin"))) -> dict:
        admin_call(admin.revoke_permission, username, package, permission, user["id"])
        return {"username": username, "package": package, "permission": permission,
                "revoked": True}

    app.include_router(router)
    return app
