import os
import logging
from pathlib import Path
from dotenv import load_dotenv

# Setup logging
logging.basicConfig(
    level=getattr(logging, os.getenv("LOG_LEVEL", "INFO").upper()),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("invest-master")

def _load_candidate_env(path: Path) -> None:
    if path.exists():
        load_dotenv(path)
        logger.info(f"Loaded configuration from {path}")


_load_candidate_env(Path.home() / ".config/openclaw/env")

# Fallback to .env in cwd or skill directory
env_path = Path(".env")
if not env_path.exists():
    env_path = Path(__file__).parent.parent / ".env"
_load_candidate_env(env_path)

class Config:
    TOKEN = os.getenv("JVQUANT_TOKEN")
    ACCOUNT = os.getenv("JVQUANT_ACCOUNT")
    PASSWORD = os.getenv("JVQUANT_PASSWORD")
    
    # Defaults
    TRADE_SERVER_DEFAULT = "http://jvquant.com/query/server?market=ab&type=trade"
    MARKET_SERVER_DEFAULT = "http://jvquant.com/query/server?market=ab&type=websocket"
    
    TRADE_SERVER = os.getenv("JVQUANT_TRADE_SERVER", TRADE_SERVER_DEFAULT)
    MARKET_SERVER = os.getenv("JVQUANT_MARKET_SERVER", MARKET_SERVER_DEFAULT)
    
    @classmethod
    def validate(cls):
        if not cls.TOKEN:
            raise ValueError("JVQUANT_TOKEN is missing. Please set it in .env or environment variables.")

# Validate on import
try:
    Config.validate()
except ValueError as e:
    logger.warning(str(e))
