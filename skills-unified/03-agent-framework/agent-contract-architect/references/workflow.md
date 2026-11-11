# Workflow and CLI

From the skill directory, using Python 3 and the bundled standard-library script:

```sh
python3 scripts/contract_tool.py audit --subagents 4 --serially-chained --lossy-handoff
python3 scripts/contract_tool.py scaffold --name example --output-dir ./contracts --intent 'Process a request'
python3 scripts/contract_tool.py verify --baseline baseline.json --current current.json
```

Use `audit --help` for flags or `audit --input architecture.json` for the
script's JSON fields. Its rules prioritize context degradation, disposable
parallel work and conflicting rules as reasons to retain isolation. Other inputs
produce folding suggestions. These are heuristics, not measured latency savings
or a decision proof; validate assumptions and performance independently.

`scaffold` writes capability, FSM and evaluation JSON plus a Python probe.
The default 15 turns, 120 seconds and `rollback_workspace` are placeholders:
the CLI does not enforce budgets, transitions or rollback. The files contain
example fields, not a complete schema or domain implementation. Existing
files with the same names are overwritten; partial writes are possible. Inspect
all four artifacts and customize before use.

For `verify`, supply JSON lists such as
`[{"case_id":"case-1","passed":true}]` on both sides; it also accepts
`id` for list entries and maps keyed by ID. Use real JSON booleans and unique,
matched case IDs. A Task Flip regression is a baseline pass that is now false
or absent; a new pass is current true when baseline was false or absent. Exit
0 means no detected regression, exit 1 means a regression or unreadable input.
Previously failing cases do not block success. The tool does not validate
coverage or result schemas, and empty or unsupported top-level data can yield a
vacuous pass; duplicates overwrite earlier entries and truthy non-booleans can
mislead. Check completeness and comparability separately before using it as a
gate. The generated probe accepts lists with `case_id` only and reports flips;
it is not interchangeable with all `verify` input formats.

Migration verification covers deterministic CLI behavior and packaging, not
cross-harness orchestration. Generated probes compare supplied results; they do
not run the agent, evaluate task correctness, or prove production reliability.
