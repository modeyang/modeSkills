import os
import tempfile
import unittest

from scripts.harness.auditors.artifacts import audit_artifacts
from scripts.harness.auditors.links import audit_links
from scripts.harness.ledger import HarnessLedger


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = f"{self.temp.name}/audit.db"
        self.ledger = HarnessLedger(self.db_path)

    def tearDown(self):
        self.temp.cleanup()

    def test_artifact_audit(self):
        run_id = "run_audit"
        self.ledger.create_run(run_id, "manual", "manual://x", "B")

        existing = os.path.join(self.temp.name, "existing.txt")
        missing = os.path.join(self.temp.name, "missing.txt")
        with open(existing, "w", encoding="utf-8") as handle:
            handle.write("ok")

        self.ledger.record_artifact(run_id, "raw_transcript", existing)
        self.ledger.record_artifact(run_id, "raw_transcript", missing)

        result = audit_artifacts(self.ledger, run_id=run_id)

        self.assertEqual(result["checked"], 2)
        self.assertEqual(result["missing"], 1)

    def test_link_audit(self):
        kb_root = os.path.join(self.temp.name, "kb")
        os.makedirs(kb_root, exist_ok=True)

        with open(os.path.join(kb_root, "a.md"), "w", encoding="utf-8") as handle:
            handle.write("[[b]] and [local](c.md)")

        with open(os.path.join(kb_root, "b.md"), "w", encoding="utf-8") as handle:
            handle.write("ok")

        result = audit_links(kb_root)
        self.assertEqual(result["files"], 2)
        self.assertEqual(result["broken"], 1)


if __name__ == "__main__":
    unittest.main()
