# setup-glab-env

Configure a GitLab project's issue, MR, label and domain documentation workflow using `glab`. Invoke `/setup-glab-env` explicitly or run from the target Git repository:

```bash
bash /path/to/setup-glab-env/scripts/setup.sh
bash /path/to/setup-glab-env/scripts/setup.sh --skip-labels --skip-auth-check --default-branch main
```

Requires Python 3.9+, Git, glab and an origin SSH or HTTP(S) GitLab remote. Online setup checks authentication on that host and uses the explicitly encoded project path for all API operations. If the remote default branch is unavailable, supply `--default-branch`. It queries existing labels before creating missing ones; failures stop and report any already created. `--skip-auth-check` requires `--skip-labels`.

Existing documents, glossaries, ADRs and changelogs are preserved. If `CHANGELOG.md` is missing, setup creates it for the repository's task entries; it rejects symlinks and non-file paths at that location. A legacy `CHANGELOGS.md` is preserved and reported for explicit migration; setup never copies or deletes it. Missing workflow pointers are appended to existing steering text. Other symlink destinations are rejected. The script reports whether `.gitlab-ci.yml` exists; it does not establish whether a pipeline passed. It never commits, pushes, deploys or merges. On GitLab Free, scoped names do not enforce mutual exclusion and dependencies must be tracked manually.

Tests run entirely in temporary repositories with a fake glab; no GitLab writes:

```bash
python3 -m unittest discover -s tests -v
```
