from __future__ import annotations

import json
from pathlib import Path
from string import Template


ROOT = Path(__file__).resolve().parent


def _read_template(name: str) -> str:
    return (ROOT / "templates" / name).read_text(encoding="utf-8")


def render_index() -> str:
    template = Template(_read_template("index.html"))
    return template.substitute(title="FinAgent Dashboard")


def render_trace_detail(detail: dict[str, object]) -> str:
    template = Template(_read_template("trace_detail.html"))
    pretty = json.dumps(detail, ensure_ascii=False, indent=2)
    return template.substitute(trace_json=pretty)
