import unittest

from scripts.harness.retry import ErrorClassifier, should_retry


class RetryTests(unittest.TestCase):
    def test_error_classification(self):
        transient = ErrorClassifier.classify("network timeout")
        recoverable = ErrorClassifier.classify("fallback used due to empty result")
        deterministic = ErrorClassifier.classify("schema invalid")
        judgment = ErrorClassifier.classify("needs review due to ambiguous mapping")

        self.assertEqual(transient.category, "Transient")
        self.assertEqual(recoverable.category, "Recoverable")
        self.assertEqual(deterministic.category, "Deterministic")
        self.assertEqual(judgment.category, "JudgmentRequired")
        self.assertEqual(judgment.resolution_mode, "manual_review")

    def test_should_retry(self):
        self.assertTrue(should_retry("Transient", 1, 2))
        self.assertFalse(should_retry("Transient", 2, 2))
        self.assertFalse(should_retry("Deterministic", 1, 2))


if __name__ == "__main__":
    unittest.main()
