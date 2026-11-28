# X (Twitter) 长文推文提取：opencli twitter article（2026-05-16 实战）

## 核心发现

| 命令 | 适用场景 | 对X推文的结果 |
|------|---------|--------------|
| `opencli twitter tweets <username> --limit N -f json` | 获取用户最近N条推文 | ❌ 只拿到短链接/thread引用，text字段是URL |
| **`opencli twitter article <tweet-id>`** | 提取单条长文推文全文 | ✅ 返回完整Markdown正文 |

**`opencli twitter article <tweet-id>`** 是专门用于提取 Twitter Article（长文推文）的命令，返回完整格式正文。`web_extract` 对 x.com 返回 Blocked，必须用此命令。

## 完整提取流程

```bash
# Step 1: 从 URL 提取 tweet ID
# URL: https://x.com/LMDFinance/status/2055236320738611657
# → tweet_id: 2055236320738611657

# Step 2: 调用 article 命令获取全文
opencli twitter article 2055236320738611657 -f json 2>/dev/null | python3 -c "
import json, sys
d = json.load(sys.stdin)
if d:
    item = d[0]
    print('ID:', item.get('id',''))
    print('Author:', item.get('author',''))
    print('Title:', item.get('title',''))
    print('Content:', item.get('content','')[:500])
"

# Step 3: 若 article 返回空或只有短链接，降级用 tweets 获取用户时间线
opencli twitter tweets <username> --limit 20 -f json 2>/dev/null | python3 -c "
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

## 判断标准：Article vs 普通 Tweet

| 推文特征 | 类型 | 正确命令 |
|---------|------|---------|
| 含 `t.co/` 短链接作为主要文本 | 普通推文/thread引用 | `opencli twitter tweets` |
| 标题 + 长段落正文 | **Twitter Article** | **`opencli twitter article`** |
| `x.com/i/article/{id}` 形式 | Article 转短链 | `opencli twitter article` |

## 实战案例（2026-05-16）

**目标**：https://x.com/LMDFinance/status/2055236320738611657

```
❌ web_extract → Blocked
❌ opencli twitter tweets LMDFinance --limit 5 
   → text 字段只是 "https://t.co/PMHTSFucRV" 短链接
✅ opencli twitter article 2055236320738611657 
   → 返回完整长文（内存芯片超级周期基本面技术面）
```

**注意**：若目标推文是 thread 内嵌链接（不是独立 Article），article 命令可能只拿到另一个短链接。需要追踪短链接目标，或从 `tweets` 返回的同批次推文中找到实际内容。