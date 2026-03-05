# 视频口播文案提取说明

## 当前状态

wanyi-watermark 项目支持视频语音转写功能，但需要有效的阿里云百炼 API Key。

## 提取口播文案的方法

### 方法1: 使用 wanyi-watermark（推荐）

```bash
cd /root/clawd/skills/wanyi-watermark
source .venv/bin/activate

# 先提取视频信息
python3 extract.py douyin "https://v.douyin.com/xxx/"

# 然后使用转写功能
python3 extract.py douyin "https://v.douyin.com/xxx/" --transcribe
```

### 方法2: 使用阿里云百炼 API 直接转写

```bash
export DASHSCOPE_API_KEY="your-api-key-here"
python3 transcribe.py "https://aweme.snssdk.com/aweme/v1/play/?video_id=..."
```

## 获取阿里云百炼 API Key

1. 访问 https://help.aliyun.com/zh/model-studio/get-api-key
2. 登录阿里云账号
3. 创建 API Key
4. 将 Key 设置到环境变量：
   ```bash
   export DASHSCOPE_API_KEY="sk-xxxx"
   ```

## 当前配置

当前配置的 API Key: `sk-4f186c2918f04402aac4eac0f8fcc813`

**注意**: 如果转写失败，可能是：
- API Key 已过期
- API Key 额度已用完
- 网络连接问题
- 视频链接无法访问

## 替代方案

### 方案1: 使用在线转写服务

- 讯飞听见: https://www.iflyrec.com
- 网易见外: https://sight.youdao.com
- 阿里云智能语音: https://www.aliyun.com/product/nls

### 方案2: 本地转写

使用 Whisper 模型本地转写：

```bash
# 安装 whisper
pip install openai-whisper

# 下载视频后转写
whisper video.mp4 --model medium --language Chinese
```

### 方案3: 使用其他 MCP 服务

一些支持语音转写的 MCP 服务：
- 讯飞语音识别 API
- 百度语音识别 API
- 腾讯云语音识别 API

## 技术说明

### 转写流程

1. 提取无水印视频链接
2. 提交视频 URL 到阿里云百炼 API
3. 等待异步转写完成（10-60秒）
4. 获取转写结果

### 费用

阿里云百炼语音转写按使用量计费，具体价格请参考：
https://www.aliyun.com/price/product?spm=5176.8789780.J_5834642020.5.6e3237b6lL8YkR#/nls/detail/speech_recognition

## 故障排查

### 转写失败的可能原因

1. **API Key 无效**
   - 检查 Key 是否正确
   - 检查 Key 是否过期

2. **视频链接无法访问**
   - 抖音链接有时效性
   - 需要重新提取最新链接

3. **网络问题**
   - 检查网络连接
   - 检查是否能访问阿里云 API

4. **视频格式不支持**
   - 确保是有效的视频文件
   - 支持的格式: mp4, mov, avi 等

## 建议

1. **先测试 API Key 是否有效**
2. **确保视频链接可以访问**
3. **长视频可能需要更长时间转写**
4. **建议保存转写结果到文件**
