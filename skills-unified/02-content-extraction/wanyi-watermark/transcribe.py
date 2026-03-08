#!/usr/bin/env python3
# 视频语音转写工具 - 使用阿里云百炼 API

import sys
import os
import json
import time
from http import HTTPStatus

# 设置环境
os.chdir('/root/clawd/skills/wanyi-watermark')
os.environ['PATH'] = '/root/clawd/skills/wanyi-watermark/.venv/bin:' + os.environ.get('PATH', '')

# 添加项目路径
sys.path.insert(0, '/root/clawd/skills/wanyi-watermark')

def transcribe_video(video_url):
    """转写视频语音"""
    import dashscope
    from urllib import request as urlrequest
    
    api_key = os.environ.get('DASHSCOPE_API_KEY')
    if not api_key:
        print("❌ 错误: 未设置 DASHSCOPE_API_KEY 环境变量")
        print("   请设置阿里云百炼 API 密钥")
        return None
    
    dashscope.api_key = api_key
    model = "paraformer-v2"
    
    print("🎙️  正在提交转写任务...")
    print(f"   视频: {video_url[:80]}...")
    
    try:
        # 发起异步转录任务
        task_response = dashscope.audio.asr.Transcription.async_call(
            model=model,
            file_urls=[video_url],
            language_hints=['zh', 'en']
        )
        
        print(f"   任务已提交，ID: {task_response.output.task_id}")
        print("⏳ 等待转写完成（可能需要 10-60 秒）...")
        
        # 等待转录完成
        transcription_response = dashscope.audio.asr.Transcription.wait(
            task=task_response.output.task_id
        )
        
        if transcription_response.status_code == HTTPStatus.OK:
            print("✅ 转写完成!")
            print("")
            
            # 获取转录结果
            full_text = []
            for transcription in transcription_response.output.get('results', []):
                url = transcription.get('transcription_url', '')
                if url:
                    try:
                        result = json.loads(urlrequest.urlopen(url).read().decode('utf8'))
                        
                        # 提取文本内容
                        if 'transcripts' in result and len(result['transcripts']) > 0:
                            text = result['transcripts'][0].get('text', '')
                            if text:
                                full_text.append(text)
                        
                        # 也尝试提取详细的句子级别结果
                        if 'sentences' in result:
                            for sent in result['sentences']:
                                if 'text' in sent:
                                    sent_text = sent['text'].strip()
                                    if sent_text and sent_text not in full_text:
                                        full_text.append(sent_text)
                                        
                    except Exception as e:
                        print(f"   ⚠️  解析结果时出错: {e}")
                        continue
            
            if full_text:
                return '\n'.join(full_text)
            else:
                return "未识别到文本内容"
        else:
            print(f"❌ 转写失败: {transcription_response.output.message}")
            return None
            
    except Exception as e:
        print(f"❌ 转写出错: {e}")
        import traceback
        traceback.print_exc()
        return None


def main():
    if len(sys.argv) < 2:
        print("视频语音转写工具")
        print("")
        print("用法:")
        print(f"  python3 {sys.argv[0]} '<视频URL>'")
        print(f"  python3 {sys.argv[0]} '<抖音分享链接>'")
        print("")
        print("示例:")
        print(f"  python3 {sys.argv[0]} 'https://aweme.snssdk.com/aweme/v1/play/...'")
        print(f"  python3 {sys.argv[0]} 'https://v.douyin.com/xxx/'")
        print("")
        sys.exit(0)
    
    input_url = sys.argv[1]
    
    # 如果是抖音分享链接，先提取视频URL
    if 'douyin.com' in input_url or 'iesdouyin.com' in input_url:
        print("🔍 检测到抖音链接，先提取视频信息...")
        print("")
        
        from douyin_mcp_server.douyin_processor import DouyinProcessor
        
        processor = DouyinProcessor("")
        try:
            video_info = processor.parse_share_url(input_url)
            video_url = video_info['url']
            print(f"✅ 视频标题: {video_info['title']}")
            print("")
        except Exception as e:
            print(f"❌ 提取视频信息失败: {e}")
            sys.exit(1)
    else:
        video_url = input_url
    
    # 开始转写
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print("🎙️  语音转写")
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    
    result = transcribe_video(video_url)
    
    if result:
        print(result)
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print("")
        print("✅ 转写完成")
        
        # 保存到文件
        output_file = f"/tmp/transcription_{int(time.time())}.txt"
        with open(output_file, 'w', encoding='utf-8') as f:
            f.write(result)
        print(f"💾 结果已保存到: {output_file}")
    else:
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print("")
        print("❌ 转写失败")


if __name__ == '__main__':
    main()
