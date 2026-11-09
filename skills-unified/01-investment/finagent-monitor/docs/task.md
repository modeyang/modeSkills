# task.md

## 项目范围（固定）
- [x] 本任务的需求 spec 与 AGENTS.md 约束均以当前目录为准：`/Users/yanggenxing/agent_knb/skills/finagent-monitor`
- [x] 本目录视为独立执行单元（即使不是独立 Git 项目）

## 历史任务清单（根据现有文档归档）
- [x] 2026-03-16 完成 FinAgent Monitor v1 初始化（目录、脚本、文档、launchd）
- [x] 2026-03-16 完成 v1 自动化运行验证（2 小时调度、日志与报告产出）
- [x] 2026-03-28 完成 v3 Phase 1 架构落地（多源接入、标准化抽取、SQLite fact-store、报告产物）
- [x] 2026-03-28 完成 v3 增强能力（链接内容提取、OCR 入库、事件聚类、作者画像、组合相关性排序、反馈校准钩子）

## 当前会话任务
- [x] 明确执行边界：以后所有需求按本目录规则执行
- [x] 建立持久化任务跟踪文件：`task.md` + `progress.md`
- [x] 将后续新增需求持续拆分为可执行 Todo（按 phase 管理）
- [x] 用 subagent 并行完成 phase-4A/4B/4C/5/6 与测试发布规范（MVP 已落地）
- [x] 用 subagent 顺序完成上线前任务（验收自动化 → 调度切换 → 运维加固 → 72h观测方案）
- [x] 用顺序任务推进上线准备（验收自动化 → 调度切换 → 运维加固）

## 上线顺序任务（本轮新增）
- [x] 顺序任务 1：验收自动化脚本（`acceptance_report.py`）并产出报告
- [x] 顺序任务 2：v3 调度切换可上线化（scheduler 参数兼容 + 切换/回滚脚本）
- [x] 顺序任务 3：运维加固与发布前检查（retention + pre_release_check）
- [ ] 顺序任务 4：72 小时真实运行观测（误报率/稳定性/跨源合并）

## 热修复任务（当前）
- [x] 修复 `bird` 返回 JSON 异常处理（容错解析 + 降级不崩溃）
- [x] 在真实 FinAgent List 跑一轮验证（成功 ingestion：`#6 source=bird fetched=20 inserted=20 signals=20`）

## Phase Todo（按你指定的目标）

### Phase-4A 信号质量修正（可并行）
- [x] 修复 `infer_tickers` 误识别（例如 `CO`、`GCC` 等噪声）
- [x] 提升链接摘要质量（过滤 twitter 跳转页，优先正文页）
- [x] 最小回归：`test_signal_quality.py` 通过
- [ ] 验收：盘中报告误报明显下降（已具备 acceptance proxy，待72h真实观测）
- [ ] 阶段提交：`phase-4a`（合并到本次最小可用提交）

### Phase-4B 反馈闭环学习（可并行）
- [x] 将 feedback 从“统计”升级为“自动调权”
- [x] 产出 `feedback_weights.json`（按标签/作者/主题调节分值）
- [x] 最小回归：`test_feedback_weights.py` + `test_scoring.py` 通过
- [ ] 验收：有反馈数据时，评分随反馈自动变化（已具备自动化检查，待72h真实反馈样本）
- [ ] 阶段提交：`phase-4b`（合并到本次最小可用提交）

### Phase-4C 多源采集扩展（可并行）
- [x] 新增第 2 个真实来源 adapter（不止 bird/json-file）
- [x] 统一落到同一 fact-store
- [x] 最小回归：`test_clustering.py` 通过（跨源相似文本归并）
- [ ] 验收：同一事件可跨源合并（已具备自动化检查，待72h真实多源跑批）
- [ ] 阶段提交：`phase-4c`（合并到本次最小可用提交）

### Phase-5 持仓联动提醒
- [x] 命中持仓时单独高亮
- [x] 给出“风险/机会/观察”动作建议
- [x] 最小回归：`test_reports.py` 通过（含“与我有关”“动作建议”）
- [ ] 验收：报告有明确“与我有关”的排序区（已具备自动化检查，待72h真实报告样例）
- [ ] 阶段提交：`phase-5`（合并到本次最小可用提交）

### Phase-6 自动化调度与运维
- [x] 固定盘前/盘中/日终任务（auto window）
- [x] 失败重试机制
- [x] 健康检查机制
- [x] 切换/回滚脚本（v2 <-> v3 launchd）
- [x] 发布前检查脚本（tests + acceptance + healthcheck）
- [x] 72h观测与总结脚本
- [ ] 验收：连续稳定跑，失败可追踪（需72h线上观察）
- [ ] 阶段提交：`phase-6`（合并到本次最小可用提交）

### 测试与发布规范
- [x] 增加最小回归测试（评分、聚类、反馈、报告渲染）
- [ ] 每个阶段单独 commit（message 必含 `phase-x`）
- [ ] 在 `progress.md` 记录每个阶段：目标、变更文件、commit hash

## Todo 工作流（执行约束）
- [x] 开始新任务前：先在本文件新增任务条目
- [x] 任务执行中：实时在 `progress.md` 记录进度与阻塞
- [ ] 任务完成后：回写本文件状态（`[ ]` -> `[x]`）并附结果说明
