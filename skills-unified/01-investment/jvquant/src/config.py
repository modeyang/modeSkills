import os
from pathlib import Path


def _load_env_file(path: Path):
    """Load a simple KEY=VALUE env file without extra dependencies."""
    if not path.exists():
        return

    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


_load_env_file(Path.home() / ".config/openclaw/env")
_load_env_file(Path(__file__).resolve().parent.parent / ".env")

# jvQuant Token
# 优先从环境变量获取，也可以在此处直接设置
JVQUANT_TOKEN = os.getenv("JVQUANT_TOKEN", "")

# 日志级别
# DEBUG, INFO, WARNING, ERROR, CRITICAL
LOG_LEVEL_STR = os.getenv("JVQUANT_LOG_LEVEL", "INFO")

def get_token():
    if not JVQUANT_TOKEN:
        raise ValueError("请设置 JVQUANT_TOKEN 环境变量或在 config.py 中配置 Token")
    return JVQUANT_TOKEN
