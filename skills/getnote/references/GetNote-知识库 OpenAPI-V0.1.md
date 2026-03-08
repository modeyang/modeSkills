---
title: "Get笔记知识库 OpenAPI v0.1"
source: "https://doc.biji.com/docs/QfMcwcoHqic5urkTBQKcAPIWnJe"
author: "Get笔记团队"
published: true
created: 2025-12-25
description: "Get笔记知识库搜索接口文档，支持AI智能搜索和知识库召回"
tags:
  - "api"
  - "knowledge-base"
  - "search"
  - "getnote"
---

# Get笔记知识库 OpenAPI v0.1

## 📋 目录

- [更新日志](#更新日志)
- [接口基本信息](#接口基本信息)
- [知识库搜索接口](#知识库搜索接口)
- [知识库召回接口](#知识库召回接口)
- [Dify外部知识库API](#dify外部知识库api)

---

## 🔄 更新日志

| 更新日期 | 更新功能 | 备注 |
|---------|---------|------|
| 2025-05-08 | 1. 简化所有接口请求参数中的 `history`，无需传递该参数且不影响接口返回<br>2. stream接口新增返回引用数据（msg_type: 105） | 优化接口性能 |

---

## 🔌 接口基本信息

### 基础信息

| 项目 | 说明 |
|-----|------|
| **接口地址** | `https://open-api.biji.com/getnote/openapi` |
| **鉴权方式** | OAuth 2.0 Bearer Token Authentication |
| **Content-Type** | `application/json` |

### 鉴权说明

所有接口需要在请求头中携带Bearer Token：

```http
Authorization: Bearer YOUR_ACCESS_TOKEN
Content-Type: application/json
```

---

## 🔍 知识库搜索接口

**经过AI处理之后的智能搜索结果**

### 接口信息

| 项目 | 说明 |
|-----|------|
| **接口地址** | `/knowledge/search` 或 `/knowledge/search/stream` |
| **请求方法** | `POST` |
| **返回格式** | JSON（普通）或 Stream（流式） |

### 请求参数

| 字段 | 类型 | 是否必须 | 说明 | 示例 |
|-----|------|---------|------|------|
| `question` | `string` | ✅ 是 | 用户问题 | `"IP是什么"` |
| `topic_ids` | `List[string]` | ✅ 是 | 知识库ID列表（当前只支持1个） | `["lJ6BmJGQ"]` |
| `deep_seek` | `bool` | ✅ 是 | 是否启用深度思考 | `true` |
| `refs` | `bool` | ❌ 否 | 是否需要引用数据 | `false`（默认） |
| `history` | `Array[object]` | ❌ 否 | 搜索历史记录（用于追问） | 见下方示例 |

#### history 参数结构

```json
[
  {
    "content": "IP是什么",
    "role": "user"
  },
  {
    "content": "IP就是网络地址",
    "role": "assistant"
  }
]
```

### 请求示例

```bash
curl -X POST "https://open-api.biji.com/getnote/openapi/knowledge/search" \
  -H "Authorization: Bearer YOUR_ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "question": "黑洞是什么？",
    "topic_ids": ["lJ6BmJGQ"],
    "deep_seek": true,
    "refs": true
  }'
```

### 响应格式

#### Stream 响应（msg_type 说明）

| msg_type | 类型 | 说明 |
|----------|------|------|
| `6` | 处理流程 | 返回当前处理状态和进度 |
| `21` | 深度思考过程 | AI深度思考的内容片段 |
| `22` | 思考时长 | 深度思考耗时（毫秒） |
| `1` | 回答内容 | AI回答的内容片段 |
| `3` | 结束 | 标记响应结束 `[END]` |
| `8` | 风控 | 风控提醒信息 |
| `0` | 错误 | 错误信息 |
| `105` | 引用数据 | 参考的知识库内容 |

#### Stream 响应示例

```bash
# msg_type: 6 - 处理流程
data: {"code":200,"data":{"msg":"收到问题","processName":"recive_question","processStatus":"end"},"msg_type":6,"retry":30000}

# msg_type: 105 - 引用数据
data: {"code":200,"msg_type":105,"retry":30000,"data":{"msg":"","ref_list":[...]}}

# msg_type: 21 - 深度思考过程
data: {"code":200,"data":{"msg":"嗯"},"msg_type":21,"retry":30000}

# msg_type: 22 - 思考时长
data: {"code":200,"data":{"msg":"22081"},"msg_type":22,"retry":30000}

# msg_type: 1 - 回答内容
data: {"code":200,"data":{"msg":"IP"},"msg_type":1,"retry":30000}

# msg_type: 3 - 结束
data: {"code":200,"data":{"msg":"[END]"},"msg_type":3,"retry":30000}
```

#### JSON 响应示例

```json
{
  "h": {
    "c": 0,
    "e": "",
    "s": 1741247909,
    "t": 26688,
    "apm": "496245180013253"
  },
  "c": {
    "answers": "\n\n根据搜索结果...",
    "deep_seek": "嗯，用户让我举个具体的例子..."
  }
}
```

---

## 📚 知识库召回接口

**未经AI处理的原始召回结果**

### 接口信息

| 项目 | 说明 |
|-----|------|
| **接口地址** | `/knowledge/search/recall` |
| **请求方法** | `POST` |
| **返回格式** | JSON |

### 请求参数

| 字段 | 类型 | 是否必须 | 说明 | 示例 | 备注 |
|-----|------|---------|------|------|------|
| `question` | `string` | ✅ 是 | 搜索问题 | `"IP是什么"` | |
| `topic_id` | `string[]` | ❌ 否 | 知识库ID | `"DMJaGYbL"` | 与 `topic_ids` 必须有一个不为空 |
| `topic_ids` | `string[]` | ❌ 否 | 知识库ID列表 | `["DMJaGYbL"]` | 当前只支持1个，优先使用 |
| `top_k` | `int` | ❌ 否 | 返回相似度最高的N个结果 | `10` | 默认：10 |
| `intent_rewrite` | `bool` | ❌ 否 | 问题意图重写 | `true` | 默认：false |
| `select_matrix` | `bool` | ❌ 否 | 对结果进行重选 | `true` | 默认：false |
| `history` | `Array[object]` | ❌ 否 | 搜索历史记录 | | 用于追问 |

### 请求示例

```bash
curl -X POST "https://open-api.biji.com/getnote/openapi/knowledge/search/recall" \
  -H "Authorization: Bearer YOUR_ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "question": "关税是什么？",
    "topic_ids": ["DMJaGYbL"],
    "top_k": 10,
    "intent_rewrite": true
  }'
```

### 响应字段说明

| 字段 | 类型 | 说明 |
|-----|------|------|
| `id` | `string` | 召回资源的唯一ID |
| `title` | `string` | 召回资源的标题（可能为空） |
| `content` | `string` | 召回的内容片段 |
| `score` | `float` | 相似度得分 |
| `type` | `string` | 资源类型：`FILE`/`NOTE`/`BLOGGER` |
| `recall_source` | `string` | 召回来源：`embedding`/`keyword` |

### 响应示例

```json
{
  "h": {
    "c": 0,
    "e": "",
    "s": 1741253826,
    "t": 2099,
    "apm": "4962fec80013253"
  },
  "c": {
    "data": [
      {
        "id": "PAO/hakxI/mel6b+g+SuCA==",
        "title": "一口气了解关税",
        "content": "📈 关税的基本概念与运行机制...",
        "score": 0.09380767438923665,
        "type": "NOTE",
        "recall_source": "embedding"
      },
      {
        "id": "PAO/hakxI/mel6b+g+SuCA==",
        "title": "【完整纯享版】一口气了解通胀",
        "content": "📈 通胀现象与案例...",
        "score": 0.07456002020546793,
        "type": "BLOGGER",
        "recall_source": "embedding"
      }
    ]
  }
}
```

---

## 🔗 Dify 外部知识库 API

Get笔记知识库已集成到 [Dify](https://dify.ai) 平台，可作为外部知识库使用。

**详见：** [在 Dify 中使用 Get 笔记知识库](https://doc.biji.com/docs/IO03w4Gm7iVmErkuyKhc3xh6ntc)

---

## 📝 附录

### 资源类型说明

| 类型值 | 说明 | 示例 |
|-------|------|------|
| `FILE` | 上传的文件 | PDF、Word、TXT等文档 |
| `NOTE` | 用户创建的笔记 | Get笔记应用中的笔记内容 |
| `BLOGGER` | 订阅的博主/直播内容 | 公众号文章、抖音视频等 |

### 召回来源说明

| 来源值 | 说明 | 特点 |
|-------|------|------|
| `embedding` | 向量检索 | 基于语义相似度，支持模糊匹配 |
| `keyword` | 关键词检索 | 基于精确关键词匹配 |

### 错误码说明

| 错误码 | 说明 | 处理建议 |
|-------|------|---------|
| `200` | 成功 | 正常处理 |
| `401` | 未授权 | 检查Token是否有效 |
| `403` | 禁止访问 | 检查知识库权限 |
| `404` | 资源不存在 | 检查知识库ID是否正确 |
| `429` | 请求过于频繁 | 降低请求频率 |
| `500` | 服务器错误 | 稍后重试或联系客服 |

---

## 📞 技术支持

- **官方文档**: https://doc.biji.com
- **API密钥申请**: https://biji.com
- **问题反馈**: 联系Get笔记技术支持团队

---

**文档版本**: v0.1
**最后更新**: 2025-12-25
