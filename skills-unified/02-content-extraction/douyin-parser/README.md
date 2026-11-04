# Wanyi Watermark CLI

基于 [wanyi-watermark](https://github.com/Ryan7t/wanyi-watermark) 的抖音/小红书视频解析与转写命令行工具。当前仓库同时包含一个 Douyin 专用 skill：`douyin-parse-transcribe`。

## 功能

- ✅ 抖音图文作品图片提取（无需转写密钥）
- ✅ 小红书图文/视频提取
- ✅ 通用网页视频兜底解析
- ✅ 抖音视频文本转写（语音转文字）

## 安装

```bash
uv sync
```

如果你希望统一管理依赖，而不是手动使用项目内 `.venv`，推荐两种方式：

```bash
# 项目内直接运行，交给 uv 管理环境
uv run --env-file .env douyin-skill --input "<douyin-link>" --mode auto

# 或全局安装为共享工具
uv tool install --editable .
uv tool update-shell
douyin-skill --input "<douyin-link>" --mode auto
```

## 使用

### 解析抖音视频或图文

```bash
uv run --env-file .env douyin-skill --input "https://v.douyin.com/PE-eUSHiuug/" --mode parse
```

图文作品返回 `type=image`、`images` 和 `image_count`；部分图片链接不可用时附带 `image_warning`。

### 提取小红书内容

```bash
uv run video-parser parse xhs "https://www.xiaohongshu.com/discovery/item/..."
```

### 通用兜底解析

```bash
uv run video-parser parse generic "https://example.com/share/..."
```

### 视频文本转写

```bash
export DASHSCOPE_API_KEY="your-api-key-here"
uv run --env-file .env douyin-skill --input "https://v.douyin.com/PE-eUSHiuug/" --mode transcribe
```

### 解析 + 转写

```bash
uv run --env-file .env douyin-skill --input "https://v.douyin.com/PE-eUSHiuug/" --mode auto
```

### JSON 输出

```bash
uv run --env-file .env douyin-skill --input "https://v.douyin.com/PE-eUSHiuug/" --mode auto
```

Douyin 结果中的主要字段包括：

- `status`
- `type`
- `platform`
- `video_id`
- `title`
- `caption`
- `url`
- `author_nickname`
- `author_uid`
- `author_sec_uid`
- `create_time`
- `create_time_iso`
- `text`
- `transcribe_status`

## 环境变量

| 变量 | 说明 | 必需 |
|------|------|------|
| `DASHSCOPE_API_KEY` | 阿里云百炼 API 密钥 | 仅文本转写 |

## 文件结构

```
wanyi-watermark/
├── video_parser/                 # CLI 包
│   ├── cli.py                    # 命令行入口
│   ├── core.py                   # 解析/转写核心逻辑
│   ├── douyin_processor.py       # 抖音处理器
│   ├── xiaohongshu_processor.py  # 小红书处理器
│   └── generic_extractor.py      # 通用兜底解析
├── backup/                       # 历史脚本归档
└── README.md                     # 本文档
```

## 技术说明

### 解析原理

1. 从分享链接中提取短链接
2. 访问短链接获取重定向后的真实 URL
3. 从真实 URL 中提取视频/笔记 ID
4. 访问详情页面并解析页面数据
5. 提取无水印视频链接、作者信息和发布时间
6. 输出无水印视频或图片链接

### 去水印原理

抖音视频链接中的 `playwm` 替换为 `play` 即可获得无水印版本：
- 有水印：`.../playwm/...`
- 无水印：`.../play/...`

## 许可证

Apache License 2.0
