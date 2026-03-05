#!/usr/bin/env python3
# 抖音视频信息提取 - 终极版
# 支持：本地解析、API调用、yt-dlp集成

import sys
import re
import json
import subprocess
import urllib.request
import urllib.parse
import ssl
from urllib.error import URLError

ssl._create_default_https_context = ssl._create_unverified_context

class DouyinExtractor:
    def __init__(self):
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.0',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
            'Referer': 'https://www.douyin.com/',
        }
    
    def extract_url(self, text):
        """提取抖音链接"""
        patterns = [
            r'https?://v\.douyin\.[a-z]+/[a-zA-Z0-9_-]+/?',
            r'https?://www\.iesdouyin\.com/share/video/\d+',
            r'https?://www\.douyin\.com/video/\d+',
        ]
        for pattern in patterns:
            match = re.search(pattern, text)
            if match:
                return match.group(0)
        return None
    
    def get_redirect_url(self, url):
        """获取重定向后的URL"""
        try:
            req = urllib.request.Request(url, headers=self.headers, method='HEAD')
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.geturl()
        except Exception as e:
            return url
    
    def fetch_page(self, url):
        """获取页面"""
        try:
            req = urllib.request.Request(url, headers=self.headers)
            with urllib.request.urlopen(req, timeout=15) as resp:
                import gzip
                data = resp.read()
                if resp.info().get('Content-Encoding') == 'gzip':
                    data = gzip.decompress(data)
                return data.decode('utf-8', errors='ignore')
        except Exception as e:
            return None
    
    def parse_embed_data(self, html):
        """解析嵌入数据"""
        # 尝试多种数据格式
        patterns = [
            r'window\._SSR_HYDRATED_DATA\s*=\s*({.+?});',
            r'<script[^>]*>window\.__INITIAL_STATE__\s*=\s*({.+?})</script>',
            r'<script[^>]*>window\.__data\s*=\s*({.+?})</script>',
        ]
        
        for pattern in patterns:
            match = re.search(pattern, html, re.DOTALL)
            if match:
                try:
                    json_str = match.group(1)
                    json_str = json_str.replace('undefined', 'null')
                    return json.loads(json_str)
                except:
                    continue
        return None
    
    def extract_info(self, data):
        """提取信息"""
        result = {}
        
        try:
            # 尝试找到视频数据
            def find_video(obj, depth=0):
                if depth > 10:
                    return None
                if isinstance(obj, dict):
                    if 'video' in obj and 'author' in obj:
                        return obj
                    for v in obj.values():
                        found = find_video(v, depth + 1)
                        if found:
                            return found
                elif isinstance(obj, list):
                    for item in obj:
                        found = find_video(item, depth + 1)
                        if found:
                            return found
                return None
            
            video_data = find_video(data)
            
            if video_data:
                # 描述
                result['desc'] = video_data.get('desc', '')
                
                # 作者
                author = video_data.get('author', {})
                result['author'] = author.get('nickname', '')
                
                # 统计
                stats = video_data.get('statistics', {})
                result['digg_count'] = stats.get('digg_count', 0)
                result['comment_count'] = stats.get('comment_count', 0)
                result['share_count'] = stats.get('share_count', 0)
                
                # 视频
                video = video_data.get('video', {})
                play_addr = video.get('play_addr', {})
                uri = play_addr.get('uri', '')
                if uri:
                    result['video_url'] = f"https://aweme.snssdk.com/aweme/v1/play/?video_id={uri}"
                
                # 封面
                cover = video.get('cover', {})
                if cover and 'url_list' in cover:
                    result['cover_url'] = cover['url_list'][0]
                
                # 时间
                result['create_time'] = video_data.get('create_time', 0)
        
        except Exception as e:
            pass
        
        return result
    
    def extract_meta(self, html):
        """从meta提取"""
        result = {}
        
        patterns = {
            'title': r'<meta[^>]*property="og:title"[^>]*content="([^"]*)"',
            'desc': r'<meta[^>]*property="og:description"[^>]*content="([^"]*)"',
            'cover': r'<meta[^>]*property="og:image"[^>]*content="([^"]*)"',
        }
        
        for key, pattern in patterns.items():
            match = re.search(pattern, html)
            if match:
                result[key] = match.group(1)
        
        return result
    
    def try_ytdlp(self, url):
        """尝试使用 yt-dlp"""
        try:
            result = subprocess.run(
                ['yt-dlp', '--dump-json', '--no-download', url],
                capture_output=True,
                text=True,
                timeout=30
            )
            if result.returncode == 0:
                data = json.loads(result.stdout)
                return {
                    'title': data.get('title', ''),
                    'desc': data.get('description', ''),
                    'author': data.get('uploader', ''),
                    'digg_count': data.get('like_count', 0),
                    'comment_count': data.get('comment_count', 0),
                    'video_url': data.get('url', ''),
                    'cover_url': data.get('thumbnail', ''),
                }
        except FileNotFoundError:
            print("   yt-dlp 未安装 (pip install yt-dlp)")
        except Exception as e:
            pass
        return {}
    
    def extract(self, input_text):
        """主函数"""
        url = self.extract_url(input_text)
        if not url:
            print("❌ 无法提取抖音链接")
            return
        
        print(f"🔍 解析链接: {url}")
        
        # 获取真实URL
        real_url = self.get_redirect_url(url)
        video_id = re.search(r'video/(\d+)', real_url)
        if video_id:
            print(f"🆔 视频ID: {video_id.group(1)}")
        print("")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print("📌 视频信息")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        
        result = {'url': url, 'real_url': real_url}
        
        # 方法1: 页面解析
        print("📄 方法1: 页面解析...")
        html = self.fetch_page(real_url)
        if html:
            data = self.parse_embed_data(html)
            if data:
                parsed = self.extract_info(data)
                result.update(parsed)
                if parsed.get('author'):
                    print("   ✅ SSR 数据解析成功")
                else:
                    print("   ⚠️  SSR 数据不完整")
            else:
                # Meta 备用
                meta = self.extract_meta(html)
                result.update(meta)
                print("   ⚠️  使用 Meta 标签")
        
        # 方法2: yt-dlp
        if not result.get('video_url'):
            print("📄 方法2: yt-dlp...")
            ytdlp_result = self.try_ytdlp(url)
            if ytdlp_result:
                result.update(ytdlp_result)
                print("   ✅ yt-dlp 解析成功")
        
        # 显示结果
        self.display(result)
    
    def display(self, result):
        """显示"""
        has_data = False
        
        if result.get('title') or result.get('desc'):
            title = result.get('title') or result.get('desc', '')[:50]
            print(f"📝 标题: {title}")
            has_data = True
        
        if result.get('author'):
            print(f"👤 作者: {result['author']}")
            has_data = True
        
        if result.get('digg_count'):
            print(f"❤️  点赞: {result['digg_count']}")
            has_data = True
        
        if result.get('comment_count'):
            print(f"💬 评论: {result['comment_count']}")
            has_data = True
        
        if result.get('share_count'):
            print(f"↗️  分享: {result['share_count']}")
            has_data = True
        
        if result.get('video_url'):
            print("")
            print("🎬 视频直链:")
            print(f"   {result['video_url'][:100]}...")
            has_data = True
        
        if result.get('cover_url'):
            print("")
            print("🖼️  封面:")
            print(f"   {result['cover_url'][:80]}...")
            has_data = True
        
        if not has_data:
            print("⚠️  未能提取到有效数据")
            print("")
            print("💡 建议:")
            print("   1. 安装 yt-dlp: pip install yt-dlp")
            print("   2. 或使用浏览器开发者工具手动获取")
        
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print("")
        print("✅ 完成")


def main():
    if len(sys.argv) < 2:
        print("抖音视频信息提取工具")
        print("")
        print("用法: python3 extract.py '<链接或分享文本>'")
        print("")
        print("示例:")
        print("  python3 extract.py 'https://v.douyin.com/PE-eUSHiuug/'")
        print("")
        sys.exit(0)
    
    DouyinExtractor().extract(sys.argv[1])


if __name__ == '__main__':
    main()
