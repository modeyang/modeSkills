# Mode Skills AGENT 使用指南

本仓库采用模块化设计，每个 Python Skill 都是一个独立的项目，使用 `uv` 进行依赖管理和运行。本文档旨在帮助 AI Agent（如 Claude Code, Trae 等）理解如何正确地调用和运行这些技能。

## 🚀 核心原则

1.  **独立环境**：每个 Skill 目录下的 `pyproject.toml` 定义了该 Skill 所需的 Python 版本和依赖。
2.  **uv 管理**：所有 Python 脚本的执行**必须**通过 `uv run` 命令进行，以确保依赖正确安装且环境隔离。
3.  **不要手动安装**：Agent 不应使用 `pip install` 全局安装依赖，也不应创建全局虚拟环境。`uv` 会自动处理这一切。

## 🛠️ 如何运行 Python Skill

当 Agent 需要执行某个 Skill 中的 Python 脚本时，请遵循以下步骤：

### 1. 定位 Skill 目录

首先进入该 Skill 的根目录。例如，如果要运行 `douyin-monitor`：

```bash
cd skills/douyin-monitor
```

### 2. 使用 `uv run` 执行脚本

直接使用 `uv run` 加上脚本名称来运行。`uv` 会自动读取 `pyproject.toml`，创建虚拟环境，安装依赖，然后执行脚本。

**示例：**

```bash
# 运行 douyin_monitor.py
uv run douyin_monitor.py

# 传递参数
uv run douyin_monitor.py --config config.json
```

**如果脚本位于子目录（如 `scripts/`）：**

```bash
# 假设在 skills/some-skill 目录下
uv run scripts/main.py
```

### 3. 添加临时依赖（如果需要）

如果 Agent 在编写临时脚本或测试代码时需要额外的库，可以使用 `uv run --with`：

```bash
# 运行一个需要 pandas 的临时脚本，但 pandas 不在 pyproject.toml 中
uv run --with pandas python temp_script.py
```

## 📦 已支持 uv 的 Skill 列表

以下 Skill 已配置 `pyproject.toml`，可直接使用 `uv` 运行：

| Skill 名称 | 目录 | 核心脚本示例 |
| :--- | :--- | :--- |
| **Douyin Monitor** | `skills/douyin-monitor` | `uv run douyin_monitor.py` |
| **Douyin Extractor** | `skills/douyin-extractor` | `uv run extract-api.py` |
| **Bilibili Parser** | `skills/bilibili-parser` | `uv run bilibili_parser.py` |
| **Markdown to WeChat** | `skills/markdown-to-wechat` | `uv run scripts/convert.py` |
| **MP Article Exporter** | `skills/mp-article-exporter` | `uv run scripts/download_article.sh` (内部调用 python) |
| **NotebookLM** | `skills/notebooklm` | `uv run scripts/run.py` |
| **Flashcard Generator** | `skills/flashcard-generator` | `uv run scripts/generate_html.py` |
| **Gemini CLI** | `skills/gemini` | `uv run scripts/gemini.py` |
| **GetNote KB** | `skills/getnote-knowledge-base` | `uv run scripts/getnote_client.py` |
| **MCP Builder** | `skills/mcp-builder` | `uv run scripts/connections.py` |
| **Market Timing** | `skills/MarketTimingAnalyzer` | `uv run scripts/calculate_timing_accuracy.py` |
| **A-Stock Test** | `skills/a-stock-test-framework` | `uv run evaluate_adata.py` |
| **Bird CLI Scripts** | `skills/bird-cli` | `uv run scripts/bookmark_analyzer.py` |
| **Browser Cookie Helper** | `skills/browser-cookie-helper` | `uv run scripts/get_cookies.py --domain github.com` |

## 🍪 Browser Cookie Helper（通用 Cookie 获取）

`browser-cookie-helper` 是一个**通用 Cookie 获取技能**，其他 Skills 可以通过它获取本地浏览器的 Cookie。

### 使用方式

```python
# 方式 1：直接导入
import sys
sys.path.insert(0, 'skills/browser-cookie-helper')
from browser_cookie_helper import get_cookies, get_session

cookies = get_cookies('github.com')  # 获取 Cookie 字典
session = get_session('github.com')  # 获取带 Cookie 的 Session
```

```bash
# 方式 2：CLI 调用
python skills/browser-cookie-helper/scripts/get_cookies.py \
  --domain bilibili.com --format json
```

### 集成到其他 Skill

当一个 Skill 需要访问需要登录的网站时，可以：

1. 导入 `browser_cookie_helper`
2. 获取浏览器 Cookie
3. 使用 Cookie 发送请求

**示例（bilibili-parser）：**

```python
from browser_cookie_helper import get_cookies

cookies = get_cookies('bilibili.com')
response = requests.get('https://api.bilibili.com/x/web-interface/nav', cookies=cookies)
```

详见：`skills/browser-cookie-helper/INTEGRATION.md`

## 🤖 Agent 必备信息

当 Agent 准备使用某个 Skill 时，应检查以下信息：

1.  **是否存在 `pyproject.toml`**：确认该项目是否已迁移到 `uv` 管理。
2.  **依赖列表**：查看 `pyproject.toml` 中的 `dependencies` 部分，了解该 Skill 依赖哪些库。
3.  **入口脚本**：通常在 `SKILL.md` 或 `README.md` 中说明，或者直接查看 `pyproject.toml` 所在的目录或 `scripts/` 子目录。
4.  **环境变量**：检查是否需要 `.env` 文件或特定的环境变量（如 API Key）。

## 📝 常见问题

*   **`uv` 命令未找到**：请确保系统已安装 `uv`。
*   **依赖冲突**：`uv` 会自动解析依赖。如果遇到无法解决的冲突，请检查 `pyproject.toml` 中的版本约束。
*   **运行速度慢**：首次运行时 `uv` 需要下载和安装依赖，后续运行会使用缓存，速度非常快。

---

**给 Agent 的指令：**

每当你需要运行 modeSkills 仓库中的 Python 代码时，**请务必使用 `uv run`**。这不仅是最佳实践，也是本项目强制的运行规范。
