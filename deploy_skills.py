#!/usr/bin/env python3

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent
HARNESS_SCRIPT = REPO_ROOT / "scripts" / "skill_harness.py"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Compatibility wrapper for the skill harness deploy flow. "
            "Defaults to a dry-run plan; pass --apply to execute changes."
        )
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Run the harness apply step. Without this flag the wrapper only runs a dry-run plan.",
    )
    return parser


def print_migration_banner(apply: bool) -> None:
    mode = "apply" if apply else "plan"
    print("⚠️  DEPRECATION NOTICE: `deploy_skills.py` is deprecated. Use TeamAI (`teamai init / teamai pull`) instead.")
    print("ℹ️  `deploy_skills.py` is now a compatibility wrapper for the skill harness.")
    print(f"ℹ️  Delegating to: {sys.executable} scripts/skill_harness.py deploy {mode}")
    print(f"ℹ️  Direct dry-run: {sys.executable} scripts/skill_harness.py deploy plan")
    print(f"ℹ️  Direct apply:   {sys.executable} scripts/skill_harness.py deploy apply")
    if apply:
        print("⚠️  Apply mode enabled by `--apply`.")
    else:
        print("✅ Dry-run mode. No deployment changes will be applied.")


def run_harness(apply: bool) -> int:
    if not HARNESS_SCRIPT.exists():
        print(f"❌ Missing harness entrypoint: {HARNESS_SCRIPT}")
        print("ℹ️  This wrapper no longer performs direct symlink deployment on its own.")
        print("ℹ️  Pull the control-plane changes that add `scripts/skill_harness.py`, then rerun.")
        return 1

    command = [
        sys.executable,
        str(HARNESS_SCRIPT),
        "deploy",
        "apply" if apply else "plan",
    ]
    if apply:
        command.append("--execute")
    completed = subprocess.run(command, check=False)
    if completed.returncode != 0:
        print(f"❌ Harness deploy command failed with exit code {completed.returncode}.")
    return completed.returncode


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    print_migration_banner(args.apply)
    return run_harness(args.apply)


if __name__ == "__main__":
    raise SystemExit(main())
