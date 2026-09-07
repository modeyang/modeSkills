"""Douyin live stream real-time transcription using paraformer-realtime-v2 via DashScope WebSocket (old protocol)."""

import json
import logging
import os
import re
import subprocess
import threading
import time
import uuid
from typing import Callable, Optional
from urllib.parse import urljoin

import requests
import websocket

logger = logging.getLogger(__name__)

WSS_URL = "wss://dashscope.aliyuncs.com/api-ws/v1/inference"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) EdgiOS/121.0.2277.107 Version/17.0 Mobile/15E148 Safari/604.1"
}


def _get_session() -> requests.Session:
    """创建 requests session（trust_env=False 避免系统代理干扰）"""
    s = requests.Session()
    s.trust_env = False
    s.headers.update(HEADERS)
    return s


def _resolve_m3u8(session: requests.Session, master_url: str) -> str:
    """解析 m3u8 master playlist，返回实际的 sub-playlist URL 或原 URL"""
    resp = session.get(master_url, timeout=15)
    resp.raise_for_status()
    text = resp.text

    if "#EXT-X-STREAM-INF" in text:
        for line in text.split("\n"):
            line = line.strip()
            if line and not line.startswith("#"):
                if line.startswith("http"):
                    return line
                else:
                    return urljoin(master_url, line)

    return master_url


def _get_sub_playlist(session: requests.Session, sub_url: str) -> list[str]:
    """获取 sub-playlist 中的 .ts 片段 URL 列表"""
    resp = session.get(sub_url, timeout=15)
    resp.raise_for_status()

    segment_urls = []
    for line in resp.text.split("\n"):
        line = line.strip()
        if line and not line.startswith("#"):
            if line.startswith("http"):
                segment_urls.append(line)
            else:
                segment_urls.append(urljoin(sub_url, line))

    return segment_urls


class DouyinLiveProcessor:
    """抖音直播实时转写处理器（DashScope 旧协议）"""

    def __init__(self, api_key: Optional[str] = None, model: str = "paraformer-realtime-v2"):
        self.api_key = api_key or os.getenv("DASHSCOPE_API_KEY")
        if not self.api_key:
            raise ValueError("未设置环境变量 DASHSCOPE_API_KEY，请先配置阿里云百炼 API 密钥")
        self.model = model
        self._text_chunks: list[str] = []
        self._final_text: str = ""

    def _get_live_stream_url(self, live_url: str) -> str:
        """获取抖音直播间音频流URL（解析HTML提取m3u8地址）"""
        session = _get_session()
        resp = session.get(live_url, timeout=15, allow_redirects=True)
        resp.raise_for_status()
        html = resp.text

        m3u8_urls = re.findall(r"https?://[^\s\"'\\]+\.m3u8(?:\\u[0-9a-fA-F]{4}|[^\s\"'\\])*", html)
        for m3u8_url in m3u8_urls:
            url = m3u8_url.replace("&amp;", "&")
            url = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), url)
            if "_or4.m3u8" in url:
                return url

        if m3u8_urls:
            url = m3u8_urls[0].replace("&amp;", "&")
            url = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), url)
            return url

        raise ValueError("无法从页面中提取直播流地址，请确保直播间正在直播")

    def _fetch_audio_segments(self, sub_url: str, write_pipe, stop_event: threading.Event, initial_segments: list[str] | None = None):
        """后台线程：持续轮询 m3u8 sub-playlist 下载 .ts 音频段并写入 ffmpeg stdin 管道"""
        session = _get_session()
        fetched_urls: set[str] = set()
        poll_interval = 2

        try:
            # 先下载预取的段
            if initial_segments:
                for seg_url in initial_segments:
                    if stop_event.is_set():
                        break
                    fetched_urls.add(seg_url)
                    try:
                        r = session.get(seg_url, timeout=30)
                        r.raise_for_status()
                        write_pipe.write(r.content)
                        write_pipe.flush()
                        logger.debug(f"[抖音直播] 已下载预取音频段: {len(r.content)} bytes")
                    except Exception as seg_err:
                        logger.warning(f"[抖音直播] 下载预取段失败: {seg_err}")
                logger.debug("[抖音直播] 预取段下载完成，开始轮询")

            logger.debug(f"[抖音直播] 开始轮询直播流: {sub_url[:80]}")

            while not stop_event.is_set():
                try:
                    segment_urls = _get_sub_playlist(session, sub_url)
                    new_segments = [u for u in segment_urls if u not in fetched_urls]
                    logger.debug(f"[抖音直播] playlist: {len(segment_urls)} 段, 新增: {len(new_segments)}")

                    for seg_url in new_segments:
                        if stop_event.is_set():
                            break
                        fetched_urls.add(seg_url)
                        try:
                            r = session.get(seg_url, timeout=30)
                            r.raise_for_status()
                            write_pipe.write(r.content)
                            write_pipe.flush()
                            logger.debug(f"[抖音直播] 已下载音频段: {len(r.content)} bytes")
                        except Exception as seg_err:
                            logger.warning(f"[抖音直播] 下载音频段失败: {seg_err}")

                    if len(fetched_urls) > 200:
                        fetched_urls.clear()

                except Exception as e:
                    logger.warning(f"[抖音直播] 获取 playlist 失败: {e}")

                for _ in range(poll_interval * 10):
                    if stop_event.is_set():
                        break
                    time.sleep(0.1)

        except Exception as e:
            logger.error(f"[抖音直播] 音频段获取失败: {e}")
        finally:
            try:
                write_pipe.close()
            except Exception:
                pass

    def _audio_capture_thread(self, sub_url: str, ws_app, task_id: str, stop_event: threading.Event, task_started: threading.Event, initial_segments: list[str] | None = None):
        """后台线程：通过 ffmpeg 转码音频并以二进制帧发送到 WebSocket"""
        read_pipe, write_pipe = os.pipe()
        read_file = os.fdopen(read_pipe, "rb")
        write_file = os.fdopen(write_pipe, "wb")

        fetch_thread = threading.Thread(
            target=self._fetch_audio_segments,
            args=(sub_url, write_file, stop_event, initial_segments),
            daemon=True,
        )
        fetch_thread.start()

        process = None
        try:
            # 等待 task-started 确认
            task_started.wait(timeout=10)

            env = os.environ.copy()
            for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY"):
                env.pop(k, None)

            cmd = [
                "ffmpeg",
                "-f", "mpegts",
                "-i", "pipe:0",
                "-ar", "16000",
                "-ac", "1",
                "-acodec", "pcm_s16le",
                "-f", "s16le",
                "-",
            ]
            process = subprocess.Popen(
                cmd,
                stdin=read_file,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=env,
            )

            chunk_size = 3200  # 16000 * 1 * 2 * 0.1s = 3200 bytes per 100ms
            chunk_interval = 0.1
            next_send_time = time.time()
            sent_count = 0

            while not stop_event.is_set():
                chunk = process.stdout.read(chunk_size)
                if not chunk:
                    break
                try:
                    now = time.time()
                    if now < next_send_time:
                        time.sleep(next_send_time - now)
                    next_send_time = time.time() + chunk_interval

                    ws_app.send(chunk, opcode=websocket.ABNF.OPCODE_BINARY)
                    sent_count += 1
                except Exception as e:
                    logger.debug(f"[抖音直播] 发送音频帧失败: {e}")
                    break

            logger.debug(f"[抖音直播] 共发送 {sent_count} 个音频帧")

            # 发送 finish-task
            try:
                finish = {
                    "header": {
                        "action": "finish-task",
                        "task_id": task_id,
                        "streaming": "duplex",
                    },
                    "payload": {"input": {}},
                }
                ws_app.send(json.dumps(finish))
                logger.debug("[抖音直播] 已发送 finish-task")
            except Exception as e:
                logger.debug(f"[抖音直播] finish-task 失败: {e}")

        except Exception as e:
            logger.error(f"[抖音直播] 音频捕获线程异常: {e}")
        finally:
            try:
                read_file.close()
            except Exception:
                pass
            try:
                write_file.close()
            except Exception:
                pass
            if process:
                try:
                    process.terminate()
                except Exception:
                    pass

    def transcribe(
        self,
        live_url: str,
        on_text: Optional[Callable[[str], None]] = None,
        duration: int = 120,
    ) -> dict:
        """
        实时转写抖音直播音频流

        Args:
            live_url: 抖音直播URL，如 https://live.douyin.com/944403691265
            on_text: 实时转写文本回调函数
            duration: 最大转写时长（秒），默认 120 秒

        Returns:
            {"status": "success", "text": "...", "chunks": [...]}
        """
        self._text_chunks = []
        self._final_text = ""

        # 1. 提取 master m3u8 URL
        master_url = self._get_live_stream_url(live_url)
        logger.debug(f"[抖音直播] Master m3u8: {master_url[:80]}")

        # 2. 解析 master → sub playlist
        session = _get_session()
        sub_url = _resolve_m3u8(session, master_url)
        logger.debug(f"[抖音直播] Sub playlist: {sub_url[:80]}")

        # 3. 预取第一批 .ts 段
        initial_segments = _get_sub_playlist(session, sub_url)
        logger.debug(f"[抖音直播] 预取到 {len(initial_segments)} 个音频段")

        if not initial_segments:
            raise ValueError("直播流中暂无音频段")

        # 4. WebSocket (DashScope 旧协议)
        task_id = uuid.uuid4().hex
        stop_event = threading.Event()
        task_started = threading.Event()
        task_finished = threading.Event()

        def on_open(ws):
            logger.debug("[抖音直播] WebSocket 已连接")
            run_task = {
                "header": {
                    "action": "run-task",
                    "task_id": task_id,
                    "streaming": "duplex",
                },
                "payload": {
                    "task_group": "audio",
                    "task": "asr",
                    "function": "recognition",
                    "model": self.model,
                    "parameters": {
                        "sample_rate": 16000,
                        "format": "pcm",
                        "enable_intermediate_result": True,
                        "enable_punctuation_prediction": True,
                        "enable_inverse_text_normalization": True,
                    },
                    "input": {
                        "audio_info": {
                            "sample_rate": 16000,
                            "format": "pcm",
                            "channels": 1,
                        }
                    },
                },
            }
            ws.send(json.dumps(run_task))
            logger.debug("[抖音直播] 已发送 run-task")

        def on_message(ws, message):
            if isinstance(message, bytes) or not message:
                return
            try:
                ev = json.loads(message)
            except json.JSONDecodeError:
                return

            header = ev.get("header", {})
            event_type = header.get("event", "")
            logger.debug(f"[抖音直播] WS 事件: {event_type}")

            if event_type == "task-started":
                task_started.set()
                logger.debug("[抖音直播] 任务已启动")

            elif event_type == "result-generated":
                output = ev.get("payload", {}).get("output", {})
                sentence = output.get("sentence", {})
                text = sentence.get("text", "")
                is_final = sentence.get("sentence_end", False)

                if text:
                    if is_final:
                        self._text_chunks.append(text)
                        self._final_text += text
                        logger.info(f"[抖音直播] 转写: {text}")
                        if on_text:
                            on_text(text)
                    else:
                        logger.debug(f"[抖音直播] 中间结果: {text}")

            elif event_type == "task-finished":
                logger.debug("[抖音直播] 任务完成")
                task_finished.set()
                stop_event.set()

            elif event_type == "task-failed":
                error_msg = header.get("error_message", str(ev))
                logger.error(f"[抖音直播] 任务失败: {error_msg}")
                stop_event.set()

        def on_error(ws, error):
            logger.warning(f"[抖音直播] WebSocket 错误: {error}")
            stop_event.set()

        def on_close(ws, close_status_code, close_msg):
            logger.debug(f"[抖音直播] WebSocket 关闭: code={close_status_code}")
            stop_event.set()

        ws_app = websocket.WebSocketApp(
            WSS_URL,
            header={
                "Authorization": f"Bearer {self.api_key}",
                "X-DashScope-DataInspection": "enable",
            },
            on_open=on_open,
            on_message=on_message,
            on_error=on_error,
            on_close=on_close,
        )

        # 在后台运行 WebSocket
        ws_thread = threading.Thread(
            target=ws_app.run_forever,
            kwargs={"ping_interval": 20, "ping_timeout": 10},
            daemon=True,
        )
        ws_thread.start()

        # 5. 启动音频捕获线程
        audio_thread = threading.Thread(
            target=self._audio_capture_thread,
            args=(sub_url, ws_app, task_id, stop_event, task_started, initial_segments),
            daemon=True,
        )
        audio_thread.start()

        # 6. 等待完成或超时
        deadline = time.time() + duration
        while not stop_event.is_set() and time.time() < deadline:
            time.sleep(0.5)

        stop_event.set()
        ws_app.close()
        audio_thread.join(timeout=5)
        ws_thread.join(timeout=5)

        return {
            "status": "success",
            "text": self._final_text,
            "chunks": self._text_chunks,
            "chunk_count": len(self._text_chunks),
        }


if __name__ == "__main__":
    import sys

    logging.basicConfig(level=logging.DEBUG)

    try:
        live_url = sys.argv[1]
    except IndexError:
        print("用法: python -m video_parser.douyin_live_processor <抖音直播URL>")
        raise SystemExit(1)

    processor = DouyinLiveProcessor()

    try:
        stream_url = processor._get_live_stream_url(live_url)
        print(f"直播流地址: {stream_url}")
    except Exception as e:
        print(f"获取直播流地址失败: {e}")
        raise SystemExit(1)
