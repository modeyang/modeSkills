# 技能独立打包、部署与执行设计准则 (Self-Contained Skill Standard)

> **生效范围**：`modeSkills` 仓库全部技能（`skills-unified/` 下所有分类）  
> **核心原则**：**声明即实现、内聚自闭环、独立可打包、独立可部署、独立可执行**。

---

## 1. 核心问题背景与设计动机

历史实践中曾出现“技能声明与实现跨项目分离”的严重反模式：
- 技能声明（`SKILL.md`）放在全局或宿主项目目录，而具体实现脚本却散落在下游消费方项目（如业务仓 `INVESTRAG/scripts/`）中；
- 依赖下游消费方私有目录中的临时静态文件（如每日生成的 `holdings.json` 软链接）作为数据源，造成知识库污染和多头维护；
- 缺少自包含的打包与测试体系，脱离特定工作区后无法独立运行、验证或分发。

本准则确立：**`modeSkills` 是所有 Agent Skill 的唯一研发、打包、版本化与分发源头。严禁将技能的声明与实现割裂在不同项目中。**

---

## 2. 三大核心准则

### 准则一：声明与实现一体化（Zero Cross-Project Split）
每个技能在 `skills-unified/<category>/<skill-name>/` 下必须是一个自包含目录，包含该技能运行所需的一切元数据与执行体：
```text
skills-unified/<category>/<skill-name>/
├── SKILL.md              # 技能入口契约与流程声明（面向 Agent）
├── OUTPUT_CONTRACT.md    # （可选）输出格式与边界契约
├── README.md             # 面向人类开发者的安装与使用指南
├── pyproject.toml / requirements.txt  # 独立依赖声明
├── scripts/              # 技能专属实现脚本与可执行 CLI
├── tests/                # 独立单元测试与端到端工作流验收测试
└── references/           # 领域参考文档、示例或模板
```
- **禁止反向依赖**：技能内部代码严禁 `import` 消费方私有业务仓库（如 `INVESTRAG`）内部的非公共模块；
- **禁止外挂脚本**：凡属于该技能职责范围的代码，必须归档于本技能的 `scripts/` 目录下，不得要求宿主项目“先手写一段脚本再跑技能”。

### 准则二：独立打包与确定性部署（Self-Contained Packaging & Deployment）
1. **控制平面统一调度**：
   - 所有技能必须在 `control-plane/registry.json` 中登记；
   - 通过 `scripts/skill_harness.py` 执行依赖锁定（`skills.lock.json`）与完整性校验（`registry validate`）；
   - 通过 `deploy_skills.py --apply` 将完备技能原子部署至各平台宿主目录（如 `~/.agents/skills/<skill-name>`、Codex、Claude 等）。
2. **零遗漏交付**：
   - 部署到宿主目录的技能必须带全自身的 `scripts/`、`references/` 和元数据，是一个即插即用的完整子系统；
   - 宿主项目只需要根据业务场景提供输入参数（或环境上下文），无需在宿主代码中复制技能实现。

### 准则三：独立执行、测试与数据源契约（Independent Execution & Contracted Data Sources）
1. **统一数据源契约**：
   - 技能如需依赖底层资产或交易数据（例如 `invest-review` 需要持仓与成交），必须对接标准数据源服务或独立管理模块（如 `portfolio-sync` 的 SQLite/Supabase 查询契约），不得要求在工作区文件系统制造静态过渡文件（如禁止要求宿主仓库每日写入 `holdings.md/json`）；
   - 数据源未就绪或未通过质量门时，技能必须具备优雅降级（Graceful Degradation）与明确的 N/A 容错机制，不能直接因找不到某个本地私有文件而抛出 `FileNotFoundError` 崩溃。
2. **测试自闭环**：
   - 技能必须在自身目录下的 `tests/` 中提供单元测试或端到端工作流测试；
   - 测试必须使用合成数据（Synthetic Fixtures）或私有临时数据库（`tempfile` / SQLite 内存库），不依赖外部真实网络、真实密钥或特定宿主机器路径；
   - 保证在任意机器运行 `pytest tests/` 或 `python3 -m unittest` 均能 100% 独立通过。

---

## 3. 验收清单（Checklist for Skills）

新技能入库或既有技能重构时，必须通过以下 5 项检查：

- [ ] **[目录完整]** 技能目录下包含 `SKILL.md`，若含执行逻辑则必须同时包含 `scripts/` 与 `tests/`。
- [ ] **[无跨项目外溢]** 技能实现不依赖宿主业务仓的未导出源码，无相对路径逃逸（如无 `../../projects/...`）。
- [ ] **[测试通过]** 在技能目录内运行 `python3 -m unittest` 无错误通过。
- [ ] **[控制平面合规]** `python3 scripts/skill_harness.py registry validate` 与 `lock check` 校验通过。
- [ ] **[部署无冲突]** `python3 deploy_skills.py` dry-run 计划无异常冲突，`--apply` 能完整同步至目标 Agent 环境。
