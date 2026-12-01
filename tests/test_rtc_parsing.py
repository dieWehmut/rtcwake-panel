"""RTC parsing and scheduling tests with Linux interactions mocked."""

import http.client
import importlib.util
import json
import sys
from pathlib import Path
import tempfile
import threading
import unittest
from unittest import mock


PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_PATH = PROJECT_ROOT / "server" / "rtcwake_panel.py"
SPEC = importlib.util.spec_from_file_location("rtcwake_panel_unit_tests", BACKEND_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("Could not load the backend module")
panel = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = panel
SPEC.loader.exec_module(panel)


class RTCParsingTests(unittest.TestCase):
    def test_01_read_epoch_file_handles_rtc_text(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "wakealarm"
            cases = (
                ("", None),
                ("1764600300", 1764600300),
                ("1764600300\n", 1764600300),
                ("not-a-number\n", None),
                ("0", None),
            )
            for raw_value, expected in cases:
                with self.subTest(raw_value=raw_value):
                    path.write_text(raw_value, encoding="ascii")
                    self.assertEqual(expected, panel.read_epoch_file(path, zero_is_empty=True))
            path.write_text("0", encoding="ascii")
            self.assertEqual(0, panel.read_epoch_file(path))
            path.unlink()
            self.assertIsNone(panel.read_epoch_file(path))


class SchedulingTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        temporary_root = Path(self.temporary_directory.name)
        self.state_path = temporary_root / "history.json"
        self.web_root = temporary_root / "web"
        self.web_root.mkdir()
        (self.web_root / "index.html").write_text("test index", encoding="utf-8")
        config = panel.PanelConfig(token="test-panel-token")
        self.application = panel.PanelApplication(config, self.state_path, self.web_root)
        for patcher in (
            mock.patch.object(panel, "rtc_present", return_value=True),
            mock.patch.object(panel, "rtcwake_available", return_value=True),
            mock.patch.object(panel, "is_root", return_value=True),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.httpd = panel.ThreadingHTTPServer(("127.0.0.1", 0), panel.PanelRequestHandler)
        self.httpd.application = self.application
        self.server_thread = threading.Thread(target=self.httpd.serve_forever)
        self.server_thread.start()
        self.addCleanup(self.server_thread.join, 5)
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.port = self.httpd.server_address[1]

    def schedule(self, payload):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(connection.close)
        body = json.dumps(payload).encode("utf-8")
        connection.request(
            "POST",
            "/api/schedule",
            body=body,
            headers={
                "X-Panel-Token": "test-panel-token",
                "Content-Type": "application/json",
                "Content-Length": str(len(body)),
            },
        )
        response = connection.getresponse()
        response_body = response.read()
        return response.status, json.loads(response_body)

    def assert_delay_rejected(self, seconds):
        # Validation is inline in the HTTP handler in the current implementation.
        with mock.patch.object(self.application, "_run_rtcwake") as run:
            status, body = self.schedule({"mode": "delay", "seconds": seconds, "action": "no"})
        self.assertEqual(400, status)
        self.assertEqual("BAD_REQUEST", body["code"])
        run.assert_not_called()

    def assert_delay_accepted(self, seconds):
        with mock.patch.object(self.application, "_run_rtcwake") as run:
            status, body = self.schedule({"mode": "delay", "seconds": seconds, "action": "no"})
        self.assertEqual(202, status, body)
        run.assert_called_once_with([str(panel.RTCWAKE_PATH), "-m", "no", "-s", str(seconds)])

    def test_02_delay_rejects_59_seconds(self):
        self.assert_delay_rejected(59)

    def test_03_delay_accepts_60_seconds(self):
        self.assert_delay_accepted(60)

    def test_04_delay_accepts_2592000_seconds(self):
        self.assert_delay_accepted(2592000)

    def test_05_delay_rejects_2592001_seconds(self):
        self.assert_delay_rejected(2592001)

    def test_06_delay_and_at_modes_build_contract_argv(self):
        target_epoch = 1764603600
        self.assertEqual(
            [str(panel.RTCWAKE_PATH), "-m", "off", "-s", "300"],
            self.application._rtcwake_args("off", "delay", 300),
        )
        self.assertEqual(
            [str(panel.RTCWAKE_PATH), "-m", "off", "-t", str(target_epoch)],
            self.application._rtcwake_args("off", "at", target_epoch),
        )

    def test_07_action_no_does_not_start_shutdown_process(self):
        with mock.patch.object(self.application, "_run_rtcwake") as run:
            with mock.patch.object(self.application, "_start_detached_rtcwake") as detached:
                status, body = self.schedule({"mode": "delay", "seconds": 300, "action": "no"})
        self.assertEqual(202, status, body)
        run.assert_called_once()
        detached.assert_not_called()
    def test_08_history_is_limited_and_latest_fifty_are_descending(self):
        config = panel.PanelConfig(token="test-panel-token", history_limit=60)
        application = panel.PanelApplication(config, self.state_path, self.web_root)
        for created_at in range(75):
            application._record_history({"id": str(created_at), "created_at": created_at})
        self.assertEqual(60, len(application._history))
        self.assertEqual(list(range(74, 14, -1)), [item["created_at"] for item in application._history])
        response_history = application.history_for_response()
        self.assertEqual(50, len(response_history))
        self.assertEqual(list(range(74, 24, -1)), [item["created_at"] for item in response_history])
        persisted_history = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertEqual(60, len(persisted_history))


if __name__ == "__main__":
    unittest.main()
