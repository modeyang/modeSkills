#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
抖音视频语音识别 - 使用阿里百炼 ASR
"""

import json
import requests
import time
from pathlib import Path

# 阿里百炼 API Key（来自 ~/.openclaw/openclaw.json）
DASHSCOPE_API_KEY = "sk-sp-fda49afebe514b3b8148451fcfb3f053"


def transcribe_video(video_url):
    """使用阿里百炼 ASR 进行语音识别"""
    
    print(f"🎤 开始语音识别...")
    print(f"   视频 URL: {video_url[:80]}...")
    
    # 阿里百炼 Paraformer ASR API
    url = "https://dashscope.aliyuncs.com/api/v1/services/audio/asr/transcription"
    
    headers = {
        "Authorization": f"Bearer {DASHSCOPE_API_KEY}",
        "Content-Type": "application/json",
        "X-DashScope-Async": "enable"
    }
    
    payload = {
        "model": "paraformer-v2",
        "input": {
            "file_url": video_url
        }
    }
    
    try:
        # 提交异步任务
        print("   提交任务...")
        response = requests.post(url, headers=headers, json=payload, timeout=30)
        result = response.json()
        
        print(f"   响应状态码：{response.status_code}")
        
        if response.status_code == 200:
            task_id = result.get('output', {}).get('task_id', '')
            print(f"   ✅ 任务提交成功：{task_id}")
            
            # 轮询任务状态
            return poll_task(task_id)
        else:
            print(f"   ❌ 提交失败：{result}")
            return None
            
    except Exception as e:
        print(f"   ❌ 异常：{e}")
        return None


def poll_task(task_id, max_attempts=30):
    """轮询 ASR 任务结果"""
    check_url = f"https://dashscope.aliyuncs.com/api/v1/tasks/{task_id}"
    
    headers = {
        "Authorization": f"Bearer {DASHSCOPE_API_KEY}",
    }
    
    print(f"   轮询任务状态...")
    
    for i in range(max_attempts):
        try:
            response = requests.get(check_url, headers=headers, timeout=10)
            result = response.json()
            
            status = result.get('output', {}).get('status', '')
            
            if status == 'SUCCEEDED':
                # 提取转录文本
                transcript = result.get('output', {}).get('transcription', {}).get('transcription', '')
                print(f"   ✅ 识别完成")
                return transcript
            elif status in ['FAILED', 'UNKNOWN']:
                print(f"   ❌ 识别失败：{status}")
                return None
            else:
                # PENDING 或 RUNNING
                print(f"   ⏳ 进行中... ({i+1}/{max_attempts})")
                time.sleep(2)
                
        except Exception as e:
            print(f"   ❌ 轮询失败：{e}")
            time.sleep(2)
    
    print(f"   ⏱️  超时")
    return None


if __name__ == "__main__":
    # 测试视频 URL（需要替换为实际的视频音频 URL）
    test_url = "https://dashscope.oss-cn-beijing.aliyuncs.com/samples/audio/paraformer/hello_world.wav"
    
    print("=" * 60)
    print("阿里百炼 ASR 语音识别测试")
    print("=" * 60)
    print()
    
    result = transcribe_video(test_url)
    
    print()
    print("=" * 60)
    print("识别结果:")
    print("=" * 60)
    if result:
        print(result)
    else:
        print("❌ 无法获取识别结果")
