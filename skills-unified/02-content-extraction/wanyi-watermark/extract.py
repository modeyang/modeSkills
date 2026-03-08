#!/usr/bin/env python3
# wanyi-watermark 包装器 - 简化版

import sys
import os
import json
from pathlib import Path

# 设置环境
os.chdir('/root/clawd/skills/wanyi-watermark')
os.environ['PATH'] = '/root/clawd/skills/wanyi-watermark/.venv/bin:' + os.environ.get('PATH', '')

# 从 .env 文件加载环境变量
def load_env_file():
    env_path = Path('/root/clawd/skills/wanyi-watermark/.env')
    if env_path.exists():
        with open(env_path, 'r') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    key, value = line.split('=', 1)
                    os.environ.setdefault(key, value)

load_env_file()

# 添加项目路径
sys.path.insert(0, '/root/clawd/skills/wanyi-watermark')

def extract_douyin(url):
    """提取抖音视频"""
    from douyin_mcp_server.douyin_processor import DouyinProcessor
    
    print(f"🔍 正在解析抖音链接...")
    print(f"   {url[:60]}...")
    print("")
    
    processor = DouyinProcessor("")  # 解析链接无需 API 密钥
    data = processor.parse_share_url(url)
    
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print("📌 视频信息")
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    
    print(f"🆔 视频ID: {data['video_id']}")
    print(f"📝 标题: {data['title']}")
    
    if data['caption'] != data['title']:
        print(f"📄 描述: {data['caption'][:200]}{'...' if len(data['caption']) > 200 else ''}")
    
    print("")
    print("🎬 无水印视频链接:")
    print(f"   {data['url']}")
    
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print("")
    print("✅ 解析完成")
    
    return data

def extract_xhs(url):
    """提取小红书内容"""
    from douyin_mcp_server.xiaohongshu_processor import XHSProcessor
    
    print(f"🔍 正在解析小红书链接...")
    print(f"   {url[:60]}...")
    print("")
    
    processor = XHSProcessor("")
    data = processor.parse_share_url(url)
    
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print("📌 内容信息")
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    
    if 'title' in data:
        print(f"📝 标题: {data['title']}")
    
    if 'desc' in data:
        print(f"📄 描述: {data['desc'][:200]}{'...' if len(data['desc']) > 200 else ''}")
    
    if 'images' in data:
        print("")
        print(f"🖼️  图片列表 ({len(data['images'])} 张):")
        for i, img in enumerate(data['images'][:3], 1):
            print(f"   {i}. {img['url'][:80]}...")
        if len(data['images']) > 3:
            print(f"   ... 还有 {len(data['images']) - 3} 张")
    
    if 'url' in data:
        print("")
        print("🎬 视频链接:")
        print(f"   {data['url']}")
    
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print("")
    print("✅ 解析完成")
    
    return data

def transcribe_douyin(url):
    """抖音视频文本转写"""
    from douyin_mcp_server.douyin_processor import DouyinProcessor
    
    print(f"🎙️  正在提取视频语音文本...")
    print(f"   这需要一些时间，请耐心等待...")
    print("")
    
    api_key = os.environ.get('DASHSCOPE_API_KEY')
    if not api_key:
        print("❌ 错误: 未设置 DASHSCOPE_API_KEY 环境变量")
        print("   请设置阿里云百炼 API 密钥")
        return
    
    try:
        processor = DouyinProcessor(api_key)
        
        # 先获取视频信息
        video_info = processor.parse_share_url(url)
        video_url = video_info['url']
        
        print(f"📥 视频链接: {video_url[:80]}...")
        print("📝 开始转写...")
        
        text = processor.extract_text_from_video_url(video_url)
        
        print("")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print("📝 转写结果")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print(text)
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        
    except Exception as e:
        print(f"⚠️  转写失败: {e}")

def main():
    if len(sys.argv) < 3:
        print("wanyi-watermark 视频提取工具")
        print("")
        print("用法:")
        print(f"  python3 {sys.argv[0]} <平台> '<链接>'")
        print(f"  python3 {sys.argv[0]} <平台> '<链接>' --transcribe")
        print("")
        print("平台:")
        print("  douyin, dy     抖音")
        print("  xhs            小红书")
        print("")
        print("示例:")
        print(f"  python3 {sys.argv[0]} douyin 'https://v.douyin.com/PE-eUSHiuug/'")
        print(f"  python3 {sys.argv[0]} douyin 'https://v.douyin.com/PE-eUSHiuug/' --transcribe")
        print("")
        sys.exit(0)
    
    platform = sys.argv[1].lower()
    url = sys.argv[2]
    transcribe = '--transcribe' in sys.argv or '-t' in sys.argv
    
    try:
        if platform in ['douyin', 'dy', '抖音']:
            data = extract_douyin(url)
            
            if transcribe:
                print("")
                transcribe_douyin(url)
                
        elif platform in ['xhs', 'xiaohongshu', '小红书']:
            extract_xhs(url)
        else:
            print(f"❌ 未知平台: {platform}")
            print("支持的平台: douyin, xhs")
            sys.exit(1)
            
    except Exception as e:
        print(f"❌ 解析失败: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == '__main__':
    main()
