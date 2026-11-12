# Mode Skills

欢迎使用 Mode Skills 仓库。这是一个集中的 Agent Skills 管理库，旨在为 OpenClaw 等智能体框架提供标准化、分类管理的能力扩展。

## 📂 项目结构

```text
modeSkills/
├── skills-unified/          # 统一管理的 Skills 源目录，按领域分类
│   ├── 01-investment/       # 投资理财相关 Skills
│   ├── 02-content-extraction/ # 内容提取相关 Skills
│   ├── 03-agent-framework/  # 智能体框架相关 Skills
│   ├── 04-content-creation/ # 内容创作相关 Skills
│   ├── 05-mcp-tools/        # MCP 工具相关 Skills
│   ├── 06-utilities/        # 通用工具相关 Skills
│   └── 07-security/         # 安全相关 Skills
├── deploy_skills.py         # 兼容层：转发到 skill harness 控制平面
└── README.md                # 本文件
```

## 🚀 快速开始

### 1. TeamAI 原生分发（推荐）

本仓库已原生接入 **TeamAI** 架构标准，实现多智能体（Claude Code, Codex, Pi, Cursor, OpenClaw 等）的无缝分发：

```bash
# 全局模式（安装至 ~/.agents/skills 等用户级目录）
teamai init https://github.com/modeyang/modeSkills.git --scope user

# 按角色定制初始化（如交易员角色）
teamai init https://github.com/modeyang/modeSkills.git --role trader

# 会话启动时自动静默拉取更新
teamai pull
```

### 2. 控制平面与 CI 校验 (Legacy Compatibility)

`deploy_skills.py` 现作为兼容层保留，实际部署推荐使用 TeamAI，CI 门禁由 `scripts/skill_harness.py` 执行。

常用命令：

```bash
python3 scripts/skill_harness.py registry validate
python3 scripts/skill_harness.py lock check
python3 deploy_skills.py  # 提示废弃并执行 dry-run
```

说明：
1. `python3 deploy_skills.py` 只执行 `deploy plan`，用于 dry-run 检查，不会落地变更。
2. `python3 deploy_skills.py --apply` 才会执行 `deploy apply`，这是唯一允许实际写入的兼容入口。
3. `registry validate` 和 `lock check` 用于控制平面自检，可直接接入 CI。
4. 内置目标包含 Codex/Claude 的用户级与项目级目录、`~/.agents/skills`，以及 OpenClaw 通用目录。没有 Harness 标记的同名路径会被视为冲突，绝不覆盖。

### 2. 使用 Skills

部署完成后，您的智能体（如 OpenClaw）即可直接在配置中引用这些 Skill 名称。例如，要使用 `adata` 技能，只需在配置中启用 `adata`。

### 3. Dry-run 与回滚

- Dry-run：先运行 `python3 deploy_skills.py`，确认计划输出与审计摘要，再决定是否执行 `--apply`。
- 回滚：按 `deploy apply` 输出中的 rollback 指令执行；本地运行态会写入 `.skill-harness/`，这些缓存/状态文件默认不入库，便于按控制平面记录执行回退。

## 📚 Skills 列表

GitLab 工程环境配置见 [setup-glab-env](skills-unified/06-utilities/setup-glab-env/README.md)。

有关所有可用 Skills 的详细列表和说明，请查看 [skills-unified/README.md](./skills-unified/README.md)。

## 🛠️ 开发与贡献

如果您想添加或维护 Skill：

1. 必须遵循 [技能自闭环与独立打包准则](docs/skill-packaging-standard.md)：技能声明（`SKILL.md`）、实现代码（`scripts/`）、测试（`tests/`）与契约必须一体化自闭环于自身目录中，严禁跨项目割裂维护。
2. 按 [技能生命周期流程](docs/agents/skill-lifecycle.md) 明确需求、实现、测试与注册。
3. 在 `skills-unified` 下选择分类并维护技能目录、`SKILL.md` 和相关代码。
4. 在项目 [CHANGELOG.md](CHANGELOG.md) 中记录需求、实现和验证状态；已有技能级变更记录时同步更新。
5. 先运行 `python3 deploy_skills.py` 检查计划，再按需执行 `python3 deploy_skills.py --apply`。
