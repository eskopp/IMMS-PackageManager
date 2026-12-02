import dataclasses
import os
import threading
import time
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from inor import app as app_module
from inor.app import create_app
from inor.config import Settings

from helpers import PASSWORD, ServerCase


class SettingsTests(unittest.TestCase):
    def test_defaults(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=False):
            for key in ("INOR_MAX_CONCURRENT_HASHES", "INOR_HASH_WAIT_SECONDS"):
                os.environ.pop(key, None)
            settings = Settings.from_env()
        self.assertEqual(settings.max_concurrent_hashes, 4)
        self.assertEqual(settings.hash_wait_seconds, 10.0)

    def test_env_values_are_read(self) -> None:
        env = {"INOR_MAX_CONCURRENT_HASHES": "2", "INOR_HASH_WAIT_SECONDS": "1.5"}
        with mock.patch.dict(os.environ, env):
            settings = Settings.from_env()
        self.assertEqual((settings.max_concurrent_hashes, settings.hash_wait_seconds), (2, 1.5))

    def test_invalid_values_are_rejected(self) -> None:
        for key, value in (("INOR_MAX_CONCURRENT_HASHES", "0"), ("INOR_HASH_WAIT_SECONDS", "0")):
            with mock.patch.dict(os.environ, {key: value}):
                with self.assertRaises(ValueError):
                    Settings.from_env()


class LoginLoadTests(ServerCase):
    def build(self, slots: int, wait: float) -> None:
        settings = dataclasses.replace(self.settings, max_concurrent_hashes=slots,
                                       hash_wait_seconds=wait)
        self.app = create_app(settings)
        self.client = TestClient(self.app)

    def attempts(self, count: int, verify) -> list[int]:
        statuses: list[int] = []
        lock = threading.Lock()

        def attempt() -> None:
            response = TestClient(self.app).post(
                "/api/v1/auth/login", json={"username": "admin", "password": "wrong-password-1"})
            with lock:
                statuses.append(response.status_code)

        with mock.patch.object(app_module, "verify_password", verify):
            threads = [threading.Thread(target=attempt) for _ in range(count)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(30)
        return statuses

    def test_concurrency_is_bounded(self) -> None:
        self.build(slots=2, wait=30)
        state = {"now": 0, "peak": 0}
        lock = threading.Lock()

        def slow(password: str, password_hash: str) -> bool:
            with lock:
                state["now"] += 1
                state["peak"] = max(state["peak"], state["now"])
            time.sleep(0.15)
            with lock:
                state["now"] -= 1
            return False

        statuses = self.attempts(8, slow)
        self.assertEqual(statuses, [401] * 8)
        self.assertEqual(state["peak"], 2)

    def test_busy_server_answers_503_with_retry_after(self) -> None:
        self.build(slots=1, wait=0.05)
        release = threading.Event()
        entered = threading.Event()

        def blocking(password: str, password_hash: str) -> bool:
            entered.set()
            release.wait(10)
            return False

        holder = threading.Thread(target=lambda: TestClient(self.app).post(
            "/api/v1/auth/login", json={"username": "admin", "password": "x" * 12}))
        with mock.patch.object(app_module, "verify_password", blocking):
            holder.start()
            self.assertTrue(entered.wait(5))
            response = self.client.post("/api/v1/auth/login",
                                        json={"username": "admin", "password": "y" * 12})
            release.set()
            holder.join(10)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"]["code"], "busy")
        self.assertEqual(response.headers["Retry-After"], "5")
        self.assertEqual(self.login("admin") != "", True)

    def test_slot_is_released_after_an_exception(self) -> None:
        self.build(slots=1, wait=0.2)

        def broken(password: str, password_hash: str) -> bool:
            raise RuntimeError("boom")

        with mock.patch.object(app_module, "verify_password", broken):
            with self.assertRaises(RuntimeError):
                TestClient(self.app).post("/api/v1/auth/login",
                                          json={"username": "admin", "password": PASSWORD})
        self.assertEqual(self.login("admin") != "", True)

    def test_creating_users_is_bounded_too(self) -> None:
        self.build(slots=1, wait=0.05)
        token = self.login("admin")
        release = threading.Event()
        entered = threading.Event()

        def blocking(password: str, password_hash: str) -> bool:
            entered.set()
            release.wait(10)
            return False

        holder = threading.Thread(target=lambda: TestClient(self.app).post(
            "/api/v1/auth/login", json={"username": "admin", "password": "x" * 12}))
        with mock.patch.object(app_module, "verify_password", blocking):
            holder.start()
            self.assertTrue(entered.wait(5))
            response = self.client.post("/api/v1/admin/users", headers=self.auth(token),
                                        json={"username": "carol", "password": PASSWORD,
                                              "role": "user"})
            release.set()
            holder.join(10)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"]["code"], "busy")
