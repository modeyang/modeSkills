# X.com / Twitter 内容抓取（2026-06-16 更新）

## 正确流程（已实战验证）

`web_extract` 对 x.com URL 返回 `Blocked` 是**预期行为**，不代表内容不可得。按以下顺序尝试：

### 第一步：`opencli twitter article <tweet-id>`（首选）

专用于 Twitter Article（长文推文），返回完整 Markdown 格式正文，无需登录cookie：
```bash
opencli twitter article 2055236320738611657 -f json
```

**输出格式**：
```json
[
  {
    "author": "LMDFinance",
    "content": "完整正文（Markdown格式）...",
    "title": "文章标题",
    "url": "https://x.com/..."
  }
]
```

**JSON 解析**（必须从 `content` 字段提取）：
```bash
opencli twitter article <id> -f json 2>/dev/null | python3 -c "
import json, sys
d = json.load(sys.stdin)
if d:
    print(d[0].get('content',''))
"
```

### 第二步：`opencli twitter tweets <username> --limit N -f json`（匹配推文ID）

当推文是短链接或 thread 引用时，先用 `tweets` 获取用户时间线，再匹配目标 tweet ID：
```bash
opencli twitter tweets LMDFinance --limit 20 -f json 2>/dev/null | python3 -c "
import json, sys
data = json.load(sys.stdin)
for t in data:
    tid = str(t.get('id',''))
    text = t.get('text','')[:200]
    print(f'ID: {tid}')
    print(f'Text: {text}')
    print('---')
"
```

**注意**：
- 同一作者类似时间戳推文可能有多条，**必须用 ID（非时间戳）精确匹配**
- 若 `text` 字段只是短链接（如 `https://t.co/XXX`），需要追踪解链

### 第三步：web_search（仅摘要）

当上两层都失败时：
```bash
web_search "site:x.com <username> <内容关键词>"
```
返回公开片段，适合碎片化信息，不适合长文分析。

## 实战案例（2026-06-16）

| 场景 | 方法 | 结果 |
|------|------|------|
| `opencli twitter article 2055500269996458113` | 直接提取长文 | ✅ 完整正文（氢氟酸+环氧树脂公司梳理15只A股） |
| `opencli twitter tweets LMDFinance --limit 5` | 获取时间线匹配ID | ✅ 匹配到目标推文 |
| web_extract x.com | 路由到Blocked | ❌ 预期行为，非内容缺失 |

## 旧版局限性（已过时）

> ❌ ~~X.com 需要登录态或官方 API 才能完整抓取~~  
> ✅ `opencli twitter article` 无需额外凭证即可提取长文正文

## 禁止行为

- ❌ 遇到 Blocked 后直接放弃或建占位 transcript（内容实际可提取）
- ❌ 用 `tweets` 匹配但只用文本内容而忽略 ID 精确性
- ❌ 把短链接的 `text` 字段当作完整正文（如 `https://t.co/XXX` 需追踪解链）
- ❌ 用 `web_search` 作为 X 内容提取的首选手段（只返回片段）

## 已知限制

- Twitter Article 格式只覆盖长文推文，普通短推文（如单条评论）需要用 `tweets` 时间线匹配
- `opencli twitter tweets` 返回的是用户时间线最新 N 条，需要从 `--limit 20` 开始估算匹配范围