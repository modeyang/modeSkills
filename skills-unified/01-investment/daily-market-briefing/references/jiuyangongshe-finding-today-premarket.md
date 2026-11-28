# 韭研公社盘前纪要定位方法（2026-05-22 实测）

## 问题
每日盘前纪要文章URL不规律，无法通过固定日期URL直接访问。

## 已验证的有效路径

### 路径A：最新互动页（第选优路径）
1. `browser_navigate: url="https://www.jiuyangongshe.com/study_action/none_101"`
2. 滚动查看第一屏内容
3. 找「盘前纪要」+「航行五百年的公社达人」+ 当天日期的帖子
4. 点击帖子链接ref进入文章详情页
5. `browser_snapshot(full=true)` 获取完整文字

**关键发现**：帖子链接ref是进入文章详情的方式，而不是固定URL。

### 路径B：作者主页搜索
1. `web_search: query="\"航行五百年的公社达人\" \"X月XX日\" site:jiuyangongshe.com"`
2. 从搜索结果找当天盘前纪要链接
3. `browser_navigate` 到文章页

### 路径C：异动页按日期
- `https://www.jiuyangongshe.com/action/YYYY-MM-DD` 显示的是**异动数据**，不是盘前纪要文章
- 此URL是日期索引页，会自动显示当天异动，但盘前纪要文章不一定在此

## 踩坑记录

- `/plan` 页面不直接显示盘前纪要文章列表
- `/action/YYYY-MM-DD` 是异动数据，不是盘前纪要文章
- 文章URL格式不固定：`/a/{hash}`，无法从日期直接构造
- `web_extract` 对 jiuyangongshe.com 报错 `Blocked: URL targets a private or internal network address`

## 最佳实践

1. **首选路径A**（study_action/none_101）+ 滚动查找作者「航行五百年的公社达人」
2. 如果A找不到，用**路径B**搜索作者名+日期
3. 进入文章后用 `browser_snapshot(full=true)` 提取全文
4. 图片用 `browser_get_images()` 配合 mmx vision describe
