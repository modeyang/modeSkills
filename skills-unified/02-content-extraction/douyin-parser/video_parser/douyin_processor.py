import re
import json
import tempfile
import logging
from datetime import datetime
from pathlib import Path
from typing import Any
from typing import Dict
from typing import Optional

import requests
from urllib import request as urlrequest
from urllib.parse import urlsplit
from http import HTTPStatus

# 请求头，模拟移动端访问
HEADERS = {
    'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) EdgiOS/121.0.2277.107 Version/17.0 Mobile/15E148 Safari/604.1'
}

# 默认 API 配置
DEFAULT_MODEL = "fun-asr"

logger = logging.getLogger(__name__)


class ImageNoteError(ValueError):
    """已识别的图文作品无法完整解析。"""

    def __init__(self, message: str):
        super().__init__(f"图文笔记: {message}")


class DouyinProcessor:
    """抖音视频处理器"""

    def __init__(self, api_key: str, model: Optional[str] = None):
        self.api_key = api_key
        self.model = model or DEFAULT_MODEL
        self.temp_dir = Path(tempfile.mkdtemp())
        self._dashscope = None
        if api_key:
            self._dashscope = self._load_dashscope()
            self._dashscope.api_key = api_key

    def __del__(self):
        """清理临时目录"""
        try:
            import shutil
            if hasattr(self, 'temp_dir') and self.temp_dir.exists():
                shutil.rmtree(self.temp_dir, ignore_errors=True)
        except (ImportError, AttributeError):
            # Python 关闭时可能无法导入模块，忽略清理
            pass

    @staticmethod
    def _load_dashscope():
        try:
            import dashscope
        except ImportError as error:
            raise ImportError("缺少 dashscope 依赖，无法执行转写功能") from error
        return dashscope

    @staticmethod
    def _extract_author_and_time(data: dict[str, Any]) -> dict[str, Any]:
        author = data.get("author", {}) or {}
        create_time = data.get("create_time")
        create_time_iso = None
        if isinstance(create_time, int | float):
            create_time_iso = datetime.fromtimestamp(create_time).isoformat()

        return {
            "author_nickname": author.get("nickname"),
            "author_uid": author.get("uid"),
            "author_sec_uid": author.get("sec_uid"),
            "create_time": create_time,
            "create_time_iso": create_time_iso,
        }

    def parse_share_url(self, share_text: str) -> Dict[str, Any]:
        """从分享文本中解析视频或图文作品信息。"""
        import time
        start_time = time.time()

        # 提取分享链接
        urls = re.findall(r'http[s]?://(?:[a-zA-Z]|[0-9]|[$-_@.&+]|[!*\(\),]|(?:%[0-9a-fA-F][0-9a-fA-F]))+', share_text)
        if not urls:
            raise ValueError("未找到有效的分享链接")

        share_url = urls[0]
        logger.debug(f"[抖音视频] 提取到的链接: {share_url}")

        is_note_url = "/note/" in urlsplit(share_url).path
        try:
            response = requests.get(share_url, headers=HEADERS, timeout=10, allow_redirects=True)
            is_note_url = is_note_url or "/note/" in urlsplit(response.url).path
            response.raise_for_status()
        except requests.RequestException as error:
            if error.response is not None and error.response.url:
                is_note_url = is_note_url or "/note/" in urlsplit(error.response.url).path
            if is_note_url:
                raise ImageNoteError(str(error)) from error
            raise
        video_id = urlsplit(response.url).path.strip("/").split("/")[-1]
        pattern = re.compile(r"window\._ROUTER_DATA\s*=\s*(.*?)</script>", re.DOTALL)

        def page_data(response):
            nonlocal is_note_url
            match = pattern.search(response.text)
            if not match:
                raise ValueError("从HTML中解析作品信息失败")
            loader = json.loads(match.group(1).strip())["loaderData"]
            is_note_url = is_note_url or "note_(id)/page" in loader
            page = loader["note_(id)/page" if is_note_url else "video_(id)/page"]
            data = page["videoInfoRes"]["item_list"][0]
            if not isinstance(data, dict):
                raise ValueError("作品数据格式异常")
            if is_note_url or data.get("images") or ("images" in data and not data.get("video")):
                is_note_url = True
                return self._image_result(data, video_id)
            if not data.get("video"):
                raise ValueError("未找到视频信息")
            # Validate the fields required by video parsing before deciding whether to retry.
            data["video"]["play_addr"]["url_list"][0].replace("playwm", "play")
            return data

        try:
            try:
                data = page_data(response)
            except (ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
                if is_note_url:
                    raise ImageNoteError(str(error)) from error
                response = requests.get(f'https://www.iesdouyin.com/share/video/{video_id}', headers=HEADERS, timeout=10)
                is_note_url = "/note/" in urlsplit(response.url).path
                response.raise_for_status()
                data = page_data(response)
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
            if is_note_url and not isinstance(error, ImageNoteError):
                raise ImageNoteError(str(error)) from error
            raise
        if is_note_url:
            return data

        # 获取视频信息（去水印：playwm -> play）
        video_url = data["video"]["play_addr"]["url_list"][0].replace("playwm", "play")
        raw_desc = data.get("desc", "").strip()
        if not raw_desc:
            raw_desc = f"douyin_{video_id}"

        # 替换文件名中的非法字符，仅用于文件命名
        safe_title = re.sub(r'[\\/:*?"<>|]', '_', raw_desc)

        total_time = time.time() - start_time
        logger.debug(f"[抖音视频] 解析完成，总耗时: {total_time:.2f}秒")
        logger.debug(f"{'='*60}\n")

        result = {
            "url": video_url,
            "title": safe_title,
            "caption": raw_desc,
            "video_id": video_id,
        }
        result.update(self._extract_author_and_time(data))
        return result

    def parse_image_note(self, share_text: str) -> Dict[str, Any]:
        """解析图文分享链接。"""
        result = self.parse_share_url(share_text)
        if result.get("type") != "image":
            raise ValueError("该链接不是图文笔记")
        return result

    def _image_result(self, data: dict[str, Any], note_id: str) -> Dict[str, Any]:
        source_images = data.get("images")
        if not isinstance(source_images, list) or not source_images:
            raise ImageNoteError("图文作品中没有找到图片")
        def valid_url(url):
            if (not isinstance(url, str)
                    or not re.fullmatch(r"https?://[^\s<>\"{}|\\^`]+", url)
                    or re.search(r"%(?![0-9a-fA-F]{2})", url)
                    or any(ord(char) < 32 or ord(char) == 127 for char in url)):
                return False
            try:
                parsed = urlsplit(url)
                return bool(parsed.hostname) and parsed.port != 0
            except ValueError:
                return False

        images = []
        for image in source_images:
            urls = image.get("url_list", []) if isinstance(image, dict) else []
            if not isinstance(urls, list):
                urls = []
            url = next((url for url in urls if valid_url(url)), None)
            if url:
                images.append({"url": url, "width": image.get("width"), "height": image.get("height")})
        if not images:
            raise ImageNoteError("图文作品没有可用的图片URL")
        caption = (data.get("desc") or "").strip()
        title = re.sub(r'[\\/:*?"<>|]', '_', caption or f"douyin_{note_id}")
        result = {"note_id": note_id, "title": title, "desc": caption, "caption": caption,
                  "type": "image", "images": images}
        if len(images) != len(source_images):
            result["image_warning"] = f"图集不完整：{len(source_images) - len(images)} 张图片缺少可用链接"
        result.update(self._extract_author_and_time(data))
        return result

    def extract_text_from_video_url(self, video_url: str) -> str:
        """从视频URL中提取文字（使用阿里云百炼API）"""
        import time
        max_retries = 3
        retry_delay = 2

        for attempt in range(max_retries):
            try:
                dashscope = self._dashscope or self._load_dashscope()
                if self.api_key:
                    dashscope.api_key = self.api_key

                # 发起异步转录任务
                task_response = dashscope.audio.asr.Transcription.async_call(
                    model=self.model,
                    file_urls=[video_url],
                    language_hints=['zh', 'en']
                )

                # 检查任务提交是否成功
                if task_response.output is None or not hasattr(task_response.output, 'task_id'):
                    error_code = getattr(task_response, 'code', '')
                    error_msg = getattr(task_response, 'message', '')

                    # 配额/模型/欠费/鉴权错误不重试，直接抛出让上层降级或快速失败
                    error_msg_lower = error_msg.lower()
                    if (
                        error_code in ['AllocationQuota.FreeTierOnly', 'InvalidParameter', 'Arrearage', 'AccessDenied']
                        or str(error_code).startswith('AccessDenied')
                        or any(
                            kw in error_msg_lower
                            for kw in ('quota', 'model', 'arrearage', 'overdue', 'accessdenied', 'access denied', 'unpurchased')
                        )
                    ):
                        raise Exception(f"任务提交失败: output={task_response.output}, code={error_code}, message={error_msg}")

                    if attempt < max_retries - 1:
                        logger.warning(f"[抖音视频] 任务提交失败，{retry_delay}秒后重试 (尝试 {attempt + 1}/{max_retries})")
                        time.sleep(retry_delay)
                        retry_delay *= 2
                        continue
                    else:
                        raise Exception(f"任务提交失败: output={task_response.output}, code={error_code}, message={error_msg}")

                task_id = task_response.output.task_id
                logger.info(f"[抖音视频] 转录任务已提交: {task_id}")

                # 等待转录完成
                transcription_response = dashscope.audio.asr.Transcription.wait(
                    task=task_id
                )

                if transcription_response.status_code == HTTPStatus.OK:
                    # 获取转录结果
                    for transcription in transcription_response.output['results']:
                        url = transcription['transcription_url']
                        result = json.loads(urlrequest.urlopen(url).read().decode('utf8'))

                        # 保存结果到临时文件
                        temp_json_path = self.temp_dir / 'transcription.json'
                        with open(temp_json_path, 'w') as f:
                            json.dump(result, f, indent=4, ensure_ascii=False)

                        # 提取文本内容
                        if 'transcripts' in result and len(result['transcripts']) > 0:
                            text = result['transcripts'][0]['text']
                            # 清理 ASR 输出的特殊标签
                            text = re.sub(r'<\|/?Speech\|>', '', text)
                            return text.strip()
                        else:
                            return "未识别到文本内容"

                else:
                    raise Exception(f"转录失败: {transcription_response.output.message}")

            except Exception as e:
                error_str = str(e).lower()
                # 配额/模型/欠费/鉴权错误不重试，直接抛出
                if any(
                    keyword in error_str
                    for keyword in [
                        'quota',
                        'allocation',
                        'invalidparameter',
                        'model',
                        'arrearage',
                        'overdue',
                        'accessdenied',
                        'access denied',
                        'unpurchased',
                    ]
                ):
                    logger.error(f"[抖音视频] 配额、欠费、鉴权或模型错误，不重试: {e}")
                    raise

                if attempt < max_retries - 1:
                    logger.warning(f"[抖音视频] 转录出错，{retry_delay}秒后重试 (尝试 {attempt + 1}/{max_retries}): {e}")
                    time.sleep(retry_delay)
                    retry_delay *= 2
                    continue
                else:
                    raise Exception(f"提取文字时出错: {str(e)}")

if __name__ == "__main__":
    # 便捷测试：
    #   python -m video_parser.douyin_processor "<douyin_share_url_or_text>"
    import sys
    try:
        share = sys.argv[1]
    except IndexError:
        print("用法: python -m video_parser.douyin_processor <抖音链接或文本>")
        raise SystemExit(1)

    p = DouyinProcessor("")  # 解析链接无需 API 密钥
    data = p.parse_share_url(share)
    print(json.dumps(data, ensure_ascii=False, indent=2))
