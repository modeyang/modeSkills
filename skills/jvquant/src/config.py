import os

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
