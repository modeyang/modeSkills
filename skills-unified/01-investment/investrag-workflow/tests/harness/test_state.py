import unittest

from scripts.harness.state import can_transition_run, can_transition_step, transition_run, transition_step


class StateTests(unittest.TestCase):
    def test_run_transitions(self):
        self.assertTrue(can_transition_run("queued", "running"))
        self.assertEqual(transition_run("running", "succeeded"), "succeeded")
        with self.assertRaises(ValueError):
            transition_run("succeeded", "running")

    def test_step_transitions(self):
        self.assertTrue(can_transition_step("pending", "running"))
        self.assertEqual(transition_step("running", "success"), "success")
        with self.assertRaises(ValueError):
            transition_step("success", "running")


if __name__ == "__main__":
    unittest.main()
