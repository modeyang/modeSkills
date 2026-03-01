# Wanyi Watermark MCP 服务

基于 [wanyi-watermark](https://github.com/Ryan7t/wanyi-watermark) 的抖音/小红书视频提取工具

## 功能

- ✅ 抖音无水印视频提取
- ✅ 小红书图文/视频提取
- ✅ 视频文本转写（语音转文字）
- ✅ 自动识别内容类型

## 安装

```bash
cd /root/clawd/skills/wanyi-watermark
source .venv/bin/activate
```

## 使用

### 提取抖音视频

```bash
python3 extract.py douyin "https://v.douyin.com/PE-eUSHiuug/"
```

**输出：**
```
🔍 正在解析抖音链接...
   https://v.douyin.com/PE-eUSHiuug/...

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📌 视频信息
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🆔 视频ID: 7602945321479556388
📝 标题: 2026.02.04  SpaceX 审厂  太空光伏 #财经#股票...

🎬 无水印视频链接:
   https://aweme.snssdk.com/aweme/v1/play/?video_id=...
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

✅ 解析完成
```

### 提取小红书内容

```bash
python3 extract.py xhs "https://www.xiaohongshu.com/discovery/item/..."
```

### 视频文本转写

```bash
python3 extract.py douyin "https://v.douyin.com/PE-eUSHiuug/" --transcribe
```

**注意：** 文本转写需要配置 `DASHSCOPE_API_KEY`

## 环境变量

| 变量 | 说明 | 必需 |
|------|------|------|
| `DASHSCOPE_API_KEY` | 阿里云百炼 API 密钥 | 仅文本转写 |

## 文件结构

```
wanyi-watermark/
├── extract.py              # 主脚本
├── wanyi-extract.sh        # Bash 包装器
├── douyin_mcp_server/      # MCP 服务代码
│   ├── douyin_processor.py # 抖音处理器
│   └── xiaohongshu_processor.py # 小红书处理器
├── .venv/                  # Python 虚拟环境
└── README.md               # 本文档
```

## 技术说明

### 解析原理

1. 从分享链接中提取短链接
2. 访问短链接获取重定向后的真实 URL
3. 从真实 URL 中提取视频/笔记 ID
4. 访问详情页面获取 `_ROUTER_DATA` 数据
5. 解析 JSON 数据获取无水印视频链接

### 去水印原理

抖音视频链接中的 `playwm` 替换为 `play` 即可获得无水印版本：
- 有水印：`.../playwm/...`
- 无水印：`.../play/...`

## 许可证

Apache License 2.0
