#!/usr/bin/env python3
"""
抖音视频语音转写工具 - 使用本地 Whisper (tiny 模型)
"""

import sys
import os
import subprocess
import tempfile

sys.path.insert(0, '/root/clawd/skills/wanyi-watermark')

def download_video(url, output_path):
    """使用 ffmpeg 下载视频"""
    print(f"📥 正在下载视频...")
    
    cmd = [
        "ffmpeg", "-y",
        "-headers", "User-Agent: Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X)",
        "-i", url,
        "-c", "copy",
        "-bsf:a", "aac_adtstoasc",
        output_path
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True)
    
    if result.returncode != 0:
        print(f"❌ 下载失败: {result.stderr}")
        return False
    
    size = os.path.getsize(output_path)
    print(f"✅ 下载完成: {output_path} ({size / 1024 / 1024:.2f} MB)")
    return True

def transcribe_with_whisper(video_path, output_dir):
    """使用 Whisper 转写视频"""
    print(f"\n🎙️  正在使用 Whisper tiny 模型转写...")
    print(f"   视频: {video_path}")
    print(f"   这可能需要 1-2 分钟...")
    
    try:
        import whisper
        
        # 加载 tiny 模型 (约 39MB)
        print("📦 加载 Whisper tiny 模型...")
        model = whisper.load_model("tiny")
        
        print("🎯 开始转写...")
        result = model.transcribe(video_path, language="zh", fp16=False)
        
        text = result.get("text", "").strip()
        return text
        
    except Exception as e:
        print(f"❌ 转写出错: {e}")
        import traceback
        traceback.print_exc()
        return None

def main():
    # 抖音视频链接
    video_url = "https://aweme.snssdk.com/aweme/v1/play/?video_id=v0300fg10000d61h9k7og65uan6gl45g&ratio=720p&line=0"
    
    with tempfile.TemporaryDirectory() as tmpdir:
        video_path = os.path.join(tmpdir, "video.mp4")
        
        # 下载视频
        if not download_video(video_url, video_path):
            print("❌ 视频下载失败")
            sys.exit(1)
        
        # 转写
        text = transcribe_with_whisper(video_path, tmpdir)
        
        if text:
            print("\n" + "="*50)
            print("📝 转写结果")
            print("="*50)
            print(text)
            print("="*50)
            
            # 保存结果
            output_file = "/tmp/douyin_transcription.txt"
            with open(output_file, 'w', encoding='utf-8') as f:
                f.write(text)
            print(f"\n💾 结果已保存到: {output_file}")
        else:
            print("❌ 转写失败")
            sys.exit(1)

if __name__ == "__main__":
    main()
