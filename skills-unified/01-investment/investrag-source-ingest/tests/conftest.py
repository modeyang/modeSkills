from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MODEL_MODULE_NAME = "investrag_source_ingest_models"
PROVIDER_MODULE_NAME = "investrag_source_ingest_providers"
EXECUTOR_MODULE_NAME = "investrag_source_ingest_executors"
MODEL_PATH = ROOT / "scripts" / "models.py"
PROVIDER_PATH = ROOT / "scripts" / "providers.py"
EXECUTOR_PATH = ROOT / "scripts" / "executors.py"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault(
    "INVESTRAG_SOURCE_INGEST_MEMORY_FILE",
    str(Path(tempfile.gettempdir()) / "investrag-source-ingest-test-memory.json"),
)

def _load_module(module_name: str, module_path: Path) -> None:
    if module_name in sys.modules:
        return
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(module_name, None)
        raise


_load_module(MODEL_MODULE_NAME, MODEL_PATH)
_load_module(PROVIDER_MODULE_NAME, PROVIDER_PATH)
_load_module(EXECUTOR_MODULE_NAME, EXECUTOR_PATH)
sys.modules.setdefault("scripts.models", sys.modules[MODEL_MODULE_NAME])
sys.modules.setdefault("scripts.providers", sys.modules[PROVIDER_MODULE_NAME])
sys.modules.setdefault("scripts.executors", sys.modules[EXECUTOR_MODULE_NAME])
