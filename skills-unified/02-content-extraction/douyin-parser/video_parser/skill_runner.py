from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .core import run_douyin_workflow
from .gemini_asr import parse_env_assignment


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def load_env_file(env_path: Path) -> None:
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        parsed = parse_env_assignment(raw_line)
        if not parsed:
            continue
        key, value = parsed
        os.environ.setdefault(key, value)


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
        "--provider",
        choices=["auto", "gemini", "dashscope"],
        default=None,
        help="ASR backend override (auto prefers Gemini and falls back to DashScope)",
    )
    parser.add_argument(
        "--model",
        help="Optional ASR model override (Gemini or DashScope)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    # 配置与密钥统一由 core/gemini_asr 按需只读解析，不在此处向 os.environ 全量注入 .env。
    payload = run_douyin_workflow(
        input_text=args.input,
        mode=args.mode,
        model=args.model,
        provider=args.provider,
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("status") != "error" else 1


if __name__ == "__main__":
    raise SystemExit(main())
