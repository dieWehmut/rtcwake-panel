"""HTTP contract tests for window scheduling mode."""

import http.client
import importlib.util
import json
import os
import sys
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest import mock


PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_PATH = PROJECT_ROOT / "server" / "rtcwake_panel.py"
SPEC = importlib.util.spec_from_file_location("rtcwake_panel_window_tests", BACKEND_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("Could not load the backend module")
panel = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = panel
SPEC.loader.exec_module(panel)


class WindowModeTests(unittest.TestCase):
    """Exercise window validation through the real HTTP handler."""

    @classmethod
    def setUpClass(cls):
        cls.temporary_directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary_directory.cleanup)
        temporary_root = Path(cls.temporary_directory.name)
        cls.state_path = temporary_root / "state" / "history.json"
        cls.web_root = temporary_root / "web"
        cls.web_root.mkdir()
        index_contents = "<!doctype html><title>rtcwake panel window test</title>"
        (cls.web_root / "index.html").write_text(index_contents, encoding="utf-8")
        config_path = temporary_root / "config.json"
        config_path.write_text(
            json.dumps({"token": "test-panel-token", "listen_host": "127.0.0.1", "listen_port": 1}),
            encoding="utf-8",
        )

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

        patchers = [
            mock.patch.object(panel, "rtc_present", return_value=True),
            mock.patch.object(panel, "rtcwake_available", return_value=True),
            mock.patch.object(panel, "is_root", return_value=True),
            mock.patch.object(panel, "read_epoch_file", return_value=None),
            mock.patch.object(panel, "read_pve_version", return_value=None),
            mock.patch.object(panel, "read_uptime_seconds", return_value=0),
            mock.patch.object(panel.PanelApplication, "_run_rtcwake"),
            mock.patch.object(panel.PanelApplication, "_start_scheduled_shutdown"),
        ]
        for patcher in patchers:
            patcher.start()
            cls.addClassCleanup(patcher.stop)
        cls.run_rtcwake = panel.PanelApplication._run_rtcwake
        cls.start_scheduled_shutdown = panel.PanelApplication._start_scheduled_shutdown

        cls.httpd = panel.ThreadingHTTPServer(("127.0.0.1", 0), panel.PanelRequestHandler)
        cls.httpd.application = cls.application
        cls.server_thread = threading.Thread(
            target=cls.httpd.serve_forever,
            name="window-mode-test-server",
        )
        cls.server_thread.start()
        cls.addClassCleanup(cls.server_thread.join, 5)
        cls.addClassCleanup(cls.httpd.server_close)
        cls.addClassCleanup(cls.httpd.shutdown)
        cls.port = cls.httpd.server_address[1]

    def setUp(self):
        with self.application._history_lock:
            self.application._history.clear()
        self.run_rtcwake.reset_mock()
        self.start_scheduled_shutdown.reset_mock()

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

    def test_01_rejects_off_at_in_the_past(self):
        now = int(time.time())
        payload = {
            "mode": "window",
            "off_at": now - 1,
            "wake_at": now + 3600,
        }
        self.assert_api_error(
            400,
            "BAD_REQUEST",
            self.request("POST", "/api/schedule", payload, self.login()),
        )
        self.run_rtcwake.assert_not_called()
        self.start_scheduled_shutdown.assert_not_called()

    def test_02_rejects_wake_at_before_off_at(self):
        now = int(time.time())
        off_at = now + 300
        payload = {"mode": "window", "off_at": off_at, "wake_at": off_at - 1}
        self.assert_api_error(
            400,
            "BAD_REQUEST",
            self.request("POST", "/api/schedule", payload, self.login()),
        )
        self.run_rtcwake.assert_not_called()
        self.start_scheduled_shutdown.assert_not_called()

    def test_03_rejects_missing_or_extra_fields(self):
        now = int(time.time())
        off_at = now + 300
        wake_at = now + 600
        cases = (
            {"off_at": off_at, "wake_at": wake_at},
            {"mode": "window", "wake_at": wake_at},
            {"mode": "window", "off_at": off_at},
            {
                "mode": "window",
                "off_at": off_at,
                "wake_at": wake_at,
                "action": "no",
            },
        )
        for payload in cases:
            with self.subTest(payload=payload):
                response = self.request("POST", "/api/schedule", payload, self.login())
                self.assert_api_error(400, "BAD_REQUEST", response)
        self.run_rtcwake.assert_not_called()
        self.start_scheduled_shutdown.assert_not_called()

    def test_04_schedules_window_and_records_history(self):
        now = int(time.time())
        off_at = now + 300
        wake_at = now + 900
        payload = {"mode": "window", "off_at": off_at, "wake_at": wake_at}
        headers = self.login()

        status, _, body, _ = self.request(
            "POST",
            "/api/schedule",
            payload,
            headers,
        )
        self.assertEqual(202, status)
        self.assertEqual(wake_at, body["target_epoch"])
        self.run_rtcwake.assert_called_once_with(
            [str(panel.RTCWAKE_PATH), "-m", "no", "-t", str(wake_at)]
        )
        self.start_scheduled_shutdown.assert_called_once_with(off_at)

        status, _, history_body, _ = self.request("GET", "/api/history", headers=headers)
        self.assertEqual(200, status)
        self.assertEqual(1, history_body["count"])
        self.assertEqual(1, len(history_body["items"]))
        entry = history_body["items"][0]
        self.assertEqual("window", entry["mode"])
        self.assertEqual(off_at, entry["off_epoch"])
        self.assertEqual(wake_at, entry["target_epoch"])


if __name__ == "__main__":
    unittest.main()
