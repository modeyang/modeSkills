#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent
V3_DIR = ROOT_DIR / "v3"
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.config import (  # noqa: E402  # pyright: ignore[reportMissingImports]
    DEFAULT_DATA_DIR,
    DEFAULT_DB_PATH,
    DEFAULT_FEEDBACK_WEIGHTS_PATH,
    ensure_private_data_dir,
)
from finagent_monitor_v3.feedback.service import (  # noqa: E402  # pyright: ignore[reportMissingImports]
    add_feedback,
    build_feedback_weights,
    load_feedback_weights,
    save_feedback_weights,
    summarize_feedback,
)

DEFAULT_DB = Path(os.getenv("FINAGENT_DB_PATH", str(DEFAULT_DB_PATH))).expanduser()
DEFAULT_WEIGHTS = Path(
    os.getenv("FINAGENT_FEEDBACK_WEIGHTS_PATH", str(DEFAULT_FEEDBACK_WEIGHTS_PATH))
).expanduser()


def _print_summary(summary: list[dict[str, int | float]]) -> None:
    if not summary:
        print("No feedback logged in the requested window.")
        return

    print("Feedback summary:")
    for row in summary:
        label = row["label"]
        count = row["count"]
        percent = row["percent"]
        print(f"- {label}: {count} ({percent}%)")


def _print_weight_summary(weights: dict[str, Any]) -> None:
    if not weights:
        print("No weights available to display.")
        return

    print("Feedback weights:")
    print(f"- Window: {weights.get('window_days')} days")
    print(f"- Total labels: {weights.get('total_feedback')}")
    print(f"- Global multiplier: {weights.get('global_multiplier')}")
    label_bias = weights.get("label_bias", {})
    if label_bias:
        print("- Label bias:")
        for label, value in label_bias.items():
            print(f"  - {label}: {value}")
    counts = weights.get("counts", {})
    if counts:
        print("- Counts:")
        for label, value in counts.items():
            print(f"  - {label}: {value}")
    author_adjustments = weights.get("author_adjustments")
    if isinstance(author_adjustments, dict) and author_adjustments:
        print("- Author adjustments:")
        for author, value in author_adjustments.items():
            print(f"  - {author}: {value}")
    theme_adjustments = weights.get("theme_adjustments")
    if isinstance(theme_adjustments, dict) and theme_adjustments:
        print("- Theme adjustments:")
        for theme, value in theme_adjustments.items():
            print(f"  - {theme}: {value}")
    theme_adjustments = weights.get("theme_adjustments")
    if isinstance(theme_adjustments, dict) and theme_adjustments:
        print("- Theme adjustments:")
        for theme, value in theme_adjustments.items():
            print(f"  - {theme}: {value}")
    tag_adjustments = weights.get("tag_adjustments")
    if isinstance(tag_adjustments, dict) and tag_adjustments:
        print("- Tag adjustments:")
        for tag, value in tag_adjustments.items():
            print(f"  - {tag}: {value}")
    theme_adjustments = weights.get("theme_adjustments")
    if isinstance(theme_adjustments, dict) and theme_adjustments:
        print("- Theme adjustments:")
        for theme, value in list(theme_adjustments.items())[:20]:
            print(f"  - {theme}: {value}")
    tag_adjustments = weights.get("tag_adjustments")
    if isinstance(tag_adjustments, dict) and tag_adjustments:
        print("- Tag adjustments:")
        for tag, value in list(tag_adjustments.items())[:20]:
            print(f"  - {tag}: {value}")


def main() -> int:
    parser = argparse.ArgumentParser(description="FinAgent feedback CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    add_parser = subparsers.add_parser("add", help="Record feedback for a signal")
    add_parser.add_argument("--db-path", type=Path, default=DEFAULT_DB, help="SQLite database to use")
    add_parser.add_argument("--signal-id", type=int, required=True, help="ID of the signal")
    add_parser.add_argument(
        "--label",
        required=True,
        choices=("useful", "useless", "neutral"),
        help="Label for the signal (useful/useless/neutral)",
    )
    add_parser.add_argument("--note", default=None, help="Optional note for the feedback")

    summary_parser = subparsers.add_parser("summary", help="Report recent feedback statistics")
    summary_parser.add_argument("--db-path", type=Path, default=DEFAULT_DB, help="SQLite database to use")
    summary_parser.add_argument("--days", type=int, default=30, help="How many days to include")

    weights_parser = subparsers.add_parser("weights", help="Compute and persist feedback weights")
    weights_parser.add_argument("--db-path", type=Path, default=DEFAULT_DB, help="SQLite database to use")
    weights_parser.add_argument("--days", type=int, default=30, help="Window size (days) for weights calculation")
    weights_parser.add_argument("--output", type=Path, default=DEFAULT_WEIGHTS, help="Path to write the weights JSON")

    show_parser = subparsers.add_parser("show-weights", help="Display saved feedback weights")
    show_parser.add_argument("--path", type=Path, required=True, help="Path to read the weights JSON from")

    args = parser.parse_args()

    if args.command == "add":
        add_feedback(args.db_path, args.signal_id, args.label, args.note)
        print(f"Recorded feedback: signal_id={args.signal_id} label={args.label}")
    elif args.command == "summary":
        stats = summarize_feedback(args.db_path, args.days)
        _print_summary(stats)
    elif args.command == "weights":
        weights = build_feedback_weights(args.db_path, args.days)
        if DEFAULT_DATA_DIR in args.output.resolve().parents:
            ensure_private_data_dir()
        save_feedback_weights(weights, args.output)
        print(f"Saved feedback weights to {args.output}")
        _print_weight_summary(weights)
    elif args.command == "show-weights":
        weights = load_feedback_weights(args.path)
        _print_weight_summary(weights)
    else:
        parser.print_help()
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
