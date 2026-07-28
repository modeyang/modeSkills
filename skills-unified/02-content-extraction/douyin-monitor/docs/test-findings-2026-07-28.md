# Douyin Monitor 测试发现与缺陷清单

日期：2026-07-28
测试环境：macOS, Python 3.10+, uv, Dashboard port 8766

---

## 一、测试覆盖范围

| 测试类型 | 覆盖内容 | 结果 |
|----------|----------|------|
| API 端点 | health/bloggers/videos/stats/scan/blogger CRUD/video_preview | 部分通过 |
| CLI 命令 | --help/blogger list/state show/monitor latest --dry-run | 部分通过 |
| 浏览器 UI | 页面渲染/博主管理/筛选/同步/控制台错误 | 部分通过 |
| 集成链路 | douyin-parser 发现/命令格式/内容提取管道 | 部分通过 |

---

## 二、缺陷清单

### P0 - 阻断性缺陷

#### BUG-001: /api/videos 返回 500（数据库记录列偏移）

- **现象**：`GET /api/videos` 返回 `{"detail":{"code":"invalid_stored_data","message":"Invalid create_time for video 7636677505005621433"}}`
- **根因**：3 条视频记录的 `create_time` 列存储了 URL 字符串而非整数时间戳，数据插入时列发生偏移（title→create_time→share_url 依次错位）
- **影响**：整个视频列表无法加载，Dashboard 视频网格为空
- **受影响记录**：video_id = 7636672539859755199, 7636673713329044643, 7636677505005621433
- **修复方案**：
  1. 数据修复：修正 3 条记录的列值
  2. 容错增强：`_decode_create_time` 遇到无效值时跳过该记录并记录警告，而非抛出异常导致整个请求失败

#### BUG-002: MonitorService 目标解析与 SQLite 存储脱节

- **现象**：`monitor latest --all` 和 Dashboard 扫描均返回 `total_bloggers: 0`
- **根因**：`MonitorService._resolve_targets()` 始终从 `RegistryStore`（JSON 文件 `bloggers.json`）读取博主列表，但实际数据存储在 SQLite 中，`bloggers.json` 不存在
- **影响**：监控扫描功能完全失效，无法获取任何博主的最新作品
- **修复方案**：当 `--backend sqlite` 时，MonitorService 应从 SQLiteStore 解析目标博主

### P1 - 功能缺失

#### MISS-001: 缺少内容提取管道

- **现象**：项目只监控和存储视频元数据（title/create_time/share_url/cover），没有调用 douyin-parser 提取视频内容（无水印链接、语音转写）并保存到本地的流程
- **用户需求**：将内容进行提取保存到本地方便后续链路处理
- **修复方案**：
  1. 新增 `scripts/content_extractor.py`：封装 douyin-parser 调用（parse + transcribe）
  2. CLI 新增 `extract` 子命令：`monitor extract --blogger <key>` / `monitor extract --video <id>`
  3. 提取结果保存到 `user-data/extracted/<video_id>/` 目录（含 metadata.json + transcript.txt）
  4. 提取完成后标记 `processed = 1`

#### MISS-002: Dashboard 缺少内容提取操作入口

- **现象**：Dashboard 只能查看视频列表和预览，无法触发内容提取
- **修复方案**：
  1. API 新增 `POST /api/video/{video_id}/extract` 端点
  2. API 新增 `POST /api/extract` 批量提取端点
  3. 前端视频卡片增加"提取"按钮
  4. 前端增加批量提取入口

### P2 - 架构/配置问题

#### ARCH-001: douyin-parser 路径发现不支持平级目录

- **现象**：`_resolve_douyin_parser_dir()` 只检查 `DOUYIN_PARSER_DIR` 环境变量和 `~/.hermes/skills/` 下的固定路径，不检查项目平级目录 `../douyin-parser`
- **影响**：在开发环境中，如果未设置环境变量且 `~/.hermes` 中无安装，则无法找到 parser
- **修复方案**：在发现候选列表中增加 `Path(__file__).resolve().parents[2] / "douyin-parser"`（即项目平级目录）

#### ARCH-002: video_upsert_batch 缺乏数据校验

- **现象**：BUG-001 的列偏移数据能成功写入数据库，说明 upsert 逻辑未校验 `create_time` 类型
- **修复方案**：在 `sqlite_store.video_upsert_batch` 中增加类型断言

### P3 - 体验优化

#### UX-001: 视频卡片未展示封面图

- **现象**：视频卡片只显示 "▶" 文字占位符，`cover` 字段有 URL 但未渲染为图片
- **修复方案**：使用 cover URL 作为卡片背景图（带 fallback）

#### UX-002: 无 processed 状态可视化

- **现象**：已提取和未提取的视频在 UI 上无区分
- **修复方案**：卡片增加状态标记（已提取/待提取）

---

## 三、正常工作的功能

- `/api/health` 健康检查
- `/api/bloggers` 博主列表（含 video_count 聚合）
- `/api/stats` 统计数据（含 tag_stats）
- `/api/scan/status` 扫描状态查询
- `POST /api/scan` 触发扫描（机制正常，但因 BUG-002 无实际效果）
- `POST /api/blogger` 添加博主（参数校验完善）
- `PUT /api/blogger/{id}` 更新博主
- `DELETE /api/blogger/{id}` 删除博主
- `/api/video_preview/{id}` 和 `/api/video_stream/{id}` 视频代理
- CLI `blogger list/add/remove/enable/disable/import/export`
- CLI `state show/clear`
- Dashboard UI 渲染（深色主题、布局、博主管理弹窗）
- douyin-parser CLI 命令格式（`video-parser parse --json douyin <link>`）与调用代码一致

---

## 四、修复优先级

1. BUG-001 → 数据修复 + 容错（解除视频列表阻断）
2. BUG-002 → MonitorService SQLite 目标解析（恢复监控核心功能）
3. ARCH-001 → parser 路径发现增强
4. MISS-001 → 内容提取管道
5. MISS-002 → Dashboard 提取入口
6. ARCH-002 → 写入校验
7. UX-001/002 → 体验优化

---

## 五、修复结果记录

| 编号 | 状态 | 修复内容 | 验证 |
|------|------|----------|------|
| BUG-001 | 已修复 | 修正 3 条 DB 记录列偏移；`_decode_create_time` 改为跳过无效记录并记录警告 | `/api/videos` 正常返回 487 条 |
| BUG-002 | 已修复 | MonitorService 接受 `sqlite_store` 参数，优先从 SQLite 解析目标 | `monitor latest --all --dry-run` 返回 20 博主/19 视频 |
| ARCH-001 | 已修复 | `_resolve_douyin_parser_dir` 增加平级目录候选（优先级仅次于环境变量） | 发现 `../douyin-parser` |
| MISS-001 | 已修复 | 新增 `scripts/content_extractor.py` + CLI `monitor extract` 子命令 | 成功提取 2 个视频（parse+transcribe） |
| MISS-002 | 已修复 | API `POST /api/video/{id}/extract` + `POST /api/extract`；前端“提取”按钮 | 端点注册成功 |
| ARCH-002 | 已修复 | `video_upsert_batch` 增加 create_time 类型校验（非法值回退为 0） | 测试通过 |
| UX-001 | 已修复 | 视频卡片渲染 cover 图片（带 fallback） | 前端代码更新 |
| UX-002 | 已修复 | 卡片增加“已提取”徽章 + 提取按钮状态 | 前端代码更新 |

测试结果：`uv run pytest tests/ -x -q` → **126 passed, 1 skipped**
