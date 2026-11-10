# FinAgent Monitor — migration handoff (2026-11-10)

## What changed

- Skill source now lives at `skills-unified/01-investment/finagent-monitor`; runtime state moved to `$HOME/.finagent` (`0700`).
- Retention keeps the last 60 days by `raw_events.created_at`; archive-then-delete is implemented in `scripts/ops/archive_old_posts.py`.
- `mode/finagent-monitor` is registered as an active, first-party, on-demand `01-investment` skill and is intentionally absent from the global profile.
- Global skill links and the six related launchd jobs point at the retained integration worktree until the PR merges.

## What was learned

- This machine's global Git ignores directories named `output`; the skill's `scripts/v3/finagent_monitor_v3/output` package needs an explicit repo-level exception.
- SQLite cascades can silently delete dead-letter and remediation rows. The schema now uses `ON DELETE SET NULL` for dead-letter rows, and retention archives then retains them.
- `report_event_state` is control state and must be preserved even when its event is pruned.
- Absolute-path migration must be checked across shell helpers, plist templates, Dashboard defaults, and Python `parents[...]` assumptions.

## Open items

- After PR `modeyang/modeSkills#74` merges, repoint global links and launchd `ProgramArguments`/`WorkingDirectory` to the `main` checkout, then remove the integration worktree.
- Historical DB blobs remain in `agent_knb` Git history; history rewrite is out of scope.
- Expired `raw_events` lose dedupe markers, so rescanning that window can reinsert posts.
- Three pre-existing exit-127 jobs and the stale `.skillclaw` copy are unchanged.
- Python 3.14 vs scheduler 3.11 compatibility differences are not resolved by this migration.

## Evidence

- `~/.finagent-backups/20261110-prelaunch/VERIFICATION.md`
- Issues #69–#73 and PR #74; companion source-repo PR `modeyang/agent_knb#12`.
