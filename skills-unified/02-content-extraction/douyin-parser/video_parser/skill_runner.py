from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .core import run_douyin_workflow


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def load_env_file(env_path: Path) -> None:
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="douyin-skill",
        description="Douyin parse + transcribe skill runner",
    )
    parser.add_argument(
        "--input",
        required=True,
        help="Douyin link or share text",
    )
    parser.add_argument(
        "--mode",
        choices=["auto", "parse", "transcribe"],
        default="auto",
        help="Workflow mode",
    )
    parser.add_argument(
        "--model",
        help="Optional DashScope ASR model override",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    load_env_file(PROJECT_ROOT / ".env")
    payload = run_douyin_workflow(
        input_text=args.input,
        mode=args.mode,
        model=args.model,
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("status") != "error" else 1


if __name__ == "__main__":
    raise SystemExit(main())
