import unittest
from pathlib import Path
import sys

TEST_DIR = Path(__file__).resolve().parent
V3_DIR = TEST_DIR.parent
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.analysis.portfolio import infer_tickers
from finagent_monitor_v3.pipeline import _best_link_summary


class TestSignalQuality(unittest.TestCase):
    def test_infer_tickers_filters_noise_tokens(self) -> None:
        text = "Macro note CO GCC are mentioned, while NVDA and AAPL show strength"
        out = infer_tickers(text, portfolio={"positions": [{"ticker": "NVDA"}], "themes": {}})
        self.assertIn("NVDA", out)
        self.assertNotIn("CO", out)
        self.assertNotIn("GCC", out)

    def test_best_link_summary_skips_low_quality(self) -> None:
        link_meta = [
            {
                "domain": "x.com",
                "summary": "https://x.com/some/status/1",
                "content_excerpt": "placeholder",
                "low_quality_summary": True,
            },
            {
                "domain": "wsj.com",
                "summary": "real article summary",
                "content_excerpt": "real article excerpt",
                "low_quality_summary": False,
            },
        ]
        self.assertEqual(_best_link_summary(link_meta), "real article summary")


if __name__ == "__main__":
    unittest.main()
