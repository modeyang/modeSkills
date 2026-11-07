# 项目变更记录

本文件记录技能功能的需求、实现及验证状态，便于从项目层追踪变更。详细设计和操作说明以对应 Issue、技能 `SKILL.md` 与技能目录内的变更记录为准；历史记录从本文件建立时开始维护，不代表此前变更的完整清单。

## 未发布

### 技能目录调整 — 退役技能移入 skills-todo

- **需求**：整理项目目录，将不再纳入统一治理的技能移出托管目录并按类别同步。
- **实现**：删除 `skills-unified/01-investment/` 下的 `MX_FinSearch`、`MX_MacroData`、`MX_StockPick`、`adata`、`hhxg-market`；adata 技能保留在 `skills-todo/adata`（含 `src/` 与 `references/`，`.venv`/`.DS_Store` 仍被 gitignore）。`registry.json` 中对应条目保留（路径失效由后续治理清理），`skills.lock.json` 已刷新。
- **验证**：`scripts/skill_harness.py registry validate` 通过（0 errors，1 warning：未注册的 quant-stock-selection）；`lock check` 通过。

### 项目级技能变更记录

- **需求**：统一记录技能功能的需求和实现，并将更新记录纳入开发流程。
- **实现**：建立本文件，在技能生命周期、Agent 规范和 PR 检查项中明确维护方式。
- **验证**：文档变更；不涉及技能运行行为。

## 已合并的近期技能变更

### portfolio-sync — 实现与技能声明集中维护

- **需求**：将采集、同步、发布契约与测试移入技能目录，兼容发布密钥编码、既有发布域和数字账户标识，并提供无需数据库密码的 SQL 批次方式。见 [Issue #48](https://github.com/modeyang/modeSkills/issues/48)。
- **实现**：在 [portfolio-sync](skills-unified/01-investment/portfolio-sync/) 中集中维护脚本、SQL、浏览器适配器和测试；支持密钥格式识别、发布域验证及经管理 API 核验的批次确认。见 [PR #49](https://github.com/modeyang/modeSkills/pull/49)。
- **验证与限制**：PR 的本地合成数据测试和 CI 通过；生产环境发布状态须另行核验，本机已知阻塞见技能操作指南。
