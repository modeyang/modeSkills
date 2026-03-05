#!/usr/bin/env python3
"""
抖音视频语音转写工具 - 使用阿里云 DashScope API
"""

import sys
import os
import subprocess
import tempfile
import json
import time

# 添加项目路径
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

def extract_audio(video_path, audio_path):
    """提取音频"""
    print(f"🎵 正在提取音频...")
    
    cmd = [
        "ffmpeg", "-y",
        "-i", video_path,
        "-vn",  # 无视频
        "-acodec", "pcm_s16le",  # PCM 16位
        "-ar", "16000",  # 16kHz
        "-ac", "1",  # 单声道
        audio_path
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True)
    
    if result.returncode != 0:
        print(f"❌ 音频提取失败: {result.stderr}")
        return False
    
    size = os.path.getsize(audio_path)
    print(f"✅ 音频提取完成: {audio_path} ({size / 1024:.2f} KB)")
    return True

def transcribe_with_dashscope(audio_path):
    """使用阿里云 DashScope 转写"""
    import dashscope
    from http import HTTPStatus
    
    api_key = os.environ.get('DASHSCOPE_API_KEY', 'sk-4f186c2918f04402aac4eac0f8fcc813')
    dashscope.api_key = api_key
    
    print(f"🎙️  正在使用 DashScope 转写...")
    print(f"   API Key: {api_key[:10]}...")
    
    try:
        # 使用文件路径调用
        from dashscope.audio.asr import Recognition
        
        recognition = Recognition(
            model="paraformer-v2",
            format="wav",
            sample_rate=16000,
            callback=None
        )
        
        result = recognition.call(audio_path)
        
        if result.status_code == HTTPStatus.OK:
            text = result.output.get('text', '')
            return text
        else:
            print(f"❌ 转写失败: {result.message}")
            return None
            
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
        audio_path = os.path.join(tmpdir, "audio.wav")
        
        # 下载视频
        if not download_video(video_url, video_path):
            print("❌ 视频下载失败")
            sys.exit(1)
        
        # 提取音频
        if not extract_audio(video_path, audio_path):
            print("❌ 音频提取失败")
            sys.exit(1)
        
        # 转写
        text = transcribe_with_dashscope(audio_path)
        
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
