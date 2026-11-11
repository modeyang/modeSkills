---
disable-model-invocation: true
name: setup-glab-env
description: "Configure a GitLab repository for agent development using glab, issue and MR workflows, labels, domain docs and CI checks."
---

# Set up a GitLab development environment

Use only on explicit invocation. Inspect the repository and explain the detected host, project, default branch, CI configuration and existing docs. Do not print remote URLs, which may contain credentials. Confirm the desired setup and remote label writes before running. Never merge without explicit authorization.

Run `bash <skill-dir>/scripts/setup.sh` from the target repository. It authenticates to the detected host, queries existing labels, creates missing labels on that project, preserves existing docs, and creates a root `CHANGELOG.md` if absent. Existing changelog content is preserved; symlinks and non-file paths at that location are rejected. A legacy root `CHANGELOGS.md` is preserved and reported; migration to `CHANGELOG.md` is explicit, never destructive. Failure during label creation reports partial progress. It does not commit, push, deploy, or change CI configuration. Use `--skip-labels --skip-auth-check --default-branch <branch>` for offline scaffolding; omit the override only when origin/HEAD or the authenticated GitLab API identifies the default branch. Never infer it from the checked-out branch.

Read [README.md](README.md) for details and tests. Review generated `docs/agents/` and steering pointers. Report absent CI as unverified. Use GitLab Premium dependency links only where available; on Free record blockers in the issue body. Scoped label exclusivity is not enforced on Free.
