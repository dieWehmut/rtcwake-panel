#!/usr/bin/env bash

set -u

usage() {
  echo "Usage: $0 [-Fix|--fix]"
}

if [[ $# -gt 1 ]]; then
  usage >&2
  exit 2
fi

fix=false
case "${1:-}" in
  "")
    ;;
  -Fix | --fix)
    fix=true
    ;;
  -h | --help)
    usage
    exit 0
    ;;
  *)
    usage >&2
    exit 2
    ;;
esac

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root" || exit 1

if [[ "$fix" == true ]]; then
  echo "[1/2] Format: src/**/*.{ts,vue,css}"
  npx prettier --write "src/**/*.{ts,vue,css}"
  prettier_exit=$?
else
  echo "[1/2] Check formatting: src/**/*.{ts,vue,css}"
  npx prettier --check "src/**/*.{ts,vue,css}"
  prettier_exit=$?
fi

if [[ $prettier_exit -eq 0 ]]; then
  echo "[1/2] PASS: Prettier"
else
  echo "[1/2] FAIL: Prettier (exit code $prettier_exit)"
fi

echo "[2/2] Type check: vue-tsc --noEmit"
npx vue-tsc --noEmit
typecheck_exit=$?

if [[ $typecheck_exit -eq 0 ]]; then
  echo "[2/2] PASS: vue-tsc"
else
  echo "[2/2] FAIL: vue-tsc (exit code $typecheck_exit)"
fi

if [[ $prettier_exit -ne 0 || $typecheck_exit -ne 0 ]]; then
  echo "Lint failed."
  exit 1
fi

echo "Lint passed."
exit 0
