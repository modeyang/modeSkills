import tempfile
import unittest

from scripts.harness.ledger import HarnessLedger


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = f"{self.temp.name}/ledger.db"
        self.ledger = HarnessLedger(self.db_path)

    def tearDown(self):
        self.temp.cleanup()

    def test_run_step_event_and_skill_invocation(self):
        run_id = "run_test_1"
        self.ledger.create_run(run_id, "manual", "manual://note", "B")
        self.ledger.create_step(run_id, "ingest", 1, "pending")
        self.ledger.update_step(run_id, "ingest", 1, "running")
        self.ledger.update_step(run_id, "ingest", 1, "success", output_ref="ingest:ok")
        self.ledger.add_event(run_id, "step_succeeded", "ingest ok", {"attempt": 1})
        self.ledger.record_skill_invocation(
            invocation_id="inv_1",
            run_id=run_id,
            step_name="ingest",
            step_attempt=1,
            skill_name="investrag-source-ingest",
            status="success",
        )

        run = self.ledger.get_run(run_id)
        steps = self.ledger.list_steps(run_id)
        events = self.ledger.list_events(run_id)
        skills = self.ledger.list_skill_invocations(run_id)

        self.assertEqual(run["run_id"], run_id)
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0]["status"], "success")
        self.assertEqual(len(events), 1)
        self.assertEqual(len(skills), 1)


if __name__ == "__main__":
    unittest.main()
