# Mode Skills

Mode Skills 是一个专为 Claude Code 和类似 AI 助手设计的模块化"技能"（Skills）和自动化工具集合。每个技能都是一个独立的模块，专注于特定的领域或任务类型，旨在增强 AI 助手的特定能力。

## 🌟 项目简介

本项目采用 Monorepo 结构，包含多个独立的技能模块（Skills）和 MCP (Model Context Protocol) 服务器。这些模块涵盖了金融分析、内容创作、媒体处理、知识管理等多个领域。

主要特点：
- **模块化设计**：每个技能独立封装，拥有独立的依赖管理。
- **多语言支持**：支持 Python 和 TypeScript/JavaScript 实现的技能。
- **MCP 集成**：提供丰富的 MCP 服务器，扩展 AI 的上下文感知和操作能力。

## 📂 目录结构

*   **`skills/`**: 核心技能目录。每个子目录是一个独立的技能，包含 `SKILL.md`（定义文档）和 `scripts/`（实现代码）。
*   **`mcps/`**: MCP 服务器目录，提供标准化的模型上下文协议服务。
*   **`agents/`**: 预定义的 AI Agent 角色和提示词模版。
*   **`commands/`**: 命令行工具集合。
*   **`prompts/`**: 通用的 Prompt 模板库。

## 🚀 快速开始

### 前置要求

*   **Python**: 建议使用 3.10+ 版本。本项目推荐使用 [uv](https://github.com/astral-sh/uv) 进行高效的 Python 依赖管理。
*   **Node.js**: 用于运行 JavaScript/TypeScript 相关的技能和工具。

### 运行 Python 技能

每个 Python 技能通常都有独立的 `pyproject.toml` 依赖配置。

1.  进入技能目录：
    ```bash
    cd skills/<skill-name>
    ```
2.  使用 `uv` 运行脚本（会自动处理依赖安装）：
    ```bash
    uv run scripts/main.py
    ```
    或者运行特定脚本：
    ```bash
    uv run python scripts/your_script.py
    ```

### 运行 JavaScript/TypeScript 技能

1.  进入技能目录：
    ```bash
    cd skills/<skill-name>
    ```
2.  安装依赖并构建：
    ```bash
    npm install
    npm run build
    ```

## 🛠️ 精选技能列表

本项目包含大量实用技能，以下是部分精选：

### 📈 金融与投资
*   **invest-master**: 综合投资分析大师，集成市场数据与交易策略。
*   **TechnicalAnalysisSkill**: 专业的股票技术分析指标计算（RSI, MACD, MA 等）。
*   **MarketSentimentSkill**: 市场情绪分析工具。
*   **jvquant**: 量化交易数据接口封装。

### 📝 内容创作与处理
*   **huashu-wechat-creation**: 微信公众号内容创作辅助工作流。
*   **geo-article-writer**: 符合 Google E-E-A-T 原则的专业文章写作助手。
*   **deep-reading**: 长文章深度阅读与分析框架。
*   **flashcard-generator**: 基于认知心理学的学习闪卡生成器。

### 🎥 媒体与设计
*   **douyin-extractor**: 抖音视频内容与数据提取。
*   **bilibili-parser**: Bilibili 视频内容解析。
*   **frontend-design**: 现代化前端设计系统生成器。

### 🧠 知识管理
*   **obsidian-manager**: Obsidian 知识库管理与交互。
*   **notebooklm**: Google NotebookLM 自动化交互工具。

## 🔌 MCP 服务器

`mcps/` 目录下提供了一系列 MCP 服务器，用于增强 AI 能力：

*   **a-share-market-data**: A股实时行情、K线与资金流向数据。
*   **a-share-fundamental**: A股基本面数据查询。
*   **a-share-news**: 金融新闻资讯聚合。

## 💻 开发指南

我们欢迎贡献新的技能！

1.  **创建技能**：在 `skills/` 目录下新建目录。
2.  **定义文档**：创建 `SKILL.md`，详细描述技能的触发条件、工作流和输入输出。
3.  **实现代码**：在 `scripts/` 目录下编写实现代码。
4.  **依赖管理**：为 Python 项目创建 `pyproject.toml`，或为 Node 项目创建 `package.json`。

详细的编码规范和开发指南，请参考 [AGENTS.md](AGENTS.md) 和 [CLAUDE.md](CLAUDE.md)。

## 📄 许可证

本项目采用 MIT 许可证。详见 [LICENSE](LICENSE) 文件。
