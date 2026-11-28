#!/usr/bin/env bash
set -euo pipefail

python3 - <<'PY'
import json
import os
import pathlib
import re

run_dir = pathlib.Path(os.environ["INVESTRAG_RUN_DIR"])
source_uri = os.environ.get("INVESTRAG_SOURCE_URI", "")

artifact_dir = run_dir / "artifacts"
artifact_dir.mkdir(parents=True, exist_ok=True)
artifact_path = artifact_dir / "verify_result.json"

source_path = ""
if source_uri.startswith("file://"):
    source_path = source_uri[7:]
elif source_uri.startswith("manual://"):
    source_path = ""
else:
    source_path = source_uri

text = ""
if source_path and pathlib.Path(source_path).exists():
    text = pathlib.Path(source_path).read_text(encoding="utf-8", errors="ignore")

codes = sorted(set(re.findall(r"\b([036]\d{5})(?:\.(?:SH|SZ))?\b", text)))
candidates = [{"name": "", "code": code} for code in codes]

artifact_payload = {
    "source_uri": source_uri,
    "source_path": source_path,
    "candidates": candidates,
}
artifact_path.write_text(json.dumps(artifact_payload, ensure_ascii=False, indent=2), encoding="utf-8")

result = {
    "status": "success",
    "summary": f"candidates={len(candidates)}",
    "output_ref": str(artifact_path),
    "artifacts": [str(artifact_path)],
    "skill_name": "MX_FinData",
    "quality_flag": "ok" if candidates else "empty_result",
}
print(json.dumps(result, ensure_ascii=True))
PY

