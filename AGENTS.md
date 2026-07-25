# AGENTS.md - Coding Guidelines for modeSkills Repository

This repository contains specialized **Claude Code Skills** and MCP servers, primarily in Python. Each skill is an independent module.

## Harness Handoff

For the current unified Skill distribution, audit, and token-optimization work, start with [docs/skill-harness-handoff.md](docs/skill-harness-handoff.md). It records the verified baseline, safety findings, and next-phase constraints.

## Repository Structure

**Monorepo of independent skills**:
- `skills-unified/` - Skills organized by category: `01-investment/`, `02-content-extraction/`, `03-agent-framework/`, `04-content-creation/`, `05-mcp-tools/`, `06-utilities/`, `07-security/`
- `mcps/*/` - MCP servers
- Each skill: `SKILL.md` (or `skill.json`), `scripts/`, `pyproject.toml` or `requirements.txt`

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
