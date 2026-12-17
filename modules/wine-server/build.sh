#!/usr/bin/env bash
set -euo pipefail
: "${WECOM_BUILD_DIR:?请通过 wecom-fix build 调用}"
python3 - <<'PY'
import hashlib
import json
from pathlib import Path

module = json.loads(Path("module.json").read_text())
for item in module["guards"] + module["bindings"]:
    with Path(item["target"]).open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != item.get("sha256") and digest not in item.get(
            "sha256_pairs", {}):
        raise SystemExit("Wine 系统组件未核验，请勿跨版本替换服务")
PY
python3 ../clipboard/riched20/source_build.py \
    --component wineserver --output "$WECOM_BUILD_DIR/wineserver"
