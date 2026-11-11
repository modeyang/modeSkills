# CHANGELOGS

## 2026-11-10

### Migrate git-task-sync and record task changes

- Add root changelog creation to `setup-glab-env`; preserve existing content and reject unsafe destinations.
- Move and register `git-task-sync` in modeSkills; normal task commits record a dated summary and delivered paths, while retries reuse the original manifest.
- Delivered paths: `CHANGELOG.md`, `control-plane/profiles/agents/global.json`, `control-plane/profiles/projects/modeskills.json`, `control-plane/registry.json`, `control-plane/skills.lock.json`, `skills-unified/06-utilities/setup-glab-env/README.md`, `skills-unified/06-utilities/setup-glab-env/SKILL.md`, `skills-unified/06-utilities/setup-glab-env/scripts/setup.py`, `skills-unified/06-utilities/setup-glab-env/templates/gitlab-workflow.md`, `skills-unified/06-utilities/setup-glab-env/tests/test_setup_glab_env.py`, and `skills-unified/06-utilities/git-task-sync/`.

## 2026-11-11

### Move agent-archive default output outside repositories

- Move the CLI default to the user-level `~/.agent-dailogues/YYYY-MM-DD/` root, document the outside-repository layout, refresh the governance lock, and record verification/limits in the root changelog.
- Delivered paths: `CHANGELOG.md`, `CHANGELOGS.md`, `skills-unified/03-agent-framework/agent-archive/README.md`, `skills-unified/03-agent-framework/agent-archive/SKILL.md`, `skills-unified/03-agent-framework/agent-archive/scripts/agent_archive/cli.py`, `control-plane/skills.lock.json`.

### Open review PR for issue #80

- Open draft PR #82 against `main` with `Closes #80`; the issue will close when the PR is merged.
- Delivered paths: `CHANGELOG.md`, `CHANGELOGS.md`.

### Complete review and mark PR #82 ready

- Independent review found no concrete issues; 3 CI checks passed and PR #82 was marked ready for review.
- Delivered paths: `CHANGELOG.md`, `CHANGELOGS.md`.
