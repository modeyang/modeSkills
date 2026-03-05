# AGENTS.md - Coding Guidelines for tx_skills Repository

This repository is a monorepo of **independent Claude Code Skills** - specialized automation tools primarily implemented in Python and JavaScript/TypeScript. Each skill is a self-contained module.

## Repository Structure

- Each subdirectory is a separate skill/module
- Skills defined via `SKILL.md` or `skill.json`
- Implementation code in `scripts/` subdirectories
- Each skill has its own `pyproject.toml` (Python) or `package.json` (Node.js)

## Build, Lint, and Test Commands

### Python Skills (use uv)

```bash
# Run a Python script with dependency auto-installation
cd <skill-directory>
uv run main.py

# Add dependencies
cd <skill-directory>
uv add <package-name>

# Type checking and linting
uv run mypy scripts/
uv run ruff check scripts/
uv run ruff format scripts/

# Run tests (if configured)
uv run pytest
uv run pytest tests/test_specific.py::test_function_name -v
uv run pytest -k "test_name_pattern"
```

### Node.js Skills

```bash
cd <skill-directory>
npm install
npm run build
npm test
```

## Code Style Guidelines

### Python

#### Naming Conventions
- **Files**: `snake_case` (e.g., `stock_data.py`, `fetch_stock_analysis.py`)
- **Classes**: `PascalCase` (e.g., `StockAnalyzer`, `DataFetcher`)
- **Functions/Variables**: `snake_case` (e.g., `fetch_stock_data`, `calculate_ma`)
- **Constants**: `UPPER_SNAKE_CASE` (e.g., `MAX_RETRIES`, `DEFAULT_DAYS`)
- **Private methods**: `_private_method(self)` (single underscore prefix)

#### Import Style
Group imports in this order with blank lines between groups:
```python
# Standard library
import os
import sys
import json
from pathlib import Path
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta

# Third-party packages
import pandas as pd
import numpy as np
import akshare as ak

# Local modules (within monorepo)
from skills.stock_data import get_stock_code
```

#### Type Hints
- Use PEP 484 type hints consistently
- Prefer `X | None` over `Optional[X]` (Python 3.10+)
- Use `Any` sparingly; prefer concrete types

#### Formatting
- Use **Ruff** for formatting (line length: 88)
- Maximum line length: 88 characters
- Use trailing commas in multi-line calls

#### Error Handling (CRITICAL)
- **NEVER use bare `except:`** — always catch specific exceptions
- **NEVER use `except Exception:` without handling** — at minimum, log the error
- Use structured error reporting with visual feedback
- Return error dictionaries rather than raising for expected failures

#### Python File Headers
```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Module description here.
"""
```

### JavaScript / TypeScript

#### Naming Conventions
- **Files**: `kebab-case` (e.g., `data-fetcher.js`)
- **Variables/Functions**: `camelCase` (e.g., `fetchData`, `newTab`)
- **Classes**: `PascalCase` (e.g., `DataProcessor`)

#### Module Imports
- Use ES6 module syntax
```javascript
import { readFile, writeFile } from 'fs/promises';
import puppeteer from 'puppeteer-core';
```

## Skill Definition

### SKILL.md Format
Include:
- **Trigger conditions**: When the skill activates
- **Task goals**: Clear description of what the skill accomplishes
- **Workflow steps**: Sequential or parallel execution plan
- **Input/Output specifications**: Data types and formats
- **Usage examples**: Concrete command examples

### skill.json Format
```json
{
  "name": "skill-name",
  "version": "1.0.0",
  "description": "What this skill does",
  "entry": "main.py",
  "type": "script",
  "commands": {
    "run": "python3 main.py",
    "test": "uv run pytest"
  },
  "examples": [
    "uv run main.py --input data.csv"
  ]
}
```

## Testing and Validation

- **Validation scripts**: Use `scripts/validate_*.py` for data integrity checks
- **Exit codes**: Scripts must return non-zero on failure with descriptive messages
- **UTF-8 encoding**: All files use UTF-8
- **Test files**: Place in `tests/` directory, name as `test_*.py`

## Logging and Output

- Use emoji prefixes: `✅` (success), `❌` (error), `ℹ️` (info)
- Progress indicators: `[步骤1/3]`, `[步骤2/3]`
- Print absolute paths for output files

## Data Attribution (Finance Skills)

Skills using external financial data must:
1. Credit data sources: "恒生聚源数据库" (HSJY), "AKShare", etc.
2. Include disclaimers: "仅供理论学习和理论练习使用，不构成投资建议"
3. Never provide direct investment recommendations or trading advice
