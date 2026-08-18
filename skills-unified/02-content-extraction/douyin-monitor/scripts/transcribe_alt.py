#!/usr/bin/env python3
"""抖音视频转写替代后端：Groq whisper-large-v3-turbo（免费）/ OpenRouter whisper 备选。

阿里云百炼 dashscope 欠费时的替代转写方案。
链路：video_id → metadata 拿直链/分享链接 → yt-dlp 下载 → ffmpeg 提 16kHz mono mp3
      → Groq(免费) 或 OpenRouter 转写 → 写 user-data/extracted/<vid>/transcript.txt

用法：
  python scripts/transcribe_alt.py --video <video_id> [--backend groq|openrouter]
  python scripts/transcribe_alt.py --url <share_url或直链> [--backend groq|openrouter]

环境变量：
  GROQ_API_KEY         Groq key（免费，console.groq.com 注册，无需信用卡）→ 默认后端
  OPENROUTER_API_KEY   OpenRouter key（openrouter.ai）→ 备选后端
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXTRACTED = ROOT / "user-data" / "extracted"

MODELS = {
    "groq": {
        "url": "https://api.groq.com/openai/v1/audio/transcriptions",
        "key_env": "GROQ_API_KEY",
        "model": "whisper-large-v3-turbo",
        "note": "免费：20 RPM / 2000 请求/天 / 8 小时音频每天",
    },
    "openrouter": {
        "url": "https://openrouter.ai/api/v1/audio/transcriptions",
        "key_env": "OPENROUTER_API_KEY",
        "model": "openai/whisper-large-v3-turbo",
        "note": "付费：约 $0.006/分钟（无免费 STT 模型）",
    },
}

MAX_AUDIO_BYTES = 24 * 1024 * 1024  # Groq 免费层 25MB 限制，留余量
MAX_CHUNK_SEC = 1500  # 单块音频最长秒数（>25MB 时切分）


def log(msg: str):
    print(f"[transcribe_alt] {msg}", flush=True)


def read_metadata(video_id: str) -> dict:
    f = EXTRACTED / video_id / "metadata.json"
    if not f.exists():
        return {}
    try:
        return json.loads(f.read_text())
    except Exception:
        return {}


DOUYIN_PARSER_DIR = ROOT.parent / "douyin-parser"


def resolve_share_direct(share_url: str) -> str | None:
    """用 video-parser 的 parse_share_url 解析抖音分享链接 → 无水印直链（无需 cookies）。"""
    try:
        import sys
        sys.path.insert(0, str(DOUYIN_PARSER_DIR))
        from video_parser.douyin_processor import DouyinProcessor
        proc = DouyinProcessor("", "")  # parse_share_url 不依赖 api_key
        info = proc.parse_share_url(share_url)
        url = (info or {}).get("url")
        if url and url.startswith("http"):
            log(f"video-parser 解析直链成功: {url[:80]}...")
            return url
        log(f"video-parser 解析无 url: {str(info)[:120]}")
    except Exception as e:
        log(f"video-parser 解析失败: {e}")
    return None


def resolve_video_source(video_id: str, direct_url: str | None, share_url: str | None) -> str:
    """返回可直接交给 yt-dlp 的目标。优先直链，其次分享链接（解析直链），最后原链接。"""
    if direct_url and direct_url.startswith("http"):
        return direct_url
    if share_url:
        if "douyin.com" in share_url or "iesdouyin.com" in share_url:
            resolved = resolve_share_direct(share_url)
            if resolved:
                return resolved
        return share_url
    raise ValueError(f"无法获取视频源：video_id={video_id} 无直链也无分享链接")


def download_audio(target: str, out_dir: Path) -> Path:
    """下载视频并提取音频为 mp3（yt-dlp -x，已验证可用）。返回 mp3 路径。"""
    out_mp3 = out_dir / "audio.mp3"
    if out_mp3.exists() and out_mp3.stat().st_size > 10_000:
        return out_mp3
    cmd = [
        "yt-dlp", "-x", "--audio-format", "mp3",
        "--audio-quality", "5",           # 低码率省空间
        "-o", str(out_dir / "audio.%(ext)s"),
        "--no-playlist", "--no-warnings",
        target,
    ]
    log("yt-dlp 下载并提取音频 ...")
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if not out_mp3.exists():
        raise RuntimeError(f"yt-dlp 失败: {r.stderr[-800:] if r.stderr else r.stdout[-800:]}")
    log(f"音频下载完成: {out_mp3.stat().st_size / 1024 / 1024:.1f} MB")
    return out_mp3


def normalize_audio(src: Path, out_dir: Path) -> Path:
    """ffmpeg 转 16kHz mono mp3，控制体积。"""
    norm = out_dir / "norm.mp3"
    if norm.exists() and norm.stat().st_size > 10_000:
        return norm
    cmd = [
        "ffmpeg", "-y", "-i", str(src),
        "-ar", "16000", "-ac", "1", "-b:a", "64k",
        str(norm),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if not norm.exists():
        raise RuntimeError(f"ffmpeg 转换失败: {r.stderr[-500:]}")
    log(f"音频标准化: {norm.stat().st_size / 1024 / 1024:.2f} MB")
    return norm


def transcribe_one(audio: Path, backend: str, api_key: str) -> str:
    import requests

    cfg = MODELS[backend]
    with open(audio, "rb") as f:
        files = {"file": (audio.name, f, "audio/mpeg")}
        data = {"model": cfg["model"], "response_format": "json", "language": "zh"}
        headers = {"Authorization": f"Bearer {api_key}"}
        log(f"调用 {backend} {cfg['model']} 转写 ...")
        t0 = time.time()
        resp = requests.post(cfg["url"], headers=headers, files=files, data=data, timeout=900)
        dt = time.time() - t0

    if resp.status_code != 200:
        raise RuntimeError(f"{backend} 返回 {resp.status_code}: {resp.text[:400]}")

    payload = resp.json()
    text = (payload.get("text") or "").strip()
    if not text:
        raise RuntimeError(f"{backend} 返回空文本: {json.dumps(payload, ensure_ascii=False)[:300]}")
    log(f"转写成功 {len(text)} 字，耗时 {dt:.1f}s")
    return text


def transcribe(audio: Path, backend: str) -> str:
    """按 25MB/时长限制切块转写，拼接结果。"""
    size = audio.stat().st_size
    api_key = os.getenv(MODELS[backend]["key_env"])
    if not api_key:
        raise ValueError(f"缺少环境变量 {MODELS[backend]['key_env']}（{backend} 后端）")

    if size <= MAX_AUDIO_BYTES:
        return transcribe_one(audio, backend, api_key)

    # 超限切块：用 ffprobe 拿时长，按秒切
    probe = subprocess.run(
        ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(audio)],
        capture_output=True, text=True,
    )
    duration = float(probe.stdout.strip() or 0)
    if duration <= 0:
        raise RuntimeError("无法读取音频时长，无法切块")
    parts = []
    tmp = audio.parent / "chunks"
    tmp.mkdir(exist_ok=True)
    n_chunks = max(1, int(duration / MAX_CHUNK_SEC) + 1)
    for i in range(n_chunks):
        chunk = tmp / f"chunk_{i:03d}.mp3"
        start = i * (duration / n_chunks)
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(audio), "-ss", str(start),
             "-t", str(duration / n_chunks), "-ar", "16000", "-ac", "1",
             "-b:a", "64k", str(chunk)],
            capture_output=True, text=True, timeout=600,
        )
        if chunk.exists():
            parts.append(transcribe_one(chunk, backend, api_key))
    return "\n".join(p for p in parts if p)


def write_result(video_id: str, text: str, backend: str, model: str) -> Path:
    d = EXTRACTED / video_id
    d.mkdir(parents=True, exist_ok=True)
    tf = d / "transcript.txt"
    tf.write_text(text, encoding="utf-8")

    # 更新 metadata.json 的 transcribe 字段，兼容现有 pipeline
    mf = d / "metadata.json"
    if mf.exists():
        try:
            meta = json.loads(mf.read_text())
        except Exception:
            meta = {}
        meta["transcribe"] = {
            "status": "success",
            "backend": backend,
            "model": model,
            "text": text,
            "extracted_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        }
        mf.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return tf


def main() -> int:
    ap = argparse.ArgumentParser(description="抖音视频转写替代后端（Groq/OpenRouter）")
    ap.add_argument("--video", help="抖音 video_id（读 user-data/extracted/<vid>/metadata.json）")
    ap.add_argument("--url", help="分享链接或视频直链（跳过 metadata 读取）")
    ap.add_argument("--backend", default=os.getenv("TRANSCRIBE_BACKEND", "groq"),
                    choices=["groq", "openrouter"])
    args = ap.parse_args()

    if not args.video and not args.url:
        ap.error("必须提供 --video 或 --url")
    if args.backend not in MODELS:
        ap.error(f"未知后端 {args.backend}，可选 {list(MODELS)}")

    video_id = args.video
    direct_url = share_url = None
    if args.video:
        meta = read_metadata(args.video)
        parse = meta.get("parse") or {}
        direct_url = args.url or parse.get("url")
        share_url = parse.get("share_url") or meta.get("share_url") or args.url
    else:
        direct_url = args.url

    target = resolve_video_source(video_id or "", direct_url, share_url)

    with tempfile.TemporaryDirectory(prefix="transcribe_alt_") as td:
        out_dir = Path(td)
        try:
            src = download_audio(target, out_dir)
            # 跳过 normalize_audio：yt-dlp 已产出小体积 mp3（<25MB 满足 Groq 限制），
            # 且本机 ffmpeg 直接调用会卡死（yt-dlp 内部转码正常）
            text = transcribe(src, args.backend)
        except ValueError as e:
            log(f"❌ {e}")
            return 2
        except Exception as e:
            log(f"❌ 失败: {e}")
            return 1

        if args.video:
            tf = write_result(args.video, text, args.backend, MODELS[args.backend]["model"])
            log(f"✅ 已写入 {tf}（{len(text)} 字）")
        else:
            print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
