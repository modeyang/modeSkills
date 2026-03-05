# Douyin Extractor Skill

抖音视频信息提取工具 - 多版本支持

## 现状说明 ⚠️

**抖音反爬机制非常严格**，目前所有开源工具都面临挑战：

- 页面返回的是 **混淆 JavaScript**，不是正常 HTML
- SSR 数据被压缩加密
- 需要签名验证才能获取视频数据
- 部分视频需要登录态

### 当前可提取的信息

| 信息 | 能否提取 | 方法 |
|------|----------|------|
| 视频ID | ✅ 可以 | 从短链接重定向提取 |
| 真实URL | ✅ 可以 | HTTP Header 中的 Location |
| 标题/描述 | ❌ 困难 | 页面被混淆 |
| 作者 | ❌ 困难 | 需要解密 SSR 数据 |
| 点赞/评论 | ❌ 困难 | 需要签名验证 |
| 视频直链 | ❌ 困难 | 需要完整解析 |

## 可用版本

| 版本 | 功能 | 状态 |
|------|------|------|
| `extract.sh` | 提取视频ID、真实URL | ✅ **可用** |
| `extract-plus.py` | 尝试多种解析方法 | ⚠️ 只能提取基础信息 |
| `extract-ytdlp.sh` | 调用 yt-dlp | ⚠️ 时灵时不灵 |
| 在线解析 | https://douyin.wtf | ✅ **推荐** |

## 推荐使用方式

### 1. 提取视频ID（稳定可用）

```bash
./extract.sh "https://v.douyin.com/PE-eUSHiuug/"
```

**输出：**
```
🔍 解析链接: https://v.douyin.com/PE-eUSHiuug/

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📌 视频信息
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🆔 视频ID: 7602945321479556388
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

🔗 视频链接: https://v.douyin.com/PE-eUSHiuug/

✅ 完成
```

### 2. 在线解析（推荐）

访问 https://douyin.wtf 粘贴链接获取完整信息

### 3. 使用 yt-dlp（可尝试）

```bash
# 安装
sudo apt install yt-dlp  # Ubuntu/Debian
brew install yt-dlp      # macOS

# 使用
yt-dlp --dump-json "https://v.douyin.com/PE-eUSHiuug/"
```

**注意：** yt-dlp 对抖音的支持时灵时不灵，取决于抖音的反爬策略

## 技术细节

### 为什么提取不到更多信息？

1. **混淆代码**
   ```bash
   curl "https://v.douyin.com/PE-eUSHiuug/"
   # 返回的是类似这样的混淆 JavaScript：
   # var glb;(glb="undefined"==typeof window?global:window)._$jsvmprt=...
   ```

2. **签名验证**
   - 需要计算 `X-Bogus` 或 `a_bogus` 签名
   - 签名算法经常更新

3. **Cookie 验证**
   - 部分接口需要 `sessionid` 等登录态

### 可行的解决方案

| 方案 | 难度 | 效果 |
|------|------|------|
| 自建 API 服务 | 高 | ⭐⭐⭐⭐⭐ |
| 浏览器自动化 | 中 | ⭐⭐⭐⭐ |
| 在线解析网站 | 低 | ⭐⭐⭐ |
| yt-dlp | 低 | ⭐⭐ |

## 自建 API 服务（最佳方案）

部署 [Douyin_TikTok_Download_API](https://github.com/Evil0ctal/Douyin_TikTok_Download_API)：

```bash
git clone https://github.com/Evil0ctal/Douyin_TikTok_Download_API.git
cd Douyin_TikTok_Download_API
pip install -r requirements.txt
python3 main.py
```

然后访问 `http://localhost:8000` 使用 API

## 文件说明

```
douyin-extractor/
├── extract.sh           # ⭐ 推荐：稳定提取视频ID
├── extract-plus.py      # 尝试多种解析方法
├── extract-plus.sh      # Bash 增强版
├── extract.py           # Python 基础版
├── extract-api.py       # API 调用版
├── extract-ytdlp.sh     # yt-dlp 包装版
├── skill.json           # OpenClaw 配置
└── README.md            # 本文档
```

## 总结

- ✅ **视频ID**：可以稳定提取
- ❌ **完整信息**：需要在线服务或自建 API
- 💡 **推荐**：使用 https://douyin.wtf 在线解析

## License

MIT
