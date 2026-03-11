
# Mode Skills

欢迎使用 Mode Skills 仓库。这是一个集中的 Agent Skills 管理库，旨在为 OpenClaw 等智能体框架提供标准化、分类管理的能力扩展。

## 📂 项目结构

```text
/root/modeSkills/
├── skills-unified/          # 统一管理的 Skills 源目录，按领域分类
│   ├── 01-investment/       # 投资理财相关 Skills
│   ├── 02-content-extraction/ # 内容提取相关 Skills
│   ├── 03-agent-framework/  # 智能体框架相关 Skills
│   ├── 04-content-creation/ # 内容创作相关 Skills
│   ├── 05-mcp-tools/        # MCP 工具相关 Skills
│   ├── 06-utilities/        # 通用工具相关 Skills
│   └── 07-security/         # 安全相关 Skills
├── deploy_skills.py         # 自动化部署脚本
└── README.md                # 本文件
```

## 🚀 快速开始

### 1. 部署 Skills

本仓库包含一个自动化部署脚本 `deploy_skills.py`，它可以将 `skills-unified` 目录下的所有 Skills 自动软链接到全局 Skill 目录（默认为 `~/.agents/skills`），从而使这些 Skills 对所有智能体可见。

**执行部署：**

```bash
python3 deploy_skills.py
```

脚本会自动：
1.  扫描 `skills-unified` 下的所有分类目录。
2.  将每个 Skill 单独链接到 `~/.agents/skills/`。
3.  跳过已存在的实体目录或同名文件，避免覆盖。

### 2. 使用 Skills

部署完成后，您的智能体（如 OpenClaw）即可直接在配置中引用这些 Skill 名称。例如，要使用 `adata` 技能，只需在配置中启用 `adata`。

## 📚 Skills 列表

有关所有可用 Skills 的详细列表和说明，请查看 [skills-unified/README.md](./skills-unified/README.md)。

## 🛠️ 开发与贡献

如果您想添加新的 Skill：
1.  在 `skills-unified` 下选择合适的分类目录（或新建分类）。
2.  创建一个新的 Skill 目录。
3.  在该目录下添加 `SKILL.md` 描述文件和相关代码。
4.  运行 `python3 deploy_skills.py` 进行部署。
