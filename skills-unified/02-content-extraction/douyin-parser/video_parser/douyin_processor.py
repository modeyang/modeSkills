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
from http import HTTPStatus

# 请求头，模拟移动端访问
HEADERS = {
    'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) EdgiOS/121.0.2277.107 Version/17.0 Mobile/15E148 Safari/604.1'
}

# 默认 API 配置
DEFAULT_MODEL = "paraformer-v1"

logger = logging.getLogger(__name__)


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
        """从分享文本中提取无水印视频链接"""
        import time
        start_time = time.time()

        # 提取分享链接
        urls = re.findall(r'http[s]?://(?:[a-zA-Z]|[0-9]|[$-_@.&+]|[!*\(\),]|(?:%[0-9a-fA-F][0-9a-fA-F]))+', share_text)
        if not urls:
            raise ValueError("未找到有效的分享链接")

        share_url = urls[0]
        logger.debug(f"[抖音视频] 提取到的链接: {share_url}")

        t1 = time.time()
        share_response = requests.get(share_url, headers=HEADERS, timeout=10, allow_redirects=True)
        logger.debug(f"[抖音视频] 短链接重定向耗时: {time.time()-t1:.2f}秒")

        video_id = share_response.url.split("?")[0].strip("/").split("/")[-1]
        logger.debug(f"[抖音视频] 视频ID: {video_id}")

        share_url = f'https://www.iesdouyin.com/share/video/{video_id}'

        # 获取视频页面内容
        t2 = time.time()
        response = requests.get(share_url, headers=HEADERS, timeout=10)
        response.raise_for_status()
        logger.debug(f"[抖音视频] 页面请求耗时: {time.time()-t2:.2f}秒")

        pattern = re.compile(
            pattern=r"window\._ROUTER_DATA\s*=\s*(.*?)</script>",
            flags=re.DOTALL,
        )
        find_res = pattern.search(response.text)

        if not find_res or not find_res.group(1):
            raise ValueError("从HTML中解析视频信息失败")

        # 解析JSON数据
        json_data = json.loads(find_res.group(1).strip())
        VIDEO_ID_PAGE_KEY = "video_(id)/page"
        NOTE_ID_PAGE_KEY = "note_(id)/page"

        if VIDEO_ID_PAGE_KEY in json_data["loaderData"]:
            original_video_info = json_data["loaderData"][VIDEO_ID_PAGE_KEY]["videoInfoRes"]
        elif NOTE_ID_PAGE_KEY in json_data["loaderData"]:
            original_video_info = json_data["loaderData"][NOTE_ID_PAGE_KEY]["videoInfoRes"]
        else:
            raise Exception("无法从JSON中解析视频或图集信息")

        data = original_video_info["item_list"][0]

        # 检查是否为图文笔记
        if "images" in data and data["images"]:
            raise ValueError("这是图文笔记，请使用 parse_image_note 方法")

        # 检查是否有视频
        if "video" not in data or not data.get("video"):
            raise ValueError("未找到视频信息")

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
        """从分享文本中提取抖音图文笔记，返回图片列表和笔记信息

        返回格式：
        {
            "note_id": str,
            "title": str,
            "desc": str,
            "type": "image",
            "images": [
                {
                    "url": str,  # 无水印图片 URL
                    "width": int,
                    "height": int
                },
                ...
            ]
        }
        """
        import time

        start_time = time.time()

        # 提取分享链接
        urls = re.findall(r'http[s]?://(?:[a-zA-Z]|[0-9]|[$-_@.&+]|[!*\(\),]|(?:%[0-9a-fA-F][0-9a-fA-F]))+', share_text)
        if not urls:
            raise ValueError("未找到有效的分享链接")

        share_url = urls[0]
        logger.debug(f"[抖音图文] 开始处理短链接: {share_url}")

        # 第一次请求：短链接重定向
        t1 = time.time()
        share_response = requests.get(share_url, headers=HEADERS, timeout=10, allow_redirects=True)
        logger.debug(f"[抖音图文] 短链接重定向耗时: {time.time()-t1:.2f}秒")

        note_id = share_response.url.split("?")[0].strip("/").split("/")[-1]
        logger.debug(f"[抖音图文] Note ID: {note_id}")

        # 第二次请求：获取页面内容（实际上第一次请求已经返回了内容，可以直接使用）
        # response = requests.get(share_response.url, headers=HEADERS, timeout=10)
        # 优化：直接使用第一次请求的响应，避免重复请求
        response = share_response
        response.raise_for_status()

        pattern = re.compile(
            pattern=r"window\._ROUTER_DATA\s*=\s*(.*?)</script>",
            flags=re.DOTALL,
        )
        find_res = pattern.search(response.text)

        if not find_res or not find_res.group(1):
            raise ValueError("从HTML中解析图文信息失败")

        # 解析JSON数据
        json_data = json.loads(find_res.group(1).strip())
        NOTE_ID_PAGE_KEY = "note_(id)/page"

        if NOTE_ID_PAGE_KEY not in json_data["loaderData"]:
            raise ValueError("该链接不是图文笔记")

        original_note_info = json_data["loaderData"][NOTE_ID_PAGE_KEY]["videoInfoRes"]
        data = original_note_info["item_list"][0]

        # 检查是否有图片
        if "images" not in data or not data["images"]:
            raise ValueError("该笔记中没有找到图片")

        # 提取图片列表（使用 url_list 获取无水印图片）
        images = []
        for img in data["images"]:
            if "url_list" in img and img["url_list"]:
                images.append({
                    "url": img["url_list"][0],  # 使用第一个 URL（无水印版本）
                    "width": img.get("width"),
                    "height": img.get("height")
                })

        if not images:
            raise ValueError("无法提取图片URL")

        # 获取标题（抖音图文没有单独的描述字段，desc 就是标题）
        desc = data.get("desc", "").strip() or f"douyin_{note_id}"
        # 替换文件名中的非法字符，仅用于文件命名
        title = re.sub(r'[\\/:*?"<>|]', '_', desc)

        total_time = time.time() - start_time
        logger.debug(f"[抖音图文] 解析完成，总耗时: {total_time:.2f}秒，图片数量: {len(images)}")
        logger.debug(f"{'='*60}\n")

        result = {
            "note_id": note_id,
            "title": title,
            "desc": desc,
            "caption": desc,
            "type": "image",
            "images": images,
        }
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

                    # 配额/模型无效错误不重试，直接抛出让上层降级
                    if error_code in ['AllocationQuota.FreeTierOnly', 'InvalidParameter'] or \
                       'quota' in error_msg.lower() or 'model' in error_msg.lower():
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
                            # 清理 sensevoice-v1 的特殊标签
                            text = re.sub(r'<\|/?Speech\|>', '', text)
                            return text.strip()
                        else:
                            return "未识别到文本内容"

                else:
                    raise Exception(f"转录失败: {transcription_response.output.message}")

            except Exception as e:
                error_str = str(e).lower()
                # 配额/模型错误不重试，直接抛出
                if any(keyword in error_str for keyword in ['quota', 'allocation', 'invalidparameter', 'model']):
                    logger.error(f"[抖音视频] 配额或模型错误，不重试: {e}")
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
