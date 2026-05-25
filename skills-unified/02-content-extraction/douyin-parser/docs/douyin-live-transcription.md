# 抖音直播实时转写功能开发记录

## 开发目标

为 douyin-parser 项目新增抖音直播间实时语音转写能力，支持：
- 输入直播间 URL，实时提取主播语音内容
- 通过 DashScope WebSocket API 实现流式 ASR
- CLI 命令行直接使用

## 开发计划

### 架构设计

```
抖音直播页面 (live.douyin.com/xxx)
    │
    ▼ HTTP GET → 解析 HTML
提取 m3u8 master playlist URL
    │
    ▼ 解析 master → sub playlist
获取 .ts 音频段列表
    │
    ▼ 后台线程持续轮询
下载 .ts 段 → ffmpeg pipe → 16kHz mono PCM
    │
    ▼ 100ms/帧 速率控制
WebSocket 发送二进制音频帧 (DashScope 旧协议)
    │
    ▼ 接收 result-generated 事件
回调 on_text → CLI 实时输出
```

### 涉及文件

| 文件 | 变更 |
|------|------|
| `video_parser/douyin_live_processor.py` | 新建 - 直播转写处理器 |
| `video_parser/core.py` | 修改 - 添加 `transcribe_douyin_live()` |
| `video_parser/cli.py` | 修改 - 添加 `live` 子命令 |

### 关键技术选型

| 决策点 | 选择 | 原因 |
|--------|------|------|
| WebSocket 协议 | DashScope 旧协议 (`/api-ws/v1/inference`) | OpenAI Realtime 兼容端点所有模型均报 "Model not found" |
| ASR 模型 | `paraformer-realtime-v2` | v1 已不推荐，v2 增强版支持实时标点 |
| 音频采集 | ffmpeg 子进程 + pipe | 自动处理 mpegts → PCM 转码 |
| HTTP 库 | `requests` (trust_env=False) | CDN 会重定向到 livehwc4.com，requests 可正确处理 |
| WebSocket 库 | `websocket.WebSocketApp` | 自动处理 ping/pong 帧，保持连接存活 |

## 开发过程中遇到的问题与修复

### 1. CDN 访问被 Clash TUN 模式拦截

**现象**: `curl`/`requests` 请求 `pull-hls-l26.douyincdn.com` 超时无响应

**原因**: Clash TUN 模式通过 fake-IP (198.18.x.x) 劫持所有 DNS，`douyincdn.com` 域名被代理后无法正常访问

**修复**: 使用 `requests.Session(trust_env=False)` 跟随 CDN 重定向链，最终请求被重定向到 `livehwc4.com` 域名（未被拦截），成功获取数据

### 2. m3u8 Master → Sub Playlist 解析

**现象**: 提取到的 m3u8 URL 是 master playlist，包含 `#EXT-X-STREAM-INF` 指向 sub playlist

**修复**: 添加 `_resolve_m3u8()` 函数，检测 master playlist 并自动解析出 sub playlist URL（CDN 会重定向到不同域名）

### 3. WebSocket 连接立即断开

**现象**: 连接后不到 1 秒就收到 close 帧，0 个音频帧被发送

**原因**: 音频管道启动太慢（ffmpeg 需要时间初始化），服务器等不到数据主动断开

**修复**: 在连接 WebSocket 前先预取第一批 .ts 音频段，确保 WebSocket 就绪后立即有数据可发送

### 4. 音频帧突发导致连接断开

**现象**: 6 秒的音频在不到 1 秒内全部发送，服务器返回 Broken pipe

**原因**: 没有速率控制，所有 PCM 数据一次性发送

**修复**: 添加速率限制 — 每 100ms 发送一个 3200 字节的 chunk（16000Hz × 1ch × 2bytes × 0.1s = 3200 bytes）

### 5. WebSocket ping/pong 未处理

**现象**: 服务器发送 ping 帧，客户端回复空文本而非 pong，连接被判定异常

**原因**: 使用 `websocket.WebSocket`（同步模式），不自动处理控制帧

**修复**: 切换到 `websocket.WebSocketApp` + `run_forever(ping_interval=20, ping_timeout=10)`

### 6. OpenAI Realtime API 兼容端点完全不可用

**现象**: 连接 `wss://dashscope.aliyuncs.com/api-ws/v1/realtime` 后，`session.created` 成功，但发送音频后所有模型名都报 "Model not found"

**测试过的模型**: `paraformer-realtime-v1`, `paraformer-realtime-v2`, `qwen3-asr-flash`, `qwen3-asr-flash-realtime` — 全部失败

**修复**: 放弃 OpenAI Realtime API 兼容端点，改用 DashScope 旧协议 (`/api-ws/v1/inference`)，使用 `run-task`/`finish-task` 消息格式

### 7. run-task 消息缺少 input.audio_info

**现象**: 服务器返回 `task-started` 但 237 个音频帧后零转写结果

**原因**: `run-task` 的 `payload.input` 为空对象 `{}`，缺少音频格式声明

**修复**: 添加 `input.audio_info` 字段：
```json
"input": {
    "audio_info": {
        "sample_rate": 16000,
        "format": "pcm",
        "channels": 1
    }
}
```

### 8. finish-task 缺少 payload.input

**现象**: 服务器报 `Missing required parameter 'payload'` 或 `Missing required parameter 'payload.input'`

**修复**: finish-task 消息添加 `payload.input`：
```json
{"header": {"action": "finish-task", "task_id": "...", "streaming": "duplex"}, "payload": {"input": {}}}
```

### 9. result-generated 事件解析崩溃

**现象**: `'>' not supported between instances of 'NoneType' and 'int'`

**原因**: `sentence.end_time` 字段在中间结果中为 `None`，直接与 `int` 比较

**修复**: 改用 `sentence.sentence_end` 布尔字段判断是否为最终结果，而非比较 `begin_time`/`end_time`

### 10. 模型版本不匹配

**现象**: `core.py` 中硬编码 `paraformer-realtime-v1`，但实际可用的是 `v2`

**修复**: 更新 `core.py` 和 `cli.py` 默认模型为 `paraformer-realtime-v2`

## 最终 DashScope WebSocket 协议格式

### 连接

```
wss://dashscope.aliyuncs.com/api-ws/v1/inference
Headers:
  Authorization: Bearer <DASHSCOPE_API_KEY>
  X-DashScope-DataInspection: enable
```

### run-task (开启任务)

```json
{
  "header": {
    "action": "run-task",
    "task_id": "<uuid_hex>",
    "streaming": "duplex"
  },
  "payload": {
    "task_group": "audio",
    "task": "asr",
    "function": "recognition",
    "model": "paraformer-realtime-v2",
    "parameters": {
      "sample_rate": 16000,
      "format": "pcm",
      "enable_intermediate_result": true,
      "enable_punctuation_prediction": true,
      "enable_inverse_text_normalization": true
    },
    "input": {
      "audio_info": {
        "sample_rate": 16000,
        "format": "pcm",
        "channels": 1
      }
    }
  }
}
```

### 音频帧发送

二进制 WebSocket 帧，每帧 3200 字节（100ms 的 16kHz mono PCM），按实时速率发送。

### finish-task (结束任务)

```json
{
  "header": {
    "action": "finish-task",
    "task_id": "<uuid_hex>",
    "streaming": "duplex"
  },
  "payload": {"input": {}}
}
```

### 服务端事件流

```
task-started → result-generated (多次，中间+最终) → task-finished
```

`result-generated` 中 `sentence.sentence_end: true` 表示一句话结束。

## 使用效果

### 测试环境
- macOS, Python 3.13, ffmpeg 7.x
- Clash TUN 模式代理
- DashScope API Key

### 实测结果

```bash
$ python3 -m video_parser live "https://live.douyin.com/944403691265" --duration 20

✅ 平台: douyin
🧠 模型: paraformer-realtime-v2
📄 转写结果:
留给自己混留后手啊。你很。一会你有护手，不然的话，你不能从出来以后你啥时破。可以可以可以可以。
```

实时转写成功提取到直播间的语音内容，延迟约 15 秒（含页面解析 + m3u8 解析 + 预取 + WebSocket 建立时间）。

## 依赖

- `requests` — HTTP 请求（CDN 重定向处理）
- `websocket-client` — WebSocket 连接
- `ffmpeg` — 音频转码（mpegts → 16kHz mono PCM）
