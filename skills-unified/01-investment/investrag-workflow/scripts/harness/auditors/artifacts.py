"""Artifact existence and integrity auditor."""

from __future__ import annotations

import hashlib
import os
from typing import Dict, Optional

from ..ledger import HarnessLedger


def audit_artifacts(ledger: HarnessLedger, run_id: Optional[str] = None) -> Dict[str, object]:
    checked = 0
    missing = 0
    updated = []

    for artifact in ledger.list_artifacts(run_id=run_id):
        checked += 1
        path = artifact["path"]
        exists = os.path.exists(path)
        checksum = _file_checksum(path) if exists and os.path.isfile(path) else None
        schema_valid = True if exists else False

        ledger.record_artifact(
            run_id=artifact["run_id"],
            artifact_type=artifact["artifact_type"],
            path=path,
            exists_flag=exists,
            checksum=checksum,
            schema_valid=schema_valid,
            linked_to=artifact.get("linked_to"),
        )

        if not exists:
            missing += 1
        updated.append({"path": path, "exists": exists})

    return {
        "checked": checked,
        "missing": missing,
        "ok": checked - missing,
        "updated": updated,
    }


def _file_checksum(path: str) -> Optional[str]:
    if not os.path.exists(path) or not os.path.isfile(path):
        return None

    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(8192), b""):
            digest.update(chunk)
    return digest.hexdigest()
