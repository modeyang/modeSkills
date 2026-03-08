# Skill Add

从 GitHub 安装 Claude Code Skills 并生成中文说明文档。

## 触发

当用户提及以下内容时触发：
- `/skill-add` 命令
- "安装 skill"
- "添加技能"
- "从 GitHub 安装技能"

## 参数

- `url` (必需)：GitHub 仓库地址，支持以下格式：
  - `https://github.com/owner/repo`
  - `github.com/owner/repo`
  - `owner/repo`
- `--output` 或 `-o` (可选)：指定保存目录
  - 默认：`~/Documents/ObsidianVault/DiaryFinance/Skills`

## 实现

```bash
# 使用 uv run 运行
uv run python ~/.claude/scripts/skill_add.py <github-url>

# 示例
uv run python ~/.claude/scripts/skill_add.py https://github.com/anthropics/claude-code-skills

# 指定输出目录
uv run python ~/.claude/scripts/skill_add.py owner/repo --output /path/to/directory
```

## 处理流程

1. **解析 GitHub URL**
   - 自动提取 `owner` 和 `repo` 名称
   - 验证 URL 格式

2. **克隆仓库**
   - 使用 `git clone` 拉取代码
   - 支持增量更新（已存在时执行 `git pull`）

3. **解析 Skill 结构**
   - 查找 `SKILL.md`、`skill.json` 或 `README.md`
   - 提取：技能名称、描述、触发词、使用示例

4. **安装依赖**
   - 自动检测并安装：
     - `package.json` → `npm install`
     - `pyproject.toml` → `uv sync`
     - `requirements.txt` → `uv pip install -r requirements.txt`

5. **生成中文文档**
   - 保留原始文件
   - 生成 `README_CN.md`（中文说明）

## 输出

最终文件结构：
```
{DIR}/
└── {skill-name}/
    ├── README_CN.md      (中文文档)
    ├── SKILL.md          (原始文档)
    └── ...               (其他文件)
```
