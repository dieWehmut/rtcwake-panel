"""HTTP edge-case tests that reuse the API contract test fixture."""

import http.client
import json
import time
import unittest

import test_api_contract as contract


panel = contract.panel


class EdgeCaseTests(unittest.TestCase):
    """Exercise security and malformed-input boundaries through real HTTP."""

    setUpClass = classmethod(contract.APIContractTests.setUpClass.__func__)
    setUp = contract.APIContractTests.setUp
    request = contract.APIContractTests.request
    login = contract.APIContractTests.login
    assert_api_error = contract.APIContractTests.assert_api_error

    def request_raw_body(self, method, path, body, headers=None):
        request_headers = dict(headers or {})
        request_headers["Content-Length"] = str(len(body))
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(connection.close)
        connection.request(method, path, body=body, headers=request_headers)
        response = connection.getresponse()
        response_body = response.read()
        parsed_body = json.loads(response_body) if response_body else None
        return response.status, response.headers, parsed_body, response_body

    def test_unauthenticated_state_and_history_return_401(self):
        for path in ("/api/state", "/api/history"):
            with self.subTest(path=path):
                self.assert_api_error(401, "AUTH_REQUIRED", self.request("GET", path))

    def test_malformed_json_body_returns_400(self):
        response = self.request_raw_body(
            "POST",
            "/api/login",
            b'{"token": invalid-json}',
            {"Content-Type": "application/json"},
        )
        self.assert_api_error(400, "BAD_REQUEST", response)

    def test_logout_invalidates_session_cookie(self):
        session_headers = self.login()
        status, _, _, _ = self.request("POST", "/api/logout", headers=session_headers)
        self.assertEqual(204, status)
        self.assert_api_error(
            401,
            "AUTH_REQUIRED",
            self.request("GET", "/api/state", headers=session_headers),
        )

    def test_at_mode_rejects_past_time(self):
        payload = {"mode": "at", "at": int(time.time()) - 1, "action": "no"}
        response = self.request("POST", "/api/schedule", payload, self.login())
        self.assert_api_error(400, "BAD_REQUEST", response)
        self.run_rtcwake.assert_not_called()
        self.start_detached_rtcwake.assert_not_called()


if __name__ == "__main__":
    unittest.main()
