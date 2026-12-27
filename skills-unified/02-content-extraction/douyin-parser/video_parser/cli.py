from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from .core import parse_douyin_link
from .core import parse_generic_link
from .core import parse_xhs_link
from .core import transcribe_douyin
from .core import transcribe_douyin_live


PLATFORM_ALIASES = {
    "douyin": "douyin",
    "dy": "douyin",
    "抖音": "douyin",
    "xhs": "xhs",
    "xiaohongshu": "xhs",
    "小红书": "xhs",
    "generic": "generic",
    "auto": "generic",
    "通用": "generic",
}


def _normalize_platform(platform: str, allowed: set[str]) -> str:
    normalized = PLATFORM_ALIASES.get(platform.lower(), platform.lower())
    if normalized not in allowed:
        raise ValueError(f"不支持的平台: {platform}")
    return normalized


def _print_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _print_parse_result(payload: dict[str, Any]) -> None:
    if payload.get("status") == "error":
        print(f"❌ {payload['error']}")
        return

    print(f"✅ 平台: {payload.get('platform', '')}")
    print(f"📦 类型: {payload.get('type', '')}")

    if payload.get("video_id"):
        print(f"🆔 视频ID: {payload['video_id']}")
    if payload.get("note_id"):
        print(f"🆔 笔记ID: {payload['note_id']}")
    if payload.get("author_nickname"):
        print(f"👤 作者: {payload['author_nickname']}")
    if payload.get("create_time_iso"):
        print(f"🗓️ 发布时间: {payload['create_time_iso']}")
    if payload.get("title"):
        print(f"📝 标题: {payload['title']}")
    if payload.get("caption"):
        print(f"📄 文案: {payload['caption']}")

    if payload.get("type") == "video" and payload.get("url"):
        print(f"🎬 视频链接: {payload['url']}")

    if payload.get("type") == "image":
        images = payload.get("images", [])
        print(f"🖼️ 图片数量: {len(images)}")
        for index, image in enumerate(images, start=1):
            if "url" in image:
                print(f"  {index}. {image['url']}")
            else:
                webp_url = image.get("url_webp", "")
                png_url = image.get("url_png", "")
                print(f"  {index}. webp={webp_url}")
                if png_url:
                    print(f"     png={png_url}")

    if payload.get("image_warning"):
        print(f"ℹ️ {payload['image_warning']}")

    if payload.get("fallback_reason"):
        print(f"ℹ️ 兜底原因: {payload['fallback_reason']}")


def _print_transcription_result(payload: dict[str, Any]) -> None:
    print(f"✅ 平台: {payload.get('platform', '')}")
    if payload.get("asr_provider"):
        print(f"🔌 后端: {payload['asr_provider']}")
    print(f"🧠 模型: {payload.get('model', '')}")
    if payload.get("author_nickname"):
        print(f"👤 作者: {payload['author_nickname']}")
    if payload.get("create_time_iso"):
        print(f"🗓️ 发布时间: {payload['create_time_iso']}")
    if payload.get("title"):
        print(f"📝 标题: {payload['title']}")
    if payload.get("url"):
        print(f"🎬 视频链接: {payload['url']}")
    print("📄 转写结果:")
    print(payload.get("text", ""))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="video-parser",
        description="抖音/小红书视频解析与转写 CLI",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    parse_parser = subparsers.add_parser("parse", help="解析分享链接并输出媒体信息")
    parse_parser.add_argument("platform", help="平台: douyin|xhs|generic")
    parse_parser.add_argument("input", help="分享链接或包含链接的文本")
    parse_parser.add_argument("--json", action="store_true", help="输出原始 JSON")

    transcribe_parser = subparsers.add_parser("transcribe", help="转写视频语音")
    transcribe_parser.add_argument("platform", help="当前仅支持 douyin")
    transcribe_parser.add_argument("input", help="抖音分享链接或视频直链")
    transcribe_parser.add_argument(
        "--provider",
        choices=["auto", "gemini", "dashscope"],
        default=None,
        help="ASR 后端（默认 auto：Gemini 优先，失败回退 DashScope）",
    )
    transcribe_parser.add_argument("--model", help="ASR 模型名称（Gemini 或 DashScope）")
    transcribe_parser.add_argument("--json", action="store_true", help="输出原始 JSON")

    live_parser = subparsers.add_parser("live", help="实时转写抖音直播")
    live_parser.add_argument("input", help="抖音直播 URL")
    live_parser.add_argument("--duration", type=int, default=30, help="最大转写时长（秒），默认 30")
    live_parser.add_argument("--model", help="阿里云百炼 ASR 模型")
    live_parser.add_argument("--json", action="store_true", help="输出原始 JSON")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "parse":
            platform = _normalize_platform(args.platform, {"douyin", "xhs", "generic"})
            if platform == "douyin":
                payload = parse_douyin_link(args.input)
            elif platform == "xhs":
                payload = parse_xhs_link(args.input)
            else:
                payload = parse_generic_link(args.input)

            if args.json:
                _print_json(payload)
            else:
                _print_parse_result(payload)
            return 0 if payload.get("status") != "error" else 1

        if args.command == "live":
            payload = transcribe_douyin_live(args.input, model=args.model, duration=args.duration)
            if args.json:
                _print_json(payload)
            else:
                _print_transcription_result(payload)
            return 0

        platform = _normalize_platform(args.platform, {"douyin"})
        if platform != "douyin":
            raise ValueError("当前仅支持 douyin 转写")

        payload = transcribe_douyin(args.input, args.model, provider=args.provider)
        if args.json:
            _print_json(payload)
        else:
            _print_transcription_result(payload)
        return 0
    except Exception as error:
        print(f"❌ {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
