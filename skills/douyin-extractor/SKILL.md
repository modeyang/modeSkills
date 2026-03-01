# Douyin Extractor

抖音视频信息提取工具 - 支持多种解析方式提取抖音链接中的视频信息。

## Description

此 Skill 用于从抖音分享链接中提取视频信息，包括视频ID、标题、作者、点赞数、评论数、视频直链等。由于抖音的反爬机制严格，提供多种解析方式以应对不同场景。

## Usage

### 基本用法

```bash
# 提取抖音链接信息
./extract.sh "https://v.douyin.com/PE-eUSHiuug/"

# 使用 Python 版本
python3 extract.py "https://v.douyin.com/PE-eUSHiuug/"

# 使用增强版（尝试多种解析方法）
python3 extract-plus.py "https://v.douyin.com/PE-eUSHiuug/"
```

### 使用 yt-dlp（推荐获取完整信息）

```bash
# 需要先安装 yt-dlp
pip install yt-dlp

# 使用 yt-dlp 版本
./extract-ytdlp.sh "https://v.douyin.com/PE-eUSHiuug/"
```

### API 调用方式

```bash
# 调用第三方 API 解析
python3 extract-api.py "https://v.douyin.com/PE-eUSHiuug/"
```

## Available Tools/Commands

| 命令 | 文件 | 说明 | 状态 |
|------|------|------|------|
| `extract` | `extract.sh` | 稳定提取视频ID和真实URL | ✅ **推荐** |
| `extract-py` | `extract.py` | Python 基础版，支持多种解析 | ⚠️ 基础功能 |
| `extract-plus` | `extract-plus.py` | 增强版，尝试多种方法 | ⚠️ 部分可用 |
| `extract-ytdlp` | `extract-ytdlp.sh` | 调用 yt-dlp 获取完整信息 | ⚠️ 时灵时不灵 |
| `extract-api` | `extract-api.py` | 调用第三方 API | ⚠️ 依赖外部服务 |

## Input Format

支持以下输入格式：

1. **纯链接**
   ```
   https://v.douyin.com/PE-eUSHiuug/
   ```

2. **从分享文本中提取**
   ```
   5.12 复制打开抖音，看看【某某的作品】https://v.douyin.com/PE-eUSHiuug/ 6@8.com :0pm
   ```

3. **完整抖音链接**
   ```
   https://www.douyin.com/video/7602945321479556388
   ```

## Output Format

```
🔍 解析链接: https://v.douyin.com/PE-eUSHiuug/

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📌 视频信息
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🆔 视频ID: 7602945321479556388
📝 标题: 视频标题内容...
👤 作者: 作者昵称
❤️  点赞: 12345
💬 评论: 678
↗️  分享: 901

🎬 视频直链:
   https://aweme.snssdk.com/aweme/v1/play/?video_id=...

🖼️  封面:
   https://p3-pc-sign.douyinpic.com/...

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

✅ 完成
```

## Dependencies

### 必需
- `bash` - 用于运行 shell 脚本
- `curl` - 用于 HTTP 请求

### 可选
- `python3` - 用于运行 Python 版本
- `yt-dlp` - 用于获取完整视频信息
  ```bash
  pip install yt-dlp
  # 或
  sudo apt install yt-dlp
  ```

## Limitations

1. **反爬限制**：抖音的反爬机制非常严格，页面返回混淆 JavaScript，SSR 数据被压缩加密
2. **签名验证**：获取完整信息需要计算 `X-Bogus` 或 `a_bogus` 签名
3. **Cookie 验证**：部分接口需要登录态
4. **可用信息**：
   - ✅ **视频ID**：可以稳定提取
   - ✅ **真实URL**：通过重定向获取
   - ❌ **完整信息**：需要 yt-dlp 或在线服务

## Examples

### 提取视频ID（稳定可用）
```bash
$ ./extract.sh "https://v.douyin.com/PE-eUSHiuug/"
🔍 解析链接: https://v.douyin.com/PE-eUSHiuug/

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📌 视频信息
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🆔 视频ID: 7602945321479556388
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

🔗 视频链接: https://v.douyin.com/PE-eUSHiuug/

✅ 完成
```

### 使用 yt-dlp 获取完整信息
```bash
$ ./extract-ytdlp.sh "https://v.douyin.com/PE-eUSHiuug/"
🔍 使用 yt-dlp 解析: https://v.douyin.com/PE-eUSHiuug/

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📌 视频信息 (yt-dlp)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🆔 视频ID: 7602945321479556388
📝 标题: 视频标题
👤 作者: 作者昵称
📅 上传时间: 20240115

🎬 视频地址:
   https://www.douyin.com/video/7602945321479556388

✅ 完成
```

## Alternative Solutions

如果本工具无法满足需求，可考虑：

1. **在线解析网站**
   - https://douyin.wtf - 推荐，效果较好

2. **自建 API 服务**
   - [Douyin_TikTok_Download_API](https://github.com/Evil0ctal/Douyin_TikTok_Download_API)

3. **浏览器自动化**
   - 使用 Playwright/Selenium 模拟浏览器访问

## Notes

- 推荐先用 `extract.sh` 提取视频ID
- 如需完整信息，可安装 yt-dlp 使用 `extract-ytdlp.sh`
- 抖音的反爬策略经常更新，各方法的可用性可能随时变化
- 频繁请求可能导致 IP 被限制，建议添加延迟或使用代理

## Author

OpenClaw

## License

MIT
