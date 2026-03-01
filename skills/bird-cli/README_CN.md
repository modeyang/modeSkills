# Bird CLI 技能

一个功能强大的 X/Twitter（原 Twitter）命令行工具技能，让 AI 智能体能够通过编程方式与 X/Twitter 进行交互。

## 📖 技能简介

Bird CLI 是一个快速的 X/Twitter 命令行工具，使用 GraphQL API 和 Cookie 认证，无需密码即可操作 X/Twitter。本技能为 Claude Code 提供了完整的 X/Twitter 自动化能力，包括发推、回复、搜索、监控、数据分析等功能。

### 适用场景

当用户需要以下功能时，应使用此技能：

- 📝 **发布内容**：发推文、回复推文、与 X/Twitter 互动
- 👀 **监控活动**：跟踪提及、话题或特定对话
- 📊 **分析互动**：研究书签、点赞或粉丝模式
- 🤖 **构建自动化**：创建自动回复机器人、内容调度或社交监听系统
- 💾 **导出数据**：提取推文、话题或用户数据（JSON 格式）用于分析
- 🔧 **脚本集成**：将 X/Twitter 集成到工作流、CI/CD 管道或数据管道

## 🎯 核心功能

### 1️⃣ 推文操作

**发布推文**：
```bash
bird tweet "你的推文内容"
```

**带媒体发布**（最多 4 张图片或 1 个视频）：
```bash
bird tweet "看看这个！" \
  --media image1.png \
  --media image2.png \
  --alt "第一张图片描述" \
  --alt "第二张图片描述"
```

**回复推文**：
```bash
bird reply 1234567890123456789 "说得好！"
bird reply https://x.com/user/status/1234567890123456789 "我同意"
```

支持的媒体格式：jpg, jpeg, png, webp, gif, mp4, mov

### 2️⃣ 阅读与发现

**读取单条推文**：
```bash
# 文本格式
bird read 1234567890123456789

# JSON 格式（用于自动化）
bird read 1234567890123456789 --json
```

**分析完整话题**：
```bash
bird thread https://x.com/user/status/1234567890123456789 --json
```

**搜索推文**：
```bash
# 基础搜索
bird search "AI 智能体" -n 10

# 高级搜索（使用搜索运算符）
bird search "from:steipete AI" -n 20 --json
bird search "#javascript filter:media" -n 15
```

**获取提及**：
```bash
# 你的提及
bird mentions -n 10

# 其他用户的提及
bird mentions --user @username -n 20 --json
```

### 3️⃣ 社交图谱操作

**书签管理**：
```bash
# 最近的书签
bird bookmarks -n 10

# 所有书签（用于分析）
bird bookmarks --all --json

# 特定文件夹
bird bookmarks --folder-id 123456789123456789 -n 20

# 移除书签
bird unbookmark 1234567890123456789
```

**粉丝和关注**：
```bash
# 你的粉丝
bird followers -n 50 --json

# 你关注的用户
bird following -n 50 --json

# 其他用户的网络（通过用户 ID）
bird followers --user 12345678 -n 100 --json
```

**点赞**：
```bash
bird likes -n 20 --json
```

### 4️⃣ 身份验证

Bird 使用基于浏览器 Cookie 的身份验证，无需密码。

**检查认证状态**：
```bash
bird whoami     # 显示登录账户
bird check      # 显示凭证来源
```

**认证来源优先级**：
1. CLI 参数：`--auth-token`, `--ct0`
2. 环境变量：`AUTH_TOKEN`, `CT0`
3. 浏览器 Cookie：Safari, Chrome, Firefox

### 5️⃣ 输出格式

**JSON 模式**（用于自动化）：
```bash
bird read 1234567890123456789 --json | jq '.author.username'
bird search "AI" -n 5 --json | jq '.[].text'
```

**纯文本模式**（用于脚本，无表情符号/颜色）：
```bash
bird tweet "自动推文" --plain
```

## 🚀 自动化工作流

本技能包含三个强大的自动化脚本：

### 📊 书签分析器 (bookmark_analyzer.py)

分析你的书签，发现趋势、热门作者和互动模式。

**运行分析器**：
```bash
python scripts/bookmark_analyzer.py --output report.md
```

**分析报告包含**：
- 互动统计（平均点赞数、转发数、回复数）
- 你最常收藏的作者排名
- 基于词频的话题分析
- 发布时间分布
- 按互动度排序的热门书签

**使用场景**：定期分析保存的内容，识别学习模式、有影响力的声音或网络中的热门话题。

### 🤖 自动回复机器人 (auto_reply.py)

监控提及并基于关键词自动回复。

**配置文件示例** (`assets/auto_reply_config.json`)：
```json
{
  "keywords": {
    "帮助": "感谢联系！请查看我们的文档：https://example.com/docs",
    "演示": "试试我们的演示：https://example.com/demo",
    "bug": "请在此提交详细的 bug 报告：https://github.com/org/repo/issues"
  },
  "check_interval": 300,
  "max_replies_per_run": 5
}
```

**测试模式运行**：
```bash
python scripts/auto_reply.py --config config.json --dry-run --once
```

**持续运行**：
```bash
python scripts/auto_reply.py --config config.json
```

**使用场景**：客户支持自动化、社区管理、产品发布的常见问题自动回复。

### 🔔 话题监控器 (thread_monitor.sh)

监控特定话题的新回复并发送通知。

**运行监控器**：
```bash
bash scripts/thread_monitor.sh 1234567890123456789 60
# 或使用 URL
bash scripts/thread_monitor.sh https://x.com/user/status/1234567890123456789
```

**功能特性**：
- 新回复的实时通知
- 跟踪已查看的回复以避免重复
- macOS 通知支持（通过 osascript）
- 可配置的检查间隔

**使用场景**：监控产品公告、跟踪客户反馈、关注高互动话题。

## 📦 技能资源

### 脚本 (scripts/)

1. **bookmark_analyzer.py** - 书签分析器：分析书签趋势和互动
2. **auto_reply.py** - 自动回复机器人：基于关键词监控和回复
3. **thread_monitor.sh** - 话题监控器：带通知的新回复监控

所有脚本都包含详细的使用说明。

### 参考文档 (references/)

- **commands.md** - 完整的命令参考，包含所有选项和示例（600+ 行）

### 资源文件 (assets/)

- **config.json5** - 全局配置模板
- **auto_reply_config.json** - 自动回复机器人配置模板

## 🔧 配置

### 全局配置

创建 `~/.config/bird/config.json5` 用于持久化设置：

```json5
{
  // Cookie 偏好设置（顺序重要）
  cookieSource: ["safari", "chrome", "firefox"],

  // 浏览器配置文件（如果使用多个）
  chromeProfile: "Default",

  // 请求设置
  timeoutMs: 30000,
  quoteDepth: 1,

  // 输出偏好
  plain: false,
  noEmoji: false,
  noColor: false
}
```

### 环境变量

```bash
# 认证
export AUTH_TOKEN="your_auth_token"
export CT0="your_ct0_token"

# 设置
export BIRD_TIMEOUT_MS=30000
export BIRD_QUOTE_DEPTH=2
export BIRD_QUERY_IDS_CACHE=/custom/path/cache.json
```

## 🎨 JSON 输出

Bird 提供丰富的 JSON 输出用于自动化和数据分析。

### 推文对象结构

```json
{
  "id": "1234567890123456789",
  "text": "完整推文文本，包括 Notes/Articles",
  "author": {
    "username": "steipete",
    "name": "Peter Steinberger"
  },
  "authorId": "12345678",
  "createdAt": "2025-01-08T10:30:00.000Z",
  "replyCount": 5,
  "retweetCount": 12,
  "likeCount": 45,
  "conversationId": "1234567890123456789",
  "inReplyToStatusId": "1111111111111111111",
  "quotedTweet": { /* 嵌套的推文对象 */ }
}
```

### 数据处理示例

**从搜索中提取用户名**：
```bash
bird search "AI agents" -n 20 --json | jq -r '.[].author.username' | sort -u
```

**计算平均互动度**：
```bash
bird bookmarks --all --json | jq '[.[].likeCount] | add / length'
```

**查找高互动推文**：
```bash
bird search "机器学习" -n 50 --json | \
  jq '[.[] | select(.likeCount > 100)] | sort_by(.likeCount) | reverse'
```

## 🔍 搜索运算符

高级搜索语法用于强大查询：

```bash
# 来自特定用户
bird search "from:username" -n 10

# 提及特定用户
bird search "to:username" -n 10

# 带标签
bird search "#hashtag" -n 20

# 精确短语
bird search '"精确短语"' -n 15

# 仅包含媒体
bird search "关键词 filter:media" -n 10

# 仅包含链接
bird search "关键词 filter:links" -n 10

# 语言过滤
bird search "keyword lang:en" -n 10
```

## ⚠️ 错误处理

### 常见问题

**认证失败**：
```bash
# 检查凭证来源
bird check

# 尝试特定浏览器
bird --cookie-source safari whoami
```

**速率限制（429 错误）**：
- 等待几分钟后重试
- 在自动化脚本中实现指数退避
- 降低请求频率

**查询 ID 无效（404 错误）**：
```bash
# 强制刷新 GraphQL 查询 ID
bird query-ids --fresh
```

### 退出代码

- **0**：成功
- **1**：运行时错误（网络、认证、速率限制）
- **2**：无效使用（错误参数、验证错误）

脚本中使用：
```bash
if bird tweet "测试" --plain; then
  echo "成功"
else
  echo "失败，代码：$?"
fi
```

## 📚 作为库使用

Bird 可以作为 Node.js/TypeScript 库使用：

```typescript
import { BirdClient } from '@steipete/bird';

const client = new BirdClient({
  authToken: process.env.AUTH_TOKEN,
  ct0: process.env.CT0
});

// 发布推文
await client.tweet("来自代码的问候！");

// 读取推文
const tweet = await client.read("1234567890123456789");
console.log(tweet.text);

// 搜索
const results = await client.search("AI agents", { count: 10 });
```

## 💡 最佳实践

### 脚本编写建议

1. **使用 `--json` 参数**获得可靠的解析
2. **使用 `--plain` 参数**获得稳定的输出（无表情符号/颜色）
3. **检查退出代码**进行错误处理
4. **设置超时**通过 `--timeout` 或配置文件
5. **处理速率限制**使用指数退避策略
6. **使用环境变量**存储凭证（而非在日志中使用 CLI 参数）

示例健壮脚本：
```bash
#!/bin/bash
set -e

# 带错误处理的获取
if ! TWEETS=$(bird search "AI agents" -n 10 --json --plain); then
  echo "获取推文出错" >&2
  exit 1
fi

# 使用 jq 处理
echo "$TWEETS" | jq -r '.[] | "\(.author.username): \(.text)"'
```

## 🚀 安装

```bash
# npm
npm install -g @steipete/bird

# pnpm
pnpm add -g @steipete/bird

# bun
bun add -g @steipete/bird

# Homebrew (macOS)
brew install steipete/tap/bird

# 一次性运行（无需安装）
bunx @steipete/bird whoami
```

## 🔗 更多资源

- **GitHub**: https://github.com/steipete/bird
- **npm**: https://www.npmjs.com/package/@steipete/bird
- **官网**: https://bird.fast

## 📄 许可证

MIT License

---

**注意**：此工具使用 X/Twitter 的**非官方** GraphQL API。X 可能随时更改端点、查询 ID 和反机器人行为 - **预计会出现故障**。Bird 包含自动恢复机制，但建议定期更新。
