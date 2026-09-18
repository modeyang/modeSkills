# 抖音博主页面改造交接文档

> 更新时间：2026-09-12 15:04（Asia/Shanghai）
> 项目目录：`/Users/yanggenxing/opensrc/modeSkills/skills-unified/02-content-extraction/douyin-monitor`
> 用途：交接本次抖音博主 Dashboard 四项需求的需求确认、设计方案、实现进度、验收结果和后续注意事项。

## 1. 用户确认的四项需求

1. **投资内容汇总与博主视频作品必须用 Tab 切换**，不能继续上下堆叠在同一个页面。
2. **第一眼快速了解每个博主视频的核心内容**，不能使用简单截断文本作为作品展示。
3. **从专业投资视角分析内容**，用于判断市场行情、投资方向和策略，并输出投资观点。
4. **AI 技术相关内容单独增加一个 Tab**，不能混在投资内容汇总中。

## 2. 已确认的产品决策

### 2.1 页面结构

右侧内容区采用三个 Tab：

- `投资汇总`
- `AI 技术`
- `博主作品`

左侧筛选栏继续保留，包括：

- 日期范围
- 标签筛选
- 博主搜索和博主选择
- 统计卡片

Tab 右侧保留时间窗选择器：`24 小时 / 48 小时 / 72 小时`，以及「刷新分析」按钮。

### 2.2 单条作品卡片

用户最终选择精简但完整的结构：

- 一句话核心结论
- 1-2 条关键信息
- 涉及公司、产品或产业环节
- 信号倾向：偏多 / 偏空 / 中性 / 风险
- 内容形态和主题标签
- 查看全文 / 视频预览入口

已取消原来 `.summary-snippet` 的两行 `line-clamp` 截断展示。

### 2.3 投资综述

投资汇总 Tab 顶部显示投资综述卡，包含：

- 市场行情
- 投资方向及强度（高 / 中 / 低）
- 策略要点
- 分歧与风险
- 样本数量、置信度、生成时间

约束：只做研究判断，不输出具体买卖指令或仓位建议。

### 2.4 AI 技术 Tab

AI 技术按以下子领域分组：

- 模型与算法
- 算力与硬件
- AI 应用与工具
- 其他 AI 资讯

AI 技术综述包含：

- 技术进展
- 关注方向
- 技术成熟度：商用 / 导入期 / 概念期
- 后续跟踪节点
- 对投资方向的映射
- 置信度

## 3. 设计方案记录

本次设计阶段生成了 5 张设计图，设计意图如下：

### 设计图 1：整体框架与 Tab 结构

展示顶部操作栏、左侧筛选栏和右侧三个 Tab 的整体布局。

### 设计图 2：投资汇总 Tab

顶部为投资综述卡，下面按主题分组展示作品卡片。投资综述包含行情、方向、策略、分歧与风险。

### 设计图 3：AI 技术 Tab

顶部为技术综述卡，下面按模型与算法、算力与硬件、AI 应用与工具分组展示。

### 设计图 4：作品卡片前后对比

左侧是旧版两行截断摘要；右侧是改版后的完整结构化卡片：核心结论、关键要点、实体和信号。

### 设计图 5：两层分析架构

- 第一层：单条作品结构化解析并缓存到 `summary.json`
- 第二层：按时间窗生成投资综述或 AI 技术综述并独立缓存
- 本地关键词分类不消耗 token

## 4. 现有实现文件

### 前端

- `web/static/index.html`
  - 三 Tab DOM 结构
  - `role="tablist"`、`role="tab"`、`role="tabpanel"`
  - 投资汇总、AI 技术、博主作品三个面板
- `web/static/js/app.js`
  - Tab 切换与左右方向键导航
  - 投资汇总加载
  - AI 技术 Tab 懒加载
  - 投资综述和 AI 技术综述渲染
  - 结构化作品卡片渲染
  - 时间窗、博主、标签、分页、视频预览联动
- `web/static/css/styles.css`
  - Tab 样式
  - 投资综述样式
  - AI 技术综述样式
  - 结构化作品卡片样式
  - 深色 / 浅色主题和响应式布局

### 后端与分析服务

- `scripts/content_summary.py`
  - 单条作品结构化分析
  - 形态与主题分类
  - AI 子领域分类
  - 投资综述生成
  - AI 技术综述生成
  - 内容哈希缓存
  - digest 独立缓存
- `scripts/dashboard_db.py`
  - 最近时间窗视频查询
  - 博主和标签筛选
- `web/server.py`
  - 内容汇总 API
  - 投资综述 API
  - AI 技术 API
  - 刷新分析 API
- `config/content_categories.json`
  - 形态词表
  - 投资主题词表
  - AI 子领域词表

### 测试

- `tests/test_content_summary.py`
- `tests/test_dashboard_api.py`
- `tests/test_dashboard_db.py`
- `tests/test_dashboard_static.py`

## 5. API 清单

```text
GET  /api/content-summary
GET  /api/content-summary/digest
GET  /api/content-summary/ai
GET  /api/content-summary/categories
POST /api/content-summary/refresh
```

常用参数：

```text
hours=24|48|72
blogger_id=<可选>
tag=<可选>
```

## 6. 缓存结构

### 单条作品分析缓存

```text
user-data/extracted/<video_id>/summary.json
```

当前单条缓存版本：`3`

缓存内容包括：

- `verdict`
- `points`
- `entities`
- `signal`
- `source`
- `status`
- `model`
- `generated_at`

分类词表已从单条分析哈希中解耦，调整关键词不会重新消耗单条 LLM 分析。

### 投资 / AI 综述缓存

```text
user-data/summary_digest/*.json
```

AI 综述缓存文件使用 `ai-` 前缀。

当前 digest 版本：`2`

## 7. 已完成进度

| 项目 | 状态 | 说明 |
|---|---|---|
| 三 Tab 页面结构 | 已完成 | 投资汇总 / AI 技术 / 博主作品 |
| 单条结构化作品卡片 | 已完成 | 取消文本截断 |
| 投资综述 | 已完成 | 行情、方向、策略、分歧风险 |
| AI 技术 Tab | 已完成 | 四类 AI 子领域和技术综述 |
| 分类词表优化 | 已完成 | 增加消费电子、大宗/有色、观点和快讯词汇；空内容形态兜底 |
| Tab 键盘导航 | 已完成 | 左右方向键切换，ARIA 属性完整 |
| 视频库功能 | 已完成 | 分页、视频预览、博主筛选、标签筛选 |
| 页面浏览器验收 | 已完成 | 已走真实浏览器流程 |

## 8. 验收结果

### 相关测试

最近一次相关测试：

```text
78 passed
```

### 完整测试

完整 pytest 曾得到：

```text
170 passed, 1 skipped
```

另有一个与本次 Dashboard 改动无关的既有失败：

```text
tests/test_cli.py::test_cli_initial_sync_new_blogger_window_and_save
```

原因：测试硬编码了旧日期 `2026-08-23`，当前日期已变为 `2026-09-12`。

### 真实浏览器验收

已验证：

- 投资汇总默认显示
- 24 / 48 / 72 小时切换
- AI 技术 Tab 加载和分组
- AI 技术综述加载
- 博主作品 Tab
- 第 1 页到第 2 页分页
- 博主筛选：口罩哥研报60秒
- 视频预览对话框
- 标签筛选
- Tab 左右方向键
- 未发现浏览器控制台错误

实测示例：

- 72 小时投资内容：107 条
- 72 小时 AI 技术内容：59 条，48 条已分析
- 口罩哥研报60秒筛选后投资汇总：29 条

## 9. 设计截图索引

以下截图已保存在当前项目目录下的 `user-data/reports/`：

- `user-data/reports/final-dashboard-three-tabs.png`
  - 三 Tab 最终页面
- `user-data/reports/step2-structured-cards.png`
  - 结构化作品卡片
- `user-data/reports/step3-invest-digest.png`
  - 投资综述页面
- `user-data/reports/step4-ai-tab.png`
  - AI 技术 Tab
- `user-data/reports/tab-invest.png`
  - 投资汇总页早期验收截图

用户提供的对照截图原始路径：

```text
/Users/yanggenxing/.workbuddy/clipboard-images/clipboard-2026-09-12T06-33-26-722Z-a747e48e.png
```

## 10. 当前截图差异调查状态

最近一次只读取证确认：

- 8765 健康检查为 200
- HTML 含新版三 Tab 标记
- OpenAPI 含五个内容汇总相关路由
- 浏览器实际视口曾为 `1280x577`
- 当前 CSS 实际为深色主题：
  - body：`rgb(11, 13, 17)`
  - topbar/sidebar：`rgb(20, 23, 29)`
  - 左栏：约 `300px`
  - 内容区：约 `980px`
- 当前模型无法直接视觉读取上传 PNG；本机 Vision OCR 尝试被系统终止，因此没有对用户截图内容做未经证实的视觉判断。

只读对照截图曾保存到：

```text
/tmp/current-dashboard-readonly.png
```

## 11. 后续 Agent 注意事项

1. 继续处理截图差异时，先做能力预检：当前模型是否能直接视觉读取图片，浏览器是否可用，是否有 computer-use / DOM / Console / Network 能力。
2. 如果截图需要精确视觉比对，不要仅凭 DOM 猜测；应使用可用的多模态或计算机视觉通道。
3. 不要在没有用户确认前触发「同步全部」「批量提取」或「刷新分析」。
4. 首次生成投资或 AI 综述可能需要几十秒；缓存命中后速度较快。
5. Dashboard 进程在某些后台启动方式下可能被宿主回收。验证时优先使用能保持进程生命周期的后台任务方式，并先检查 `/api/health`。
6. 不要覆盖或删除 `.workbuddy` 目录。
7. 当前项目有未提交改动，先查看 `git status`，不要擅自提交或重置。

## 12. 建议下一 Agent 调用的 Skills

- `agent-browser`：真实浏览器、DOM、交互、截图和页面验收。
- `frontend-dev`：继续做前端结构、样式、响应式和可访问性调整时使用。
- `impeccable`：需要重新设计视觉层级、布局或高质量界面时使用。
- `buddy-image-processing`：仅在用户明确要求图片增强、修复、去水印或抠图时使用；它不等同于截图理解能力。
