#!/usr/bin/env bash
set -euo pipefail

usage() {
    printf 'Usage: %s v1.0.0\n' "$(basename "$0")" >&2
    exit 1
}

if [[ $# -ne 1 ]]; then
    usage
fi

VERSION="$1"
if [[ ! "$VERSION" =~ ^v[0-9]+\.[0-9]+\.[0-9]+([-+][0-9A-Za-z.-]+)?$ ]]; then
    printf 'error: version must look like v1.0.0 (received: %s)\n' "$VERSION" >&2
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd -P)"
cd "$PROJECT_ROOT"

DIST_DIR="$PROJECT_ROOT/dist"
PACKAGE_NAME="rtcwake-panel-$VERSION"
ARCHIVE_PATH="$DIST_DIR/$PACKAGE_NAME.tar.gz"
STAGING_DIR=""

cleanup() {
    if [[ -n "${STAGING_DIR:-}" && -d "$STAGING_DIR" ]]; then
        rm -rf "$STAGING_DIR"
    fi
}
trap cleanup EXIT

for command_name in npm python3 tar; do
    if ! command -v "$command_name" >/dev/null 2>&1; then
        printf 'error: required command not found: %s\n' "$command_name" >&2
        exit 1
    fi
done

printf '==> npm ci\n'
npm ci
printf '==> npm run build\n'
npm run build
printf '==> python3 -m py_compile server/rtcwake_panel.py\n'
python3 -m py_compile server/rtcwake_panel.py

release_items=(server web install.sh systemd README.md LICENSE docs)
for item in "${release_items[@]}"; do
    if [[ ! -e "$item" ]]; then
        printf 'error: required release item not found: %s\n' "$item" >&2
        exit 1
    fi
done

mkdir -p "$DIST_DIR"
rm -f "$ARCHIVE_PATH"
STAGING_DIR="$(mktemp -d "$DIST_DIR/.stage.XXXXXX")"
PACKAGE_ROOT="$STAGING_DIR/$PACKAGE_NAME"
mkdir -p "$PACKAGE_ROOT"
cp -a "${release_items[@]}" "$PACKAGE_ROOT/"

# Keep generated Python bytecode out of the release archive.
find "$PACKAGE_ROOT" -type d -name '__pycache__' -prune -exec rm -rf {} +
find "$PACKAGE_ROOT" -type f \( -name '*.pyc' -o -name '*.pyo' \) -exec rm -f {} +

tar -C "$STAGING_DIR" -czf "$ARCHIVE_PATH" "$PACKAGE_NAME"

SIZE_BYTES="$(wc -c < "$ARCHIVE_PATH" | tr -d '[:space:]')"
SIZE_KIB="$(awk -v bytes="$SIZE_BYTES" 'BEGIN { printf "%.2f", bytes / 1024 }')"

if command -v sha256sum >/dev/null 2>&1; then
    SHA256="$(sha256sum "$ARCHIVE_PATH" | awk '{print $1}')"
elif command -v shasum >/dev/null 2>&1; then
    SHA256="$(shasum -a 256 "$ARCHIVE_PATH" | awk '{print $1}')"
elif command -v openssl >/dev/null 2>&1; then
    SHA256="$(openssl dgst -sha256 "$ARCHIVE_PATH" | awk '{print $NF}')"
else
    printf 'error: no SHA256 utility found (tried sha256sum, shasum, openssl)\n' >&2
    exit 1
fi

printf '\nRelease archive created:\n'
printf '  Path:   %s\n' "$ARCHIVE_PATH"
printf '  Size:   %s bytes (%s KiB)\n' "$SIZE_BYTES" "$SIZE_KIB"
printf '  SHA256: %s\n' "$SHA256"