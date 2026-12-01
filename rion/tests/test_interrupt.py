import hashlib
import io
import json
import os
import signal
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

from rion.cli import main

PAYLOAD_SIZE = 4 * 1024 * 1024


def make_archive() -> bytes:
    manifest = json.dumps({"format_version": 1, "name": "demo-slow", "version": "1.0.0",
                           "dependencies": {}}).encode()
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        info = tarfile.TarInfo("manifest.json")
        info.size = len(manifest)
        tar.addfile(info, io.BytesIO(manifest))
        blob = os.urandom(PAYLOAD_SIZE)
        info = tarfile.TarInfo("payload/blob.bin")
        info.size = len(blob)
        tar.addfile(info, io.BytesIO(blob))
    return buffer.getvalue()


ARCHIVE = make_archive()


class SlowServer(BaseHTTPRequestHandler):
    def log_message(self, *args) -> None:
        pass

    def do_GET(self) -> None:
        if self.path.endswith("/versions"):
            body = json.dumps([{"version": "1.0.0", "dependencies": {}, "size": len(ARCHIVE),
                                "sha256": hashlib.sha256(ARCHIVE).hexdigest()}]).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path.endswith("/download"):
            self.send_response(200)
            self.send_header("Content-Length", str(len(ARCHIVE)))
            self.end_headers()
            try:
                for start in range(0, len(ARCHIVE), 32768):
                    self.wfile.write(ARCHIVE[start:start + 32768])
                    self.wfile.flush()
                    time.sleep(0.02)
            except OSError:
                pass
        else:
            self.send_response(404)
            self.end_headers()


class InterruptTests(unittest.TestCase):
    def test_keyboard_interrupt_gives_a_short_message_and_exit_code_130(self) -> None:
        with mock.patch("rion.cli.run", side_effect=KeyboardInterrupt), \
                mock.patch("sys.stderr", new=io.StringIO()) as err:
            try:
                code = main(["list"])
            except KeyboardInterrupt:
                self.fail("KeyboardInterrupt escaped from main()")
        self.assertEqual(code, 130)
        self.assertIn("rion: interrupted", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())

    def test_real_process_interrupted_during_a_download_cleans_up_and_exits_quietly(self) -> None:
        server = HTTPServer(("127.0.0.1", 0), SlowServer)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            env = dict(os.environ, RION_HOME=str(home), PYTHONDONTWRITEBYTECODE="1")
            env.pop("RION_CONFIG", None)
            url = f"http://127.0.0.1:{server.server_port}"
            subprocess.run([sys.executable, "-m", "rion", "config", "set", "server.url", url],
                           env=env, check=True, capture_output=True)
            process = subprocess.Popen([sys.executable, "-m", "rion", "install", "demo-slow"], env=env,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            started = time.time()
            downloading = False
            while time.time() - started < 30 and process.poll() is None:
                if any(f.stat().st_size > 256 * 1024 for f in (home / "packages").glob(".staging-*/*.tar.gz")):
                    downloading = True
                    break
                time.sleep(0.02)
            self.assertTrue(downloading, "the download did not start in time")
            process.send_signal(signal.SIGINT)
            _, stderr = process.communicate(timeout=30)
            self.assertEqual(process.returncode, 130)
            self.assertIn("interrupted", stderr)
            self.assertNotIn("Traceback", stderr)
            self.assertEqual(list((home / "packages").glob(".staging-*")), [])
            listing = subprocess.run([sys.executable, "-m", "rion", "list"], env=env, capture_output=True, text=True)
            self.assertEqual(listing.stdout.strip(), "")
            checked = subprocess.run([sys.executable, "-m", "rion", "check"], env=env, capture_output=True, text=True)
            self.assertEqual(checked.returncode, 0, checked.stdout)
