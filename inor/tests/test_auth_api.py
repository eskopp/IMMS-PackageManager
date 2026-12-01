
from inor.auth import hash_token
from helpers import PASSWORD, ServerCase


class AuthApiTests(ServerCase):
    def test_login_failures_are_uniform(self) -> None:
        for body in ({"username": "admin", "password": "wrong-password-1"},
                     {"username": "nobody", "password": "wrong-password-1"}):
            response = self.client.post("/api/v1/auth/login", json=body)
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.json()["detail"]["code"], "invalid_credentials")

    def test_protected_endpoints_require_token(self) -> None:
        response = self.client.get("/api/v1/auth/me")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.headers["www-authenticate"], "Bearer")
        response = self.client.get("/api/v1/auth/me", headers=self.auth("bogus"))
        self.assertEqual(response.status_code, 401)

    def test_me_and_logout_revoke_the_token(self) -> None:
        token = self.create_user("alice", "user")
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=self.auth(token)).json()["username"], "alice")
        self.assertEqual(self.client.post("/api/v1/auth/logout", headers=self.auth(token)).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=self.auth(token)).status_code, 401)

    def test_tokens_are_stored_hashed_only(self) -> None:
        with self.database.connect() as connection:
            hashes = [row[0] for row in connection.execute("SELECT token_hash FROM tokens")]
        self.assertNotIn(self.admin_token, hashes)
        self.assertIn(hash_token(self.admin_token), hashes)

    def test_expired_token_is_rejected(self) -> None:
        with self.database.connect() as connection:
            connection.execute("UPDATE tokens SET expires_at = '2000-01-01T00:00:00+00:00'")
        response = self.client.get("/api/v1/auth/me", headers=self.auth(self.admin_token))
        self.assertEqual(response.status_code, 401)

    def test_disabling_a_user_blocks_existing_token_immediately(self) -> None:
        token = self.create_user("bob", "user")
        users = self.client.get("/api/v1/admin/users", headers=self.auth(self.admin_token)).json()
        bob = next(user["id"] for user in users if user["username"] == "bob")
        response = self.client.patch(f"/api/v1/admin/users/{bob}", headers=self.auth(self.admin_token),
                                     json={"disabled": True})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=self.auth(token)).status_code, 401)
        login = self.client.post("/api/v1/auth/login", json={"username": "bob", "password": PASSWORD})
        self.assertEqual(login.status_code, 403)
        self.client.patch(f"/api/v1/admin/users/{bob}", headers=self.auth(self.admin_token),
                          json={"disabled": False})
        self.assertEqual(self.login("bob") != "", True)

    def test_admin_can_revoke_single_token(self) -> None:
        token = self.create_user("carol", "user")
        tokens = self.client.get("/api/v1/admin/tokens", headers=self.auth(self.admin_token)).json()
        carol_token = next(item["id"] for item in tokens if item["username"] == "carol")
        response = self.client.delete(f"/api/v1/admin/tokens/{carol_token}",
                                      headers=self.auth(self.admin_token))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=self.auth(token)).status_code, 401)
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=self.auth(self.admin_token)).status_code, 200)

    def test_admin_endpoints_require_admin_role(self) -> None:
        token = self.create_user("dave", "maintainer")
        for method, path in (("get", "/api/v1/admin/users"), ("get", "/api/v1/admin/tokens"),
                             ("get", "/api/v1/admin/audit"), ("get", "/api/v1/admin/permissions")):
            self.assertEqual(getattr(self.client, method)(path, headers=self.auth(token)).status_code, 403)

    def test_last_admin_cannot_be_disabled_or_demoted(self) -> None:
        headers = self.auth(self.admin_token)
        me = self.client.get("/api/v1/auth/me", headers=headers).json()["id"]
        for body in ({"disabled": True}, {"role": "user"}):
            response = self.client.patch(f"/api/v1/admin/users/{me}", headers=headers, json=body)
            self.assertEqual(response.status_code, 409)
            self.assertEqual(response.json()["detail"]["code"], "last_admin")

    def test_validation_errors_use_json_error_shape(self) -> None:
        response = self.client.post("/api/v1/auth/login", json={"username": "x"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["detail"]["code"], "invalid_request")
        response = self.client.post("/api/v1/admin/users", headers=self.auth(self.admin_token),
                                    json={"username": "short", "password": "tiny", "role": "user"})
        self.assertEqual(response.status_code, 400)

    def test_audit_log_records_admin_actions(self) -> None:
        self.create_user("erin", "user")
        entries = self.client.get("/api/v1/admin/audit", headers=self.auth(self.admin_token)).json()
        actions = {entry["action"] for entry in entries}
        self.assertTrue({"user.create", "auth.login"} <= actions)
        self.assertNotIn(PASSWORD, str(entries))
        self.assertNotIn(self.admin_token, str(entries))
