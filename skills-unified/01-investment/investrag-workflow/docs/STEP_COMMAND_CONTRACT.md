# Step Command Contract (Adapter Mode)

This document defines the contract between harness and external step executors.

Harness remains orchestration + observability only.
Business semantics stay in the original workflow implementation.

## 1. Configure Step Commands

Each step command is optional and configured by environment variable:

```bash
INVESTRAG_STEP_CMD_VERIFY
INVESTRAG_STEP_CMD_EXTRACT
INVESTRAG_STEP_CMD_KNOWLEDGE
INVESTRAG_STEP_CMD_SIGNAL
INVESTRAG_STEP_CMD_MEMORY
INVESTRAG_STEP_CMD_LOG
```

If a step command is not configured:
- the bridge does passive observation only
- step status becomes `skipped` (except `ingest`, which is metadata capture)

Configured command strings are tokenized with POSIX `shlex` and launched without a shell. Shell operators and variable expansion are not interpreted; invoke an explicit wrapper such as `bash /abs/path/step.sh` when a shell script is needed.

If a step command is not configured:
- the bridge does passive observation only
- step status becomes `skipped` (except `ingest`, which is metadata capture)

### Env loading semantics (as implemented in this repo)

The loader reads `INVESTRAG_STEP_CMD_<STEP_NAME_UPPER>` verbatim from the environment.
It performs **no `${...}` or `$VAR` expansion itself** — do not write unexpanded
variables in the value. This repo's bridge launches the string with `shlex.split` and **no shell**, so no
variable would ever be expanded: always write a **literal, quoted absolute path** (this also
stays compatible with deployments that tokenize with `shlex` and no shell).

```bash
# Correct (literal path):
export INVESTRAG_STEP_CMD_LOG="python3 '/abs/path/to/branch/scripts/harness/adapters/log_writer.py'"
# Wrong (loader does not implement expansion):
export INVESTRAG_STEP_CMD_LOG="python3 '${BRANCH_ROOT}/log_writer.py'"
```

## 2. Input Contract (env from harness)

Harness exports these variables to each configured step command:

```bash
INVESTRAG_RUN_ID
INVESTRAG_STEP_NAME
INVESTRAG_STEP_ATTEMPT
INVESTRAG_SOURCE_URI
INVESTRAG_RATING
INVESTRAG_RUN_DIR
INVESTRAG_KB_ROOT
```

Commands must treat these values as immutable runtime context.

## 3. Output Contract (stdout JSON)

Step command should print exactly one JSON object to `stdout`.

Minimum shape:

```json
{
  "status": "success",
  "summary": "short human-readable result"
}
```

Recommended full shape:

```json
{
  "status": "success",
  "summary": "updated 2 cards",
  "output_ref": "/abs/path/step-output.json",
  "artifacts": [
    "/abs/path/file1.md",
    "/abs/path/file2.md"
  ],
  "skill_name": "investrag-knowledge-writer",
  "quality_flag": "ok"
}
```

### Field semantics

- `status`: `success` or `skipped`
- `summary`: short message used by harness reports
- `output_ref`: primary artifact path (optional)
- `artifacts`: extra artifact paths (optional)
- `skill_name`: overrides step default skill label in sidecar (optional)
- `quality_flag`: runtime quality label (optional)

If stdout is not valid JSON:
- harness falls back to raw stdout as `summary`
- status defaults to `success` unless command exits non-zero

## 4. Failure Contract

If command exits with non-zero code:
- harness marks step failed
- stderr (or stdout fallback) is recorded as error message
- retry / review behavior follows harness error classifier

Command authors should:
- return non-zero for deterministic failures
- keep stderr short and specific

## 5. Per-Step Guidance (non-binding)

- `verify`: emit refs for verification output files
- `extract`: emit extracted note path
- `knowledge`: emit updated card file paths
- `signal`: emit signal file path and action summary
- `memory`: emit created/updated memory file paths
- `log`: emit log file path and appended entry summary

These are conventions for observability, not business constraints.

## 6. Wrapper Template

Use this shell template to call existing workflow code without moving logic into harness:

```bash
#!/usr/bin/env bash
set -euo pipefail

# Example: call existing script/skill here
# python3 existing_step_runner.py --source "$INVESTRAG_SOURCE_URI" --run-id "$INVESTRAG_RUN_ID"

OUTPUT_JSON="${INVESTRAG_RUN_DIR}/adapter_${INVESTRAG_STEP_NAME}.json"
echo "{\"status\":\"success\",\"summary\":\"${INVESTRAG_STEP_NAME} done\",\"output_ref\":\"${OUTPUT_JSON}\",\"artifacts\":[\"${OUTPUT_JSON}\"]}"
```

Keep wrapper thin. Do not re-implement workflow semantics here.

## 7. Example Session

```bash
export INVESTRAG_STEP_CMD_VERIFY="bash /abs/path/verify_wrapper.sh"
export INVESTRAG_STEP_CMD_EXTRACT="bash /abs/path/extract_wrapper.sh"

python3 scripts/run_workflow.py run \
  --source-type douyin \
  --source-uri "/abs/path/source.md" \
  --rating B
```


## 8. Isolation Validation (pin adapters to the branch under test)

Isolation validation MUST run the adapters of the branch under test, never a
deployed copy (`~/.agents/skills/...`, `~/.hermes/...`) and never another
worktree's copy. Set both commands explicitly, with literal branch paths
(the loader does not expand `${...}`; see §1):

```bash
BRANCH=/Users/yanggenxing/orca/workspaces/modeSkills/gulper/skills-unified/01-investment/investrag-workflow
export INVESTRAG_STEP_CMD_LOG="python3 '$BRANCH/scripts/harness/adapters/log_writer.py'"
export INVESTRAG_STEP_CMD_SIGNAL_PUSH="python3 '/path/to/pusher_probe.py'"   # probe imports $BRANCH adapters and blocks sends
unset INVESTRAG_RUNTIME_ROOT   # force bundled gate defaults; keep all state inside INVESTRAG_RUN_DIR
```

Rules:
- `INVESTRAG_KB_ROOT` must point at the isolated KB (or pass `--kb-root`); a
  non-manual run without it fails closed and never writes the production
  knowledge base.
- The signal-push probe monkeypatches `push_via_available_channel`, so no real
  Feishu send can happen; it records the imported module's `__file__` as proof.
- Assertions: `step8_log.json.command` and `step6_signal_push.json.command`
  equal the literal branch commands above; `push_probe.json.module_file` equals
  the branch `feishu_signal_pusher.py`; `push_probe.json.calls == 0`.

Reproducible entry (same assertions, automated):

```bash
cd /Users/yanggenxing/orca/workspaces/modeSkills/gulper/skills-unified/01-investment/investrag-workflow
python3 -m unittest discover -s tests/harness -p 'test_kb_isolation.py' -v
# 关键用例：test_step_commands_pin_branch_adapters_for_log_and_signal_push
```

Restrictions: validation runs write only to their temp KB/runtime; the
production `~/INVESTRAG` snapshot (HEAD + `git status --porcelain=v1 -uall`)
must stay byte-identical before and after (asserted in the test).
