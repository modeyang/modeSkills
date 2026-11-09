# FinAgent Monitor AI-native 改造方案

更新时间：2026-09-23

## 1. 目标

将 FinAgent Monitor 从“规则优先、LLM 独立回填”升级为“AI 负责语义理解、路由、证据计划与不确定性表达；确定性代码负责采集、去重、状态机、数据库写入和安全门禁”。

AI-native 不等于所有函数都调用 LLM。不可交给模型的边界必须保持确定性：

- 原始来源保存与不可变事实存储
- X/网页采集、超时、重试、去重
- Schema、枚举、权限、幂等和写入
- INVESTRAG 的 workflow 门禁与最终落盘

## 2. 当前状态诊断

当前系统已经具备：

- X 多通道采集与原始载荷保留
- 标准化、富化、长文展开和 SQLite fact-store
- `signal_entities` / `entity_extraction_state` 语义实体表
- INVESTRAG workflow 写入边界
- 人工 feedback 与基础校准

主要缺口：

1. 主入库管线仍主要由关键词、正则、固定权重评分驱动。
2. `analysis/entity_extraction.py` 目前是独立回填 CLI，没有进入主入库闭环。
3. 事件聚类使用文本相似度，缺少语义事件归并。
4. Claim、证据引用、冲突和验证状态没有成为一等对象。
5. 报告基本是模板拼接，没有基于证据的上下文综合。
6. feedback 只是乘数调整，没有主动学习、校准和回测闭环。
7. Dashboard/调度器还没有统一的异步 AI 任务状态与预算管理。

## 3. 最小可行改造顺序

### Phase 1：接入语义实体抽取（已完成）

目标：把既有 LLM 实体抽取能力接入主 pipeline，但不改变确定性评分和原始入库。

要求：

- 可选开启；没有 LLM key 时完全不影响采集和评分。
- 入库成功优先，LLM 失败只记录 `entity_extraction_state`，不得阻塞 raw/normalized/fact signal。
- 复用现有 `signal_entities`、`entity_extraction_state`、`LLMConfig` 和 `EntityExtractor`。
- 使用 normalized hash / extraction state 幂等，避免重复付费。
- 有并发、limit、genre、since-hours 等预算控制。
- 保留模型名、状态、错误和抽取时间。
- Dashboard 的板块、博主实体和报告可读取已有实体表。

验收：

- 无 LLM key 的现有 pipeline 测试通过。
- LLM 开启时可产生实体记录。
- 单条 LLM 失败不会让整批 ingestion 失败。
- 重跑不会重复写相同实体。
- 现有 deterministic score、dedup、workflow 边界不变。

### Phase 2：Claim / Evidence / Verification

新增 claim 单元和证据引用：

```text
post -> claims -> evidence_refs -> verification_result
```

AI 负责拆解事实、推断、预测、情绪；工具负责检索公司公告、财报、交易所和政府来源；确定性代码保存引用、状态和审计记录。

### Phase 3：语义事件图与校准评分

- embedding 初筛 + LLM 事件归并
- 事件主线、别名、上下游关系
- 分离事实置信度、来源质量、推理置信度和市场影响
- 规则只作为安全底线，不再作为唯一投资评分来源

### Phase 4：证据型报告与 Dashboard Agent

- 报告 Agent 只能引用 fact-store / evidence graph
- 根据用户问题动态选择时间窗、板块、持仓和证据
- Dashboard 增加自然语言查询、解释、冲突查看和人工批准

### Phase 5：反馈主动学习与自适应调度

- 主动选择最有信息量的人工标注
- 按作者、主题、内容类型和模型版本校准
- 根据市场状态、作者活跃度和事件热度调整采集预算

## 4. 本轮开发任务

- [x] 保存本方案
- [x] 接入 Phase 1 语义实体抽取
- [x] 增加 Phase 1 回归测试
- [x] 运行 focused test、isolated pipeline test 和 acceptance review
- [ ] 记录未完成的 Phase 2-5 作为 backlog，不在本轮扩大范围

## 5. 回滚与故障策略

- 默认关闭或自动降级：无 key、超时、解析失败均不影响原始入库。
- 不删除历史 `signal_entities`；模型升级通过 model/version 和 extraction state 重新抽取。
- 任何 AI 输出必须经过结构化解析、长度/枚举/数量校验。
- AI 输出不能直接创建 INVESTRAG 正式知识或交易指令。
- 所有新 AI 阶段必须可通过环境变量关闭，并保留 deterministic fallback。

## 6. 当前明确不做

- 不在本轮实现 Claim 验证 Agent。
- 不在本轮替换现有评分器。
- 不在本轮重写事件聚类器。
- 不在本轮改造报告模板为完全自由生成。
- 不在本轮引入新依赖或新的向量数据库。
