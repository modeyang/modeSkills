# 抖音视频下载 + Whisper 本地转写工具

import sys
import os
import subprocess
import tempfile
import json

# 抖音视频链接
DOUYIN_VIDEO_URL = "https://aweme.snssdk.com/aweme/v1/play/?video_id=v0300fg10000d61h9k7og65uan6gl45g&ratio=720p&line=0"

def download_video(url, output_path):
    """使用 ffmpeg 下载视频"""
    print(f"📥 正在下载视频...")
    print(f"   URL: {url[:80]}...")
    
    cmd = [
        "ffmpeg", "-y",
        "-headers", "User-Agent: Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15",
        "-i", url,
        "-c", "copy",
        "-bsf:a", "aac_adtstoasc",
        output_path
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True)
    
    if result.returncode != 0:
        print(f"❌ 下载失败: {result.stderr}")
        return False
    
    # 检查文件大小
    size = os.path.getsize(output_path)
    print(f"✅ 下载完成: {output_path} ({size / 1024 / 1024:.2f} MB)")
    return True

def transcribe_with_whisper(video_path, output_dir):
    """使用 Whisper 转写视频"""
    print(f"\n🎙️  正在使用 Whisper 转写视频...")
    print(f"   视频: {video_path}")
    print(f"   这可能需要几分钟，取决于视频长度...")
    
    # 使用 uv run 运行 whisper
    cmd = [
        "uv", "run", "--with", "openai-whisper",
        "whisper", video_path,
        "--model", "medium",
        "--language", "Chinese",
        "--output_dir", output_dir,
        "--output_format", "txt"
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True)
    
    if result.returncode != 0:
        print(f"❌ 转写失败: {result.stderr}")
        return None
    
    print(result.stdout)
    
    # 找到生成的 txt 文件
    base_name = os.path.splitext(os.path.basename(video_path))[0]
    txt_file = os.path.join(output_dir, f"{base_name}.txt")
    
    if os.path.exists(txt_file):
        with open(txt_file, 'r', encoding='utf-8') as f:
            text = f.read()
        return text
    
    return None

def main():
    # 创建临时目录
    with tempfile.TemporaryDirectory() as tmpdir:
        video_path = os.path.join(tmpdir, "video.mp4")
        
        # 下载视频
        if not download_video(DOUYIN_VIDEO_URL, video_path):
            print("❌ 视频下载失败")
            sys.exit(1)
        
        # 转写视频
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
