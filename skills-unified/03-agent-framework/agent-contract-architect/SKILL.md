---
name: agent-contract-architect
description: >
  Use when designing machine contracts for agent capabilities, assessing whether
  subagents should be folded, or comparing baseline and current evaluation results.
version: 1.0.0
author: TechAlpha
license: MIT
metadata:
  hermes:
    tags: [agent-architecture, machine-contract, subagents, evaluation, regression-testing]
---

# Agent contract architect

Use on demand for agent architecture review, contract scaffolding and regression
comparison. Do not use as a substitute for implementation, security review,
production enforcement or cross-harness orchestration testing.

1. Define the capability, boundaries and evidence. Review the four contract
   areas in [method](references/method.md).
2. Choose a justified architecture; run `audit` if its heuristic inputs are
   available. Generate and tailor a scaffold when useful.
3. Build representative golden cases and executable probes. Compare matched
   results with `verify`; investigate missing or malformed data before claiming
   success. See [workflow and CLI](references/workflow.md).

Commands run from the skill directory with `python3 scripts/contract_tool.py`.
The script is standard-library Python; the references are self-contained.
Source attribution and license scope are described in [method](references/method.md).
