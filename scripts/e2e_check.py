#!/usr/bin/env python3
"""Contract-driven end-to-end checks for the rtCWake Panel HTTP API."""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from http.cookiejar import CookieJar
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPCookieProcessor, Request, build_opener

REQUEST_TIMEOUT_SECONDS = 8.0
SESSION_COOKIE_NAME = "rtw_session"


class CheckFailure(Exception):
    """A check failed without an unexpected Python traceback."""


@dataclass
class HttpResponse:
    status: int
    headers: Dict[str, str]
    body: bytes
    elapsed_ms: float

    def json_object(self) -> Dict[str, Any]:
        if not self.body:
            raise CheckFailure("response body was empty, expected a JSON object")
        try:
            value = json.loads(self.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CheckFailure(f"response was not valid UTF-8 JSON ({exc})") from exc
        if not isinstance(value, dict):
            raise CheckFailure(f"response JSON was {type(value).__name__}, expected an object")
        return value

    def media_type(self) -> str:
        return self.headers.get("content-type", "").split(";", 1)[0].strip().lower()


class PanelClient:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.cookie_jar = CookieJar()
        self.opener = build_opener(HTTPCookieProcessor(self.cookie_jar))

    def request(
        self,
        method: str,
        path: str,
        json_body: Optional[Dict[str, Any]] = None,
    ) -> HttpResponse:
        body: Optional[bytes] = None
        headers = {
            "Accept": "application/json",
            "User-Agent": "rtcwake-panel-e2e/1.0",
        }
        if json_body is not None:
            body = json.dumps(
                json_body,
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"

        request = Request(
            self.base_url + path,
            data=body,
            headers=headers,
            method=method,
        )
        started = time.monotonic()
        try:
            with self.opener.open(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
                response_body = response.read()
                response_headers = {
                    key.lower(): value for key, value in response.headers.items()
                }
                status = response.status
        except HTTPError as exc:
            response_body = exc.read()
            response_headers = {
                key.lower(): value for key, value in exc.headers.items()
            }
            status = exc.code
        except (URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise CheckFailure(f"{method} {path} failed: {reason}") from exc

        elapsed_ms = (time.monotonic() - started) * 1000.0
        return HttpResponse(
            status=status,
            headers=response_headers,
            body=response_body,
            elapsed_ms=elapsed_ms,
        )

    def has_session_cookie(self) -> bool:
        return any(cookie.name == SESSION_COOKIE_NAME for cookie in self.cookie_jar)


def normalized_base_url(value: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme not in ("http", "https"):
        raise argparse.ArgumentTypeError("--base-url must start with http:// or https://")
    if not parsed.netloc:
        raise argparse.ArgumentTypeError("--base-url must include a host and optional port")
    if parsed.query or parsed.fragment:
        raise argparse.ArgumentTypeError("--base-url must not contain a query or fragment")
    return value.rstrip("/")


def mask_token(token: str) -> str:
    return token[:4] + "..."


def require_status(response: HttpResponse, expected: int, endpoint: str) -> None:
    if response.status != expected:
        raise CheckFailure(
            f"{endpoint} returned HTTP {response.status}, expected HTTP {expected}"
        )


def response_code(response: HttpResponse) -> Any:
    try:
        return response.json_object().get("code")
    except CheckFailure:
        return None


def history_key(record: Dict[str, Any]) -> Tuple[Any, ...]:
    identifier = record.get("id")
    if identifier is not None:
        return ("id", str(identifier))
    return (
        "fields",
        record.get("created_at"),
        record.get("mode"),
        record.get("requested_seconds"),
        record.get("target_epoch"),
        record.get("action"),
    )


class E2EChecks:
    def __init__(self, base_url: str, token: str, destructive: bool) -> None:
        self.client = PanelClient(base_url)
        self.token = token
        self.destructive = destructive
        self.session_ready = False
        self.state_baseline_ready = False
        self.history_baseline: Set[Tuple[Any, ...]] = set()
        self.schedule_attempted = False
        self.schedule_accepted = False
        self.schedule_id: Optional[str] = None
        self.passed = 0
        self.failed = 0

    def run_check(self, description: str, check: Callable[[], Optional[str]]) -> None:
        started = time.monotonic()
        try:
            key_info = check()
        except CheckFailure as exc:
            print(f"[FAIL] {description} -> {exc}")
            self.failed += 1
            return
        except Exception as exc:  # Defensive boundary: keep checking later steps.
            print(
                f"[FAIL] {description} -> unexpected "
                f"{type(exc).__name__}: {exc}"
            )
            self.failed += 1
            return

        elapsed_ms = (time.monotonic() - started) * 1000.0
        suffix = f", {key_info}" if key_info else ""
        print(f"[PASS] {description}{suffix} ({elapsed_ms:.0f} ms)")
        self.passed += 1

    def require_session(self) -> None:
        if not self.session_ready:
            raise CheckFailure("authenticated session was not established by the login check")

    def check_health_unauthenticated(self) -> str:
        response = self.client.request("GET", "/api/health")
        require_status(response, 200, "GET /api/health")
        payload = response.json_object()
        if payload.get("ok") is not True:
            raise CheckFailure(f"GET /api/health returned ok={payload.get('ok')!r}, expected true")
        return "ok=true"

    def check_state_requires_auth(self) -> str:
        response = self.client.request("GET", "/api/state")
        require_status(response, 401, "GET /api/state without credentials")
        return "HTTP 401"

    def check_invalid_login(self) -> str:
        response = self.client.request(
            "POST",
            "/api/login",
            {"token": self.token + "-invalid"},
        )
        require_status(response, 401, "POST /api/login with a wrong token")
        code = response_code(response)
        if code != "AUTH_INVALID":
            raise CheckFailure(
                f"POST /api/login with a wrong token returned code={code!r}, "
                "expected 'AUTH_INVALID'"
            )
        return "HTTP 401, code=AUTH_INVALID"

    def check_valid_login(self) -> str:
        response = self.client.request(
            "POST",
            "/api/login",
            {"token": self.token},
        )
        require_status(response, 204, "POST /api/login with the configured token")
        set_cookie = response.headers.get("set-cookie", "")
        if SESSION_COOKIE_NAME + "=" not in set_cookie:
            raise CheckFailure(
                "POST /api/login returned 204 but its Set-Cookie header "
                "did not contain rtw_session"
            )
        if not self.client.has_session_cookie():
            raise CheckFailure(
                "POST /api/login returned 204 but no rtw_session cookie was stored"
            )
        self.session_ready = True
        return f"HTTP 204, session cookie stored for {mask_token(self.token)}"

    def check_authenticated_state(self) -> str:
        self.require_session()
        response = self.client.request("GET", "/api/state")
        require_status(response, 200, "GET /api/state with the session cookie")
        payload = response.json_object()

        required_fields = ("host", "rtc", "rtcwake", "permission", "history")
        missing = [field for field in required_fields if field not in payload]
        if missing:
            raise CheckFailure("GET /api/state is missing top-level fields: " + ", ".join(missing))

        host = payload.get("host")
        rtc = payload.get("rtc")
        rtcwake = payload.get("rtcwake")
        permission = payload.get("permission")
        history = payload.get("history")
        if not isinstance(host, dict):
            raise CheckFailure("GET /api/state host must be an object")
        if not isinstance(rtc, dict):
            raise CheckFailure("GET /api/state rtc must be an object")
        if not isinstance(rtcwake, dict):
            raise CheckFailure("GET /api/state rtcwake must be an object")
        if not isinstance(permission, dict):
            raise CheckFailure("GET /api/state permission must be an object")
        if not isinstance(history, list):
            raise CheckFailure("GET /api/state history must be an array")

        host_name = host.get("name")
        if not isinstance(host_name, str) or not host_name.strip():
            raise CheckFailure("GET /api/state host.name must be a non-empty string")
        if type(rtc.get("present")) is not bool:
            raise CheckFailure("GET /api/state rtc.present must be a boolean")
        if type(rtcwake.get("available")) is not bool:
            raise CheckFailure("GET /api/state rtcwake.available must be a boolean")

        history_records = [record for record in history if isinstance(record, dict)]
        self.history_baseline = {history_key(record) for record in history_records}
        self.state_baseline_ready = True
        return (
            f"HTTP 200, host={host_name}, "
            f"history={len(history_records)} records"
        )

    def check_invalid_schedule_parameters(self) -> str:
        self.require_session()
        now = int(time.time())
        cases: Sequence[Tuple[str, Dict[str, Any]]] = (
            ("seconds=0", {"mode": "delay", "seconds": 0, "action": "no"}),
            ("seconds as a string", {"mode": "delay", "seconds": "600", "action": "no"}),
            ("past at", {"mode": "at", "at": now - 3600, "action": "no"}),
        )
        failures: List[str] = []
        for label, body in cases:
            response = self.client.request("POST", "/api/schedule", body)
            code = response_code(response)
            if response.status != 400 or code != "BAD_REQUEST":
                failures.append(
                    f"{label} returned HTTP {response.status}, code={code!r}"
                )
        if failures:
            raise CheckFailure("; ".join(failures))
        return "3 invalid payloads returned HTTP 400, code=BAD_REQUEST"

    def check_content_types(self) -> str:
        health_response = self.client.request("GET", "/api/health")
        require_status(health_response, 200, "GET /api/health")
        health_type = health_response.media_type()
        if health_type != "application/json":
            raise CheckFailure(
                f"GET /api/health Content-Type was {health_type or '<missing>'}, "
                "expected application/json"
            )

        index_response = self.client.request("GET", "/")
        require_status(index_response, 200, "GET /")
        index_type = index_response.media_type()
        if index_type != "text/html":
            raise CheckFailure(
                f"GET / Content-Type was {index_type or '<missing>'}, expected text/html"
            )
        return "health=application/json, index=text/html"

    def check_destructive_schedule(self) -> str:
        self.require_session()
        if not self.state_baseline_ready:
            raise CheckFailure(
                "authenticated state baseline is unavailable; refusing to write RTC"
            )

        started = time.time()
        self.schedule_attempted = True
        response = self.client.request(
            "POST",
            "/api/schedule",
            {"mode": "delay", "seconds": 600, "action": "no"},
        )
        finished = time.time()
        require_status(response, 202, "POST /api/schedule delay/no")
        self.schedule_accepted = True
        response_payload = response.json_object()
        identifier = response_payload.get("id")
        if isinstance(identifier, str) and identifier:
            self.schedule_id = identifier

        state_response = self.client.request("GET", "/api/state")
        require_status(state_response, 200, "GET /api/state after arming RTC")
        state_payload = state_response.json_object()
        rtc = state_payload.get("rtc")
        if not isinstance(rtc, dict):
            raise CheckFailure("GET /api/state after arming RTC has no rtc object")
        alarm_epoch = rtc.get("alarm_epoch")
        if type(alarm_epoch) is not int:
            raise CheckFailure(
                f"rtc.alarm_epoch was {alarm_epoch!r}, expected a Unix-second integer"
            )

        lower_bound = started + 600 - 120
        upper_bound = finished + 600 + 120
        if not lower_bound <= alarm_epoch <= upper_bound:
            raise CheckFailure(
                f"rtc.alarm_epoch={alarm_epoch} was outside the expected interval "
                f"[{int(lower_bound)}, {int(upper_bound)}]"
            )
        return (
            f"HTTP 202, alarm_epoch={alarm_epoch}, "
            f"expected interval=[{int(lower_bound)}, {int(upper_bound)}]"
        )

    def check_cancel(self) -> str:
        self.require_session()
        if not self.schedule_attempted:
            raise CheckFailure(
                "destructive schedule was not attempted; refusing to issue cancel"
            )

        cancel_response = self.client.request("POST", "/api/cancel")
        if not 200 <= cancel_response.status < 300:
            raise CheckFailure(
                f"POST /api/cancel returned HTTP {cancel_response.status}, "
                "expected a 2xx response"
            )

        state_response = self.client.request("GET", "/api/state")
        require_status(state_response, 200, "GET /api/state after cancel")
        state_payload = state_response.json_object()
        rtc = state_payload.get("rtc")
        if not isinstance(rtc, dict):
            raise CheckFailure("GET /api/state after cancel has no rtc object")
        alarm_epoch = rtc.get("alarm_epoch")
        if alarm_epoch is not None:
            raise CheckFailure(
                f"rtc.alarm_epoch was {alarm_epoch!r} after cancel, expected null"
            )
        return f"HTTP {cancel_response.status}, alarm_epoch=null"

    def check_history_record(self) -> str:
        self.require_session()
        if not self.state_baseline_ready:
            raise CheckFailure("history baseline is unavailable")

        response = self.client.request("GET", "/api/state")
        require_status(response, 200, "GET /api/state for history verification")
        payload = response.json_object()
        history = payload.get("history")
        if not isinstance(history, list):
            raise CheckFailure("GET /api/state history must be an array")

        records = [record for record in history if isinstance(record, dict)]
        if self.schedule_id is not None:
            matching = [
                record for record in records
                if str(record.get("id")) == self.schedule_id
                and history_key(record) not in self.history_baseline
            ]
            new_no_action = [record for record in matching if record.get("action") == "no"]
        else:
            new_records = [
                record for record in records
                if history_key(record) not in self.history_baseline
            ]
            new_no_action = [record for record in new_records if record.get("action") == "no"]

        if not new_no_action:
            raise CheckFailure(
                "no new history record with action=no was found after scheduling"
            )
        record_id = new_no_action[0].get("id")
        return f"new action=no history record id={record_id!r}"

    def run(self) -> int:
        # Checks 1-7 are safe to run against a live panel by default.
        self.run_check("1. GET /api/health works without a token", self.check_health_unauthenticated)
        self.run_check("2. GET /api/state rejects missing credentials", self.check_state_requires_auth)
        self.run_check("3. POST /api/login rejects a wrong token", self.check_invalid_login)
        self.run_check("4. POST /api/login accepts the configured token", self.check_valid_login)
        self.run_check("5. GET /api/state returns the contract fields", self.check_authenticated_state)
        self.run_check("6. POST /api/schedule rejects invalid parameters", self.check_invalid_schedule_parameters)
        self.run_check("7. health and index return the expected content types", self.check_content_types)

        if self.destructive:
            # Check 9 always runs after an attempted schedule, even if check 8 fails.
            self.run_check("8. POST /api/schedule arms delay/no for 600 seconds", self.check_destructive_schedule)
            self.run_check("9. POST /api/cancel clears the RTC alarm", self.check_cancel)
            self.run_check("10. history contains the new action=no record", self.check_history_record)

        print()
        print(f"{self.passed} passed, {self.failed} failed")
        return 0 if self.failed == 0 else 1


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Run contract-driven rtCWake Panel API checks. "
            "Default checks are non-destructive; --destructive writes and clears an RTC alarm."
        )
    )
    parser.add_argument("--base-url", required=True, type=normalized_base_url)
    parser.add_argument("--token", required=True)
    parser.add_argument(
        "--destructive",
        action="store_true",
        help="write a delay/no RTC alarm, verify it, and cancel it",
    )
    args = parser.parse_args(argv)
    if not args.token:
        parser.error("--token must not be empty")
    return args


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    checks = E2EChecks(args.base_url, args.token, args.destructive)
    return checks.run()


if __name__ == "__main__":
    sys.exit(main())