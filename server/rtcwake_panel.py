#!/usr/bin/env python3
"""HTTP backend for the rtCWake panel."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import mimetypes
import os
import platform
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import unquote, urlsplit


VERSION = "1.0.0"
SESSION_COOKIE = "rtw_session"
SESSION_MAX_AGE = 604800
MAX_BODY_BYTES = 64 * 1024
HISTORY_RESPONSE_LIMIT = 50
RTCWAKE_PATH = Path("/usr/sbin/rtcwake")
SYSTEMCTL_PATH = Path(shutil.which("systemctl") or "/usr/bin/systemctl")
SYSTEMD_RUN_PATH = Path(shutil.which("systemd-run") or "/usr/bin/systemd-run")
SHUTDOWN_PATH = Path(shutil.which("shutdown") or "/sbin/shutdown")
SHUTDOWN_UNIT = "rtcwake-panel-off"
RTC_DEVICE_PATH = Path("/dev/rtc0")
RTC_WAKEALARM_PATH = Path("/sys/class/rtc/rtc0/wakealarm")
RTC_SINCE_EPOCH_PATH = Path("/sys/class/rtc/rtc0/since_epoch")

DEFAULT_CONFIG_PATH = Path("/etc/rtcwake-panel/config.json")
DEFAULT_STATE_PATH = Path("/var/lib/rtcwake-panel/history.json")
DEFAULT_HISTORY_LIMIT = 200
DEFAULT_PORT = 8787

LOGGER = logging.getLogger("rtcwake-panel")

_DETACHED_RTCWAKE = r"""
import os
import sys
import time

time.sleep(1.5)
pending_path = sys.argv[1]
entry_id = sys.argv[2]
try:
    with open(pending_path, "r", encoding="ascii") as handle:
        if handle.read().strip() != entry_id:
            sys.exit(0)
except OSError as exc:
    print("rtcwake-panel: failed to read pending task: %s" % exc, file=sys.stderr, flush=True)
    sys.exit(1)
args = sys.argv[3:]
try:
    os.execv(args[0], args)
except Exception as exc:
    print("rtcwake-panel: failed to execute rtcwake: %s" % exc, file=sys.stderr, flush=True)
    raise
"""


class APIError(Exception):
    """An expected API error that can be returned as JSON."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class RTCUnavailable(APIError):
    def __init__(self, message: str) -> None:
        super().__init__(409, "RTC_UNAVAILABLE", message)


class RTCWakeFailed(APIError):
    def __init__(self, message: str) -> None:
        super().__init__(500, "RTCWAKE_FAILED", message)


@dataclass
class PanelConfig:
    listen_host: str = "0.0.0.0"
    listen_port: int = DEFAULT_PORT
    token: str = ""
    history_limit: int = DEFAULT_HISTORY_LIMIT


def configure_logging() -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    root_logger = logging.getLogger()
    if not root_logger.handlers:
        root_logger.addHandler(handler)
    root_logger.setLevel(logging.INFO)


def local_iso(epoch: Optional[int]) -> Optional[str]:
    if epoch is None:
        return None
    try:
        return datetime.fromtimestamp(epoch).astimezone().isoformat(timespec="seconds")
    except (OSError, OverflowError, ValueError):
        return None


def timezone_name() -> str:
    try:
        configured = Path("/etc/timezone").read_text(encoding="utf-8").strip()
    except OSError:
        configured = ""
    if configured:
        return configured
    environment_zone = os.environ.get("TZ", "").strip()
    if environment_zone:
        return environment_zone
    current = datetime.now().astimezone()
    return current.tzname() or "UTC"


def read_uptime_seconds() -> int:
    clock_boottime = getattr(time, "CLOCK_BOOTTIME", None)
    if clock_boottime is not None:
        try:
            return max(0, int(time.clock_gettime(clock_boottime)))
        except (AttributeError, OSError, ValueError):
            pass
    try:
        return max(0, int(float(Path("/proc/uptime").read_text().split()[0])))
    except (OSError, ValueError, IndexError):
        return 0


def read_pve_version() -> Optional[str]:
    pveversion = shutil.which("pveversion") or "/usr/bin/pveversion"
    if not Path(pveversion).is_file():
        return None
    try:
        completed = subprocess.run(
            [pveversion],
            check=False,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    first_line = completed.stdout.strip().splitlines()
    if not first_line:
        return None
    return first_line[0].split(maxsplit=1)[0] or None


def read_epoch_file(path: Path, *, zero_is_empty: bool = False) -> Optional[int]:
    try:
        value = path.read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        return None
    if not value:
        return None
    try:
        epoch = int(value)
    except ValueError:
        LOGGER.warning("RTC file contains a non-integer value: %s", path)
        return None
    if epoch < 0 or (zero_is_empty and epoch == 0):
        return None
    return epoch


def rtc_present() -> bool:
    return RTC_DEVICE_PATH.exists() and RTC_WAKEALARM_PATH.exists()


def rtcwake_available() -> bool:
    return RTCWAKE_PATH.is_file() and os.access(str(RTCWAKE_PATH), os.X_OK)


def is_root() -> bool:
    geteuid = getattr(os, "geteuid", None)
    return bool(geteuid and geteuid() == 0)


def rtc_status(now: int) -> Dict[str, Any]:
    present = rtc_present()
    if not present:
        return {
            "device": str(RTC_DEVICE_PATH),
            "present": False,
            "alarm_epoch": None,
            "alarm_iso": None,
            "alarm_in_seconds": None,
            "rtc_now": None,
        }

    alarm_epoch = read_epoch_file(RTC_WAKEALARM_PATH, zero_is_empty=True)
    rtc_now = read_epoch_file(RTC_SINCE_EPOCH_PATH)
    return {
        "device": str(RTC_DEVICE_PATH),
        "present": True,
        "alarm_epoch": alarm_epoch,
        "alarm_iso": local_iso(alarm_epoch),
        "alarm_in_seconds": alarm_epoch - now if alarm_epoch is not None else None,
        "rtc_now": rtc_now,
    }


def permission_status() -> Dict[str, Any]:
    root = is_root()
    present = rtc_present()
    wake_available = rtcwake_available()
    if not present:
        reason: Optional[str] = "RTC device unavailable"
    elif not root:
        reason = "root permission required"
    elif not wake_available:
        reason = "rtcwake unavailable"
    else:
        reason = None
    return {
        "root": root,
        "can_schedule": reason is None,
        "reason": reason,
    }


def load_config(path: Path) -> PanelConfig:
    config = PanelConfig()
    if not path.exists():
        LOGGER.info("Configuration file missing, using defaults: %s", path)
        return config
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError("invalid configuration") from exc
    except json.JSONDecodeError as exc:
        raise ValueError("invalid configuration") from exc
    if not isinstance(raw, dict):
        raise ValueError("invalid configuration") from exc

    listen_host = raw.get("listen_host")
    if isinstance(listen_host, str) and listen_host.strip():
        config.listen_host = listen_host.strip()

    listen_port = raw.get("listen_port")
    if isinstance(listen_port, int) and not isinstance(listen_port, bool):
        if 1 <= listen_port <= 65535:
            config.listen_port = listen_port
        else:
            LOGGER.warning("listen_port is outside 1-65535, using default")
    elif listen_port is not None:
        LOGGER.warning("listen_port has an invalid type, using default")

    token = raw.get("token")
    if isinstance(token, str):
        config.token = token
    elif token is not None:
        LOGGER.warning("Configured token has an invalid type, using empty development token")

    history_limit = raw.get("history_limit")
    if isinstance(history_limit, int) and not isinstance(history_limit, bool):
        if history_limit >= 1:
            config.history_limit = history_limit
        else:
            LOGGER.warning("history_limit must be positive, using default")
    elif history_limit is not None:
        LOGGER.warning("history_limit has an invalid type, using default")

    if not config.token:
        LOGGER.warning("Configured token is empty; this is intended for local development only")
    return config


def path_is_within(root: Path, candidate: Path) -> bool:
    return candidate == root or root in candidate.parents


def history_sort_value(item: Dict[str, Any]) -> float:
    value = item.get("created_at", 0)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return float(value)


class PanelApplication:
    def __init__(self, config: PanelConfig, state_path: Path, web_root: Path) -> None:
        self.config = config
        self.state_path = state_path.resolve(strict=False)
        self.web_root = web_root.expanduser().resolve(strict=False)
        self._history_lock = threading.RLock()
        self._pending_lock = threading.Lock()
        self._pending_off: Dict[str, int] = {}
        self._revoked_lock = threading.Lock()
        self._revoked_sessions: Dict[str, int] = {}
        self._history: List[Dict[str, Any]] = self._load_history()

    def revoke_session(self, signature: str, expires: int) -> None:
        now = int(time.time())
        with self._revoked_lock:
            expired = [key for key, value in self._revoked_sessions.items() if value <= now]
            for key in expired:
                del self._revoked_sessions[key]
            self._revoked_sessions[signature] = expires

    def is_session_revoked(self, signature: str) -> bool:
        now = int(time.time())
        with self._revoked_lock:
            expires = self._revoked_sessions.get(signature)
            if expires is None:
                return False
            if expires <= now:
                del self._revoked_sessions[signature]
                return False
            return True

    def _load_history(self) -> List[Dict[str, Any]]:
        if not self.state_path.exists():
            return []
        try:
            raw = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            LOGGER.warning("Failed to read history, starting empty: %s", exc)
            return []
        if isinstance(raw, dict) and isinstance(raw.get("history"), list):
            raw = raw["history"]
        if not isinstance(raw, list):
            LOGGER.warning("History has an invalid format, starting empty")
            return []

        entries = [item for item in raw if isinstance(item, dict)]
        entries.sort(key=history_sort_value, reverse=True)
        return entries[: self.config.history_limit]

    def _write_history_locked(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=".%s." % self.state_path.name,
            suffix=".tmp",
            dir=str(self.state_path.parent),
        )
        temporary_path = Path(temporary_name)
        try:
            os.chmod(temporary_path, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
                json.dump(self._history, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(str(temporary_path), str(self.state_path))
        except Exception:
            try:
                temporary_path.unlink()
            except OSError:
                pass
            raise

    def _record_history(self, entry: Dict[str, Any]) -> None:
        with self._history_lock:
            self._history.insert(0, entry)
            self._history.sort(key=history_sort_value, reverse=True)
            self._history = self._history[: self.config.history_limit]
            self._write_history_locked()

    def history_for_response(self) -> List[Dict[str, Any]]:
        with self._history_lock:
            return [dict(item) for item in self._history[:HISTORY_RESPONSE_LIMIT]]

    def state(self) -> Dict[str, Any]:
        now = int(time.time())
        return {
            "host": {
                "name": socket.gethostname(),
                "kernel": platform.release(),
                "pve_version": read_pve_version(),
                "uptime_seconds": read_uptime_seconds(),
                "now": now,
                "now_iso": local_iso(now),
                "timezone": timezone_name(),
            },
            "rtc": rtc_status(now),
            "rtcwake": {
                "path": str(RTCWAKE_PATH),
                "available": rtcwake_available(),
            },
            "permission": permission_status(),
            "history": self.history_for_response(),
            "pending_window": self._pending_window(),
        }

    def health(self) -> Dict[str, Any]:
        return {
            "ok": True,
            "version": VERSION,
            "rtc": rtc_present(),
            "root": is_root(),
        }

    def _rtcwake_args(self, action: str, mode: str, target: int) -> List[str]:
        option = "-s" if mode == "delay" else "-t"
        return [str(RTCWAKE_PATH), "-m", action, option, str(target)]

    @staticmethod
    def _command_detail(args: List[str]) -> str:
        return " ".join(args)

    def _run_rtcwake(self, args: List[str]) -> None:
        try:
            completed = subprocess.run(
                args,
                check=False,
                capture_output=True,
                text=True,
                timeout=15,
            )
        except subprocess.TimeoutExpired as exc:
            raise RTCWakeFailed("rtcwake \u5931\u8d25: operation timed out") from exc
        except OSError as exc:
            raise RTCWakeFailed("rtcwake \u5931\u8d25: operation failed: %s" % exc) from exc

        if completed.returncode != 0:
            output = (completed.stderr or completed.stdout or "").strip()
            detail = output.splitlines()[-1] if output else "exit code %d" % completed.returncode
            raise RTCWakeFailed("rtcwake \u5931\u8d25: %s" % detail[:1000])

    def _pending_path(self, entry_id: str) -> Path:
        return self.state_path.parent / (".pending-%s" % entry_id)

    def _arm_pending_off(self, entry_id: str, created_at: int) -> None:
        with self._pending_lock:
            cutoff = created_at - 1
            self._pending_off = {
                identifier: timestamp
                for identifier, timestamp in self._pending_off.items()
                if timestamp >= cutoff
            }
            self._pending_off[entry_id] = created_at

    def _start_detached_rtcwake(
        self,
        entry_id: str,
        created_at: int,
        args: List[str],
    ) -> None:
        pending_path = self._pending_path(entry_id)
        self._arm_pending_off(entry_id, created_at)
        try:
            pending_path.write_text(entry_id + "\n", encoding="ascii")
        except OSError as exc:
            self._remove_pending_off(entry_id)
            raise RTCWakeFailed(
                "rtcwake \u5931\u8d25: cannot create pending task: %s" % exc
            ) from exc
        try:
            process = subprocess.Popen(
                [
                    sys.executable,
                    "-c",
                    _DETACHED_RTCWAKE,
                    str(pending_path),
                    entry_id,
                    *args,
                ],
                stdin=subprocess.DEVNULL,
                stdout=None,
                stderr=None,
                close_fds=True,
                start_new_session=True,
            )
        except OSError as exc:
            self._remove_pending_off(entry_id)
            try:
                pending_path.unlink()
            except OSError:
                pass
            raise RTCWakeFailed(
                "rtcwake \u5931\u8d25: operation failed: %s" % exc
            ) from exc

        def reap_child() -> None:
            try:
                return_code = process.wait()
            except Exception:
                LOGGER.exception("Failed to wait for detached rtcwake child")
                return
            finally:
                self._remove_pending_off(entry_id)
                try:
                    pending_path.unlink()
                except OSError:
                    pass
            if return_code != 0:
                LOGGER.error("Detached rtcwake child exited with code %d", return_code)

        threading.Thread(
            target=reap_child,
            name="rtcwake-reaper",
            daemon=True,
        ).start()

    def _start_scheduled_shutdown(self, off_at: int) -> None:
        delay = max(1, off_at - int(time.time()))
        args = [
            str(SYSTEMD_RUN_PATH),
            "--quiet",
            "--collect",
            "--unit",
            SHUTDOWN_UNIT,
            "--description",
            "rtcwake-panel scheduled shutdown",
            "--on-active=%ds" % delay,
            str(SHUTDOWN_PATH),
            "-h",
            "now",
        ]
        try:
            completed = subprocess.run(
                args,
                check=False,
                capture_output=True,
                text=True,
                timeout=20,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RTCWakeFailed("scheduled shutdown failed: %s" % exc) from exc
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "").strip()
            raise RTCWakeFailed(
                "scheduled shutdown failed: %s" % (detail or completed.returncode)
            )

    def _cancel_scheduled_shutdown(self) -> None:
        for unit in (SHUTDOWN_UNIT + ".timer", SHUTDOWN_UNIT + ".service"):
            try:
                subprocess.run(
                    [str(SYSTEMCTL_PATH), "stop", unit],
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
            except (OSError, subprocess.TimeoutExpired):
                LOGGER.debug("Failed to stop %s", unit)

    def _mark_window_cancelled(self) -> None:
        now = int(time.time())
        changed = False
        with self._history_lock:
            for item in self._history:
                if item.get("mode") != "window" or item.get("status") != "armed":
                    continue
                wake = item.get("target_epoch")
                if isinstance(wake, int) and wake > now:
                    item["status"] = "cancelled"
                    changed = True
            if changed:
                self._write_history_locked()

    def schedule_window(self, off_at: int, wake_at: int) -> Dict[str, Any]:
        permission = permission_status()
        if not permission["can_schedule"]:
            raise RTCUnavailable(permission["reason"] or "RTC device unavailable")

        now = int(time.time())
        arm_args = [str(RTCWAKE_PATH), "-m", "no", "-t", str(wake_at)]
        self._run_rtcwake(arm_args)
        try:
            self._start_scheduled_shutdown(off_at)
        except RTCWakeFailed:
            try:
                self._run_rtcwake([str(RTCWAKE_PATH), "-m", "no", "-t", str(now)])
            except RTCWakeFailed:
                LOGGER.exception("Failed to roll back RTC alarm after shutdown error")
            raise

        entry = {
            "id": secrets.token_hex(3),
            "created_at": now,
            "created_iso": local_iso(now),
            "mode": "window",
            "action": "off",
            "requested_seconds": wake_at - now,
            "target_epoch": wake_at,
            "target_iso": local_iso(wake_at),
            "off_epoch": off_at,
            "off_iso": local_iso(off_at),
            "status": "armed",
            "detail": "%s; shutdown at %s"
            % (self._command_detail(arm_args), local_iso(off_at)),
        }
        self._record_history(entry)
        return {
            "id": entry["id"],
            "message": "已安排 %s 关机，%s 自动开机"
            % (local_iso(off_at), local_iso(wake_at)),
            "target_epoch": wake_at,
        }

    def _pending_window(self) -> Optional[Dict[str, Any]]:
        now = int(time.time())
        with self._history_lock:
            for item in self._history:
                if item.get("mode") != "window" or item.get("status") != "armed":
                    continue
                wake = item.get("target_epoch")
                off = item.get("off_epoch")
                if not isinstance(wake, int) or not isinstance(off, int) or wake <= now:
                    continue
                return {
                    "off_epoch": off,
                    "off_iso": item.get("off_iso"),
                    "wake_epoch": wake,
                    "wake_iso": item.get("target_iso"),
                    "entry_id": item.get("id"),
                }
        return None

    def schedule(
        self,
        mode: str,
        action: str,
        target_epoch: int,
        requested_seconds: int,
    ) -> Dict[str, Any]:
        permission = permission_status()
        if not permission["can_schedule"]:
            raise RTCUnavailable(permission["reason"] or "RTC device unavailable")

        now = int(time.time())
        wake_value = requested_seconds if mode == "delay" else target_epoch
        args = self._rtcwake_args(action, mode, wake_value)
        entry = {
            "id": secrets.token_hex(3),
            "created_at": now,
            "created_iso": local_iso(now),
            "mode": mode,
            "action": action,
            "requested_seconds": requested_seconds,
            "target_epoch": target_epoch,
            "target_iso": local_iso(target_epoch),
            "status": "armed",
            "detail": self._command_detail(args),
        }

        if action == "off":
            self._record_history(entry)
            self._start_detached_rtcwake(entry["id"], entry["created_at"], args)
            message = "\u5df2\u8bbe\u7f6e %d \u79d2\u540e\u5524\u9192\u5e76\u5173\u673a" % requested_seconds
        else:
            self._run_rtcwake(args)
            self._record_history(entry)
            message = "\u5df2\u8bbe\u7f6e %d \u79d2\u540e\u5524\u9192" % requested_seconds

        return {
            "id": entry["id"],
            "message": message,
            "target_epoch": target_epoch,
        }

    def _remove_pending_off(self, entry_id: str) -> None:
        with self._pending_lock:
            self._pending_off.pop(entry_id, None)

    def cancel(self) -> None:
        permission = permission_status()
        if not permission["can_schedule"]:
            raise RTCUnavailable(permission["reason"] or "RTC device unavailable")
        self._run_rtcwake(
            [str(RTCWAKE_PATH), "-m", "no", "-t", str(int(time.time()))]
        )
        self._cancel_scheduled_shutdown()
        self._mark_window_cancelled()
        with self._pending_lock:
            pending_identifiers = list(self._pending_off)
            self._pending_off.clear()
        for identifier in pending_identifiers:
            pending_path = self._pending_path(identifier)
            try:
                pending_path.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                LOGGER.exception("Failed to remove cancelled pending task file")


class PanelHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: Tuple[str, int], application: PanelApplication) -> None:
        self.application = application
        super().__init__(address, PanelRequestHandler)


class PanelRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "rtcwake-panel/%s" % VERSION

    @property
    def application(self) -> PanelApplication:
        return self.server.application  # type: ignore[attr-defined]

    @staticmethod
    def _safe_log_path(raw_path: str) -> str:
        try:
            path = urlsplit(raw_path).path or "/"
        except ValueError:
            return "<invalid>"
        known_api_paths = {
            "/api/login",
            "/api/logout",
            "/api/state",
            "/api/history",
            "/api/schedule",
            "/api/cancel",
            "/api/health",
        }
        if path in known_api_paths:
            return path
        if path in ("/", "/index.html"):
            return path
        if path.startswith("/assets/"):
            return "/assets/*"
        return "<other>"

    def log_request(self, code: Any = "-", size: Any = "-") -> None:
        safe_path = self._safe_log_path(self.path)
        client = self.client_address[0] if self.client_address else "-"
        LOGGER.info("%s %s %s %s", client, self.command or "-", safe_path, code)

    def log_message(self, format: str, *args: Any) -> None:
        LOGGER.debug("HTTP handler message")

    def log_error(self, format: str, *args: Any) -> None:
        safe_path = self._safe_log_path(self.path)
        LOGGER.warning("%s %s: HTTP handler error", self.command or "-", safe_path)

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_HEAD(self) -> None:
        self._dispatch("HEAD")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_OPTIONS(self) -> None:
        self._dispatch("OPTIONS")

    def do_PUT(self) -> None:
        self._dispatch("PUT")

    def do_PATCH(self) -> None:
        self._dispatch("PATCH")

    def do_DELETE(self) -> None:
        self._dispatch("DELETE")

    def _dispatch(self, method: str) -> None:
        try:
            parsed = urlsplit(self.path)
            path = unquote(parsed.path)
            if "\x00" in path:
                raise APIError(404, "NOT_FOUND", "not found")
            if path.startswith("/api/"):
                self._handle_api(method, path)
            elif method in ("GET", "HEAD"):
                self._serve_static(path, method == "HEAD")
            else:
                raise APIError(404, "NOT_FOUND", "not found")
        except APIError as exc:
            self._send_json(
                exc.status,
                {"error": exc.message, "code": exc.code},
                close=exc.status >= 400,
            )
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception:
            LOGGER.exception("Unhandled exception while handling request")
            self._send_json(
                500,
                {"error": "internal server error", "code": "INTERNAL_ERROR"},
                close=True,
            )

    def _handle_api(self, method: str, path: str) -> None:
        known_routes = {
            "/api/login",
            "/api/logout",
            "/api/state",
            "/api/history",
            "/api/schedule",
            "/api/cancel",
            "/api/health",
        }
        if path not in known_routes:
            raise APIError(404, "NOT_FOUND", "not found")

        valid_method = (
            (path == "/api/state" and method == "GET")
            or (path == "/api/history" and method == "GET")
            or (path == "/api/health" and method == "GET")
            or (path in {"/api/login", "/api/logout", "/api/schedule", "/api/cancel"} and method == "POST")
        )
        if not valid_method:
            raise APIError(404, "NOT_FOUND", "not found")

        if path == "/api/health":
            self._send_json(200, self.application.health())
            return
        if path == "/api/login":
            self._login()
            return
        if not self._authenticated():
            raise APIError(401, "AUTH_REQUIRED", "unauthorized")

        if path == "/api/logout":
            self._revoke_current_session()
            self._send_empty(
                204,
                {"Set-Cookie": self._cleared_session_cookie()},
            )
        elif path == "/api/state":
            self._send_json(200, self.application.state())
        elif path == "/api/history":
            history = self.application.history_for_response()
            self._send_json(200, {"items": history, "count": len(history)})
        elif path == "/api/schedule":
            self._schedule()
        elif path == "/api/cancel":
            self.application.cancel()
            self._send_json(200, {"message": "\u5df2\u6e05\u9664\u5524\u9192\u95f9\u949f"})

    def _login(self) -> None:
        payload = self._read_json_object()
        if set(payload) != {"token"} or not isinstance(payload.get("token"), str):
            raise APIError(400, "BAD_REQUEST", "token must be a string")
        submitted = payload["token"].encode("utf-8")
        expected = self.application.config.token.encode("utf-8")
        if not hmac.compare_digest(submitted, expected):
            raise APIError(401, "AUTH_INVALID", "invalid token")
        self._send_empty(
            204,
            {"Set-Cookie": self._new_session_cookie()},
        )

    def _schedule(self) -> None:
        payload = self._read_json_object()
        if "mode" not in payload:
            raise APIError(400, "BAD_REQUEST", "missing mode")
        mode = payload.get("mode")
        if mode not in ("delay", "at", "window"):
            raise APIError(400, "BAD_REQUEST", "mode must be delay, at or window")

        now = int(time.time())
        if mode == "window":
            if set(payload) != {"mode", "off_at", "wake_at"}:
                raise APIError(400, "BAD_REQUEST", "invalid window request fields")
            off_at = payload.get("off_at")
            wake_at = payload.get("wake_at")
            for name, value in (("off_at", off_at), ("wake_at", wake_at)):
                if isinstance(value, bool) or not isinstance(value, int):
                    raise APIError(400, "BAD_REQUEST", name + " must be an integer")
            if off_at <= now + 60 or off_at > now + 2678400:
                raise APIError(
                    400,
                    "BAD_REQUEST",
                    "off_at must be at least 60 seconds and at most 31 days in the future",
                )
            if wake_at <= off_at + 60 or wake_at > now + 2678400:
                raise APIError(
                    400,
                    "BAD_REQUEST",
                    "wake_at must be at least 60 seconds after off_at and within 31 days",
                )
            result = self.application.schedule_window(off_at=off_at, wake_at=wake_at)
            self._send_json(202, result)
            return

        action = payload.get("action")
        if action not in ("off", "no"):
            raise APIError(400, "BAD_REQUEST", "action must be off or no")

        if mode == "delay":
            if set(payload) != {"mode", "seconds", "action"}:
                raise APIError(400, "BAD_REQUEST", "invalid delay request fields")
            seconds = payload.get("seconds")
            if isinstance(seconds, bool) or not isinstance(seconds, int):
                raise APIError(400, "BAD_REQUEST", "seconds must be an integer")
            if not 60 <= seconds <= 2592000:
                raise APIError(400, "BAD_REQUEST", "seconds must be between 60 and 2592000")
            target_epoch = now + seconds
            requested_seconds = seconds
        else:
            if set(payload) != {"mode", "at", "action"}:
                raise APIError(400, "BAD_REQUEST", "invalid at request fields")
            at = payload.get("at")
            if isinstance(at, bool) or not isinstance(at, int):
                raise APIError(400, "BAD_REQUEST", "at must be an integer")
            if at <= now + 60 or at > now + 2592000:
                raise APIError(
                    400,
                    "BAD_REQUEST",
                    "at must be more than 60 seconds and at most 30 days in the future",
                )
            target_epoch = at
            requested_seconds = at - now

        result = self.application.schedule(
            mode=mode,
            action=action,
            target_epoch=target_epoch,
            requested_seconds=requested_seconds,
        )
        self._send_json(202, result)

    def _read_json_object(self) -> Dict[str, Any]:
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            raise APIError(400, "BAD_REQUEST", "missing Content-Length")
        try:
            length = int(raw_length)
        except ValueError as exc:
            raise APIError(400, "BAD_REQUEST", "invalid Content-Length")
        if length <= 0 or length > MAX_BODY_BYTES:
            raise APIError(400, "BAD_REQUEST", "invalid request body length")
        body = self.rfile.read(length)
        if len(body) != length:
            raise APIError(400, "BAD_REQUEST", "incomplete request body")
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise APIError(400, "BAD_REQUEST", "request body must be valid JSON")
        if not isinstance(payload, dict):
            raise APIError(400, "BAD_REQUEST", "request body must be a JSON object")
        return payload

    def _authenticated(self) -> bool:
        if self._cookie_is_valid():
            return True
        supplied = self.headers.get("X-Panel-Token")
        if supplied is None:
            return False
        return hmac.compare_digest(
            supplied.encode("utf-8"),
            self.application.config.token.encode("utf-8"),
        )

    def _session_signature(self, expires: int) -> str:
        message = ("rtcwake-panel-session:v1:%d" % expires).encode("ascii")
        secret = self.application.config.token.encode("utf-8")
        return hmac.new(secret, message, hashlib.sha256).hexdigest()

    def _session_parts(self) -> Optional[Tuple[int, str]]:
        raw_cookie = self.headers.get("Cookie")
        if not raw_cookie:
            return None
        try:
            cookie = SimpleCookie()
            cookie.load(raw_cookie)
            morsel = cookie.get(SESSION_COOKIE)
            if morsel is None:
                return None
            expires_text, signature = morsel.value.split(".", 1)
            return int(expires_text), signature
        except (CookieError, ValueError, TypeError):
            return None

    def _cookie_is_valid(self) -> bool:
        parts = self._session_parts()
        if parts is None:
            return False
        expires, signature = parts
        if expires < int(time.time()):
            return False
        expected = self._session_signature(expires)
        try:
            if not hmac.compare_digest(signature, expected):
                return False
        except TypeError:
            return False
        return not self.application.is_session_revoked(signature)

    def _revoke_current_session(self) -> None:
        parts = self._session_parts()
        if parts is None:
            return
        expires, signature = parts
        if expires >= int(time.time()):
            self.application.revoke_session(signature, expires)

    def _new_session_cookie(self) -> str:
        expires = int(time.time()) + SESSION_MAX_AGE
        value = "%d.%s" % (expires, self._session_signature(expires))
        return (
            "%s=%s; HttpOnly; SameSite=Lax; Path=/; Max-Age=%d"
            % (SESSION_COOKIE, value, SESSION_MAX_AGE)
        )

    def _cleared_session_cookie(self) -> str:
        return (
            "%s=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0"
            % SESSION_COOKIE
        )

    def _serve_static(self, path: str, head_only: bool) -> None:
        web_root = self.application.web_root
        if path in ("/", "/index.html"):
            candidate = self._safe_candidate(web_root, web_root / "index.html")
            cache_control = "no-store"
        elif path.startswith("/assets/") or path.startswith("/fonts/"):
            asset_prefix, asset_directory = (
                ("/assets/", "assets") if path.startswith("/assets/") else ("/fonts/", "fonts")
            )
            assets_root = (web_root / asset_directory).resolve(strict=False)
            if not path_is_within(web_root, assets_root):
                raise APIError(404, "NOT_FOUND", "not found")
            relative = path[len(asset_prefix) :]
            if not relative:
                raise APIError(404, "NOT_FOUND", "not found")
            candidate = self._safe_candidate(assets_root, assets_root / relative)
            cache_control = "public, max-age=31536000, immutable"
        else:
            candidate = self._safe_candidate(web_root, web_root / "index.html")
            cache_control = "no-store"

        if not candidate.is_file():
            raise APIError(404, "NOT_FOUND", "not found")
        self._send_file(candidate, cache_control, head_only)

    @staticmethod
    def _safe_candidate(root: Path, candidate: Path) -> Path:
        try:
            resolved = candidate.resolve(strict=False)
        except (OSError, RuntimeError, ValueError) as exc:
            raise APIError(404, "NOT_FOUND", "not found") from exc
        if not path_is_within(root, resolved):
            raise APIError(404, "NOT_FOUND", "not found")
        return resolved

    def _send_file(self, path: Path, cache_control: str, head_only: bool) -> None:
        try:
            size = path.stat().st_size
            content_type = "font/ttf" if path.suffix.lower() == ".ttf" else (
                mimetypes.guess_type(str(path))[0] or "application/octet-stream"
            )
            handle = path.open("rb")
        except OSError as exc:
            raise APIError(404, "NOT_FOUND", "not found") from exc

        with handle:
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", cache_control)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if not head_only:
                shutil.copyfileobj(handle, self.wfile)

    def _send_empty(self, status: int, headers: Optional[Dict[str, str]] = None) -> None:
        self.send_response(status)
        if headers:
            for name, value in headers.items():
                self.send_header(name, value)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _send_json(
        self,
        status: int,
        payload: Dict[str, Any],
        *,
        close: bool = False,
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if close:
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        self.wfile.write(body)


def resolve_runtime_paths() -> Tuple[Path, Path, Path]:
    config_path = Path(
        os.environ.get("RTCWAKE_PANEL_CONFIG", str(DEFAULT_CONFIG_PATH))
    ).expanduser()
    state_path = Path(
        os.environ.get("RTCWAKE_PANEL_STATE", str(DEFAULT_STATE_PATH))
    ).expanduser()
    default_web_root = Path(__file__).resolve().parent.parent / "web"
    web_root = Path(
        os.environ.get("RTCWAKE_PANEL_ROOT", str(default_web_root))
    ).expanduser()
    return config_path, state_path, web_root


def parse_arguments(argv: List[str]) -> Any:
    import argparse

    parser = argparse.ArgumentParser(description="rtCWake panel backend")
    parser.add_argument(
        "--check",
        action="store_true",
        help="print the /api/health JSON and exit",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    configure_logging()
    arguments = parse_arguments(sys.argv[1:] if argv is None else argv)
    config_path, state_path, web_root = resolve_runtime_paths()
    try:
        config = load_config(config_path)
        application = PanelApplication(config, state_path, web_root)
    except (OSError, ValueError) as exc:
        LOGGER.error("Startup failed: %s", exc)
        return 1

    if arguments.check:
        print(json.dumps(application.health(), ensure_ascii=False, separators=(",", ":")))
        return 0

    try:
        server = PanelHTTPServer(
            (config.listen_host, config.listen_port),
            application,
        )
    except OSError as exc:
        LOGGER.error(
            "listen failed: %s:%d: %s",
            config.listen_host,
            config.listen_port,
            exc,
        )
        return 1

    LOGGER.info(
        "rtcwake-panel %s listening on %s:%d",
        VERSION,
        config.listen_host,
        config.listen_port,
    )
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        LOGGER.info("Interrupt received, shutting down")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
