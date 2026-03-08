# Manus API 参考

本文档提供 Manus API 的完整参考，包括端点、请求/响应格式、错误处理指南和高级功能。

**基础信息**:
- **基础 URL**: `https://api.manus.im`
- **OpenAI SDK 兼容性**: v1.100.2
- **认证方式**: Header-based (API_KEY)

---

## 核心 API 端点

### 1. 任务创建

**端点**: `POST /v1/responses`

#### 请求结构
```json
{
  "input": [
    {
      "role": "user",
      "content": [
        {
          "type": "input_text",
          "text": "你的查询内容"
        }
      ]
    }
  ],
  "extra_body": {
      "task_mode": "agent",
      "agent_profile": "manus-1.6",
      "project_id": "proj_abc123",
      "create_shareable_link": true,
      "hide_in_task_list": false,
      "task_id": "previous_task_id"
  }
}
```

#### extra_body 参数

| 参数 | 类型 | 必需 | 描述 |
|------|--------|------|
| task_mode | string | 是 | 任务模式："agent" |
| agent_profile | string | 是 | 代理配置：`manus-1.6-lite`, `manus-1.6`, `manus-1.6-max` |
| project_id | string | 否 | 分配到项目的 ID |
| create_shareable_link | boolean | 否 | 启用公共分享链接 |
| hide_in_task_list | boolean | 否 | 从任务列表中隐藏任务 |
| task_id | string | 否 | 链接到之前任务的 ID（用于多轮对话） |
| previous_response_id | string | 否 | 链接到之前响应的 ID（替代 task_id） |

#### content 类型

| 类型 | 说明 | 示例 |
|------|------|------|
| input_text | 纯文本输入 | `{"type": "input_text", "text": "查询内容"}` |
| input_file | 通过 file_id 引用预上传文件 | `{"type": "input_file", "file_id": "file-abc123"}` |
| input_image | 公共图像 URL | `{"type": "input_image", "image_url": "https://example.com/image.jpg"}` |
| input_image | Base64 编码图像 | `{"type": "input_image", "image_url": "data:image/png;base64,..."}` |

#### 响应结构
```json
{
  "id": "a5ej4FnVPLP8Vjvb6FoeAu",
  "object": "response",
  "status": "running",
  "model": "manus-1.6-agent",
  "createdAt": "1704134910",
  "metadata": {
      "credit_usage": "12",
      "task_url": "https://manus.im/app/a5ej4FnVPLP8Vjvb6FoeAu",
      "share_url": "https://manus.im/share/abc123"
  },
  "output": [
      {
          "id": "jxdOzAoH8RxKi45YJvww2a",
          "role": "user",
          "content": [
              {
                  "type": "input_text",
                  "text": "天空是什么颜色的？"
              }
          ]
      },
      {
          "id": "lJLNeZP1bnHE0YsAPq3Vzd",
          "role": "assistant",
          "content": [
              {
                  "type": "output_file",
                  "fileUrl": "https://manus.im/files/doc_benefits.md",
                  "fileName": "notion_benefits.md",
                  "mimeType": "text/markdown"
              }
          ]
      }
  ]
}
```

#### 任务状态
| 状态 | 说明 |
|------|------|
| running | 代理正在积极处理请求 |
| pending | 代理已暂停，等待用户输入（常见于交互式会话） |
| completed | 任务成功完成，完整结果可检索 |
| error | 任务无法完成，遇到错误 |

### 2. 任务检索

**端点**: `GET /v1/responses/{response_id}`

```python
completed_response = client.responses.retrieve(response_id="m2rLPAbg5PW76A7GYWS72B")
```

### 3. 文件管理

#### 创建文件记录
**端点**: `POST /files`

```python
class FileCreate(BaseModel):
    id: str
    object: Literal["file"]
    filename: str
    status: str
    upload_url: str
    upload_expires_at: str
    created_at: str

file_record = client.post(
    "/files",
    body={"filename": "document.pdf"},
    cast_to=FileCreate
)
```

#### 检索文件详情
**端点**: `GET /files/{file_id}`

```python
file = client.files.retrieve(file_id="file-abc123xyz")
```

#### 列出所有文件
**端点**: `GET /files`

```python
files = client.files.list()

for file in files.data:
    print(f"{file.id}: {file.filename} - {file.status}")
```

#### 删除文件
**端点**: `DELETE /files/{file_id}`

```python
client.files.delete(file_id="file-abc123xyz")
```

#### 文件状态
| 状态 | 说明 |
|------|------|
| pending | 文件记录已创建，等待上传完成 |
| uploaded | 文件成功上传并准备好使用 |
| deleted | 文件已删除（手动或48小时后自动） |

**重要提示**:
- 预签名上传 URL 在 **3 分钟**内过期
- 上传的文件在 **48 小时**后自动删除

### 4. 任务管理

#### 列出所有任务
**端点**: `GET /v1/tasks`

```python
response = client.get("/v1/tasks", cast_to=object)
tasks = response.data

for task in tasks:
    print(f"{task.id}: {task.status}")
```

#### 筛选和搜索参数

| 参数 | 类型 | 说明 | 示例 |
|------|--------|------|
| status | array | 按状态筛选 | `?status=completed&status=running` |
| limit | integer | 最大任务数（1-1000，默认100） | `?limit=50` |
| after | string | 分页光标 | `?after=task_id_123` |
| order | string | 排序方向："asc" 或 "desc" | `?order=desc` |
| order_by | string | 排序字段："created_at" 或 "updated_at" | `?order_by=created_at` |
| query | string | 搜索标题或内容 | `?query=financial%20analysis` |
| created_after | integer | Unix 时间戳 | `?created_after=1704134910` |
| created_before | integer | Unix 时间戳 | `?created_before=1704134910` |

#### 响应格式
```json
{
  "data": [
      {
          "id": "task_id_1",
          "status": "completed",
          "createdAt": "1704134910",
          "metadata": {
              "task_title": "任务标题",
              "task_url": "https://manus.im/app/...",
              "share_url": "https://manus.im/share/..."
          }
      }
  ],
  "first_id": "task_id_1",
  "last_id": "task_id_50",
  "has_more": true
}
```

#### 删除任务
**端点**: `DELETE /v1/responses/{response_id}`

```python
client.responses.delete(response_id="task_id_here")
```

#### 更新任务
**端点**: `PUT /v1/tasks/{task_id}`

```python
client.put(
    "/v1/tasks/task_id_here",
    options={
        "extra_headers": {"API_KEY": "your-api-key"},
        "extra_body": {
            "enable_shared": True,      # 启用共享
            "enable_visible_in_task_list": False,  # 从列表中隐藏
            "title": "更新后的标题"      # 重命名任务
        },
    },
)
```

### 5. 项目管理

#### 创建项目
**端点**: `POST /projects`

```python
project = client.post(
    "/projects",
    body={
        "name": "文档分析项目",
        "instructions": "始终提供关键点摘要和行动建议"
    }
)
```

#### 列出项目
**端点**: `GET /projects`

```python
projects = client.get("/projects")
```

---

## 分页处理

```python
from openai import BaseModel

class TaskList(BaseModel):
    data: list
    first_id: str
    last_id: str
    has_more: bool

all_tasks = []
after_cursor = None

while True:
    url = f"/v1/tasks?limit=50&order=desc"
    if after_cursor:
        url += f"&after={after_cursor}"

    response = client.get(url, cast_to=TaskList)
    all_tasks.extend(response.data)

    if not response.has_more:
        break

    after_cursor = response.last_id

print(f"总任务数: {len(all_tasks)}")
```

**分页方向**:
- `order=desc`: 从最新 → 最旧
- `order=asc`: 从最旧 → 最新

---

## 支持的文件类型

### 文档格式
- PDF (`.pdf`)
- DOCX (`.docx`)
- 纯文本 (`.txt`)
- Markdown (`.md`)

### 表格格式
- CSV (`.csv`)
- XLSX (`.xlsx`)

### 代码格式
- JSON (`.json`)
- YAML (`.yaml`, `.yml`)
- Python (`.py`)
- JavaScript (`.js`)
- TypeScript (`.ts`)
- 等等

### 图像格式
- PNG (`.png`)
- JPEG/JPG (`.jpg`, `.jpeg`)
- GIF (`.gif`)
- WebP (`.webp`)

---

## 代理配置

### Lite 代理
**配置**: `manus-1.6-lite`
- **用途**: 简单查询和快速任务
- **优势**: 低延迟，高性能
- **适用场景**:
  - 简单问答
  - 快速信息检索
  - 基础文本处理

### 标准代理
**配置**: `manus-1.6`
- **用途**: 通用任务
- **优势**: 平衡性能
- **适用场景**:
  - 大多数日常任务
  - 文档分析
  - 一般性 AI 处理
  - **推荐为默认配置**

### Max 代理
**配置**: `manus-1.6-max`
- **用途**: 复杂分析
- **优势**: 最大能力
- **适用场景**:
  - 深度推理任务
  - 复杂文档分析
  - 多步骤研究
  - 需要深入分析的任务

---

## 错误处理

### 常见错误码

| 错误类型 | 说明 | 解决方案 |
|---------|------|----------|
| 401 Unauthorized | API key 无效或缺失 | 验证 API_KEY header |
| 429 Rate Limit | 超过速率限制 | 实现指数退避重试 |
| 400 Bad Request | 请求格式错误 | 检查请求体格式 |
| 404 Not Found | 资源不存在 | 验证 ID 或路径 |
| 500 Internal Server | 服务器错误 | 稍后重试 |

### 错误处理示例

```python
import time

def safe_task_creation(client, content, max_retries=3):
    retries = 0
    while retries < max_retries:
        try:
            response = client.responses.create(
                input={
                    "role": "user",
                    "content": content
                },
                extra_body={
                    "task_mode": "agent",
                    "agent_profile": "manus-1.6"
                },
            )
            return response
        except Exception as e:
            retries += 1
            if retries < max_retries:
                wait_time = 2 ** retries  # 指数退避
                time.sleep(wait_time)
            else:
                raise e
```

---

## 高级功能

### 1. Webhook 集成

设置 webhooks 以实时接收任务状态更新。

1. 创建 webhook 端点（POST 接收）
2. 在 Manus 仪表板中配置 webhook URL
3. 接收包含以下数据的事件：

```json
{
  "event": "task.completed",
  "task_id": "a5ej4FnVPLP8Vjvb6FoeAu",
  "status": "completed",
  "timestamp": "1704134910"
}
```

### 2. 批量操作

高效处理多个文件或任务：

```python
# 批量上传文件
file_ids = []
for filename in ["doc1.pdf", "doc2.pdf", "doc3.pdf"]:
    file_record = upload_file(filename)
    file_ids.append(file_record.id)

# 批量创建任务
for file_id in file_ids:
    client.responses.create(
        input={
            "role": "user",
            "content": [
                {"type": "input_text", "text": "分析这个文档"},
                {"type": "input_file", "file_id": file_id},
            ],
        },
        extra_body={
            "task_mode": "agent",
            "agent_profile": "manus-1.6"
        },
    )
```

### 3. 多轮对话最佳实践

```python
# 初始请求
initial = client.responses.create(
    input={
        "role": "user",
        "content": [{"type": "input_text", "text": "分析这个图表"}],
    },
    extra_body={"task_mode": "agent", "agent_profile": "manus-1.6"},
)

# 后续请求链
followups = [
    "提供更详细的数据分析",
    "解释 Q4 的含义",
    "给出战略建议"
]

response_id = initial.id
for followup in followups:
    response = client.responses.create(
        input={
            "role": "user",
            "content": [{"type": "input_text", "text": followup}],
        },
        previous_response_id=response_id,
        extra_body={"task_mode": "agent", "agent_profile": "manus-1.6"},
    )
    response_id = response.id
```

---

## 使用示例

### 示例 1: 简单文本查询

```python
response = client.responses.create(
    input={
        "role": "user",
        "content": [{
            "type": "input_text",
            "text": "解释量子计算的基本原理"
        }]
    },
    extra_body={
        "task_mode": "agent",
        "agent_profile": "manus-1.6",
    },
)

# 轮询完成
while client.responses.retrieve(response_id=response.id).status == "running":
    time.sleep(5)

final_result = client.responses.retrieve(response_id=response.id)
print(final_result.output)
```

### 示例 2: 文档分析

```python
# 1. 上传文档
file_record = client.post(
    "/files",
    body={"filename": "report.pdf"},
    cast_to=FileCreate
)
pdf_content = requests.get("https://example.com/report.pdf").content
requests.put(file_record.upload_url, data=pdf_content)

# 2. 创建分析任务
response = client.responses.create(
    input={
        "role": "user",
        "content": [
            {"type": "input_text", "text": "总结关键财务指标"},
            {"type": "input_file", "file_id": file_record.id},
        ],
    },
    extra_body={
        "task_mode": "agent",
        "agent_profile": "manus-1.6",
        "create_shareable_link": True,
    },
)

# 3. 获取结果
while True:
    task = client.responses.retrieve(response_id=response.id)
    if task.status != "running":
        print(f"任务完成: {task.status}")
        print(f"分享链接: {task.metadata.get('share_url')}")
        break
    time.sleep(5)
```

---

## 安全和性能

### 安全最佳实践
1. **API 密钥管理**
   - 使用环境变量存储密钥
   - 开发和生产使用不同密钥
   - 定期轮换密钥以确保安全

2. **文件安全**
   - 验证文件来源
   - 仅对非敏感内容启用公共分享
   - 监控文件过期时间

3. **网络安全**
   - 所有 API 调用使用安全的 HTTPS 连接
   - 实现请求验证
   - 使用安全的依赖库

### 性能优化
1. **代理配置选择**
   - 简单任务: `manus-1.6-lite`
   - 通用任务: `manus-1.6`（推荐默认）
   - 复杂分析: `manus-1.6-max`

2. **轮询策略**
   - 使用 5-10 秒间隔
   - 避免过于频繁的轮询
   - 实现指数退避处理错误

3. **批量操作**
   - 批量上传文件
   - 批量创建相似任务
   - 使用项目组织相关任务

---

## 参考资源

- **官方文档**: https://open.manus.ai/docs/openai-compatibility
- **API 参考**: https://open.manus.ai/docs/api-reference
- **Webhooks 指南**: https://open.manus.ai/docs/webhooks
- **集成文档**: https://open.manus.ai/docs/integrations

---

**文档版本**: 1.0.0  
**最后更新**: 2025-01-13  
**Manus API 版本**: OpenAI SDK v1.100.2 兼容
