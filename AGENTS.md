# AGENTS.md - Coding Guidelines for modeSkills Repository

This repository contains specialized **Claude Code Skills** and MCP servers, primarily in Python. Each skill is an independent module.

## Handoff Documents

Handoff / onboarding docs are **indexed here** so a fresh agent can find them without guessing. **When you create or update a handoff doc, add or refresh its row below in the same commit.**

| Scope | Document | Last updated | What it covers |
|---|---|---|---|
| Repo-wide — unified Skill distribution / harness / token optimization | [docs/skill-harness-handoff.md](docs/skill-harness-handoff.md) | 2026-07-25 | Verified baseline, safety findings, next-phase constraints; authoritative design artifacts under `control-plane/`. |
| `skills-unified/02-content-extraction/douyin-monitor` — dashboard rework | [HANDOFF_DOUYIN_DASHBOARD.md](skills-unified/02-content-extraction/douyin-monitor/HANDOFF_DOUYIN_DASHBOARD.md) | 2026-09-18 | Four confirmed requirements, page/tab structure, API list, cache layout, acceptance results, screenshot index. |
| `skills-unified/02-content-extraction/douyin-monitor` — weekly ops | [HANDOFF_WEEKLY_20260920.md](skills-unified/02-content-extraction/douyin-monitor/HANDOFF_WEEKLY_20260920.md) | 2026-09-20 | Argus anti-bot outage timeline, browser signature channel, 18 lessons learned, open backfill risk. |
| `skills-unified/02-content-extraction/douyin-parser` — image notes | [HANDOFF_IMAGE_NOTE.md](skills-unified/02-content-extraction/douyin-parser/HANDOFF_IMAGE_NOTE.md) | 2026-11-04 | Live acceptance status, browser prototype findings, and remaining implementation work. |
| `skills-unified/01-investment/finagent-monitor` — migration & runtime ops | [HANDOFF_MIGRATION_20261110.md](skills-unified/01-investment/finagent-monitor/HANDOFF_MIGRATION_20261110.md) | 2026-11-10 | Source-only import, `~/.finagent` runtime root, 60-day retention, service/symlink switch, and post-merge follow-ups. |
| Repo-wide — retrospective & continuous learning closed loop | [docs/projects/retrospective-closed-loop/README.md](docs/projects/retrospective-closed-loop/README.md) | 2026-11-08 | First principles, four-module architecture, Phase 0–3 roadmap, and machine data contracts. |

**Conventions**

- Name weekly/per-period handoffs `HANDOFF_WEEKLY_YYYYMMDD.md`; place them in the skill directory they describe.
- A handoff doc summarises **what changed, what was learned, and what is still open** — do not restate details already captured in `CHANGELOG.md`, `SKILL.md`, or commit messages; link to them by path instead.
- Redact secrets (cookies, tokens, API keys) before committing.
- Working memory under `.workbuddy/` is git-ignored, so handoff docs are the **only tracked channel** for session knowledge — keep them current.

## Repository Structure

**Monorepo of independent skills**:
- `skills-unified/` - Skills organized by category: `01-investment/`, `02-content-extraction/`, `03-agent-framework/`, `04-content-creation/`, `05-mcp-tools/`, `06-utilities/`, `07-security/`
- `mcps/*/` - MCP servers
- Each skill: `SKILL.md` (or `skill.json`), `scripts/`, `tests/`, `pyproject.toml` or `requirements.txt`

### 技能自闭环与独立打包准则 (Self-Contained Skills Standard)

详见 [docs/skill-packaging-standard.md](docs/skill-packaging-standard.md)：
- **零跨项目割裂**：技能的声明（`SKILL.md`）与具体实现（`scripts/`、`tests/`）必须统一维护在 `modeSkills` 内部同一技能目录中，严禁声明在技能库而脚本散落在业务消费仓（如 INVESTRAG）。
- **可独立打包部署**：每个技能目录必须是完备的自闭环单元，可由 `scripts/skill_harness.py` 与 `deploy_skills.py` 统一部署至目标宿主（`~/.agents/skills/` 等）。
- **契约化数据源解耦**：需要消费持仓或流水数据的技能，统一对接标准服务（如 `portfolio-sync` 的 SQLite/Supabase 查询契约），禁止要求宿主仓库在文件系统中维护静态过渡文件（如废除生成 `holdings.md/json` 与 `latest_holdings` 软链接）。
- **测试自包含**：技能必须自带测试，且必须使用合成数据或临时私有数据库，脱离外部环境可独立执行并通过。

## Build, Lint, Test Commands

### Python Skills
```bash
cd <skill-directory>
uv run main.py                    # Run script
uv run mypy scripts/                # Type check
uv run ruff check scripts/          # Lint
uv run ruff format scripts/          # Format
uv run pytest tests/ -v             # Run tests (if configured)
uv run pytest -k "pattern"          # By name pattern
uv run pytest -v --asyncio-mode=auto # Async tests
```

### JavaScript/Node.js
```bash
cd <skill-directory>
npm install && npm run build && npm test && npm run lint
```

### Quick Reference - Single Test
```bash
cd skills-unified/01-investment/china-stock-analysis
uv run pytest tests/test_analyzer.py::test_specific_function -v
```

**Note**: Most skills have no tests. MCP servers (`mcps/*/tests/`) are the primary test locations.

## Code Style Guidelines

### Python
- **Files**: `snake_case` (e.g., `stock_data.py`)
- **Classes**: `PascalCase` (e.g., `StockAnalyzer`)
- **Functions/Variables**: `snake_case` (e.g., `fetch_data`)
- **Constants**: `UPPER_SNAKE_CASE` (e.g., `BASE_URL`)
- **Private methods**: `_private_method(self)`

#### Import Style (group when applicable)
```python
# Standard library
import os
from pathlib import Path
from typing import Optional, List

# Third-party
import pandas as pd

# Local modules
from skills.stock_data import get_stock_code
```

#### Type Hints
```python
def analyze(stocks: List[str], include_charts: bool = True) -> Dict[str, Any] | None:
    """Analyze stocks."""
```

#### Error Handling
- Never use bare `except:` - catch specific exceptions
- Use emojis for user feedback: `✅` (success), `❌` (error), `ℹ️` (info)
- Return error dicts rather than raising for expected failures
```python
try:
    result = fetch_data(symbol)
except ValueError as e:
    print(f"❌ Invalid input: {e}")
    return {"status": "error", "error": str(e)}
```

### JavaScript / TypeScript
- **Files**: `kebab-case`
- **Variables/Functions**: `camelCase`
- **Classes**: `PascalCase`
- **Imports**: ES6 syntax
```javascript
import { readFile } from 'fs/promises';
import puppeteer from 'puppeteer-core';
```

## Skill Creation Guidelines

For every skill addition, feature, behavior change, fix, or deprecation, update the root [CHANGELOG.md](CHANGELOG.md) in the same change with the requirement, implementation, verification status, limitations, and relevant Issue/PR links. Update an existing skill-level changelog for detailed history. Never include secrets or private data. Follow the full workflow in [skill-lifecycle.md](docs/agents/skill-lifecycle.md).

### Directory Structure
```
skill-name/
├── SKILL.md           # Trigger conditions, workflow
├── skill.json         # Optional structured definition
├── pyproject.toml     # Dependencies (or requirements.txt)
├── scripts/           # Implementation
│   └── main.py
├── assets/           # Templates, images
└── user-data/        # Cache, generated files
```

## Testing and Validation
- **Tests**: `tests/test_*.py` (mostly in MCP servers)
- **Validation**: `scripts/validate_*.py` - auto-fix common issues, report only unrecoverable errors
- **Exit codes**: Non-zero on failure with descriptive messages
- **UTF-8**: All files use UTF-8

## File Encoding
- Python scripts: `#!/usr/bin/env python3` (optional shebang)
- UTF-8 is assumed, not always explicitly declared
- JSON output: `indent=2`

## Data Attribution (Finance Skills)
- Credit data sources: "恒生聚源数据库" (HSJY)
- Disclaimer: "仅供理论学习和理论练习使用，不构成投资建议"
- Never provide direct investment recommendations

## Agent skills

### Issue tracker
GitHub Issues and Pull Requests managed via `gh` CLI. See `docs/agents/issue-tracker.md`.

### Skill lifecycle workflow
All skills follow the 6-stage lifecycle (`lifecycle::proposed` ➔ `lifecycle::specified` ➔ `lifecycle::in-progress` ➔ `lifecycle::verified` ➔ `lifecycle::active` ➔ `lifecycle::deprecated`). See `docs/agents/skill-lifecycle.md`.

### Triage labels
Lifecycle, triage roles, category, type, and priority label taxonomy. See `docs/agents/triage-labels.md`.

### Domain docs & ADRs
Repository architecture conventions and decision records. See `docs/agents/domain.md`.

## Cursor Cloud specific instructions

- System Python is 3.12, with PyYAML 6.0.1 from the `python3-yaml` package. `uv` and `node`/`npm` are on `/usr/local/bin`. Skill virtualenvs are created with `uv sync --frozen` in each `skills-unified/**` directory that has a `uv.lock`. `adata` pins Python 3.13 via `.python-version`; `uv` installs that interpreter. Run a skill from its directory with `uv run`.
- Harness checks from the repository root (same commands as `.github/workflows/skill-harness.yml` and `.github/workflows/skill-lifecycle-ci.yml`):
  - `python3 deploy_skills.py` is a dry-run plan and does not write deployments.
  - `python3 scripts/skill_harness.py registry validate`
  - `python3 scripts/skill_harness.py lock check`
  - `python3 scripts/skill_harness.py profile resolve project/modeskills`
  - `python3 -m unittest discover -s tests/skill_harness -p 'test_*.py' -v`
- The Skill Governance Workbench is started on boot and listens only on `http://127.0.0.1:8787`. Readiness is `GET /api/v1/health`. The server rejects any host other than loopback.
- `skills-unified/01-investment/to-ontology/tests/test_cli.py` `test_browser_explorer` launches `google-chrome --headless --dump-dom`. Chrome in this image prints the DOM and then does not exit, so that test hits its 60-second timeout. The other ontology tests, including `python3 scripts/acceptance.py`, pass without a browser. CI skips this test when Chrome is absent.
- `python3 deploy_skills.py --apply` is the only compatibility command that writes skill installs. Do not run it while checking the environment.

