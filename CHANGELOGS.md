# CHANGELOGS

## 2026-11-10

### Migrate git-task-sync and record task changes

- Add root changelog creation to `setup-glab-env`; preserve existing content and reject unsafe destinations.
- Move and register `git-task-sync` in modeSkills; normal task commits record a dated summary and delivered paths, while retries reuse the original manifest.
- Delivered paths: `CHANGELOG.md`, `control-plane/profiles/agents/global.json`, `control-plane/profiles/projects/modeskills.json`, `control-plane/registry.json`, `control-plane/skills.lock.json`, `skills-unified/06-utilities/setup-glab-env/README.md`, `skills-unified/06-utilities/setup-glab-env/SKILL.md`, `skills-unified/06-utilities/setup-glab-env/scripts/setup.py`, `skills-unified/06-utilities/setup-glab-env/templates/gitlab-workflow.md`, `skills-unified/06-utilities/setup-glab-env/tests/test_setup_glab_env.py`, and `skills-unified/06-utilities/git-task-sync/`.
