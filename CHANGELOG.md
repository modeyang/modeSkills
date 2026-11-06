# 项目变更记录

本文件记录技能功能的需求、实现及验证状态，便于从项目层追踪变更。详细设计和操作说明以对应 Issue、技能 `SKILL.md` 与技能目录内的变更记录为准；历史记录从本文件建立时开始维护，不代表此前变更的完整清单。

## 未发布

### invest-review — 盘后复盘迁移

- **需求**：将盘后复盘迁入项目并复用 portfolio-sync，见 [Issue #53](https://github.com/modeyang/modeSkills/issues/53)。
- **实现**：迁入手动触发的 [复盘技能](skills-unified/01-investment/invest-review/SKILL.md)，成交接口明确返回覆盖证据不足和冲突数量；明确冲突记录的局限、最新入口资格及历史复盘不得回退较新入口。
- **产物写入**：通过 [写入契约](skills-unified/01-investment/invest-review/OUTPUT_CONTRACT.md) 校验 Agent 提供的证据和四份内容，保护已有文件及较新的持仓入口；每个链接独立原子替换，失败时尽力恢复。
- **验证与限制**：合成 CLI 测试覆盖快照、历史证据、N/A、四类产物和链接保护，以及成交覆盖不足与冲突；当前采集器缺少可核验的日期覆盖、完整账户摘要和历史日终证据。Agent 仍负责验证证据及分析真实性；未使用真实账户或知识库验收。

### 项目级技能变更记录

- **需求**：统一记录技能功能的需求和实现，并将更新记录纳入开发流程。
- **实现**：建立本文件，在技能生命周期、Agent 规范和 PR 检查项中明确维护方式。
- **验证**：文档变更；不涉及技能运行行为。

## 已合并的近期技能变更

### portfolio-sync — 实现与技能声明集中维护

- **需求**：将采集、同步、发布契约与测试移入技能目录，兼容发布密钥编码、既有发布域和数字账户标识，并提供无需数据库密码的 SQL 批次方式。见 [Issue #48](https://github.com/modeyang/modeSkills/issues/48)。
- **实现**：在 [portfolio-sync](skills-unified/01-investment/portfolio-sync/) 中集中维护脚本、SQL、浏览器适配器和测试；支持密钥格式识别、发布域验证及经管理 API 核验的批次确认。见 [PR #49](https://github.com/modeyang/modeSkills/pull/49)。
- **验证与限制**：PR 的本地合成数据测试和 CI 通过；生产环境发布状态须另行核验，本机已知阻塞见技能操作指南。
