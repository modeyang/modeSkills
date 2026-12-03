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

