#!/usr/bin/env python3
# 抖音视频信息提取 - API 增强版
# 使用在线解析服务，无需安装 yt-dlp

import sys
import re
import json
import urllib.request
import urllib.parse
import ssl

ssl._create_default_https_context = ssl._create_unverified_context

class DouyinExtractorAPI:
    def __init__(self):
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'application/json, text/plain, */*',
            'Accept-Language': 'zh-CN,zh;q=0.9',
        }
    
    def extract_url(self, text):
        """提取链接"""
        patterns = [
            r'https?://v\.douyin\.[a-z]+/[a-zA-Z0-9_-]+/?',
            r'https?://www\.iesdouyin\.com/share/video/\d+',
            r'https?://www\.douyin\.com/video/\d+',
        ]
        for p in patterns:
            m = re.search(p, text)
            if m:
                return m.group(0)
        return None
    
    def api_parse(self, url):
        """使用在线 API 解析"""
        # 尝试多个 API 服务
        apis = [
            # 方法1: 使用 douyin.wtf API
            {
                'url': f'https://api.douyin.wtf/api?url={urllib.parse.quote(url)}',
                'parser': self.parse_douyin_wtf
            },
            # 方法2: 使用备用解析服务
            {
                'url': f'https://douyin.vogso.com/api?url={urllib.parse.quote(url)}',
                'parser': self.parse_generic
            },
        ]
        
        for api in apis:
            try:
                print(f"   尝试 API: {api['url'][:50]}...")
                req = urllib.request.Request(api['url'], headers=self.headers)
                with urllib.request.urlopen(req, timeout=15) as resp:
                    data = json.loads(resp.read().decode('utf-8'))
                    result = api['parser'](data)
                    if result and result.get('title'):
                        return result
            except Exception as e:
                print(f"   ⚠️  API 失败: {e}")
                continue
        
        return None
    
    def parse_douyin_wtf(self, data):
        """解析 douyin.wtf API 响应"""
        if data.get('status') != 'success':
            return None
        
        d = data.get('data', {})
        return {
            'title': d.get('title', ''),
            'desc': d.get('desc', ''),
            'author': d.get('author', ''),
            'digg_count': d.get('digg_count', 0),
            'comment_count': d.get('comment_count', 0),
            'share_count': d.get('share_count', 0),
            'video_url': d.get('video_url', ''),
            'cover_url': d.get('cover_url', ''),
            'create_time': d.get('create_time', 0),
        }
    
    def parse_generic(self, data):
        """通用解析"""
        if data.get('code') not in [200, 0, '200', '0']:
            return None
        
        d = data.get('data', data)
        return {
            'title': d.get('title', d.get('desc', '')),
            'desc': d.get('desc', ''),
            'author': d.get('author', d.get('nickname', '')),
            'digg_count': d.get('digg_count', d.get('like_count', 0)),
            'comment_count': d.get('comment_count', 0),
            'share_count': d.get('share_count', 0),
            'video_url': d.get('video_url', d.get('play_url', '')),
            'cover_url': d.get('cover_url', d.get('cover', '')),
        }
    
    def direct_parse(self, url):
        """直接解析分享页面"""
        try:
            # 获取重定向后的 URL
            req = urllib.request.Request(url, headers={
                'User-Agent': 'Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36',
            }, method='HEAD')
            
            with urllib.request.urlopen(req) as resp:
                real_url = resp.geturl()
            
            # 提取视频 ID
            video_id = re.search(r'video/(\d+)', real_url)
            if video_id:
                return {
                    'video_id': video_id.group(1),
                    'real_url': real_url,
                }
        except:
            pass
        return {}
    
    def extract(self, input_text):
        """主函数"""
        url = self.extract_url(input_text)
        if not url:
            print("❌ 无法提取抖音链接")
            return
        
        print(f"🔍 解析链接: {url}")
        print("")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print("📌 视频信息")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        
        # 直接解析获取视频ID
        direct = self.direct_parse(url)
        if direct.get('video_id'):
            print(f"🆔 视频ID: {direct['video_id']}")
        
        # API 解析
        print("")
        print("📡 调用在线 API 解析...")
        result = self.api_parse(url)
        
        if result:
            print("   ✅ API 解析成功!")
            print("")
            self.display(result)
        else:
            print("")
            print("⚠️  所有 API 均失败")
            print("")
            print("💡 建议方案:")
            print("   1. 手动访问: https://douyin.wtf")
            print("   2. 安装 yt-dlp: pip install yt-dlp")
            print("   3. 使用浏览器开发者工具")
    
    def display(self, result):
        """显示结果"""
        if result.get('title'):
            print(f"📝 标题: {result['title']}")
        
        if result.get('desc') and result['desc'] != result.get('title'):
            print(f"📄 描述: {result['desc']}")
        
        if result.get('author'):
            print(f"👤 作者: {result['author']}")
        
        if result.get('digg_count'):
            print(f"❤️  点赞: {result['digg_count']}")
        
        if result.get('comment_count'):
            print(f"💬 评论: {result['comment_count']}")
        
        if result.get('share_count'):
            print(f"↗️  分享: {result['share_count']}")
        
        if result.get('create_time'):
            import time
            t = time.strftime('%Y-%m-%d %H:%M', time.localtime(result['create_time']))
            print(f"📅 发布时间: {t}")
        
        if result.get('video_url'):
            print("")
            print("🎬 视频直链:")
            print(f"   {result['video_url'][:100]}...")
        
        if result.get('cover_url'):
            print("")
            print("🖼️  封面地址:")
            print(f"   {result['cover_url'][:80]}...")
        
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print("")
        print("✅ 完成")


def main():
    if len(sys.argv) < 2:
        print("抖音视频信息提取工具 - API版")
        print("")
        print("用法: python3 extract-api.py '<链接或分享文本>'")
        print("")
        print("示例:")
        print("  python3 extract-api.py 'https://v.douyin.com/PE-eUSHiuug/'")
        print("")
        print("特点:")
        print("  ✅ 使用在线 API，无需安装 yt-dlp")
        print("  ✅ 自动提取链接")
        print("  ✅ 获取完整视频信息")
        print("")
        sys.exit(0)
    
    DouyinExtractorAPI().extract(sys.argv[1])


if __name__ == '__main__':
    main()
