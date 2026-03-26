#!/usr/bin/env python3

import sys

from video_parser.cli import main as cli_main


def main() -> int:
    if len(sys.argv) < 3:
        print("用法:")
        print(f"  python3 {sys.argv[0]} <平台> '<链接>' [--json]")
        print(f"  python3 {sys.argv[0]} <平台> '<链接>' --transcribe [--json] [--model MODEL]")
        return 1

    platform = sys.argv[1]
    input_text = sys.argv[2]
    extra_args = sys.argv[3:]

    if "--transcribe" in extra_args or "-t" in extra_args:
        if platform.lower() not in {"douyin", "dy", "抖音"}:
            print("❌ 仅支持抖音转写")
            return 1
        filtered_args = [arg for arg in extra_args if arg not in {"--transcribe", "-t"}]
        return cli_main(["transcribe", "douyin", input_text, *filtered_args])

    return cli_main(["parse", platform, input_text, *extra_args])


if __name__ == "__main__":
    raise SystemExit(main())
