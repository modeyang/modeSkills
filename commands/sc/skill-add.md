# Skill Add

从 GitHub 安装 Claude Code Skills 并生成中文说明文档。

## 使用方式

```bash
# 使用 uv run 运行
uv run python ~/.claude/scripts/skill_add.py <github-url>

# 示例
uv run python ~/.claude/scripts/skill_add.py https://github.com/anthropics/claude-code-skills

# 指定输出目录
uv run python ~/.claude/scripts/skill_add.py owner/repo --output /path/to/directory
```

## 参数

- `url` (必需)：GitHub 仓库地址
- `--output` 或 `-o` (可选)：指定保存目录（默认：`~/Documents/ObsidianVault/DiaryFinance/Skills`）

## 步骤

1. **解析 GitHub 仓库信息**
   - 提取 `owner/repo` 格式
   - 克隆仓库到本地

2. **解析 Skill 结构**
   - 查找 `SKILL.md` 或 `skill.json` 文件
   - 提取技能名称、描述、触发词、实现逻辑

3. **生成中文文档**
   - 解析原始文档内容
   - 翻译为中文
   - 保存到指定目录

4. **安装依赖**
   - Node.js：`npm install`
   - Python：`uv sync`（优先）或 `uv pip install -r requirements.txt`

## 输出

- **Markdown 文档**：`{skill_name}/README_CN.md`
  - 技能名称和简介
  - 功能描述
  - 使用场景
  - 触发方式
  - 参数说明
  - 使用示例

- **原始文件**：`{skill_name}/`（保留原版文件）
