#!/usr/bin/env python3
# 抖音视频信息提取 - yt-dlp 自动版
# 自动下载并使用 yt-dlp，无需手动安装

import sys
import os
import re
import json
import subprocess
import urllib.request
import stat

class DouyinExtractorYTDL:
    def __init__(self):
        self.ytdlp_path = os.path.expanduser('~/.local/bin/yt-dlp')
        self.ytdlp_url = 'https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp'
        
    def ensure_ytdlp(self):
        """确保 yt-dlp 可用"""
        # 检查系统是否已有 yt-dlp
        try:
            result = subprocess.run(['yt-dlp', '--version'], 
                                  capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                print(f"✅ 使用系统 yt-dlp: {result.stdout.strip()}")
                return 'yt-dlp'
        except:
            pass
        
        # 检查本地是否已下载
        if os.path.exists(self.ytdlp_path):
            try:
                result = subprocess.run([self.ytdlp_path, '--version'],
                                      capture_output=True, text=True, timeout=5)
                if result.returncode == 0:
                    print(f"✅ 使用本地 yt-dlp: {result.stdout.strip()}")
                    return self.ytdlp_path
            except:
                pass
        
        # 自动下载
        print("📥 正在下载 yt-dlp...")
        return self.download_ytdlp()
    
    def download_ytdlp(self):
        """下载 yt-dlp"""
        try:
            # 创建目录
            os.makedirs(os.path.dirname(self.ytdlp_path), exist_ok=True)
            
            # 尝试多个镜像源
            mirrors = [
                'https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp',
                'https://ghproxy.com/https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp',
                'https://github.moeyy.xyz/https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp',
            ]
            
            for url in mirrors:
                try:
                    print(f"   尝试: {url[:50]}...")
                    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
                    with urllib.request.urlopen(req, timeout=30) as resp:
                        with open(self.ytdlp_path, 'wb') as f:
                            f.write(resp.read())
                        
                        # 添加执行权限
                        os.chmod(self.ytdlp_path, stat.S_IRWXU)
                        
                        # 验证
                        result = subprocess.run([self.ytdlp_path, '--version'],
                                              capture_output=True, text=True, timeout=5)
                        if result.returncode == 0:
                            print(f"✅ yt-dlp 下载成功: {result.stdout.strip()}")
                            return self.ytdlp_path
                        break
                except Exception as e:
                    print(f"   ⚠️  失败: {e}")
                    continue
            
            print("❌ 无法下载 yt-dlp")
            return None
            
        except Exception as e:
            print(f"❌ 下载失败: {e}")
            return None
    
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
    
    def extract(self, input_text):
        """主函数"""
        url = self.extract_url(input_text)
        if not url:
            print("❌ 无法提取抖音链接")
            return
        
        print(f"🔍 解析链接: {url}")
        print("")
        
        # 确保 yt-dlp 可用
        ytdlp = self.ensure_ytdlp()
        if not ytdlp:
            print("")
            print("💡 备用方案:")
            print("   1. 手动安装: pip install yt-dlp")
            print("   2. 访问: https://douyin.wtf")
            print("   3. 使用 ./extract.sh 提取基础信息")
            return
        
        print("")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print("📌 视频信息")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        
        try:
            # 调用 yt-dlp 提取信息
            result = subprocess.run(
                [ytdlp, '--dump-json', '--no-download', url],
                capture_output=True,
                text=True,
                timeout=60
            )
            
            if result.returncode != 0:
                print(f"⚠️  yt-dlp 错误: {result.stderr}")
                return
            
            # 解析 JSON
            data = json.loads(result.stdout)
            
            # 显示结果
            self.display(data)
            
        except subprocess.TimeoutExpired:
            print("⚠️  请求超时，抖音反爬机制可能阻止了访问")
        except Exception as e:
            print(f"⚠️  解析失败: {e}")
    
    def display(self, data):
        """显示结果"""
        # 标题
        title = data.get('title', '')
        if title:
            print(f"📝 标题: {title}")
        
        # 描述
        desc = data.get('description', '')
        if desc and desc != title:
            print(f"📄 描述: {desc[:200]}{'...' if len(desc) > 200 else ''}")
        
        # 作者
        uploader = data.get('uploader', '')
        if uploader:
            print(f"👤 作者: {uploader}")
        
        # 数据
        like = data.get('like_count', 0)
        if like:
            print(f"❤️  点赞: {like}")
        
        comment = data.get('comment_count', 0)
        if comment:
            print(f"💬 评论: {comment}")
        
        repost = data.get('repost_count', 0)
        if repost:
            print(f"↗️  分享: {repost}")
        
        # 时长
        duration = data.get('duration', 0)
        if duration:
            mins = int(duration // 60)
            secs = int(duration % 60)
            print(f"⏱️  时长: {mins}:{secs:02d}")
        
        # 视频链接
        video_url = data.get('url', '')
        if video_url:
            print("")
            print("🎬 视频直链:")
            print(f"   {video_url[:100]}...")
        
        # 封面
        thumbnail = data.get('thumbnail', '')
        if thumbnail:
            print("")
            print("🖼️  封面:")
            print(f"   {thumbnail}")
        
        # 下载命令
        print("")
        print("💾 下载命令:")
        print(f"   yt-dlp '{data.get('webpage_url', '')}'")
        
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print("")
        print("✅ 完成")


def main():
    if len(sys.argv) < 2:
        print("抖音视频信息提取工具 - yt-dlp 自动版")
        print("")
        print("用法: python3 extract-ytdlp.py '<链接或分享文本>'")
        print("")
        print("特点:")
        print("  ✅ 自动下载 yt-dlp，无需手动安装")
        print("  ✅ 支持从分享文本提取链接")
        print("  ✅ 获取完整视频信息")
        print("")
        print("示例:")
        print("  python3 extract-ytdlp.py 'https://v.douyin.com/PE-eUSHiuug/'")
        print("")
        sys.exit(0)
    
    DouyinExtractorYTDL().extract(sys.argv[1])


if __name__ == '__main__':
    main()
