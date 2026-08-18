#!/usr/bin/env python3
"""dashscope fun-asr 批量转写：对缺口视频用阿里云语音模型提转写并写 transcript.txt。

链路：video_id → 直链(metadata.parse.url 或 video-parser 解析分享链接)
      → Transcription.async_call(file_urls=[url]) → wait → transcript.txt + metadata 更新

优势：file_urls 直接把公网视频 URL 传给阿里云侧下载，无需本地下载/提音频，
     彻底绕开 yt-dlp cookies 问题。模型降级链为实测可用组合。
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXTRACTED = ROOT / "user-data" / "extracted"
PARSER_DIR = ROOT.parent / "douyin-parser"
sys.path.insert(0, str(PARSER_DIR))

MODEL_CHAIN = [
    "fun-asr",                   # 多语种, 任意采样率
    "fun-asr-mtl",               # 多语种, 说话人分离
    "qwen3-asr-flash-filetrans", # 多语种, 情感识别
    "paraformer-8k-v2",          # 8kHz 电话场景, 中文
    "paraformer-8k-v1",          # 8kHz 电话场景, 中文
]


def log(msg: str):
    print(f"[dashscope_batch] {msg}", flush=True)


def get_url(vid: str) -> str | None:
    """取视频公网直链：metadata.parse.url 优先，否则 video-parser 解析分享链接。"""
    mf = EXTRACTED / vid / "metadata.json"
    url = share = None
    if mf.exists():
        try:
            meta = json.loads(mf.read_text())
            parse = meta.get("parse") or {}
            url = parse.get("url")
            share = parse.get("share_url") or meta.get("share_url")
        except Exception:
            pass
    if url and str(url).startswith("http"):
        return url
    if share and ("douyin.com" in str(share) or "iesdouyin.com" in str(share)):
        try:
            from video_parser.douyin_processor import DouyinProcessor
            info = DouyinProcessor("", "").parse_share_url(str(share))
            u = (info or {}).get("url")
            if u and str(u).startswith("http"):
                return u
        except Exception as e:
            log(f"{vid} video-parser 解析失败: {str(e)[:100]}")
    return None


def transcribe(vid: str, url: str):
    """按降级链提交并等待转写，返回 (text, model)。"""
    import dashscope
    from dashscope.audio.asr import Transcription
    dashscope.api_key = os.environ.get("DASHSCOPE_API_KEY", "")
    if not dashscope.api_key:
        raise RuntimeError("缺少 DASHSCOPE_API_KEY")

    last = None
    for m in MODEL_CHAIN:
        try:
            r = Transcription.async_call(model=m, file_urls=[url])
            out = getattr(r, "output", None)
            task_id = getattr(out, "task_id", None)
            if not task_id:
                last = f"{getattr(r,'code','')} {(getattr(r,'message','') or '')[:100]}"
                log(f"{vid} {m} 提交失败: {last}")
                continue
            wr = Transcription.wait(task=task_id)
            if wr.status_code == 200:
                for t in wr.output.get("results", []):
                    tu = t.get("transcription_url")
                    if not tu:
                        continue
                    data = json.loads(urllib.request.urlopen(tu).read().decode("utf-8"))
                    texts = data.get("transcripts") or []
                    if texts:
                        return texts[0]["text"].strip(), m
            last = f"wait失败 code={wr.status_code}"
        except Exception as e:
            last = str(e)[:150]
            log(f"{vid} {m} 异常: {last}")
    raise RuntimeError(f"全部模型失败: {last}")


def write_result(vid: str, text: str, model: str):
    d = EXTRACTED / vid
    d.mkdir(parents=True, exist_ok=True)
    (d / "transcript.txt").write_text(text, encoding="utf-8")
    mf = d / "metadata.json"
    if mf.exists():
        try:
            meta = json.loads(mf.read_text())
        except Exception:
            meta = {}
        meta["transcribe"] = {
            "status": "success",
            "backend": "dashscope",
            "model": model,
            "text": text,
            "extracted_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        }
        mf.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    list_file = ROOT / "user-data" / "runs" / "retry_caijing_ids.txt"
    vids = [l.strip() for l in list_file.read_text().splitlines() if l.strip()]
    log(f"开始批量转写: {len(vids)} 条（模型链: {MODEL_CHAIN[0]} 打头）")

    ok = fail = skip = 0
    for i, vid in enumerate(vids, 1):
        f = EXTRACTED / vid / "transcript.txt"
        if f.exists() and f.stat().st_size > 200:
            skip += 1
            log(f"[{i}/{len(vids)}] skip {vid}（已有）")
            continue
        try:
            url = get_url(vid)
            if not url:
                log(f"[{i}/{len(vids)}] ❌ {vid} 无直链")
                fail += 1
                continue
            text, model = transcribe(vid, url)
            write_result(vid, text, model)
            ok += 1
            log(f"[{i}/{len(vids)}] ✅ {vid} ({model}) {len(text)}字")
        except Exception as e:
            fail += 1
            log(f"[{i}/{len(vids)}] ❌ {vid} {str(e)[:130]}")
        time.sleep(1)

    log(f"完成: ok={ok} fail={fail} skip={skip}")


if __name__ == "__main__":
    main()
