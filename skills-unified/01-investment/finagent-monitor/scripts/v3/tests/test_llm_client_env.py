import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.analysis.llm_client import LLMConfig


class LLMClientEnvTest(unittest.TestCase):
    def test_loads_openai_compatible_values_from_scripts_env(self) -> None:
        with TemporaryDirectory() as td:
            env_file = Path(td) / ".env"
            env_file.write_text(
                "LLM_API_KEY='file-key'\n"
                "LLM_BASE_URL=https://example.test/v1\n"
                "LLM_MODEL=file-model\n"
                "LLM_TIMEOUT_SEC=12\n"
                "LLM_MAX_RETRIES=4\n",
                encoding="utf-8",
            )
            with mock.patch.dict(
                os.environ,
                {
                    "FINAGENT_LLM_ENV_FILE": str(env_file),
                    "FINAGENT_LLM_API_KEY": "",
                    "DASHSCOPE_API_KEY": "",
                    "OPENAI_API_KEY": "",
                    "FINAGENT_LLM_BASE_URL": "",
                    "FINAGENT_LLM_MODEL": "",
                },
                clear=False,
            ):
                config = LLMConfig.from_env()

        self.assertTrue(config.enabled)
        self.assertEqual(config.api_key, "file-key")
        self.assertEqual(config.base_url, "https://example.test/v1")
        self.assertEqual(config.model, "file-model")
        self.assertEqual(config.timeout_sec, 12.0)
        self.assertEqual(config.max_retries, 4)

    def test_process_environment_overrides_dotenv(self) -> None:
        with TemporaryDirectory() as td:
            env_file = Path(td) / ".env"
            env_file.write_text(
                "LLM_API_KEY=file-key\nLLM_MODEL=file-model\n",
                encoding="utf-8",
            )
            with mock.patch.dict(
                os.environ,
                {
                    "FINAGENT_LLM_ENV_FILE": str(env_file),
                    "FINAGENT_LLM_API_KEY": "process-key",
                    "FINAGENT_LLM_MODEL": "process-model",
                },
                clear=False,
            ):
                config = LLMConfig.from_env()

        self.assertEqual(config.api_key, "process-key")
        self.assertEqual(config.model, "process-model")


if __name__ == "__main__":
    unittest.main()
