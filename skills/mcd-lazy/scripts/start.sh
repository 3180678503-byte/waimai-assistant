#!/bin/sh
set -eu
umask 077
ulimit -c 0
cd "$(dirname "$0")"
path=$(mktemp -d "${TMPDIR:-/tmp}/mcd-lazy.XXXXXXXX")
trap 'rm -f -- "$path/authorize"; rmdir "$path" 2>/dev/null || true' EXIT
swiftc authorize.swift -o "$path/authorize"
MCD_PROMPT_PATH="$path/authorize" uv --offline run --with 'mcp==1.30.0' python -Bu limited.py
