import tempfile
import unittest

from scripts.harness.ledger import HarnessLedger
from scripts.harness.reports import daily_report, failed_report, save_daily_report, save_failed_report


class ReportsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = f"{self.temp.name}/reports.db"
        self.ledger = HarnessLedger(self.db_path)

    def tearDown(self):
        self.temp.cleanup()

    def test_daily_and_failed_reports(self):
        self.ledger.create_run("run_a", "manual", "manual://a", "B")
        self.ledger.create_step("run_a", "ingest", 1, "pending")
        self.ledger.update_step("run_a", "ingest", 1, "running")
        self.ledger.update_step("run_a", "ingest", 1, "success", output_ref="ingest:run_a:1")
        self.ledger.record_skill_invocation(
            invocation_id="inv_run_a_ingest",
            run_id="run_a",
            step_name="ingest",
            step_attempt=1,
            skill_name="investrag-source-ingest",
            status="success",
        )
        self.ledger.update_run("run_a", status="succeeded")

        self.ledger.create_run("run_b", "manual", "manual://b", "B")
        self.ledger.create_step("run_b", "verify", 1, "pending")
        self.ledger.update_step("run_b", "verify", 1, "running")
        self.ledger.update_step("run_b", "verify", 1, "failed", error_message="boom")
        self.ledger.record_skill_invocation(
            invocation_id="inv_run_b_verify",
            run_id="run_b",
            step_name="verify",
            step_attempt=1,
            skill_name="MX_FinData",
            status="failed",
        )
        self.ledger.update_run("run_b", status="failed", error_message="boom")

        daily = daily_report(self.ledger)
        failed = failed_report(self.ledger)
        daily_files = save_daily_report(self.ledger, daily)
        failed_files = save_failed_report(self.ledger, failed)

        self.assertEqual(daily["total_runs"], 2)
        self.assertGreaterEqual(daily["success_rate"], 0.0)
        self.assertIn("step_metrics", daily)
        self.assertIn("skill_metrics", daily)
        self.assertEqual(failed["count"], 1)
        self.assertTrue(daily_files["json"].endswith(".json"))
        self.assertTrue(daily_files["markdown"].endswith(".md"))
        self.assertTrue(failed_files["json"].endswith(".json"))
        self.assertTrue(failed_files["markdown"].endswith(".md"))


if __name__ == "__main__":
    unittest.main()
