#!/usr/bin/env python3
# 抖音视频信息提取 - 终极解析版
# 尝试所有可能的提取方法

import sys
import re
import json
import urllib.request
import ssl
import gzip
from urllib.error import URLError, HTTPError

ssl._create_default_https_context = ssl._create_unverified_context

class DouyinParser:
    def __init__(self):
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Linux; Android 10; SM-G981B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/80.0.3987.162 Mobile Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9',
            'Referer': 'https://www.douyin.com/',
        }
        self.result = {}
    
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
    
    def fetch(self, url):
        """获取页面"""
        try:
            req = urllib.request.Request(url, headers=self.headers)
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = resp.read()
                # 尝试解压 gzip
                try:
                    data = gzip.decompress(data)
                except:
                    pass
                return data.decode('utf-8', errors='ignore')
        except Exception as e:
            print(f"   ⚠️  获取失败: {e}")
            return None
    
    def parse_meta(self, html):
        """解析 meta 标签"""
        print("   尝试 Meta 标签...")
        
        patterns = {
            'title': r'<meta[^>]*property="og:title"[^>]*content="([^"]*)"',
            'desc': r'<meta[^>]*property="og:description"[^>]*content="([^"]*)"',
            'image': r'<meta[^>]*property="og:image"[^>]*content="([^"]*)"',
            'url': r'<meta[^>]*property="og:url"[^>]*content="([^"]*)"',
        }
        
        found = False
        for key, pattern in patterns.items():
            match = re.search(pattern, html, re.IGNORECASE)
            if match:
                val = match.group(1).strip()
                if val and val != 'null':
                    self.result[f'meta_{key}'] = val
                    found = True
        
        return found
    
    def parse_ssr(self, html):
        """解析 SSR 数据"""
        print("   尝试 SSR 数据...")
        
        # 多种 SSR 数据格式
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
                    # 清理
                    json_str = json_str.replace('undefined', 'null')
                    json_str = json_str.replace('\\n', ' ')
                    json_str = json_str.replace('\\t', ' ')
                    
                    data = json.loads(json_str)
                    self.extract_from_data(data)
                    return True
                except Exception as e:
                    print(f"      SSR 解析失败: {e}")
                    continue
        
        return False
    
    def extract_from_data(self, data, depth=0):
        """从数据结构中提取信息"""
        if depth > 10:
            return
        
        if isinstance(data, dict):
            # 直接字段
            for key in ['desc', 'title', 'nickname', 'digg_count', 'comment_count', 
                       'share_count', 'create_time', 'duration']:
                if key in data and data[key] not in [None, '', 'null']:
                    self.result[key] = data[key]
            
            # 递归查找
            for v in data.values():
                self.extract_from_data(v, depth + 1)
        
        elif isinstance(data, list):
            for item in data:
                self.extract_from_data(item, depth + 1)
    
    def parse_json_ld(self, html):
        """解析 JSON-LD"""
        print("   尝试 JSON-LD...")
        
        pattern = r'<script type="application/ld\+json">(.+?)</script>'
        matches = re.findall(pattern, html, re.DOTALL)
        
        for match in matches:
            try:
                data = json.loads(match.strip())
                if isinstance(data, dict):
                    if 'name' in data:
                        self.result['jsonld_title'] = data['name']
                    if 'description' in data:
                        self.result['jsonld_desc'] = data['description']
                    if 'author' in data:
                        self.result['jsonld_author'] = str(data['author'])
            except:
                continue
    
    def parse_inline(self, html):
        """从页面文本中提取"""
        print("   尝试内联数据...")
        
        # 尝试找到作者名
        author_patterns = [
            r'"nickname":"([^"]+)"',
            r'"author_name":"([^"]+)"',
            r'<span[^>]*class="[^"]*author[^"]*"[^>]*>([^<]+)</span>',
        ]
        
        for pattern in author_patterns:
            match = re.search(pattern, html)
            if match:
                val = match.group(1).strip()
                if val and len(val) < 50:
                    self.result['inline_author'] = val
                    break
        
        # 尝试找到描述
        desc_patterns = [
            r'"desc":"([^"]{10,200})"',
            r'<div[^>]*class="[^"]*desc[^"]*"[^>]*>([^<]{10,200})</div>',
        ]
        
        for pattern in desc_patterns:
            match = re.search(pattern, html)
            if match:
                val = match.group(1).strip()
                if val and len(val) > 5:
                    self.result['inline_desc'] = val
                    break
    
    def extract(self, input_text):
        """主函数"""
        url = self.extract_url(input_text)
        if not url:
            print("❌ 无法提取抖音链接")
            return
        
        print(f"🔍 解析链接: {url}")
        print("")
        
        # 获取重定向信息
        print("📡 获取重定向...")
        try:
            req = urllib.request.Request(url, headers=self.headers, method='HEAD')
            with urllib.request.urlopen(req) as resp:
                real_url = resp.geturl()
                self.result['real_url'] = real_url
                
                # 提取视频ID
                video_id = re.search(r'video/(\d+)', real_url)
                if video_id:
                    self.result['video_id'] = video_id.group(1)
        except Exception as e:
            print(f"   ⚠️  重定向获取失败: {e}")
            self.result['url'] = url
        
        print("")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print("📌 提取结果")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        
        # 显示基础信息
        if 'video_id' in self.result:
            print(f"🆔 视频ID: {self.result['video_id']}")
        
        if 'real_url' in self.result:
            print(f"📍 真实地址: {self.result['real_url'][:80]}...")
        
        # 下载并解析页面
        print("")
        print("📥 下载页面并解析...")
        html = self.fetch(url)
        
        if html:
            print("")
            print("🔎 尝试多种解析方法...")
            print("")
            
            # 尝试各种方法
            methods = [
                ('Meta 标签', self.parse_meta),
                ('SSR 数据', self.parse_ssr),
                ('JSON-LD', self.parse_json_ld),
                ('内联数据', self.parse_inline),
            ]
            
            for name, method in methods:
                print(f"📄 {name}:")
                try:
                    method(html)
                except Exception as e:
                    print(f"   错误: {e}")
        
        # 显示所有结果
        self.display()
    
    def display(self):
        """显示结果"""
        print("")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print("📊 提取到的信息")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        
        has_data = False
        
        # 优先显示字段
        priority_fields = [
            ('title', '📝 标题'),
            ('meta_title', '📌 分享标题'),
            ('desc', '📄 描述'),
            ('meta_desc', '📄 分享描述'),
            ('nickname', '👤 作者'),
            ('meta_author', '👤 分享作者'),
            ('digg_count', '❤️  点赞'),
            ('comment_count', '💬 评论'),
            ('share_count', '↗️  分享'),
            ('create_time', '📅 发布时间'),
            ('duration', '⏱️  时长'),
        ]
        
        for key, label in priority_fields:
            if key in self.result:
                val = self.result[key]
                if val and val not in ['null', '']:
                    print(f"{label}: {val}")
                    has_data = True
        
        # 图片
        if 'meta_image' in self.result:
            print("")
            print("🖼️  封面:")
            print(f"   {self.result['meta_image']}")
            has_data = True
        
        if not has_data:
            print("⚠️  未能提取到额外信息")
            print("")
            print("可能原因:")
            print("   • 抖音页面被严重混淆")
            print("   • 需要登录才能查看")
            print("   • 反爬机制阻止了访问")
        
        print("")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print("")
        print("💡 建议:")
        print("   1. 访问 https://douyin.wtf 在线解析")
        print("   2. 安装 yt-dlp: pip install yt-dlp")
        print("   3. 使用浏览器开发者工具查看页面源码")
        print("")
        print("✅ 完成")


def main():
    if len(sys.argv) < 2:
        print("抖音视频信息提取工具 - 终极版")
        print("")
        print("用法: python3 extract-plus.py '<链接或分享文本>'")
        print("")
        print("示例:")
        print("  python3 extract-plus.py 'https://v.douyin.com/PE-eUSHiuug/'")
        print("")
        sys.exit(0)
    
    DouyinParser().extract(sys.argv[1])


if __name__ == '__main__':
    main()
