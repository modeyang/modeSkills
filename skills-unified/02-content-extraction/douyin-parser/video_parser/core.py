from __future__ import annotations

import logging
from typing import Any

from .douyin_live_processor import DouyinLiveProcessor
from .douyin_processor import DouyinProcessor, ImageNoteError
from .gemini_asr import (
    DEFAULT_GEMINI_MODEL,
    GEMINI_MODEL_FALLBACK_LIST,
    GeminiASRClient,
    resolve_config_value,
    resolve_gemini_api_key,
)
from .generic_extractor import extract_generic_media
from .xiaohongshu_processor import XiaohongshuProcessor


DEFAULT_ASR_PROVIDER = "auto"
SUPPORTED_ASR_PROVIDERS = ("auto", "gemini", "dashscope")
DEFAULT_MODEL = DEFAULT_GEMINI_MODEL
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
        info = DouyinProcessor("").parse_share_url(share_link)
        if info.get("type") == "image":
            payload = {"status": "success", "type": "image", "platform": "douyin",
                       "note_id": info["note_id"], "title": info["title"],
                       "caption": info.get("caption", ""), "images": info["images"],
                       "image_count": len(info["images"])}
            if "image_warning" in info:
                payload["image_warning"] = info["image_warning"]
        else:
            payload = {"status": "success", "type": "video", "platform": "douyin",
                       "video_id": info["video_id"], "title": info["title"],
                       "caption": info.get("caption", ""), "url": info["url"]}
        _copy_douyin_metadata(info, payload)
        return payload
    except ImageNoteError as error:
        return {"status": "error", "platform": "douyin", "error": f"抖音解析失败: {error}"}
    except Exception as error:
        return _generic_fallback(share_link, f"抖音解析失败: {error}")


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


def _infer_provider_from_model(model: str | None) -> str | None:
    if not model:
        return None
    normalized = model.strip().lower()
    if normalized.startswith("gemini"):
        return "gemini"
    if normalized.startswith(("fun-asr", "paraformer", "qwen")):
        return "dashscope"
    return None


def _transcribe_with_gemini(
    video_url: str,
    model: str | None,
    api_key: str,
) -> tuple[str, str]:
    env_model = resolve_config_value("GEMINI_ASR_MODEL")
    if model and model.strip():
        models_to_try = [model.strip()]
    elif env_model:
        models_to_try = [env_model]
    else:
        models_to_try = list(GEMINI_MODEL_FALLBACK_LIST)

    with GeminiASRClient(api_key, model=models_to_try[0]) as client:
        return client.transcribe_video_url(video_url, models=models_to_try)


def _transcribe_with_dashscope(
    video_url: str,
    model: str | None,
    api_key: str,
) -> tuple[str, str]:
    logger = logging.getLogger(__name__)
    models_to_try = [model.strip()] if (model and model.strip()) else MODEL_FALLBACK_LIST
    last_error = None

    for try_model in models_to_try:
        try:
            processor = DouyinProcessor(api_key, try_model)
            text = processor.extract_text_from_video_url(video_url)

            if try_model != models_to_try[0]:
                logger.info(f"[抖音视频] 使用备用模型 {try_model} 成功")
            return text, try_model
        except Exception as e:
            error_msg = str(e).lower()
            # 账户欠费或鉴权/权限拒绝时立即中止，避免盲目遍历全部模型
            if any(
                keyword in error_msg
                for keyword in (
                    "arrearage",
                    "overdue",
                    "accessdenied",
                    "access denied",
                    "unpurchased",
                    "invalidapikey",
                    "unauthorized",
                )
            ):
                raise
            # 检查是否是配额/模型相关错误
            if any(keyword in error_msg for keyword in ["quota", "free", "allocation", "limit", "model", "invalidparameter"]):
                logger.warning(f"[抖音视频] 模型 {try_model} 不可用，尝试下一个模型")
                last_error = e
                continue
            raise

    raise Exception(f"所有模型都不可用，最后错误: {last_error}")


def transcribe_douyin(
    share_link_or_video_url: str,
    model: str | None = None,
    provider: str | None = None,
) -> dict[str, Any]:
    logger = logging.getLogger(__name__)
    input_text = share_link_or_video_url.strip()

    if "douyin.com" in input_text or "iesdouyin.com" in input_text:
        # 先解析获取视频 URL（不需要 processor）
        processor = DouyinProcessor("")
        video_info = processor.parse_share_url(input_text)
        if video_info.get("type") == "image":
            raise ValueError("图文笔记不是视频，无法转写")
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

    raw_provider = (
        provider if provider is not None else resolve_config_value("DOUYIN_ASR_PROVIDER")
    )
    resolved_provider = (raw_provider or DEFAULT_ASR_PROVIDER).strip().lower() or DEFAULT_ASR_PROVIDER
    if resolved_provider not in SUPPORTED_ASR_PROVIDERS:
        raise ValueError(
            f"不支持的 ASR 后端: {resolved_provider}（可选: {', '.join(SUPPORTED_ASR_PROVIDERS)}）"
        )

    # 按目标后端按需读取密钥，避免无意义读取无关凭据文件。
    plan: list[tuple[str, str]]
    if resolved_provider == "gemini":
        gemini_key = resolve_gemini_api_key()
        if not gemini_key:
            raise ValueError(
                "未设置环境变量 GEMINI_API_KEY（未在环境变量、.env 或 ~/.config/agents/env 中找到）"
            )
        plan = [("gemini", gemini_key)]
    elif resolved_provider == "dashscope":
        dashscope_key = resolve_config_value("DASHSCOPE_API_KEY")
        if not dashscope_key:
            raise ValueError("未设置环境变量 DASHSCOPE_API_KEY，请先配置阿里云百炼 API 密钥")
        plan = [("dashscope", dashscope_key)]
    else:
        inferred = _infer_provider_from_model(model)
        if inferred == "gemini":
            gemini_key = resolve_gemini_api_key()
            if not gemini_key:
                raise ValueError(
                    "指定了 Gemini 模型但未找到 GEMINI_API_KEY（未在环境变量、.env 或 ~/.config/agents/env 中找到）"
                )
            plan = [("gemini", gemini_key)]
        elif inferred == "dashscope":
            dashscope_key = resolve_config_value("DASHSCOPE_API_KEY")
            if not dashscope_key:
                raise ValueError("指定了 DashScope 模型但未设置环境变量 DASHSCOPE_API_KEY")
            plan = [("dashscope", dashscope_key)]
        else:
            gemini_key = resolve_gemini_api_key()
            dashscope_key = resolve_config_value("DASHSCOPE_API_KEY")
            plan = []
            if gemini_key:
                plan.append(("gemini", gemini_key))
            if dashscope_key:
                plan.append(("dashscope", dashscope_key))
            if not plan:
                raise ValueError(
                    "未配置转写 API 密钥，请设置 GEMINI_API_KEY（推荐）或 DASHSCOPE_API_KEY"
                )

    errors: list[str] = []
    used_provider = ""
    used_model = ""
    text = ""

    for idx, (cand_provider, cand_key) in enumerate(plan):
        try:
            if cand_provider == "gemini":
                text, used_model = _transcribe_with_gemini(video_url, model, cand_key)
            else:
                text, used_model = _transcribe_with_dashscope(video_url, model, cand_key)
            used_provider = cand_provider
            break
        except Exception as exc:
            errors.append(f"{cand_provider}: {exc}")
            if idx < len(plan) - 1:
                logger.warning(
                    "[抖音视频] 后端 %s 转写失败，尝试回退到 %s: %s",
                    cand_provider,
                    plan[idx + 1][0],
                    exc,
                )
                continue
            if len(errors) == 1:
                raise
            raise RuntimeError(f"所有 ASR 后端均失败: {'；'.join(errors)}") from exc

    payload: dict[str, Any] = {
        "status": "success",
        "type": "transcription",
        "platform": "douyin",
        "asr_provider": used_provider,
        "model": used_model,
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
    if errors:
        payload["fallback_reason"] = "；".join(errors)
    return payload


def transcribe_douyin_live(share_link_or_url: str, model: str | None = None, duration: int = 120) -> dict[str, Any]:
    api_key = resolve_config_value("DASHSCOPE_API_KEY")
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
        "asr_provider": "dashscope",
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
    provider: str | None = None,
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

    def _invoke_transcribe(target: str) -> dict[str, Any]:
        if provider is None:
            return transcribe_douyin(target, model)
        return transcribe_douyin(target, model, provider=provider)

    if normalized_mode == "transcribe":
        try:
            payload = _invoke_transcribe(input_text)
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
        transcription = _invoke_transcribe(parsed["url"])
        parsed["text"] = transcription.get("text", "")
        if transcription.get("model"):
            parsed["model"] = transcription["model"]
        if transcription.get("asr_provider"):
            parsed["asr_provider"] = transcription["asr_provider"]
        if transcription.get("fallback_reason"):
            parsed["fallback_reason"] = transcription["fallback_reason"]
        parsed["transcribe_status"] = "success"
        return parsed
    except Exception as error:
        parsed["status"] = "partial_success"
        parsed["transcribe_status"] = "error"
        parsed["transcribe_error"] = str(error)
        return parsed
