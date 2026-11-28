# X/Twitter 图片推文提取流程（2026-05-17 实测）

## 场景

X/Twitter 推文含图片附件（`has_media: true`），内容在图片中而非文字中。

## 正确流程

### 第一步：获取推文元数据

```bash
opencli twitter tweets <username> --limit N -f json 2>/dev/null | python3 -c "
import json, sys
data = json.load(sys.stdin)
for t in data:
    tid = str(t.get('id',''))
    has_media = t.get('has_media', False)
    media_urls = t.get('media_urls', [])
    text = t.get('text','')[:100]
    print(f'ID: {tid} | has_media: {has_media}')
    if media_urls:
        for u in media_urls:
            print(f'  MEDIA: {u}')
    print(f'  Text: {text}')
    print('---')
"
```

### 第二步：下载图片

```bash
# 从 media_urls[] 取 PBS 图片 URL
curl -sL "https://pbs.twimg.com/media/HIfAuCmbEAAbPV5.jpg" -o ~/.hermes/image_cache/img_$(date +%Y%m%d%H%M%S).jpg
```

### 第三步：OCR 提取（mmx vision 首选）

```bash
mmx vision describe --image ~/.hermes/image_cache/img_XXXXXXXXXXXXX.jpg \
  --prompt "请详细描述图片中所有投资相关内容，包括：股票名称、股票代码、涨跌幅、持仓数据、行情数据、产业链信息、材料信息等所有可见文字。请完整输出所有内容。" \
  2>&1 | python3 -c "import json,sys; d=json.load(sys.stdin); print(d.get('content','NO CONTENT'))"
```

### 第四步：extracted 命名

图片推文的 extracted 文件名格式：

```bash
# HHMM 取自下载时刻，不是 tweet 发布时间
asset_{HHMM}_{原图名}.md   # extracted
asset_{YYYY-MM-dd}_{原图名}.md  # source_index
```

**注意**：`opencli twitter article <id>` 对带图片的推文返回空/截断 JSON，不能用它提取图片内容。

## 错误路径

| 方法 | 结果 | 原因 |
|------|------|------|
| `opencli twitter article <id>` | ❌ 空/截断 | 只适用于纯文字长文推文 |
| `web_extract` on x.com | ❌ Blocked | 预期行为，非内容缺失 |
| `tweets` 但不看 `media_urls` | ❌ 漏掉图片 | 图片在 `media_urls[]` 不在 `text` |

## 本次实战

- 推文：https://x.com/aiwangupiao/status/2055823678332670360
- 作者：@aiwangupiao (爱玩股票AiWanGuPiao)
- 内容：英伟达M10材料核心概念全景梳理（图片）
- 52 likes, 11 retweets, 7124 views
- media_urls: `["https://pbs.twimg.com/media/HIfAuCmbEAAbPV5.jpg"]`
- 提取结果：M10材料体系全景图（PCB/CCL/树脂/填料全产业链），A- 级 Signal