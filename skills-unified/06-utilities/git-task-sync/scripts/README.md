# git-task-sync engine contract (#55–#58)

Python 3.10+ and Git are required; there are no Python dependencies. The public seam is the subprocess CLI. The CLI remains manifest-only and never edits `CHANGELOG.md`; the `SKILL.md` workflow updates its Unreleased section before a new task commit and includes that file in the manifest. Direct CLI callers must do the same themselves. Retries reuse the original commit's exact manifest and do not add another entry.

```sh
python3 skills-unified/06-utilities/git-task-sync/scripts/sync.py \
  --files Wiki/example.md CHANGELOG.md 'notes with spaces.md' \
  --message 'docs: update task deliverables' --dry-run
# Remove --dry-run to commit and push; use --no-push for a local commit.
# --message-file PATH accepts a UTF-8 message instead of --message.
```

`--decide --files ...` is a local-only routing hint printed as `[DECIDE] direct|worktree`; it reads status/index only, changes nothing, and cannot detect foreign edits inside a listed file. It accepts only `--files`; operation flags are rejected. All other modes require a manifest plus message.

Paths are literal file paths relative to the invocation directory (absolute paths inside the repository also work). Prefix option-like names with `./`. All inputs are validated before staging. Empty lists, paths outside the repository, directories, symlinks (including parent aliases), `.git`, the actual Git directory/common directory, pathspec magic, ignored files and nonexistent untracked paths are rejected. This includes metadata stored under an ordinary directory name inside a worktree. Deleted tracked files are supported; a missing path deleted by the current HEAD is also accepted for no-op reruns and retries. NUL-separated status preserves Unicode, whitespace, quotes and newlines. Renames are treated as two literal paths: authorize both to deliver the deletion and addition; listing only the destination never implicitly includes the source. Staging uses `git --literal-pathspecs add -- ...` without a shell.

Any preexisting staged state, including intent-to-add, causes refusal with the index preserved. Detached HEAD and pending merge, cherry-pick, revert, rebase or sequencer operations are refused before mutation. An existing HEAD is required. A clean manifest returns `[SKIPPED]`, exit 0, without contacting the remote. Dry run previews the manifest and message without changing the index/HEAD or contacting the remote; it does not validate remote availability.

Default push uses the configured upstream remote and `branch.*.merge` ref, falling back to `origin` and the current branch. Preflight resolves the **single actual push destination** via `remote get-url --push --all`, rejects multiple push URLs, and inspects that destination rather than the fetch URL. Transport commands use an unused command-scoped alias that Git resolves once to that destination, preventing either `url.*.insteadOf` or `url.*.pushInsteadOf` from rewriting it again. The final push uses the same destination and the verified full commit SHA, so a hook changing `remote.*.pushurl` or adding URL rewrite rules cannot redirect it. URLs and Git stderr are never printed. Remote labels, manifest paths and commit messages remain caller-provided text.

For an existing target branch, its tip must equal the captured local HEAD before committing. For a missing target, the base must equal **some branch tip advertised by that actual push destination**. This permits a normal first push on a new task branch without publishing unrelated local ancestors. An empty remote, an unpublished local base, or a base known only in local tracking refs is refused before staging. No fetch/history search is performed; an older remote ancestor that is not a current branch tip is conservatively refused. No automatic pull, rebase or force push occurs. A concurrent remote update can still reject the final normal push. An absent ref (`ls-remote` exit 2) is handled as a safety decision; transport/authentication failures return exit 2.

## Commit hooks and outcomes

User hooks run normally. A `pre-push` hook receives the internal transport alias as its first argument and the frozen destination URL as its second; hooks inspecting the destination should use the second argument. Staging and commit do not receive the transport overrides. After staging, the tool records the expected complete tree and checks the exact changed paths. After commit, it verifies that the resulting tree equals that snapshot and has exactly one parent equal to the preflight HEAD. A hook adding unrelated files, omitting a target, rewriting staged content or changing ancestry causes exit 2 with `[LOCAL-COMMIT] <SHA>` and an explicit **local commit retained, not pushed** error. Such a commit requires manual inspection/correction; it is not reported as `[COMMITTED]` success or automatically retried.

A successful verified commit emits `[STAGED]`, `[COMMITTED] <full_SHA> - <message>` and `[PUSHED] <remote>/<branch>` (or `[SKIPPED]` for `--no-push`). Paths/messages may contain newlines, so output is tagged text, not line-delimited records or JSON. A failed commit leaves the then-current staging state for inspection, potentially including hook changes; rerunning requires resolving that staged state first. No automatic reset/rollback risks discarding user work.

## Push failure and explicit retry

A failed push returns 2 and keeps the new local commit. Repeating a normal clean-manifest invocation is a no-op; it does not push existing commits. To authorize an exact retry:

```sh
python3 skills-unified/06-utilities/git-task-sync/scripts/sync.py \
  --files Wiki/example.md 'notes with spaces.md' \
  --message 'docs: update task deliverables' \
  --retry-push FULL_HEAD_SHA
```

Retry requires push enabled, a clean manifest, a full SHA equal to HEAD, one commit parent, and an exact manifest match to that commit's changed paths, including deletions and both sides of a rename without collapsing them. For an existing remote target, its tip must equal that parent or HEAD itself. If the target is still absent after a failed first push, the parent must equal a branch tip advertised by the actual destination. Retry creates no commit; repeated successful retries are safe. The SHA is explicit user authorization, not automatic provenance proof: review the named commit first. Multiple pending commits, merges, changed parents and remote advancement require manual integration/review. No retry state database is maintained.

Exit codes: 0 success/dry run/no-op; 1 input or safety refusal; 2 Git/environment/argument syntax failure, transport failure or post-commit verification mismatch; 3 push succeeded but PR is incomplete. Missing/unlaunchable Git returns a safe phase error, not a traceback. Git stdout/stderr from failed commands is suppressed, including credential-bearing diagnostics. Caller-provided messages/paths may still contain user text; do not put secrets there.

## Isolation limits

A file manifest isolates paths, **not contributions inside the same file**. Every current change in a listed file is staged, including another agent's edits. No expected-hash protocol or content ownership tracking is provided. Coordinate writers or use isolated worktrees. The post-commit check prevents detected hook/index contamination from being pushed; it cannot undo hook effects or a local commit. Preflight and verification are not a lock or sandbox: concurrent index/worktree/ref/config writers, filters, hooks and remote-helper side effects can still alter local state. No concurrent-index preservation guarantee is made, and the tool never restores an old index over another writer's changes. Commit and push are separate phases, not a remote transaction.

## Verification

```sh
python3 -m unittest discover -s skills-unified/06-utilities/git-task-sync/tests -v
```

Tests invoke only the public CLI against throwaway Git repositories and local bare remotes, inspecting externally observable index/history/remote state. A shell Git shim supplies synthetic credential diagnostics and transport failures; an empty PATH checks missing Git. No real credentials or real repository pushes are used. Tests require the installed `trash` CLI: cleanup moves temporary directories/files to trash, never recursively deletes them. Review fixes were developed in incremental failing CLI-test slices before each production fix; supplemental cases cover normal hooks, ancestry checks and literal rename behavior.

Knowledge consulted: `Wiki/maps/engineering-task-router.md`, `Wiki/playbooks/engineering-knowledge-workflow.md`, and `Wiki/concepts/agentic-development-lessons-loop.md`. Behavioral claims above are supported by this project's local CLI tests, not inferred from those documents.

## Target protection and PR recovery (#79–#80)

`--online-plan` checks the actual destination without writes and reports the protected target and effective PR intent; `--dry-run` remains offline. The destination default branch must be identifiable. A differently named current branch cannot push to main, master or the destination default branch unless `--allow-primary --no-pr` is explicit; explicit `--pr` always rejects protected targets. Default automatic PR skips protected branches. Sparse checkout rules are checked for the manifest before staging; unsupported rule checks fail closed.

PR creation targets the actual GitHub push repository and its default base. Only an open PR from the same head repository and branch is reused. Failure returns 3 after `[PUSHED]` and `[PR-INCOMPLETE]` with the branch and SHA; no push is rolled back. `--retry-pr FULL_HEAD_SHA` verifies HEAD equals the target remote branch and only creates or reuses the PR. The single-parent commit and the entire PR diff against the advertised default base must each match the exact manifest; the base commit must already exist locally and have a unique merge base with HEAD, or the retry stops; fetch the base if missing. It does not stage, commit or push. `gh --repo` is pinned to `github.com/OWNER/REPO` and returned PR URLs must name that repository. Effective PR intent is frozen before any Git writes, so hooks cannot alter it. A PR awaiting review is not a merged delivery.

For normal commits and `--retry-push` with effective PR intent on a non-primary target, the same complete PR diff check runs before staging or pushing. The projected diff includes pending manifest changes, including deletions, renames and changes that restore base content; after committing, the actual diff is checked again before push. A mismatch retains the local commit and returns 2. Missing base objects or a non-unique merge base fail closed. Explicit `--pr --no-push` is rejected before writes; implicit automatic PR remains skipped with `--no-push`. The remote base can move after preflight; this check is not a remote lock.

Safety-related status and path comparisons explicitly include submodule gitlink changes even when `diff.ignoreSubmodules=all` or submodule ignore settings are configured. A staged gitlink change blocks syncing; checked-out submodule directories remain invalid manifest entries.
