# AGENTS.md - Coding Guidelines for modeSkills Repository

This repository contains a collection of specialized **Claude Code Skills** and automation tools, primarily implemented in Python and JavaScript/TypeScript. Each skill is an independent, self-contained module.

## Handoff Documents

Per-scope handoff / onboarding docs are indexed in the repository root [AGENTS.md](../AGENTS.md#handoff-documents). Check it before starting work on an existing skill, and register any new handoff doc there in the same commit.

## Repository Structure

This is a **monorepo of independent skills**, not a single unified project:
- Each subdirectory (`skills/*/`, `mcps/*/`) is a separate skill/module
- Skills are organized by category: `01-investment/`, `02-content-extraction/`, etc.
- Skills are defined via `SKILL.md` (instruction-based) or `skill.json` (structured) files
- Implementation code resides in `scripts/` subdirectories within each skill folder
- Each skill has its own `pyproject.toml` for dependencies

## Build, Lint, and Test Commands

### Python Skills

**Run a Python script with dependency auto-installation:**
```bash
cd <skill-directory>
uv run main.py
```

**Run with specific Python version:**
```bash
uv run --python 3.11 python script.py
```

**Add dependencies:**
```bash
cd <skill-directory>
uv add <package-name>
```

**Type checking (recommended):**
```bash
uv run mypy scripts/
```

**Linting (recommended):**
```bash
uv run ruff check scripts/
uv run ruff format scripts/
```

**Run tests (if pytest is configured):**
```bash
uv run pytest
uv run pytest tests/test_specific.py::test_function_name -v
```

### JavaScript/Node.js Skills

```bash
cd <skill-directory>
npm install
npm run build
npm test
npm run lint
```

### Quick Reference - Running a Single Test

```bash
# Python (pytest)
cd skills/stock-analysis
uv run pytest tests/test_analyzer.py::test_specific_function -v

# Python - run test by name pattern
uv run pytest -k "test_name_pattern"

# JavaScript
npm test -- --testNamePattern="test name"
```

## Code Style Guidelines

### Python

#### Naming Conventions
- **Files**: `snake_case` (e.g., `stock_data.py`, `finance_query.py`)
- **Classes**: `PascalCase` (e.g., `StockHoldingsAnalyzer`, `FinanceMCP`)
- **Functions/Variables**: `snake_case` (e.g., `generate_header_card`, `market_cap`)
- **Constants**: `UPPER_SNAKE_CASE` (e.g., `REQUIRED_FIELDS`)
- **Private methods**: `_private_method(self)` (single underscore prefix)

#### Import Style
Group imports in this order with blank lines between groups:
```python
# Standard library
import os
import sys
from pathlib import Path
from typing import Optional, List, Dict, Any

# Third-party packages
import pandas as pd
import matplotlib.pyplot as plt
from httpx import AsyncClient

# Local modules (relative imports within monorepo)
from skills.stock_data import get_stock_code
from mcps.a_share_trading import TradingClient
```

#### Type Hints
- Use PEP 484 type hints consistently
- Prefer `X | None` over `Optional[X]` (Python 3.10+)
- Use `Any` sparingly; prefer concrete types
```python
def generate_report(
    stocks: List[str],
    output_dir: str = "./output",
    include_charts: bool = True,
) -> Dict[str, Any] | None:
    """Generate a stock analysis report."""
    ...
```

#### Formatting
- Use **Black** for formatting (line length: 88)
- Use **Ruff** for linting (enable `isort`, `pyupgrade`, `flake8`)
- Maximum line length: 88 characters
- Use trailing commas in multi-line calls

#### Error Handling
- Never use bare `except:` — catch specific exceptions
- Use comprehensive try/except blocks with structured error reporting
- Include visual feedback (✅, ❌, ℹ️ emojis for user clarity)
- Return error dictionaries rather than raising for expected failures
```python
try:
    result = fetch_data(symbol)
    print("✅ Success: Data fetched")
except ValueError as e:
    print(f"❌ Invalid input: {e}")
    return {"status": "error", "error": str(e)}
except ConnectionError as e:
    print(f"❌ Network error: {e}")
    return {"status": "error", "error": "Connection failed"}
```

### JavaScript / TypeScript

#### Naming Conventions
- **Files**: `kebab-case` (e.g., `security-lookup-cli.py`, `eval.js`)
- **Variables/Functions**: `camelCase` (e.g., `browserURL`, `newTab`)
- **Classes**: `PascalCase` (e.g., `TradingClient`)
- **Constants**: `UPPER_SNAKE_CASE` or `camelCase` with `const` prefix

#### Module Imports
- Use ES6 module syntax
```javascript
import { readFile, writeFile } from 'fs/promises';
import puppeteer from 'puppeteer-core';
```

## Skill Creation Guidelines

### Directory Structure
```
skill-name/
├── SKILL.md           # Main skill definition (trigger conditions, workflow)
├── skill.json         # Optional structured definition (inputs/outputs/dependencies)
├── pyproject.toml     # Dependencies (uses uv)
├── scripts/           # Implementation scripts
│   └── main.py
├── references/        # Documentation, data schemas, guides
├── assets/           # Static files (HTML templates, images)
└── user-data/        # Runtime data (cache, generated files)
```

### SKILL.md Format
Skills should include:
- **Trigger conditions**: When the skill activates
- **Task goals**: Clear description of what the skill accomplishes
- **Workflow steps**: Sequential or parallel execution plan
- **Input/Output specifications**: Data types and formats
- **Usage examples**: Concrete command examples

See `flashcard-generator/SKILL.md` for a comprehensive example.

## Testing and Validation

- **Validation scripts**: Many skills include `scripts/validate_*.py` for data integrity checks
- **Exit codes**: Scripts should return non-zero on failure with descriptive error messages
- **UTF-8 encoding**: All files use UTF-8
- **Test files**: Place in `tests/` directory, name as `test_*.py`

## Logging and Output

- Use emoji prefixes for clarity: `✅` (success), `❌` (error), `ℹ️` (info)
- Provide progress indicators for multi-step operations: `[步骤1]`, `[步骤2]`
- Print absolute paths for output files to help users locate results

## File Encoding

- All Python files start with: `#!/usr/bin/env python3` and `# -*- coding: utf-8 -*-`
- JSON output files use `indent=2` for human readability

## Data Attribution (Finance Skills)

Skills using external databases (e.g., sector-hotness-analysis) must:
1. Credit data sources: "恒生聚源数据库" (HSJY)
2. Include disclaimers: "仅供理论学习和理论练习使用，不构成投资建议"
3. Never provide direct investment recommendations or trading advice
