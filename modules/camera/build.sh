#!/usr/bin/env bash
set -euo pipefail
: "${WECOM_BUILD_DIR:?必须提供独立构建目录}"
arguments=(--output "$WECOM_BUILD_DIR")
if [[ -n "${WECOM_WINE_SOURCE:-}" ]]; then
    arguments+=(--source "$WECOM_WINE_SOURCE")
fi
python3 build.py "${arguments[@]}"
