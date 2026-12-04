# Isolated Signal workflow validation — 2026-12-03

## Scope and isolation

Ran `run_workflow.py run --source-type extracted` with a real existing extracted Markdown file copied into a temporary KB. Source and copy SHA-256 matched (`77a7819370bd3e6e504fbdbeff0a80708aa37702d668ceaa3e5fd59691c4f8ca`). The run used a temporary SQLite ledger/runtime root and temporary KB; `INVESTRAG_FEISHU_TARGET=oc_test_only_nonexternal`. The configured pusher command invoked the checked-out `feishu_signal_pusher.main()` through a temporary probe that replaced `push_via_available_channel` with a counter and a non-sending stub.

Run ID: `run_01f099c4ffce` (`succeeded`).

## Evidence: steps 1–6

| Artifact | Status | Observed result |
|---|---|---|
| `step1_ingest.json` | success | `metadata_only`; source and KB paths both under the temporary KB. |
| `step2_verify.json` | skipped | `verify-command-not-configured`. |
| `step3_extract.json` | success | Observed the copied existing extracted file; no extraction was rerun. |
| `step4_knowledge.json` | skipped | `knowledge-command-not-configured`. |
| `step5_signal.json` | skipped | `signal-command-not-configured`; `artifacts: []`, so no Signal file was produced. |
| `step6_signal_push.json` | success | Pusher entrypoint ran and returned `no signal artifact, skipped`; `pushed: false`, `artifacts: []`. |

The full harness ledger reached `run_succeeded`; `signal` was skipped and `signal_push` was recorded as a primary invocation with the skip summary above. The pusher send-function counter was **0**. `runtime/logs/gate_decisions.jsonl` was absent.

## Chain conclusion

The harness invocation, existing-extracted-artifact observation, and configured pusher invocation are verified. The configured workflow has no verify, knowledge, or signal command, so it does not create a Signal artifact. Consequently the pusher exits before evaluating `push_gate`: there is no `gate_decisions.jsonl` row, `config_version`, matched rule, or verdict to report for this run. This confirms the missing production link: Signal creation must produce `step5_signal.json` containing a Signal artifact before gate evaluation can be exercised by a full workflow run. No synthetic Signal artifact was injected.

This run verifies the harness wiring, not the business actions of the skipped intake/verify/knowledge/signal adapters; `ingest` is explicitly metadata-only and `extract` only observes the supplied file.

## Runtime-root evidence

Read-only inspection of the legacy `.hermes` tree found `investrag_harness.db` at 22,335,488 bytes, 2,745 runs, with the latest run started at `2026-10-25T13:30:08+00:00` (file mtime 2026-10-25 local). The tree was not modified, migrated, or deleted.

Defaults now point to `~/.local/share/investrag-workflow/data` in the step-command env and harness DB configuration. The push gate redirects an explicit legacy `.hermes/workspaces/investrag-workflow/data` runtime root to the new default and warns on stderr. The workflow bridge exports the runtime root derived from the selected ledger DB path to external steps, so the pusher's config, decision log, and lock paths follow that same root. Tests cover legacy redirect, new config/log/lock placement, absence of writes to the legacy tree, and external-step runtime-root propagation.

The separate `finagent-workflow-runner.py` uses its required `--db-path`: the shared orchestrator derives the runtime root from the ledger DB parent; its retry artifact validation also passes `args.db_path.resolve().parent` explicitly. Its direct-business `signal_push` branch is intentionally skipped (`Signal decision is NO`), so it does not exercise the Feishu pusher.
