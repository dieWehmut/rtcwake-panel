"""End-to-end HTTP contract tests using only the Python standard library."""

import http.client
import importlib.util
import json
import os
import sys
from pathlib import Path
import tempfile
import threading
import unittest
from unittest import mock


PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_PATH = PROJECT_ROOT / "server" / "rtcwake_panel.py"
SPEC = importlib.util.spec_from_file_location("rtcwake_panel_api_tests", BACKEND_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("Could not load the backend module")
panel = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = panel
SPEC.loader.exec_module(panel)


class APIContractTests(unittest.TestCase):
    """Exercise the actual server, handler, and application together."""

    @classmethod
    def setUpClass(cls):
        cls.temporary_directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary_directory.cleanup)
        temporary_root = Path(cls.temporary_directory.name)
        cls.state_path = temporary_root / "state" / "history.json"
        cls.web_root = temporary_root / "web"
        cls.web_root.mkdir()
        cls.index_contents = "<!doctype html><title>rtcwake panel test</title>"
        (cls.web_root / "index.html").write_text(cls.index_contents, encoding="utf-8")
        (cls.web_root / "fonts").mkdir()
        (cls.web_root / "fonts" / "panel.ttf").write_bytes(b"\x00\x01\x00\x00test-font")
        config_path = temporary_root / "config.json"
        config_path.write_text(
            json.dumps({"token": "test-panel-token", "listen_host": "127.0.0.1", "listen_port": 1}),
            encoding="utf-8",
        )

        # Use the production configuration and environment entry points.
        with mock.patch.dict(
            os.environ,
            {
                "RTCWAKE_PANEL_CONFIG": str(config_path),
                "RTCWAKE_PANEL_STATE": str(cls.state_path),
                "RTCWAKE_PANEL_ROOT": str(cls.web_root),
            },
            clear=True,
        ):
            resolved_config_path, resolved_state_path, resolved_web_root = panel.resolve_runtime_paths()
            cls.config = panel.load_config(resolved_config_path)
            cls.application = panel.PanelApplication(cls.config, resolved_state_path, resolved_web_root)

        # rtc_present/rtcwake_available/is_root stand in for the Linux device
        # paths and executable checks. No real rtcwake subprocess is started.
        patchers = [
            mock.patch.object(panel, "rtc_present", return_value=True),
            mock.patch.object(panel, "rtcwake_available", return_value=True),
            mock.patch.object(panel, "is_root", return_value=True),
            mock.patch.object(panel, "read_epoch_file", return_value=None),
            mock.patch.object(panel, "read_pve_version", return_value=None),
            mock.patch.object(panel, "read_uptime_seconds", return_value=0),
            mock.patch.object(panel.PanelApplication, "_run_rtcwake"),
            mock.patch.object(panel.PanelApplication, "_start_detached_rtcwake"),
        ]
        for patcher in patchers:
            patcher.start()
            cls.addClassCleanup(patcher.stop)
        cls.run_rtcwake = panel.PanelApplication._run_rtcwake
        cls.start_detached_rtcwake = panel.PanelApplication._start_detached_rtcwake

        cls.httpd = panel.ThreadingHTTPServer(("127.0.0.1", 0), panel.PanelRequestHandler)
        cls.httpd.application = cls.application
        cls.server_thread = threading.Thread(target=cls.httpd.serve_forever, name="api-contract-server")
        cls.server_thread.start()
        cls.addClassCleanup(cls.server_thread.join, 5)
        cls.addClassCleanup(cls.httpd.server_close)
        cls.addClassCleanup(cls.httpd.shutdown)
        cls.port = cls.httpd.server_address[1]

    def setUp(self):
        with self.application._history_lock:
            self.application._history.clear()
        self.run_rtcwake.reset_mock()
        self.start_detached_rtcwake.reset_mock()

    def request(self, method, path, payload=None, headers=None):
        request_headers = dict(headers or {})
        body = None
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            request_headers["Content-Type"] = "application/json"
            request_headers["Content-Length"] = str(len(body))
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(connection.close)
        connection.request(method, path, body=body, headers=request_headers)
        response = connection.getresponse()
        response_body = response.read()
        parsed_body = json.loads(response_body) if response_body else None
        return response.status, response.headers, parsed_body, response_body

    def login(self):
        status, headers, _, _ = self.request("POST", "/api/login", {"token": self.config.token})
        self.assertEqual(204, status)
        cookie = headers.get("Set-Cookie").split(";", 1)[0]
        return {"Cookie": cookie}

    def assert_api_error(self, status, code, response):
        actual_status, _, body, _ = response
        self.assertEqual(status, actual_status)
        self.assertEqual(code, body["code"])

    def test_01_health_has_contract_fields(self):
        status, _, body, _ = self.request("GET", "/api/health")
        self.assertEqual(200, status)
        self.assertEqual({"ok", "version", "rtc", "root"}, set(body))
        self.assertIs(True, body["ok"])

    def test_02_state_without_credentials_returns_auth_required(self):
        self.assert_api_error(401, "AUTH_REQUIRED", self.request("GET", "/api/state"))

    def test_03_login_rejects_bad_token_and_sets_secure_session_cookie(self):
        self.assert_api_error(
            401,
            "AUTH_INVALID",
            self.request("POST", "/api/login", {"token": "incorrect-token"}),
        )
        status, headers, _, _ = self.request("POST", "/api/login", {"token": self.config.token})
        self.assertEqual(204, status)
        cookie = headers.get("Set-Cookie")
        self.assertIsNotNone(cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)

    def test_04_cookie_can_read_state(self):
        status, _, body, _ = self.request("GET", "/api/state", headers=self.login())
        self.assertEqual(200, status)
        self.assertLessEqual({"host", "rtc", "rtcwake", "permission", "history"}, set(body))

    def test_05_token_header_can_read_state(self):
        status, _, body, _ = self.request(
            "GET", "/api/state", headers={"X-Panel-Token": self.config.token}
        )
        self.assertEqual(200, status)
        self.assertIn("history", body)

    def test_06_schedule_rejects_invalid_seconds_and_past_time(self):
        cases = (
            {"mode": "delay", "seconds": 0, "action": "no"},
            {"mode": "delay", "seconds": "abc", "action": "no"},
            {"mode": "at", "at": 1, "action": "no"},
        )
        for payload in cases:
            with self.subTest(payload=payload):
                response = self.request("POST", "/api/schedule", payload, self.login())
                self.assert_api_error(400, "BAD_REQUEST", response)
        self.run_rtcwake.assert_not_called()
        self.start_detached_rtcwake.assert_not_called()

    def test_07_schedule_rejects_unknown_mode(self):
        payload = {"mode": "unknown", "seconds": 300, "action": "no"}
        self.assert_api_error(400, "BAD_REQUEST", self.request("POST", "/api/schedule", payload, self.login()))

    def test_08_unknown_api_returns_not_found(self):
        self.assert_api_error(404, "NOT_FOUND", self.request("GET", "/api/xxx"))

    def test_09_serves_local_font_as_binary_asset(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(connection.close)
        connection.request("GET", "/fonts/panel.ttf")
        response = connection.getresponse()
        body = response.read()
        self.assertEqual(200, response.status)
        self.assertEqual("font/ttf", response.headers.get("Content-Type"))
        self.assertEqual(b"\x00\x01\x00\x00test-font", body)

    def test_09_asset_traversal_does_not_leak_system_file(self):
        for path in (
            "/assets/../../etc/passwd",
            "/assets/%2e%2e/%2e%2e/etc/passwd",
        ):
            with self.subTest(path=path):
                status, _, _, body = self.request("GET", path)
                if status == 200:
                    self.assertEqual(self.index_contents.encode("utf-8"), body)
                else:
                    self.assertEqual(404, status)
                self.assertNotIn(b"root:x:", body)
                self.assertNotIn(b"[boot loader]", body)

    def test_10_logout_clears_session_cookie(self):
        status, headers, _, _ = self.request("POST", "/api/logout", headers=self.login())
        self.assertEqual(204, status)
        cookie = headers.get("Set-Cookie")
        self.assertIsNotNone(cookie)
        self.assertTrue(cookie.startswith(f"{panel.SESSION_COOKIE}=;"), cookie)
        self.assertIn("Max-Age=0", cookie)


if __name__ == "__main__":
    unittest.main()
