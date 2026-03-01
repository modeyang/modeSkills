# 抖音视频口播文案提取 - 完整解决方案

## 当前状态

✅ **视频信息提取** - 可用（标题、描述、无水印链接）  
⚠️ **语音转写** - 需要有效的阿里云百炼 API Key

## 提取流程

### 1. 基础信息提取（可用）

```bash
cd /root/clawd/skills/wanyi-watermark
source .venv/bin/activate
python3 extract.py douyin "https://v.douyin.com/xxx/"
```

**输出：**
- 🆔 视频ID
- 📝 标题
- 📄 描述
- 🎬 无水印视频链接

### 2. 口播文案提取（需配置）

#### 方法A: 使用 wanyi-watermark（推荐）

```bash
# 设置 API Key
export DASHSCOPE_API_KEY="your-api-key-here"

# 提取视频 + 转写
python3 extract.py douyin "https://v.douyin.com/xxx/" --transcribe

# 或完整提取
./extract-full.sh "https://v.douyin.com/xxx/"
```

#### 方法B: 使用在线转写服务

1. **讯飞听见** (https://www.iflyrec.com)
   - 上传视频或粘贴视频链接
   - 自动识别语音并转写
   - 支持导出文本

2. **网易见外** (https://sight.youdao.com)
   - 免费使用
   - 支持视频转写

3. **剪映** / **CapCut**
   - 导入视频
   - 使用"识别字幕"功能
   - 导出字幕文本

#### 方法C: 本地 Whisper 转写

```bash
# 安装 whisper
pip install openai-whisper

# 下载视频
yt-dlp "https://v.douyin.com/xxx/" -o video.mp4

# 转写
whisper video.mp4 --model medium --language Chinese

# 输出: video.txt (口播文案)
```

## 获取阿里云百炼 API Key

1. 访问 https://help.aliyun.com/zh/model-studio/get-api-key
2. 登录阿里云账号
3. 进入"模型广场" → "语音合成与识别"
4. 创建 API Key
5. 复制 Key 并设置环境变量：
   ```bash
   export DASHSCOPE_API_KEY="sk-xxxx"
   ```

## 费用说明

阿里云百炼语音转写：
- 新用户有免费额度
- 超出后按使用量计费
- 具体价格: https://www.aliyun.com/price/product#/nls/detail

## 故障排查

### 转写失败的可能原因

| 问题 | 原因 | 解决方案 |
|------|------|----------|
| API Key 无效 | Key 错误或过期 | 重新获取有效 Key |
| 额度不足 | 免费额度用完 | 充值或更换账号 |
| 视频无法访问 | 链接过期 | 重新提取视频链接 |
| 网络问题 | 连接阿里云失败 | 检查网络或稍后重试 |

### 检查 API Key 是否有效

```bash
curl -X POST https://dashscope.aliyuncs.com/api/v1/services/audio/asr/transcription \
  -H "Authorization: Bearer $DASHSCOPE_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "paraformer-v2",
    "input": {
      "file_urls": ["https://example.com/test.mp3"]
    }
  }'
```

## 推荐方案

### 方案1: 完整自动化（需有效 API Key）

```bash
./extract-full.sh "https://v.douyin.com/xxx/"
```

### 方案2: 分步处理（推荐）

```bash
# 步骤1: 提取视频信息
python3 extract.py douyin "https://v.douyin.com/xxx/"

# 步骤2: 复制无水印链接
# 步骤3: 使用剪映/讯飞等工具转写
```

### 方案3: 在线工具（最简单）

1. 使用 https://douyin.wtf 提取无水印视频
2. 下载视频到本地
3. 使用剪映识别字幕
4. 导出字幕文本

## 文件说明

```
wanyi-watermark/
├── extract.py           # 视频信息提取
├── transcribe.py        # 语音转写
├── extract-full.sh      # 完整提取流程
├── TRANSCRIBE.md        # 转写说明文档
└── README.md            # 主文档
```

## 当前配置的 API Key

`DASHSCOPE_API_KEY=sk-4f186c2918f04402aac4eac0f8fcc813`

如果转写失败，请检查此 Key 是否有效。
