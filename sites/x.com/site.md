---
name: x.com
description: "How x.com (Twitter) works: what the agent has learned there"
sites:
  - x.com
  - twitter.com
  - mobile.twitter.com
kind: site
learned:
  runs: 5
  updated: 2026-11-15
---

## Overview
- 全球实时社交网络与短内容/长文资讯平台（原 Twitter，现 X Corp）。 (✓ 2026-11-15)
- 域名体系：主站为 `x.com`，历史域名 `twitter.com` 均 301 重定向至 `x.com`；短链服务为 `t.co`，多媒体 CDN 为 `pbs.twimg.com`。 (✓ 2026-11-15)
- 认证机制：基于 Cookie（主要为 `auth_token` 与 `ct0`）。其中 `ct0` 同时充当 CSRF Token，发起 GraphQL 请求时需置于 Header `x-csrf-token`。全站 Web 请求使用通用公开的静态 Bearer Token。 (✓ 2026-11-15)
- 交互原则：优先使用已内置的 OpenCLI `twitter` / BrowserMCP 适配器命令（通过已登录页面 Cookie 直接调用 GraphQL 接口，自动展开 t.co 真实链接并格式化输出）；仅在需要人工查看复杂排版或处理人机验证时使用浏览器操作。 (✓ 2026-11-15)

## Page map
- 首页时间线：`/home`，包含“为你推荐” (`For You` 算法流) 与“正在关注” (`Following` 时间序流) 双标签页。 (✓ 2026-11-15)
- 搜索与发现：`/search?q={query}&f={top|live|user|image|video}`，支持高级布尔运算符、时间范围、互动阈值及语言过滤。 (✓ 2026-11-15)
- 推文详情页：`/{username}/status/{tweet_id}` 或规范重定向路由 `/i/status/{tweet_id}`。 (✓ 2026-11-15)
- X 长文文章：`/i/article/{article_id}`，支持富文本排版、嵌入图表和多媒体。 (✓ 2026-11-15)
- 个人主页：`/{username}`，包含 Posts（帖子）、Replies（回复）、Highlights（精选）、Articles（文章）、Media（媒体）和 Likes（喜欢）。 (✓ 2026-11-15)
- 书签管理：`/i/bookmarks`（所有书签）与 `/i/bookmarks/folders/{folder_id}`（书签分类文件夹）。 (✓ 2026-11-15)
- 通知中心：`/notifications`、`/notifications/verified`、`/notifications/mentions`。 (✓ 2026-11-15)
- 私信对话：`/messages` 及指定私信流 `/messages/{conversation_id}`。 (✓ 2026-11-15)
- 趋势热榜：`/explore` 与 `/explore/tabs/trending`。 (✓ 2026-11-15)
- 列表功能：`/i/lists` 及自定义列表时间线 `/i/lists/{list_id}`。 (✓ 2026-11-15)

## How to
- 读取推荐与关注时间线：优先执行 `opencli twitter timeline --type for-you --limit 20` 或 `--type following`；可附加 `--top_by_engagement <N>` 进行加权互动排序。 (✓ 2026-11-15)
- 关键词与推文搜索：执行 `opencli twitter search --query "<关键词>" --sort top/latest --limit 20`；使用返回的 `nextCursor` 进行连续深度翻页。 (✓ 2026-11-15)
- 获取推文线程及回复：执行 `opencli twitter thread --tweet_id <ID/URL> --limit 50`，获取主推文及全部关联回复链条。 (✓ 2026-11-15)
- 提取并转换长文：执行 `opencli twitter article --tweet_id <ID/URL>`，将 X Article 自动解析为结构化 Markdown。 (✓ 2026-11-15)
- 拉取用户发帖历史：执行 `opencli twitter tweets --username <handle> --limit 20`，或使用 `opencli twitter collection --username <handle> --until <RFC3339>` 抓取直至时间边界。 (✓ 2026-11-15)
- 提取推文媒体资源：执行 `opencli twitter download --tweet_url <URL>` 获取高清图片原图与 MP4 视频链接。 (✓ 2026-11-15)
- 发帖与互动操作：
  - 发布新推：`opencli twitter post --text "内容"`
  - 评论回复：`opencli twitter reply --tweet_id <ID> --text "回复"`
  - 引用转推：`opencli twitter quote --tweet_id <ID> --text "评价"`
  - 点赞/取赞：`opencli twitter like` / `unlike --tweet_id <ID>`
  - 转推/撤销：`opencli twitter retweet` / `unretweet --tweet_id <ID>`
  - 书签收藏：`opencli twitter bookmark` / `unbookmark --tweet_id <ID>`
  - 用户关注：`opencli twitter follow` / `unfollow --username <handle>`
- 探测当前登录用户：读取 DOM 属性 `document.querySelector('a[data-testid="AppTabBar_Profile_Link"]').getAttribute('href')`，无需额外发起 API 消耗配额。 (✓ 2026-11-15)

## Endpoints
- 通用 Header 规范：
  - `authorization: Bearer AAAAAAAAAAAAAAAAAAAAANRILgAAAAAAnNwIzUejRCOuH5E6I8xnZz4puTs%3D1Zv7ttfk8LF81IUq16cHjhLTvJu4FA33AGWWjCpTnA`
  - `x-csrf-token: {ct0}`（从会话 Cookie `ct0` 读取）
  - `content-type: application/json`
- 用户 ID 解析：`GET /i/api/graphql/IGgvgiOx4QZndDHuD3x9TQ/UserByScreenName?variables={"screen_name":"{handle}","withSafetyModeUserFields":true}`。返回用户内部 rest_id。 (✓ 2026-11-15)
- 推荐时间线 (For You)：`GET /i/api/graphql/c-CzHF1LboFilMpsx4ZCrQ/HomeTimeline?variables={"count":20,"includePromotedContent":false}`。 (✓ 2026-11-15)
- 关注时间线 (Following)：`POST /i/api/graphql/BKB7oi212Fi7kQtCBGE4zA/HomeLatestTimeline`，请求体带 variables 与 features。 (✓ 2026-11-15)
- 推文线程详情：`GET /i/api/graphql/{queryId}/TweetDetail?variables={"focalTweetId":"{id}","referrer":"tweet"}`。返回核心推文与回帖链。 (✓ 2026-11-15)
- 用户推文流：`GET /i/api/graphql/{queryId}/UserTweets?variables={"userId":"{rest_id}","count":20}`。 (✓ 2026-11-15)
- 发推 (CreateTweet)：`POST /i/api/graphql/{queryId}/CreateTweet`，请求体为 `{ variables: { tweet_text: "...", ... } }`。 (✓ 2026-11-15)
- 点赞 (FavoriteTweet)：`POST /i/api/graphql/{queryId}/FavoriteTweet`，参数包含 `tweet_id`。 (✓ 2026-11-15)
- 转推 (CreateRetweet)：`POST /i/api/graphql/{queryId}/CreateRetweet`，参数包含 `tweet_id`。 (✓ 2026-11-15)
- 书签 (CreateBookmark)：`POST /i/api/graphql/{queryId}/CreateBookmark`。 (✓ 2026-11-15)
- 长文解析：`GET /i/api/graphql/7xflPyRiUxGVbJd4uWmbfg/TwitterArticleByRestId`，带 `fieldToggles: { withArticleRichContentState: true, withArticlePlainText: true }`。 (✓ 2026-11-15)

## Where the data is
- 推文正文定位：
  - 常见推文（<=280 字符）：位于 GraphQL 响应的 `legacy.full_text`。
  - 长文本（Note Tweet）：位于 `note_tweet.note_tweet_results.result.text`。
  - X Article 长文：位于 `articleResults.content_state.blocks`，需按 block 类型拼合文本与图片媒体。 (✓ 2026-11-15)
- 真实 URL 提取：正文中包含的所有外部链接均被缩略为 `t.co`，原始未缩略网址挂载于 `legacy.entities.urls` 及 `entity_set.urls` 的 `expanded_url` 字段。 (✓ 2026-11-15)
- 互动数据：`favorite_count`（点赞）、`retweet_count`（转推）、`reply_count`（回复）、`bookmark_count`（书签）、`views.count`（浏览量）。 (✓ 2026-11-15)
- 多媒体资源：包含于 `extended_entities.media`。图片直接取 `media_url_https`（追加 `:orig` 可下载原图分辨率）；视频在 `video_info.variants` 中选取高码率 MP4。 (✓ 2026-11-15)
- 页面关键 DOM：推文卡片 `article[data-testid="tweet"]`，推文文本 `div[data-testid="tweetText"]`，发布者信息 `div[data-testid="User-Name"]`。 (✓ 2026-11-15)

## Pitfalls
- 短链接陷阱：直接读取推文正文会得到未展开的 `https://t.co/...` 链接。进行自动化归档或内容提炼前，必须结合 `entities.urls` 将其还原为 `expanded_url`。 (✓ 2026-11-15)
- 频控与限流 (HTTP 429)：X 拥有极严苛的滑动窗口限流策略。批量读取或连续写入操作必须保留冷却间隔（单次操作间隔建议 >= 1500ms），遇到 429 报错必须停止请求并等待 15-30 分钟。 (✓ 2026-11-15)
- Likes 隐私政策变更：自 2024 年 6 月起，X 隐藏了所有普通用户的公开 Likes 列表，仅账号本人在登录态下可读取自己的 Likes；查询第三方用户的 Likes 接口会返回空数组或权限错误。 (✓ 2026-11-15)
- 长推文截断风险：不要只读取 `legacy.full_text`，长帖超过限制会被截断并带省略号，必须先检测是否存在 `note_tweet` 并优先采用其完整文本。 (✓ 2026-11-15)
- 游标时效性：GraphQL 返回的 bottom cursor 具有会话绑定性且有效期较短，不应长期保存在持久缓存中，应即查即用。 (✓ 2026-11-15)
