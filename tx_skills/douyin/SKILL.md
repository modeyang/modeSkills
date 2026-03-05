---
name: douyin
description: "Download Douyin (抖音) videos. Use when user wants to: (1) download Douyin videos, (2) get video info (title, author, stats). Supports short links (v.douyin.com) and full URLs."
---

# Douyin Skill - 抖音视频解析

## 功能

- ✅ 解析抖音短链接 (v.douyin.com)
- ✅ 获取视频 ID 和真实 URL
- ⚠️ 视频信息获取（受抖音 API 限制）
- ⚠️ 视频下载（需要 yt-dlp 和登录状态）
- ✅ 投资分析工作流集成

## 快速使用

### 方法 1: 使用解析器脚本（推荐）

```bash
# 解析视频链接
python3 /root/data/investment/scripts/douyin_parser.py "https://v.douyin.com/xxx/"

# 仅获取信息（不下载视频）
python3 /root/data/investment/scripts/douyin_parser.py "https://v.douyin.com/xxx/" --info-only

# 下载视频到指定目录
python3 /root/data/investment/scripts/douyin_parser.py "https://v.douyin.com/xxx/" --output ./videos
```

### 方法 2: 使用投资分析工作流

```bash
# 完整分析流程（解析 + 转写 + 关键词提取 + 报告生成）
bash /root/data/investment/scripts/douyin_investment_analysis.sh "https://v.douyin.com/xxx/"
```

### 方法 3: 使用 OpenClaw 命令

```bash
# 通过 invest_douyin 命令
invest_douyin "https://v.douyin.com/xxx/"
```

## 输出文件

- **转写文件**: `/root/data/investment/transcripts/YYYY-MM-DD_抖音视频_{video_id}.md`
- **分析报告**: `/root/data/investment/reports/YYYY-MM-DD_抖音视频_{video_id}.md`
- **关键词**: `/root/data/investment/summaries/YYYY-MM-DD_关键词.txt`

## 限制说明

⚠️ **抖音反爬虫限制**:
- 抖音有严格的反爬虫机制
- 自动化访问可能被阻止
- 部分视频需要登录状态

✅ **解决方案**:
1. 使用解析器脚本获取视频 ID
2. 手动观看视频并提供关键内容
3. AI 辅助生成投资分析报告

## 手动输入模板

如果自动获取失败，可以手动提供视频信息：

```markdown
# 抖音视频信息

**视频 URL**: https://v.douyin.com/xxx/
**视频 ID**: 7610341739659857193
**标题**: [手动填写]
**作者**: [手动填写]

## 核心内容
[手动填写视频中的投资逻辑、提到的公司、数据等]

## 投资关键词
[手动填写关键词]
```

## 相关脚本

- `scripts/douyin_parser.py` - 视频解析器
- `scripts/douyin_investment_analysis.sh` - 投资分析工作流
- `scripts/extract_douyin_keywords.py` - 关键词提取
- `scripts/update_douyin_archives.sh` - 档案更新
