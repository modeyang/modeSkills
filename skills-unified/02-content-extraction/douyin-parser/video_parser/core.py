from __future__ import annotations

import os
from pathlib import Path
from typing import Any


def _load_local_dotenv() -> None:
    """Load parser project .env before reading API credentials."""
    dotenv_path = Path(__file__).resolve().parents[1] / ".env"
    if not dotenv_path.exists():
        return
    try:
        lines = dotenv_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key or os.environ.get(key):
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        os.environ[key] = value


_load_local_dotenv()

from .douyin_live_processor import DouyinLiveProcessor
from .douyin_processor import DouyinProcessor
from .generic_extractor import extract_generic_media
from .xiaohongshu_processor import XiaohongshuProcessor


DEFAULT_MODEL = "fun-asr"
MODEL_FALLBACK_LIST = [
    "fun-asr",                       # 多语种, 任意采样率, 实测可用
    "fun-asr-mtl",                   # 多语种, 说话人分离
    "qwen3-asr-flash-filetrans",     # 多语种, 情感识别
    "paraformer-8k-v2",              # 8kHz 电话场景, 中文
    "paraformer-8k-v1",              # 8kHz 电话场景, 中文
]

DOUYIN_METADATA_FIELDS = (
    "author_nickname",
    "author_uid",
    "author_sec_uid",
    "create_time",
    "create_time_iso",
)


def _copy_douyin_metadata(source: dict[str, Any], target: dict[str, Any]) -> None:
    for field in DOUYIN_METADATA_FIELDS:
        if field in source:
            target[field] = source.get(field)


def _generic_fallback(share_link: str, reason: str) -> dict[str, Any]:
    try:
        fallback_data = extract_generic_media(share_link)
        fallback_data.setdefault("fallback_reason", reason)
        return fallback_data
    except Exception as fallback_error:
        return {
            "status": "error",
            "error": f"{reason}；兜底解析失败：{fallback_error}",
        }


def parse_douyin_link(share_link: str) -> dict[str, Any]:
    try:
        processor = DouyinProcessor("")

        try:
            video_info = processor.parse_share_url(share_link)
            payload = {
                "status": "success",
                "type": "video",
                "platform": "douyin",
                "video_id": video_info["video_id"],
                "title": video_info["title"],
                "caption": video_info.get("caption", ""),
                "url": video_info["url"],
            }
            _copy_douyin_metadata(video_info, payload)
            return payload
        except Exception as video_error:
            if "这是图文笔记" in str(video_error):
                try:
                    note_data = processor.parse_image_note(share_link)
                    payload = {
                        "status": "success",
                        "type": "image",
                        "platform": "douyin",
                        "note_id": note_data["note_id"],
                        "title": note_data["title"],
                        "caption": note_data.get("caption", ""),
                        "image_count": len(note_data["images"]),
                        "images": note_data["images"],
                    }
                    _copy_douyin_metadata(note_data, payload)
                    return payload
                except Exception as image_error:
                    return _generic_fallback(share_link, f"抖音图文解析失败: {image_error}")
            return _generic_fallback(share_link, f"抖音视频解析失败: {video_error}")

    except Exception as error:
        return _generic_fallback(share_link, f"解析抖音链接失败: {error}")


def parse_xhs_link(share_link: str) -> dict[str, Any]:
    try:
        processor = XiaohongshuProcessor()

        try:
            video_info = processor.parse_share_url(share_link)
            return {
                "status": "success",
                "type": "video",
                "platform": "xiaohongshu",
                "note_id": video_info.get("note_id", ""),
                "title": video_info["title"],
                "caption": video_info.get("desc", ""),
                "url": video_info["url"],
            }
        except Exception as video_error:
            error_msg = str(video_error).lower()
            if "未从页面中发现可用视频直链" in error_msg or "video" in error_msg or "候选" in error_msg:
                try:
                    note_data = processor.parse_image_note(share_link)
                    return {
                        "status": "success",
                        "type": "image",
                        "platform": "xiaohongshu",
                        "note_id": note_data["note_id"],
                        "title": note_data["title"],
                        "caption": note_data.get("desc", ""),
                        "image_count": len(note_data["images"]),
                        "images": note_data["images"],
                        "format_info": {
                            "webp": "轻量格式，体积小，适合快速预览和节省带宽",
                            "png": "无损格式，适合编辑和打印",
                        },
                    }
                except Exception as image_error:
                    return _generic_fallback(share_link, f"小红书图文解析失败: {image_error}")
            return _generic_fallback(share_link, f"小红书视频解析失败: {video_error}")

    except Exception as error:
        return _generic_fallback(share_link, f"解析小红书链接失败: {error}")


def parse_generic_link(share_link: str) -> dict[str, Any]:
    try:
        result = extract_generic_media(share_link)
        result.setdefault("fallback_reason", "generic_tool_invocation")
        return result
    except Exception as error:
        return {
            "status": "error",
            "error": f"通用解析失败: {error}",
        }


def transcribe_douyin(share_link_or_video_url: str, model: str | None = None) -> dict[str, Any]:
    import logging
    logger = logging.getLogger(__name__)

    api_key = os.getenv("DASHSCOPE_API_KEY")
    if not api_key:
        raise ValueError("未设置环境变量 DASHSCOPE_API_KEY，请先配置阿里云百炼 API 密钥")

    input_text = share_link_or_video_url.strip()

    if "douyin.com" in input_text or "iesdouyin.com" in input_text:
        # 先解析获取视频 URL（不需要 processor）
        processor = DouyinProcessor(api_key, DEFAULT_MODEL)
        video_info = processor.parse_share_url(input_text)
        video_url = video_info["url"]
        title = video_info.get("title", "")
        caption = video_info.get("caption", "")
        video_id = video_info.get("video_id", "")
        author_nickname = video_info.get("author_nickname")
        author_uid = video_info.get("author_uid")
        author_sec_uid = video_info.get("author_sec_uid")
        create_time = video_info.get("create_time")
        create_time_iso = video_info.get("create_time_iso")
    else:
        video_url = input_text
        title = ""
        caption = ""
        video_id = ""
        author_nickname = None
        author_uid = None
        author_sec_uid = None
        create_time = None
        create_time_iso = None

    # 模型降级逻辑
    models_to_try = [model] if model else MODEL_FALLBACK_LIST
    last_error = None

    for try_model in models_to_try:
        try:
            processor = DouyinProcessor(api_key, try_model)
            text = processor.extract_text_from_video_url(video_url)

            if try_model != models_to_try[0]:
                logger.info(f"[抖音视频] 使用备用模型 {try_model} 成功")

            return {
                "status": "success",
                "type": "transcription",
                "platform": "douyin",
                "model": try_model,
                "video_id": video_id,
                "title": title,
                "caption": caption,
                "author_nickname": author_nickname,
                "author_uid": author_uid,
                "author_sec_uid": author_sec_uid,
                "create_time": create_time,
                "create_time_iso": create_time_iso,
                "url": video_url,
                "text": text,
            }
        except Exception as e:
            error_msg = str(e).lower()
            # 检查是否是配额/模型相关错误
            if any(keyword in error_msg for keyword in ["quota", "free", "allocation", "limit", "model", "invalidparameter"]):
                logger.warning(f"[抖音视频] 模型 {try_model} 不可用，尝试下一个模型")
                last_error = e
                continue
            else:
                # 其他错误直接抛出
                raise

    # 所有模型都失败
    raise Exception(f"所有模型都不可用，最后错误: {last_error}")


def transcribe_douyin_live(share_link_or_url: str, model: str | None = None, duration: int = 120) -> dict[str, Any]:
    api_key = os.getenv("DASHSCOPE_API_KEY")
    if not api_key:
        raise ValueError("未设置环境变量 DASHSCOPE_API_KEY，请先配置阿里云百炼 API 密钥")

    actual_model = model or "paraformer-realtime-v2"
    processor = DouyinLiveProcessor(api_key, actual_model)
    input_text = share_link_or_url.strip()

    text_chunks: list[str] = []

    def on_text(text: str):
        text_chunks.append(text)

    result = processor.transcribe(input_text, on_text=on_text, duration=duration)

    return {
        "status": "success",
        "type": "transcription",
        "platform": "douyin",
        "model": actual_model,
        "is_live": True,
        "text": result.get("text", ""),
        "chunks": result.get("chunks", []),
        "chunk_count": result.get("chunk_count", 0),
    }


def run_douyin_workflow(
    input_text: str,
    mode: str = "auto",
    model: str | None = None,
) -> dict[str, Any]:
    normalized_mode = mode.strip().lower()
    if normalized_mode not in {"auto", "parse", "transcribe"}:
        return {
            "status": "error",
            "platform": "douyin",
            "workflow_mode": normalized_mode,
            "transcribe_status": "error",
            "error": f"不支持的模式: {mode}",
        }

    if normalized_mode == "transcribe":
        try:
            payload = transcribe_douyin(input_text, model)
            payload["workflow_mode"] = normalized_mode
            payload["transcribe_status"] = "success"
            return payload
        except Exception as error:
            return {
                "status": "error",
                "platform": "douyin",
                "workflow_mode": normalized_mode,
                "transcribe_status": "error",
                "error": str(error),
            }

    parsed = parse_douyin_link(input_text)
    parsed["workflow_mode"] = normalized_mode

    if parsed.get("status") == "error":
        if normalized_mode == "parse":
            parsed["transcribe_status"] = "not_requested"
        else:
            parsed["transcribe_status"] = "not_started"
        return parsed

    if normalized_mode == "parse":
        parsed["transcribe_status"] = "not_requested"
        return parsed

    if parsed.get("type") != "video":
        parsed["status"] = "partial_success"
        parsed["transcribe_status"] = "skipped"
        parsed["transcribe_reason"] = "当前内容不是视频，无法转写"
        return parsed

    try:
        transcription = transcribe_douyin(parsed["url"], model)
        parsed["text"] = transcription.get("text", "")
        parsed["model"] = transcription.get("model", DEFAULT_MODEL)
        parsed["transcribe_status"] = "success"
        return parsed
    except Exception as error:
        parsed["status"] = "partial_success"
        parsed["transcribe_status"] = "error"
        parsed["transcribe_error"] = str(error)
        return parsed
