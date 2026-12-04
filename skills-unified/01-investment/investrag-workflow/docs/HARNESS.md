# INVESTRAG Harness (Minimal Runtime)

## Scope

This harness is an internal runtime kernel for `investrag-workflow`.
It does not replace workflow semantics. It adds:

- run/step traceability
- retry for transient errors
- review queue for judgment-required failures
- sidecar skill invocation metrics
- artifact/link audits
- daily and failed reports

## Data Ownership

- Runtime DB default:
  - `/Users/yanggenxing/.hermes/workspaces/investrag-workflow/data/investrag_harness.db`
- Runtime report output:
  - `/Users/yanggenxing/.hermes/workspaces/investrag-workflow/data/reports/`
- Knowledge base root constant:
  - `/Users/yanggenxing/INVESTRAG/`
- Harness DB stores runtime metadata only, not knowledge content.

## Runtime Entry

```bash
python scripts/run_workflow.py run --source-type manual --source-uri "manual://sample"
```

## Supported Commands

```bash
python scripts/run_workflow.py run --source-type manual --source-uri "manual://x"
python scripts/run_workflow.py status --run-id <run_id>
python scripts/run_workflow.py retry --run-id <run_id>
python scripts/run_workflow.py review list
python scripts/run_workflow.py report daily
python scripts/run_workflow.py report failed
python scripts/run_workflow.py audit artifacts [--run-id <run_id>]
python scripts/run_workflow.py audit links [--kb-root <path>]
```

## Minimal Behavior

- Orchestrator creates run + step placeholders for:
  - `ingest -> verify -> extract -> knowledge -> signal -> memory -> log`
- Each step emits events.
- Step bridge is adapter-only:
  - `ingest` captures source metadata for traceability
  - For `verify/extract/knowledge/signal/memory/log`, bridge executes external step command only when configured:
    - env key format: `INVESTRAG_STEP_CMD_<STEP_NAME_UPPER>`
  - Without external command configuration, bridge only does passive observation and marks step `skipped` (except `ingest`)
- Harness does not generate workflow business outputs or apply investment semantics.
- Each step records skill invocations into `step_skill_invocations`.
- `signal/memory` can be `skipped` without turning the whole run into failed.
- Error categories:
  - `Transient/retry`
  - `Recoverable/fallback`
  - `Deterministic/drop`
  - `JudgmentRequired/manual_review`

## Adapter Contract

- Step command protocol is defined in:
  - `docs/STEP_COMMAND_CONTRACT.md`
- Env key values are literal commands: the loader performs no `${...}` expansion;
  write quoted absolute paths only (see contract §1).
- Isolation validation (branch-under-test adapters, no production writes, no real
  sends): see `docs/STEP_COMMAND_CONTRACT.md` §8.
