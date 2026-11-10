# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository Type

**AI Agent Skills Collection** - This repository contains modular "skills" (specialized prompt frameworks) for Claude Code and similar AI assistants. Each skill is a self-contained module focused on a specific domain or task type.

## Skills Overview

| Skill Directory | Purpose |
|-----------------|---------|
| `stock-finance-analyze` | A股财务数据可视化分析 - Generate multi-chart financial dashboards |
| `sector-hotness-analysis` | A股板块政策与热度分析 - Sector capital flow and policy analysis |
| `stock_analysis_skill` | 持仓股票智能分析助手 - Portfolio analysis with trading recommendations |
| `a-stock-analysis` | A股实时行情与分时量能分析 - Real-time quotes and intraday volume analysis |
| `auction-analyzer` | A股集合竞价分析 - Call auction analysis for market sentiment |
| `MX_FinData` | 全能金融数据查询 - Multi-asset financial data query (Stocks, Bonds, Indices) |
| `MX_FinSearch` | 金融资讯与研报搜索 - Financial news, announcements, and research reports search |
| `MX_MacroData` | 宏观经济数据查询 - Macroeconomic data query (GDP, CPI, etc.) |
| `MX_StockPick` | 智能选股与基金筛选 - AI-powered stock and fund screening (A-share/HK/US) |
| `investment-deep-research` | 投资深度研究综合技能 - Deep research framework for industries and stocks |
| `market-research` | 市场调研与竞品分析 - Market sizing and competitor analysis |
| `deep-reading` | 长文深度解读综合框架 - Multi-model deep reading framework |
| `huashu-wechat-creation` | 公众号内容创作辅助 - WeChat public account content workflow |
| `geo-article-writer` | GEO/E-E-A-T文章写作 - Search-optimized article generation |
| `flashcard-generator` | 认知心理学闪卡生成器 - Interactive HTML flashcard generator |

## Skill Structure Pattern

Most skills follow this structure:
```
skill-name/
├── SKILL.md              # Main documentation & workflow instructions
├── OUTPUT_CONTRACT.md    # Optional output specification
├── manus_prompt.md       # Agent prompt (for workflow skills)
├── scripts/              # Python helper scripts
├── tests/                # Self-contained test suite
├── references/           # Additional reference docs
└── assets/               # Templates or examples
```

## 核心架构原则：独立打包、部署与执行 (Self-Contained Skills)

详见 [docs/skill-packaging-standard.md](docs/skill-packaging-standard.md)：
1. **严禁跨项目割裂**：技能的声明（`SKILL.md`）与实现（`scripts/`、`tests/`）必须位于同一技能目录下，严禁声明在 modeSkills 而实现分散在下游消费方项目（如 INVESTRAG）。
2. **独立打包与部署**：技能目录是完备自闭环单元，通过控制平面（`skill_harness.py` / `deploy_skills.py`）统一部署至目标宿主环境，无外部悬空代码依赖。
3. **数据源标准化**：技能消费数据通过标准化服务契约（如 `portfolio-sync` 的 SQLite/Supabase 接口），严禁在消费方工作区文件系统生成静态过渡文件（如禁止在每日复盘中生成冗余的 `holdings.md/json`）。
4. **测试自闭环**：技能在自身 `tests/` 目录下必须提供独立测试，使用合成数据或临时内存库，100% 可独立执行与验证。

## Critical Constraints

### Investment-Related Skills
- `stock_analysis_skill`, `sector-hotness-analysis`, `stock-finance-analyze`, `a-stock-analysis`, `auction-analyzer`, `investment-deep-research`, `MX_FinData`, `MX_FinSearch`, `MX_MacroData`, `MX_StockPick`:
  - Must always include investment disclaimers
  - Must cite data sources (恒生聚源数据库, akshare, etc.)
  - Must state "仅供参考，不构成投资建议"

### Content Requirements
- `geo-article-writer`: Must follow E-E-A-T (Experience, Expertise, Authoritativeness, Trustworthiness) principles
- `huashu-wechat-creation`: Must follow the 10 must-do + 10 must-avoid style rules
- `deep-reading`: Match thinking model depth to task complexity (15min to 120min+)

## Available MCP Servers

Configured in `.claude/settings.local.json`:
- **a-share-market-data**: A股实时行情、K线、技术指标、资金流向
- **context7**: Library documentation lookup
- **GitHub**: GitHub API integration
- **Supabase-mcp**: Database management
- **chrome-devtools**: Browser automation
- **ffmpeg**: Video/audio processing
- **video-parser**: Chinese video content extraction
- **resend-mcp**: Email sending
- **memory**: Knowledge graph memory
- **skill-seeker**: Skills discovery

## Common Development Patterns

### Adding a New Skill
1. Create the skill directory with SKILL.md and manus_prompt.md
2. Add Python scripts in `scripts/` if data processing needed
3. Reference documentation in `references/`
4. Examples in `assets/` if applicable

### Running Python Scripts
Most skills use Python scripts located in their `scripts/` directories. Run with:
```bash
cd skill-directory && python scripts/script_name.py
```

### Validation
- `flashcard-generator`: Use `scripts/validate_data.py` for format compliance
- All skills: Ensure output follows format specified in SKILL.md

## When to Use Each Skill

| User Request | Use This Skill |
|--------------|----------------|
| "分析股票财务数据" | stock-finance-analyze |
| "分析板块热度/资金流向" | sector-hotness-analysis |
| "分析我的持仓股票" | stock_analysis_skill |
| "查看实时行情/分时量能" | a-stock-analysis |
| "分析集合竞价/开盘预判" | auction-analyzer |
| "查询股票/债券/基金详细数据" | MX_FinData |
| "搜索最新研报/公告/财经新闻" | MX_FinSearch |
| "查询GDP/CPI等宏观数据" | MX_MacroData |
| "自然语言选股/选基金" | MX_StockPick |
| "进行行业/个股深度研究" | investment-deep-research |
| "做市场调研/竞品分析" | market-research |
| "深度解读一篇长文章" | deep-reading |
| "写一篇公众号文章" | huashu-wechat-creation |
| "写一篇SEO友好的专业文章" | geo-article-writer |
| "生成学习闪卡" | flashcard-generator |

## Skill Lifecycle & GitHub Development Workflow

This repository uses a structured 6-stage lifecycle for all Skills:
`Proposal` ➔ `Specification` ➔ `In-Development` ➔ `Verification & Lock` ➔ `Active` ➔ `Deprecation`.

- **Issue Tracker**: GitHub Issues & PRs via `gh` CLI (`docs/agents/issue-tracker.md`).
- **Lifecycle SOP**: End-to-end development rules (`docs/agents/skill-lifecycle.md`).
- **Triage & Labels**: Status and role mapping (`docs/agents/triage-labels.md`).
- **Domain Docs**: Architecture Decision Records (`docs/agents/domain.md`).

