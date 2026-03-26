#!/usr/bin/env python3

import sys

from video_parser.cli import main as cli_main


def main() -> int:
    if len(sys.argv) < 2:
        print("用法:")
        print(f"  python3 {sys.argv[0]} '<抖音分享链接或视频URL>' [--json] [--model MODEL]")
        return 1

    return cli_main(["transcribe", "douyin", *sys.argv[1:]])


if __name__ == "__main__":
    raise SystemExit(main())
