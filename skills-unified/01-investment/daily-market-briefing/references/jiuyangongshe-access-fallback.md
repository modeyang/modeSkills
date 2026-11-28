# 韭研公社访问Fallback路径 (2026-05-12)

## 问题现象

`browser_navigate("https://www.jiuyangongshe.com/plan")` 持续超时（60s×3次），网站无法直接访问。

`web_extract` 能获取页面HTML，但内容仅含 logo/navigation 图片链接，无实际文章列表。

## 根因

网站为 SPA (Vue/Nuxt)，内容通过 JS 动态渲染，`web_extract` 只能抓到 shell，无法获取实际文章列表。

## 已验证的Fallback路径

### 路径1：web_search 发现文章URL

```bash
# 搜索"5月12日盘前纪要"（注意加引号和年份）
web_search: query='site:jiuyangongshe.com "5月12日盘前纪要" 2026'
# 或搜索最新发布
web_search: query='site:jiuyangongshe.com "盘前纪要" 2026'
```

结果中提取形如 `https://www.jiuyangongshe.com/a/xxxxxxxx` 的URL。

### 路径2：web_search 搜索"研究优选-最新发布"

```bash
web_search: query='site:jiuyangongshe.com/study_publish'
# 或直接
web_extract: urls=["https://www.jiuyangongshe.com/study_publish"]
```

study_publish 页面摘要信息量大（主题分布、板块复盘、大宗商品），可直接作为韭研划重点使用。

### 路径3：搜索引擎全文搜索

对于具体文章内容不足时，用关键词在搜索引擎搜索：
```
"5月12日" 股市早报 site:jiuyangongshe.com
```

## 已知发布规律

- 盘前纪要通常在前一天晚上22:00-23:00发布
- 最新发布列表 URL: `https://www.jiuyangongshe.com/study_publish`
- 文章URL格式: `https://www.jiuyangongshe.com/a/{8位字母数字}`
- 搜索结果最多显示10条，需要加日期精确查找

## 优先级顺序

1. 已有盘前纪要文件 → 直接读取（如 `2026-05-12.md` 已存在）
2. web_search 找当天盘前纪要 URL → web_extract
3. study_publish 页面 → 获取热点摘要
4. 搜索引擎搜索具体内容

## 注意事项

- web_search 每次最多返回10条，需要排序筛选
- 2026年5月12日的盘前纪要搜索词：`"5月12日盘前纪要" 2026` 或 `"5月12日" 盘前纪要 site:jiuyangongshe.com 2026-05`
- 由于 cron 每天7:30运行，如果当天盘前纪要未发布，应使用前一天的盘前纪要数据 + 隔夜外围市场数据
