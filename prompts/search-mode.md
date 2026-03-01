# Search Mode Prompt

## Description
Maximum search effort mode for code exploration and research.

## Usage
When you need to explore codebase patterns, file structures, or search for implementations.

## Guidelines
- Launch multiple explore agents IN PARALLEL:
  - explore agents (codebase patterns, file structures, ast-grep)
  - librarian agents (remote repos, official docs, GitHub examples)
- Use direct tools: Grep, ripgrep (rg), ast-grep (sg)
- NEVER stop at first result - be exhaustive.
