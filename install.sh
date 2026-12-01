#!/usr/bin/env bash
set -euo pipefail

readonly REPO_URL="https://github.com/dieWehmut/rtcwake-panel"
readonly ARCHIVE_URL="${REPO_URL}/archive/refs/heads/main.tar.gz"
readonly SERVICE_NAME="rtcwake-panel.service"
readonly INSTALL_DIR="/opt/rtcwake-panel"
readonly CONFIG_DIR="/etc/rtcwake-panel"
readonly CONFIG_FILE="${CONFIG_DIR}/config.json"
readonly STATE_DIR="/var/lib/rtcwake-panel"
readonly UNIT_FILE="/etc/systemd/system/${SERVICE_NAME}"
readonly PYTHON_BIN="/usr/bin/python3"
readonly RTCWAKE_BIN="/usr/sbin/rtcwake"

UNINSTALL=0
PURGE=0
REMOTE_SOURCE=0
SOURCE_DIR=""
TEMP_DIR=""
CONFIG_TOKEN=""
LISTEN_HOST="0.0.0.0"
LISTEN_PORT="8787"

log() {
    printf '[rtcwake-panel] %s\n' "$*"
}

warn() {
    printf '[rtcwake-panel] warning: %s\n' "$*" >&2
}

die() {
    printf '[rtcwake-panel] error: %s\n' "$*" >&2
    exit 1
}

usage() {
    cat <<'EOF'
Usage: sudo ./install.sh [--uninstall [--purge]]

  --uninstall  Stop and disable the service, then remove the program and unit.
  --purge      With --uninstall, also remove configuration and history.
EOF
}

cleanup() {
    if [[ -n "${TEMP_DIR}" && -d "${TEMP_DIR}" ]]; then
        rm -rf -- "${TEMP_DIR}"
    fi
}

trap cleanup EXIT

if (( EUID != 0 )); then
    printf '[rtcwake-panel] error: run this installer as root, for example: sudo ./install.sh\n' >&2
    exit 1
fi

while (( $# > 0 )); do
    case "$1" in
        --uninstall)
            UNINSTALL=1
            ;;
        --purge)
            PURGE=1
            ;;
        --help|-h)
            usage
            exit 0
            ;;
        *)
            usage >&2
            die "unknown argument: $1"
            ;;
    esac
    shift
done

if (( PURGE == 1 && UNINSTALL == 0 )); then
    die "--purge requires --uninstall"
fi

show_journal() {
    printf '[rtcwake-panel] recent journal:\n' >&2
    journalctl -u "${SERVICE_NAME}" -n 40 --no-pager >&2 || true
}

uninstall_panel() {
    log "Stopping and disabling ${SERVICE_NAME}"
    if command -v systemctl >/dev/null 2>&1; then
        systemctl stop "${SERVICE_NAME}" >/dev/null 2>&1 || true
        systemctl disable "${SERVICE_NAME}" >/dev/null 2>&1 || true
    fi

    rm -rf -- "${INSTALL_DIR}"
    rm -f -- "${UNIT_FILE}"

    if command -v systemctl >/dev/null 2>&1; then
        systemctl daemon-reload >/dev/null 2>&1 || true
    fi

    if (( PURGE == 1 )); then
        rm -f -- "${CONFIG_FILE}"
        rmdir -- "${CONFIG_DIR}" >/dev/null 2>&1 || true
        rm -rf -- "${STATE_DIR}"
        log "Removed program, systemd unit, configuration, and history"
    else
        log "Removed program and systemd unit; retained ${CONFIG_FILE}"
        printf 'To remove configuration and history, run: %s --uninstall --purge\n' "$0"
    fi
}

detect_source_mode() {
    if [[ -n "${RTCWAKE_PANEL_SOURCE:-}" ]]; then
        SOURCE_DIR="$(cd -- "${RTCWAKE_PANEL_SOURCE}" 2>/dev/null && pwd -P)" \
            || die "RTCWAKE_PANEL_SOURCE directory does not exist"
        return
    fi

    local script_path="${BASH_SOURCE[0]:-}"
    if [[ -n "${script_path}" && -f "${script_path}" ]]; then
        local script_dir
        script_dir="$(cd -- "$(dirname -- "${script_path}")" && pwd -P)"
        SOURCE_DIR="${script_dir}"
        return
    fi

    REMOTE_SOURCE=1
}

install_dependencies() {
    local -a packages=()

    if [[ ! -x "${PYTHON_BIN}" ]]; then
        packages+=("python3")
    fi
    if [[ ! -x "${RTCWAKE_BIN}" ]]; then
        packages+=("util-linux")
    fi
    if ! command -v curl >/dev/null 2>&1; then
        packages+=("curl")
    fi
    if (( REMOTE_SOURCE == 1 )); then
        if ! command -v tar >/dev/null 2>&1; then
            packages+=("tar")
        fi
        if [[ ! -f /etc/ssl/certs/ca-certificates.crt ]]; then
            packages+=("ca-certificates")
        fi
    fi

    if (( ${#packages[@]} > 0 )); then
        command -v apt-get >/dev/null 2>&1 \
            || die "Missing dependencies ${packages[*]}, and apt-get is unavailable"
        log "Installing dependencies: ${packages[*]}"
        apt-get update -qq
        DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${packages[@]}"
    fi

    [[ -x "${PYTHON_BIN}" ]] || die "Missing ${PYTHON_BIN}"
    [[ -x "${RTCWAKE_BIN}" ]] || die "Missing ${RTCWAKE_BIN}"
    "${PYTHON_BIN}" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)' \
        || die "Python 3.9 or later is required"
    command -v systemctl >/dev/null 2>&1 || die "systemd is required"
    command -v curl >/dev/null 2>&1 || die "curl is required for the health check"
}

download_source() {
    local archive
    TEMP_DIR="$(mktemp -d)"
    archive="${TEMP_DIR}/source.tar.gz"
    log "Downloading source from ${ARCHIVE_URL}"
    curl -fsSL --retry 3 --retry-delay 1 --connect-timeout 10 \
        "${ARCHIVE_URL}" -o "${archive}"
    tar -xzf "${archive}" --strip-components=1 -C "${TEMP_DIR}"
    SOURCE_DIR="${TEMP_DIR}"
}

validate_source() {
    [[ -d "${SOURCE_DIR}" ]] || die "Source directory does not exist: ${SOURCE_DIR}"
    [[ -f "${SOURCE_DIR}/server/rtcwake_panel.py" ]] \
        || die "Source is missing server/rtcwake_panel.py"
    [[ -f "${SOURCE_DIR}/systemd/${SERVICE_NAME}" ]] \
        || die "Source is missing systemd/${SERVICE_NAME}"
    [[ -f "${SOURCE_DIR}/web/index.html" ]] \
        || die "Source is missing built web/index.html"
}

read_existing_token() {
    "${PYTHON_BIN}" - "${CONFIG_FILE}" <<'PY'
import json
import pathlib
import sys

path = pathlib.Path(sys.argv[1])
try:
    data = json.loads(path.read_text(encoding="utf-8"))
except (OSError, json.JSONDecodeError) as exc:
    raise SystemExit("Existing configuration is unreadable or invalid JSON: %s" % exc)
if not isinstance(data, dict):
    raise SystemExit("Existing configuration must contain a JSON object")
token = data.get("token", "")
if token is not None and not isinstance(token, str):
    raise SystemExit("Existing configuration token must be a string")
print(token or "")
PY
}

write_config() {
    local token="$1"
    "${PYTHON_BIN}" - "${CONFIG_FILE}" "${token}" <<'PY'
import json
import os
import pathlib
import sys
import tempfile

path = pathlib.Path(sys.argv[1])
token = sys.argv[2]
if not token:
    raise SystemExit("token must not be empty")

if path.exists():
    try:
        existing = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit("Existing configuration is unreadable or invalid JSON: %s" % exc)
    if not isinstance(existing, dict):
        raise SystemExit("Existing configuration must contain a JSON object")
else:
    existing = {}

listen_host = existing.get("listen_host", "0.0.0.0")
if not isinstance(listen_host, str) or not listen_host.strip():
    listen_host = "0.0.0.0"

listen_port = existing.get("listen_port", 8787)
if isinstance(listen_port, bool) or not isinstance(listen_port, int) or not 1 <= listen_port <= 65535:
    listen_port = 8787

history_limit = existing.get("history_limit", 200)
if isinstance(history_limit, bool) or not isinstance(history_limit, int) or history_limit < 1:
    history_limit = 200

output = dict(existing)
output.update({
    "listen_host": listen_host.strip(),
    "listen_port": listen_port,
    "token": token,
    "history_limit": history_limit,
})

path.parent.mkdir(parents=True, exist_ok=True)
descriptor, temporary_name = tempfile.mkstemp(prefix=".config.", dir=str(path.parent))
temporary_path = pathlib.Path(temporary_name)
try:
    os.chmod(temporary_path, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(output, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary_path, path)
except Exception:
    try:
        temporary_path.unlink()
    except OSError:
        pass
    raise
PY
    chmod 0600 "${CONFIG_FILE}"
}

ensure_config() {
    local token=""
    if [[ -f "${CONFIG_FILE}" ]]; then
        token="$(read_existing_token)"
    fi
    if [[ -z "${token}" ]]; then
        token="$(python3 -c 'import secrets;print(secrets.token_urlsafe(24))')"
        log "Generated a new access token"
    else
        log "Retained the existing access token"
    fi
    write_config "${token}"
    CONFIG_TOKEN="${token}"
}

load_config_values() {
    LISTEN_HOST="$("${PYTHON_BIN}" -c \
        'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["listen_host"])' \
        "${CONFIG_FILE}")"
    LISTEN_PORT="$("${PYTHON_BIN}" -c \
        'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["listen_port"])' \
        "${CONFIG_FILE}")"
}

health_host() {
    case "${LISTEN_HOST}" in
        0.0.0.0|"")
            printf '127.0.0.1'
            ;;
        ::)
            printf '[::1]'
            ;;
        *)
            printf '%s' "${LISTEN_HOST}"
            ;;
    esac
}

wait_for_health() {
    local host url deadline remaining
    host="$(health_host)"
    url="http://${host}:${LISTEN_PORT}/api/health"
    deadline=$((SECONDS + 15))

    while (( SECONDS < deadline )); do
        remaining=$((deadline - SECONDS))
        if (( remaining < 1 )); then
            remaining=1
        fi
        local response=""
        if response="$(curl -fsS --max-time "${remaining}" --noproxy '*' "${url}" 2>/dev/null)" \
            && grep -Eq '"ok"[[:space:]]*:[[:space:]]*true' <<< "${response}"; then
            return 0
        fi
        sleep 0.5
    done
    return 1
}

first_host_ip() {
    local address=""
    local addresses=""
    if command -v hostname >/dev/null 2>&1; then
        addresses="$(hostname -I 2>/dev/null || true)"
        read -r address _ <<< "${addresses}" || true
    fi
    if [[ -z "${address}" ]]; then
        address="127.0.0.1"
    fi
    printf '%s' "${address}"
}

print_access_details() {
    local address
    address="$(first_host_ip)"
    printf '\nrtCWake Panel installation complete\n'
    printf 'Access URL: http://%s:%s\n' "${address}" "${LISTEN_PORT}"
    printf 'Listen port: %s\n' "${LISTEN_PORT}"
    printf 'Token: %s\n' "${CONFIG_TOKEN}"
    printf '\350\257\267\345\246\245\345\226\204\344\277\235\345\255\230\350\257\245 token\n'
}

install_panel() {
    detect_source_mode
    install_dependencies

    if (( REMOTE_SOURCE == 1 )); then
        download_source
    fi
    validate_source

    if [[ ! -e /sys/class/rtc/rtc0/wakealarm ]]; then
        warn "Missing /sys/class/rtc/rtc0/wakealarm; installation will continue and the panel will show RTC as unavailable"
    fi

    install -d -o root -g root -m 0755 "${INSTALL_DIR}"
    install -d -o root -g root -m 0755 "${INSTALL_DIR}/server"
    install -d -o root -g root -m 0755 "${CONFIG_DIR}"
    install -d -o root -g root -m 0750 "${STATE_DIR}"

    ensure_config
    load_config_values

    log "Stopping the previous service, if present"
    systemctl stop "${SERVICE_NAME}" >/dev/null 2>&1 || true

    log "Installing backend and frontend files"
    install -o root -g root -m 0644 \
        "${SOURCE_DIR}/server/rtcwake_panel.py" \
        "${INSTALL_DIR}/server/rtcwake_panel.py"
    rm -rf -- "${INSTALL_DIR}/web"
    install -d -o root -g root -m 0755 "${INSTALL_DIR}/web"
    cp -a -- "${SOURCE_DIR}/web/." "${INSTALL_DIR}/web/"

    install -o root -g root -m 0644 \
        "${SOURCE_DIR}/systemd/${SERVICE_NAME}" \
        "${UNIT_FILE}"

    log "Starting ${SERVICE_NAME}"
    systemctl daemon-reload
    if ! systemctl enable --now "${SERVICE_NAME}"; then
        show_journal
        die "Service failed to start"
    fi

    log "Waiting for the health check"
    if ! wait_for_health; then
        show_journal
        die "The /api/health check did not succeed within 15 seconds"
    fi

    print_access_details
}

if (( UNINSTALL == 1 )); then
    uninstall_panel
else
    install_panel
fi
