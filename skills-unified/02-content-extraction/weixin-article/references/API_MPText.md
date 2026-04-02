---
title: "API | 公众号文章导出（已验证版本）"
source: "https://down.mptext.top/dashboard/api"
created: 2026-04-03
tags:
  - "api"
  - "wechat"
  - "mptext"
---

# MPText API 说明

本文档不是对官网页面的机械摘录，而是基于 2026-04-03 对线上接口的实测结果整理而成。

结论优先级：
1. 实际接口返回
2. `https://down.mptext.top/dashboard/api` 页面说明
3. 仓库中的旧文档或旧脚本

## 总览

- 基础地址：`https://down.mptext.top`
- 官方页面：`https://down.mptext.top/dashboard/api`
- 认证方式：
  - 请求头：`X-Auth-Key`
  - Cookie：`auth-key`
- 鉴权来源：
  - 网站扫码登录后会刷新 API key
  - 网站登录失效后，API key 也会失效

注意：
- 请不要把真实 key 写入仓库。
- 官方页面当前是前端动态页面，直接抓取 HTML 通常只能拿到 Nuxt 壳，不适合作为稳定文档源。

## 已验证接口状态

| 接口 | 路径 | 实测状态 | 备注 |
|------|------|----------|------|
| 搜索公众号 | `/api/public/v1/account` | 可用 | 文档基本可信 |
| 文章链接反查公众号 | `/api/public/v1/accountbyurl` | 不稳定 | 实测样例返回 HTTP 500 |
| 获取文章列表 | `/api/public/v1/article` | 可用 | 主返回字段是 `articles` |
| 下载文章内容 | `/api/public/v1/download` | 可用 | 无鉴权可访问 |
| 查询主体/作者信息 | `/api/public/beta/authorinfo` | 可用 | 无鉴权可访问 |
| 查询业务主体信息 | `/api/public/beta/aboutbiz` | 文档漂移 | 实测返回“密钥已过期” |

## 认证规则

除非接口特别说明，否则默认需要认证。

推荐本地优先级：
1. `MPTEXT_API_KEY`
2. `WEIXIN_API_KEY`
3. `~/.claude/.weixin_api_key`

## 1. 根据关键字搜索公众号

- 路径：`GET /api/public/v1/account`
- 是否需要鉴权：是

请求参数：

| 参数名 | 位置 | 必填 | 默认值 | 类型 | 说明 |
|--------|------|------|--------|------|------|
| `keyword` | query | 是 | - | String | 公众号名称或关键字 |
| `begin` | query | 否 | `0` | Int | 起始索引，不能为负 |
| `size` | query | 否 | `5` | Int | 返回条数，最大 `20` |

实测示例：

```http
GET /api/public/v1/account?keyword=人工智能&begin=0&size=2
X-Auth-Key: <YOUR_KEY>
```

实测返回结构：

```json
{
  "base_resp": {
    "ret": 0,
    "err_msg": "ok"
  },
  "list": [
    {
      "fakeid": "MzkxMjcyMDk3OQ==",
      "nickname": "人工智能行动信息港AI HUB",
      "alias": "",
      "round_head_img": "http://mmbiz.qpic.cn/...",
      "service_type": 1,
      "signature": "人工智能行动信息港...",
      "username": "",
      "verify_status": 2
    }
  ],
  "total": 2
}
```

结论：
- 该接口当前稳定可用。
- `list` 和 `total` 字段可信。

## 2. 根据文章链接搜索公众号

- 路径：`GET /api/public/v1/accountbyurl`
- 是否需要鉴权：是

请求参数：

| 参数名 | 位置 | 必填 | 默认值 | 类型 | 说明 |
|--------|------|------|--------|------|------|
| `url` | query | 是 | - | String | 公众号文章链接 |

文档声称返回：
- `base_resp`
- `list`
- `total`

但 2026-04-03 实测样例：

```http
GET /api/public/v1/accountbyurl?url=https%3A%2F%2Fmp.weixin.qq.com%2Fs%2FBO1_Wh2yAy60Tu1pp46f2w
X-Auth-Key: <YOUR_KEY>
```

返回：

```json
{
  "error": true,
  "url": "https://down.mptext.top/api/public/v1/accountbyurl?...",
  "statusCode": 500,
  "statusMessage": "Server Error",
  "message": "Server Error"
}
```

结论：
- 文档仍把它写成正常可用接口，但线上至少对部分真实文章链接会返回 `HTTP 500`。
- 调用方必须把它当成不稳定接口处理。

## 3. 获取文章列表

- 路径：`GET /api/public/v1/article`
- 是否需要鉴权：是

请求参数：

| 参数名 | 位置 | 必填 | 默认值 | 类型 | 说明 |
|--------|------|------|--------|------|------|
| `fakeid` | query | 是 | - | String | 公众号 fakeid |
| `begin` | query | 否 | `0` | Int | 起始索引 |
| `size` | query | 否 | `5` | Int | 返回消息条数，最大 `20` |

实测示例：

```http
GET /api/public/v1/article?fakeid=MzAwNzIyMTQ2MA==&begin=0&size=2
X-Auth-Key: <YOUR_KEY>
```

实测返回结构：

```json
{
  "base_resp": {
    "err_msg": "ok",
    "ret": 0
  },
  "articles": [
    {
      "aid": "2649695977_1",
      "title": "“龙虾”来了，程序员该往哪去？",
      "cover": "https://mmbiz.qpic.cn/...",
      "link": "https://mp.weixin.qq.com/s/BO1_Wh2yAy60Tu1pp46f2w",
      "digest": "哪些程序员最危险？",
      "update_time": 1773135000,
      "appmsgid": 2649695977,
      "itemidx": 1,
      "author_name": "人工智能",
      "create_time": 1773133222
    }
  ]
}
```

结论：
- 当前真实主字段是 `articles`。
- 不应再按旧版 `list -> app_msg_ext_info` 结构开发新逻辑。

## 4. 获取文章内容

- 路径：`GET /api/public/v1/download`
- 是否需要鉴权：否

请求参数：

| 参数名 | 位置 | 必填 | 默认值 | 类型 | 说明 |
|--------|------|------|--------|------|------|
| `url` | query | 是 | - | String | 文章链接，建议 URL 编码 |
| `format` | query | 否 | `html` | String | 支持 `html` / `markdown` / `text` |

实测示例：

```http
GET /api/public/v1/download?url=https%3A%2F%2Fmp.weixin.qq.com%2Fs%2FBO1_Wh2yAy60Tu1pp46f2w&format=markdown
```

实测返回：
- HTTP `200`
- `Content-Type: text/markdown; charset=UTF-8`
- 响应体是 Markdown 文本

结论：
- 该接口当前稳定可用。
- 仓库内整合后的 `weixin-article download` 已按这个行为实现。

## 5. 查询公众号主体信息（beta）

- 路径：`GET /api/public/beta/authorinfo`
- 是否需要鉴权：否

请求参数：

| 参数名 | 位置 | 必填 | 默认值 | 类型 | 说明 |
|--------|------|------|--------|------|------|
| `fakeid` | query | 是 | - | String | 公众号 fakeid |

实测示例：

```http
GET /api/public/beta/authorinfo?fakeid=MzAwNzIyMTQ2MA==
```

实测返回结构：

```json
{
  "base_resp": {
    "exportkey_token": "",
    "ret": 0
  },
  "identity_name": "郑州夺蓝网络技术有限公司",
  "is_verify": 0,
  "original_article_count": 7
}
```

结论：
- 当前可用。
- 文档关于“无需鉴权”的描述与实测一致。

## 6. 查询公众号业务主体信息（beta）

- 路径：`GET /api/public/beta/aboutbiz`
- 文档写法：无需鉴权
- 实测结果：与文档不一致

请求参数：

| 参数名 | 位置 | 必填 | 默认值 | 类型 | 说明 |
|--------|------|------|--------|------|------|
| `fakeid` | query | 是 | - | String | 公众号 fakeid |
| `key` | query | 否 | - | String | 文档称为抓包得到的 `x-wechat-key` |

实测示例：

```http
GET /api/public/beta/aboutbiz?fakeid=MzAwNzIyMTQ2MA==
```

实测返回：

```json
{
  "base_resp": {
    "ret": -1,
    "err_msg": "密钥已过期"
  }
}
```

结论：
- 文档中“此接口不需要 API 密钥”的说法当前不可信。
- 调用方必须假定此接口可能需要额外 key，或处于服务端校验变更中。

## 推荐实现策略

如果你在代码里接 MPText：

- `account`：可以直接使用
- `article`：按 `articles` 结构处理
- `download`：可以直接使用
- `authorinfo`：可以直接使用
- `accountbyurl`：要有失败降级
- `aboutbiz`：不要再按“免鉴权”假设编码

## 已知偏差总结

| 项目 | 文档写法 | 实测情况 |
|------|----------|----------|
| `/api/public/v1/accountbyurl` | 正常返回账号列表 | 测试样例返回 `HTTP 500` |
| `/api/public/v1/article` | 旧脚本曾按 `list` 结构消费 | 实际应读取 `articles` |
| `/api/public/beta/aboutbiz` | 不需要 API 密钥 | 实测返回“密钥已过期” |

## 维护建议

- 每次改 CLI 或 service 层前，优先用真实接口回归一次：
  - `account`
  - `article`
  - `download`
  - `authorinfo`
- 对 `accountbyurl` 和 `aboutbiz`，保留结构化错误输出，不要假定必成功。
