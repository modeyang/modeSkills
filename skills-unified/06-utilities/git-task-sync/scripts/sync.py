#!/usr/bin/env python3
"""git-task-sync: Safe, manifest-driven Git synchronization tool.

Stages only explicitly specified files, protecting all other uncommitted
working tree changes from accidental staging or commit.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit


def run_git(args: list[str], cwd: Path, *, ok: tuple[int, ...] = (0,),
            failure: str | None = None, input_data: bytes | None = None) -> subprocess.CompletedProcess[str]:
    phase = args[1] if args[0] == "--literal-pathspecs" else args[0]
    command = ["git"] + args
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    if phase in ("ls-remote", "push"):
        config = run_git(["config", "--null", "--get-regexp", r"^url\."], cwd, ok=(0, 1))
        alias = "git-task-sync-destination"
        while (alias in config.stdout or
               run_git(["remote", "get-url", "--push", alias], cwd, ok=(0, 2)).returncode == 0):
            alias += "-"
        destination_index = args.index("--") + 1
        destination = args[destination_index]
        # Git rewrites once; an unused exact-match alias beats every configured prefix.
        env["GIT_TASK_SYNC_DESTINATION_ALIAS"] = alias
        command = ["git", *(f"--config-env=url.{destination}.{kind}=GIT_TASK_SYNC_DESTINATION_ALIAS"
                            for kind in ("insteadOf", "pushInsteadOf")),
                   *args[:destination_index], alias, *args[destination_index + 1:]]
    try:
        result = subprocess.run(
            command,
            cwd=cwd,
            capture_output=True,
            input=input_data,
            env=env,
        )
    except OSError:
        raise GitError(failure or f"Git {phase} could not start; check installation and environment.") from None
    if result.returncode not in ok:
        raise GitError(failure or f"Git {phase} failed; no further action taken.")
    # Git diagnostics may contain credentials or remote URLs; never forward them.
    return subprocess.CompletedProcess(result.args, result.returncode, os.fsdecode(result.stdout), "")


class GitError(Exception):
    pass


def get_git_root(cwd: Path) -> Path:
    res = run_git(["rev-parse", "--show-toplevel"], cwd)
    return Path(res.stdout.strip()).resolve()


def get_dirty_files(git_root: Path) -> dict[str, str]:
    """NUL-separated status keeps whitespace, quotes and unicode paths literal."""
    res = run_git(["status", "--ignore-submodules=none", "--porcelain", "--no-renames", "-z", "-uall"], git_root)
    dirty: dict[str, str] = {}
    for entry in res.stdout.split("\0")[:-1]:
        dirty[entry[3:]] = entry[:2].strip()
    return dirty


def resolve_push(git_root: Path, head: str, retry: str | None, *,
                 allow_primary: bool = False, explicit_pr: bool = False) -> tuple[str, str, str, str] | str:
    """Return (destination, remote label, branch) or an error message."""
    branch = run_git(["symbolic-ref", "--short", "-q", "HEAD"], git_root, ok=(0, 1)).stdout.strip()
    if not branch:
        return "Error: detached HEAD; refusing to commit or push."
    remote = run_git(["config", f"branch.{branch}.remote"], git_root, ok=(0, 1)).stdout.strip()
    merge = run_git(["config", f"branch.{branch}.merge"], git_root, ok=(0, 1)).stdout.strip()
    if remote and merge.startswith("refs/heads/"):
        ref = merge.removeprefix("refs/heads/")
        if remote == ".":
            return "Error: upstream is the local repository; refusing."
    else:
        remote, ref = "origin", branch
    if retry and retry != head:
        return "Error: --retry-push must name the full current HEAD commit."
    base = run_git(["rev-parse", f"{head}^"], git_root).stdout.strip() if retry else head
    if remote not in run_git(["remote"], git_root).stdout.splitlines():
        return "Error: push remote does not exist; use --no-push or configure it."
    urls = run_git(["remote", "get-url", "--push", "--all", remote], git_root)
    destinations = urls.stdout.splitlines()
    if len(destinations) != 1 or not destinations[0]:
        return "Error: a single push destination is required; multiple pushurls are refused."
    destination = destinations[0]
    symref = run_git(["ls-remote", "--symref", "--", destination, "HEAD"], git_root).stdout
    defaults = [line.split()[1].removeprefix("refs/heads/") for line in symref.splitlines()
                if line.startswith("ref: refs/heads/") and line.endswith("\tHEAD")]
    if len(defaults) != 1:
        return "Error: cannot determine push destination default branch; refusing."
    protected = {"main", "master", defaults[0]}
    if ref in protected and (explicit_pr or (branch != ref and not allow_primary)):
        return f"Error: protected destination {branch} -> {remote}/{ref}; refusing."
    result = run_git(["ls-remote", "--exit-code", "--heads", "--", destination,
                      f"refs/heads/{ref}"], git_root, ok=(0, 2))
    if result.returncode == 2:
        heads = run_git(["ls-remote", "--heads", "--", destination], git_root).stdout
        if base not in {line.split()[0] for line in heads.splitlines()}:
            return "Error: new branch base must equal a remote branch tip; refusing unpublished ancestry."
    else:
        remote_head = result.stdout.split()[0]
        if retry:
            if base != remote_head and head != remote_head:
                return "Error: retry commit parent does not match remote head; refusing unrelated push."
        elif head != remote_head:
            return f"Error: branch may be ahead or diverged from {remote}/{ref}; integrate or explicitly retry."
    return (destination, remote, ref, defaults[0])


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Synchronize task-specific deliverables to Git without polluting unrelated changes."
    )
    parser.add_argument(
        "--decide",
        action="store_true",
        help="Read-only: recommend direct Git sync vs isolated worktree, then exit.",
    )
    parser.add_argument(
        "--files",
        "-f",
        nargs="*",
        help="Explicit list of files to stage and commit.",
    )
    messages = parser.add_mutually_exclusive_group()
    messages.add_argument(
        "--message",
        "-m",
        help="Commit message.",
    )
    messages.add_argument("--message-file", type=Path, help="UTF-8 commit message file.")
    parser.add_argument(
        "--push",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Push commit to remote branch (default: true; use --no-push to disable).",
    )
    parser.add_argument(
        "--retry-push",
        metavar="COMMIT",
        help="Retry pushing this already-created commit after an earlier push failure.",
    )
    parser.add_argument(
        "--pr",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Create GitHub Pull Request via gh CLI after pushing non-main branch (default: config git-task-sync.autoPr or true).",
    )
    parser.add_argument("--retry-pr", metavar="COMMIT", help="Retry only PR creation for an already pushed full HEAD SHA.")
    parser.add_argument("--online-plan", action="store_true", help="Check the actual push destination without writing Git state.")
    parser.add_argument("--allow-primary", action="store_true", help="Explicitly allow a non-PR task branch push to a protected branch.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview what would be staged and committed without altering Git state.",
    )
    return parser.parse_args(argv)

def get_noise_prefixes(git_root: Path) -> list[str]:
    """Repo-relative environment-noise path prefixes, normalized lexically.

    Every value is interpreted relative to the repository root, so a leading "/" or
    "./" is noise rather than an absolute filesystem path. The filesystem is never
    consulted: a symlinked directory must match the path that was configured, and a
    malformed value must never crash the read-only decision path.
    """
    res = run_git(["config", "--get-all", "git-task-sync.noisePath"], git_root, ok=(0, 1))
    prefixes: list[str] = []
    for raw in res.stdout.splitlines():
        candidate = raw.strip().lstrip("/")
        if not candidate:
            continue
        normalized = PurePosixPath(os.path.normpath(candidate)).as_posix()
        if normalized in ("", ".") or normalized == ".." or normalized.startswith("../"):
            continue
        if normalized not in prefixes:
            prefixes.append(normalized)
    return prefixes


def is_noise_path(path: str, prefixes: list[str]) -> bool:
    """Directory-boundary prefix match: `.obsidian` never swallows `.obsidian-backup`."""
    return any(path == prefix or path.startswith(prefix + "/") for prefix in prefixes)


def decide(git_root: Path, files: list[str]) -> int:
    """Local-only routing hint. Same-file mixed edits still need a human diff check."""
    dirty = get_dirty_files(git_root)
    wanted = []
    for raw in files:
        path = Path(os.path.abspath(Path.cwd() / raw)).resolve()
        try:
            wanted.append(path.relative_to(git_root).as_posix())
        except ValueError:
            sys.stderr.write(f"Error: Path '{raw}' is outside repository root ({git_root}).\n")
            return 1
    wanted_set = set(wanted)
    prefixes = get_noise_prefixes(git_root)
    others = sorted(path for path in dirty
                    if path not in wanted_set and not is_noise_path(path, prefixes))
    noisy = sorted(path for path in dirty
                   if path not in wanted_set and is_noise_path(path, prefixes))
    changed = [path for path in wanted if path in dirty]
    staged = run_git(["diff", "--ignore-submodules=none", "--cached", "--quiet", "--ita-visible-in-index"], git_root, ok=(0, 1))

    if staged.returncode:
        sys.stdout.write("[DECIDE] worktree\n- index already has staged changes\n")
        return 0
    if not changed:
        sys.stdout.write("[DECIDE] direct\n- manifest has no pending changes; normal rerun is a no-op\n")
        return 0
    if others:
        sys.stdout.write(f"[DECIDE] worktree\n- {len(others)} unrelated change(s) share this worktree\n")
    else:
        sys.stdout.write("[DECIDE] direct\n- manifest is the only pending change outside noise paths\n")
    if noisy:
        sys.stdout.write(f"- ignored {len(noisy)} noise change(s): {', '.join(noisy)}\n")
    if changed:
        tracked_changed = [path for path in changed if dirty[path] != "??"]
        for path in tracked_changed:
            sys.stdout.write(f"- same-file mixed edits possible; review `git diff` for {path}\n")
        if not tracked_changed:
            sys.stdout.write("- same-file mixed edits cannot be detected; review `git diff` before syncing\n")
    return 0


def sync(argv: list[str] | None = None) -> int:
    args = parse_args(argv if argv is not None else sys.argv[1:])
    if args.decide and (args.message is not None or args.message_file is not None or
                        args.push is not None or args.pr is not None or args.retry_push is not None or
                        args.retry_pr is not None or args.online_plan or args.allow_primary or args.dry_run):
        sys.stderr.write("Error: --decide accepts only --files; operation options are incompatible.\n")
        return 1
    if args.pr is True and args.push is False:
        sys.stderr.write("Error: --pr cannot be combined with --no-push.\n")
        return 1
    if args.push is None:
        args.push = True
    if args.retry_pr and (args.retry_push or args.dry_run or args.online_plan or not args.push or args.pr is False or args.allow_primary):
        sys.stderr.write("Error: --retry-pr cannot be combined with push retry, dry run, plan, --no-push, --no-pr or primary override.\n")
        return 1
    if args.online_plan and (args.dry_run or not args.push):
        sys.stderr.write("Error: --online-plan requires push and cannot combine with --dry-run.\n")
        return 1
    if args.allow_primary and args.pr is not False:
        sys.stderr.write("Error: --allow-primary requires --no-pr.\n")
        return 1
    if args.decide:
        return decide(get_git_root(Path.cwd().resolve()), args.files or [])
    if not args.files or not args.message_file and args.message is None:
        sys.stderr.write("Error: --decide, or --files with --message/--message-file, is required.\n")
        return 1

    if args.message_file:
        try:
            args.message = args.message_file.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            sys.stderr.write("Error: cannot read UTF-8 message file.\n")
            return 1
    if not args.message.strip() or "\0" in args.message:
        sys.stderr.write("Error: commit message must be nonempty and contain no NUL.\n")
        return 1

    cwd = Path.cwd().resolve()
    git_root = get_git_root(cwd)

    if not args.files:
        sys.stderr.write("Error: No files specified. Refusing to run blind staging.\n")
        return 1

    locations = run_git(["rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir"], git_root)
    git_dir, common_dir = [Path(p).resolve() for p in locations.stdout.splitlines()]
    if any((git_dir / name).exists() for name in
           ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "sequencer")):
        sys.stderr.write("Error: Git operation in progress; finish or abort it before syncing.\n")
        return 1

    staged = run_git(["diff", "--ignore-submodules=none", "--cached", "--quiet", "--ita-visible-in-index"], git_root, ok=(0, 1))
    if staged.returncode:
        sys.stderr.write("Error: preexisting staged changes; preserve or commit them first.\n")
        return 1

    head = run_git(["rev-parse", "--verify", "HEAD"], git_root).stdout.strip()
    deleted_in_head = set(run_git(["diff-tree", "--ignore-submodules=none", "--no-commit-id", "--name-only", "--no-renames",
                                   "--diff-filter=D", "-r", "-z", head], git_root).stdout.split("\0")[:-1])

    # Validate and canonicalize all file paths relative to git root
    canonical_files: list[str] = []
    for raw in args.files:
        if not raw or raw.startswith(":") or ".git" in Path(raw).parts:
            sys.stderr.write("Error: empty, magic or .git path rejected.\n")
            return 1
        target_path = Path(os.path.abspath(cwd / raw))
        resolved = target_path.resolve()
        if any(resolved.is_relative_to(directory) for directory in (git_dir, common_dir)):
            sys.stderr.write("Error: Git metadata path rejected.\n")
            return 1
        try:
            resolved.relative_to(git_root)
            rel_path = target_path.relative_to(git_root).as_posix()
        except ValueError:
            sys.stderr.write(f"Error: Path '{raw}' is outside repository root ({git_root}).\n")
            return 1
        tracked = run_git(["--literal-pathspecs", "ls-files", "-z", "--", rel_path], git_root)
        if (resolved != target_path or ".git" in resolved.parts or rel_path.startswith(":")
                or target_path.is_dir() or target_path.is_symlink()
                or (not target_path.is_file() and tracked.stdout != rel_path + "\0"
                    and rel_path not in deleted_in_head)):
            sys.stderr.write("Error: manifest requires an existing file or deleted tracked file.\n")
            return 1
        if run_git(["check-ignore", "--quiet", "--", rel_path], git_root, ok=(0, 1)).returncode == 0:
            sys.stderr.write("Error: ignored manifest path rejected.\n")
            return 1
        canonical_files.append(rel_path)

    if not canonical_files:
        sys.stderr.write("Error: Files argument contained only empty paths.\n")
        return 1

    sparse = run_git(["config", "--bool", "core.sparseCheckout"], git_root, ok=(0, 1)).stdout.strip()
    if sparse == "true" and not args.dry_run:
        included = run_git(["sparse-checkout", "check-rules", "-z"], git_root,
                           input_data=os.fsencode("\0".join(canonical_files) + "\0"),
                           failure="Cannot check sparse rules; refusing before staging.")
        excluded = set(canonical_files) - set(included.stdout.split("\0")[:-1])
        if excluded:
            sys.stderr.write(f"Error: paths outside sparse checkout: {sorted(excluded)!r}; adjust sparse rules in this worktree.\n")
            return 1

    dirty_map = get_dirty_files(git_root)

    # Filter to only canonical files that actually have modifications in git
    to_stage: list[str] = []
    for path_str in canonical_files:
        if path_str in dirty_map:
            to_stage.append(path_str)

    if run_git(["symbolic-ref", "-q", "HEAD"], git_root, ok=(0, 1)).returncode:
        sys.stderr.write("Error: detached HEAD; refusing to commit or push.\n")
        return 1

    if args.retry_pr and (args.retry_pr != head or to_stage):
        sys.stderr.write("Error: --retry-pr requires a clean manifest and the full current HEAD SHA.\n")
        return 1

    if args.retry_push or args.retry_pr:
        if not args.push or to_stage:
            sys.stderr.write("Error: retry requires push enabled and a clean manifest.\n")
            return 1
        committed = run_git(["diff-tree", "--ignore-submodules=none", "--no-commit-id", "--name-only", "--no-renames",
                             "-r", "-z", head], git_root).stdout.split("\0")[:-1]
        parents = run_git(["rev-list", "--parents", "-n", "1", head], git_root).stdout.split()
        if len(parents) != 2 or set(committed) != set(canonical_files):
            sys.stderr.write("Error: retry requires a single-parent commit matching the exact manifest.\n")
            return 1

    if args.dry_run:
        sys.stdout.write(f"[DRY-RUN] Files: {to_stage!r}; message: {args.message!r}\n")
        return 0

    should_pr = (bool(args.retry_pr) or wants_pr(git_root, args.pr)) if args.push else False
    push_plan = None
    if args.push and (to_stage or args.retry_push or args.retry_pr or args.online_plan):
        plan = resolve_push(git_root, head, args.retry_push or args.retry_pr, allow_primary=args.allow_primary,
                            explicit_pr=args.pr is True or bool(args.retry_pr))
        if isinstance(plan, str):
            sys.stderr.write(plan + "\n")
            return 1
        push_plan = plan
        branch = run_git(["symbolic-ref", "--short", "HEAD"], git_root).stdout.strip()
        sys.stdout.write(f"[PLAN] {branch} -> {plan[1]}/{plan[2]}; primary override: {args.allow_primary}; files: {canonical_files!r}\n")
        if args.online_plan:
            protected = plan[2] in ("main", "master", plan[3])
            if not should_pr:
                pr_status = "disabled"
            elif protected:
                pr_status = "skipped (primary branch)"
            elif not github_repo(plan[0]) or not shutil.which("gh"):
                pr_status = "unavailable (GitHub destination or gh missing)"
            else:
                pr_status = "create or reuse open PR"
            sys.stdout.write(f"[PLAN] protected: {protected}; default branch: {plan[3]}; PR: {pr_status}\n")
            return 0
        pr_base = None
        if args.retry_pr:
            remote_head = run_git(["ls-remote", "--exit-code", "--heads", "--", plan[0], f"refs/heads/{plan[2]}"], git_root, ok=(0, 2))
            if remote_head.returncode or remote_head.stdout.split()[0] != head:
                sys.stderr.write("Error: PR retry requires the remote branch to equal the specified commit.\n")
                return 1
        if should_pr and plan[2] not in ("main", "master", plan[3]):
            base_tip = run_git(["ls-remote", "--exit-code", "--heads", "--", plan[0],
                                f"refs/heads/{plan[3]}"], git_root, ok=(0, 2))
            if base_tip.returncode:
                sys.stderr.write("Error: PR base branch is unavailable; refusing.\n")
                return 1
            base_sha = base_tip.stdout.split()[0]
            if run_git(["cat-file", "-e", f"{base_sha}^{{commit}}"], git_root, ok=(0, 1, 128)).returncode:
                sys.stderr.write("Error: PR base commit is not available locally; fetch it before retry.\n")
                return 1
            bases = run_git(["merge-base", "--all", base_sha, head], git_root, ok=(0, 1)).stdout.split()
            if len(bases) != 1:
                sys.stderr.write("Error: PR requires a unique locally available merge base; refusing.\n")
                return 1
            pr_base = bases[0]
            diff = run_git(["diff", "--ignore-submodules=none", "--name-only", "--no-renames", "-z", pr_base, head], git_root)
            paths = set(diff.stdout.split("\0")[:-1])
            for path in to_stage:
                if dirty_map[path] == "??":
                    entry = run_git(["--literal-pathspecs", "ls-tree", "-z", pr_base, "--", path], git_root).stdout
                    if entry:
                        # A path deleted in HEAD but restored as an untracked file needs Git's filters.
                        meta = entry.split("\t", 1)[0].split()
                        blob = run_git(["hash-object", "--path", path, "--", path], git_root).stdout.strip()
                        mode = "100755" if (git_root / path).stat().st_mode & 0o111 else "100644"
                        changed = meta[0] != mode or meta[2] != blob
                    else:
                        changed = True
                else:
                    changed = bool(run_git(["--literal-pathspecs", "diff", "--ignore-submodules=none", "--no-ext-diff", "--no-textconv", "--name-only", "--no-renames", "-z", pr_base, "--", path], git_root).stdout)
                if changed:
                    paths.add(path)
                else:
                    paths.discard(path)
            if paths != set(canonical_files):
                sys.stderr.write("Error: complete PR diff must match the exact manifest.\n")
                return 1
            if args.retry_pr:
                return ensure_pr(git_root, plan[0], plan[1], plan[2], plan[3], head, args.message)

    if not to_stage:
        if push_plan is not None:
            return push(git_root, *push_plan, commit_sha=args.retry_push, pr_opt=should_pr, message=args.message)
        sys.stdout.write("[SKIPPED] No changes detected for specified files.\n")
        return 0

    parent = head

    # Stage explicitly
    run_git(["--literal-pathspecs", "add", "--"] + to_stage, git_root,
            failure="Git add failed; staging retained for inspection, not committed or pushed.")

    for f in to_stage:
        sys.stdout.write(f"[STAGED] {f}\n")

    expected_tree = run_git(["write-tree"], git_root)
    staged_paths = run_git(["diff", "--ignore-submodules=none", "--cached", "--name-only", "--no-renames", "-z", parent], git_root)
    if set(staged_paths.stdout.split("\0")[:-1]) != set(to_stage):
        sys.stderr.write("Error: staged tree does not match expected manifest; staging retained, not committed or pushed.\n")
        return 2

    # Commit with the user's hooks, then verify the complete tree and ancestry.
    run_git(["commit", "-m", args.message], git_root,
            failure="Git commit failed; staging retained for inspection, not pushed.")

    revision = run_git(["show", "-s", "--format=%H %T %P", "HEAD"], git_root,
                       failure="Post-commit verification failed; local commit retained, not pushed.")
    fields = revision.stdout.split()
    if len(fields) != 3 or fields[1:] != [expected_tree.stdout.strip(), parent]:
        if fields:
            sys.stdout.write(f"[LOCAL-COMMIT] {fields[0]}\n")
        sys.stderr.write("Error: post-commit tree or parent mismatch; local commit retained for inspection, not pushed.\n")
        return 2
    commit_sha = fields[0]
    if push_plan is not None and pr_base:
        actual = run_git(["diff", "--ignore-submodules=none", "--name-only", "--no-renames", "-z", pr_base, commit_sha], git_root)
        if set(actual.stdout.split("\0")[:-1]) != set(canonical_files):
            sys.stdout.write(f"[LOCAL-COMMIT] {commit_sha}\n")
            sys.stderr.write("Error: complete PR diff does not match manifest; local commit retained, not pushed.\n")
            return 2
    sys.stdout.write(f"[COMMITTED] {commit_sha} - {args.message}\n")
    if push_plan is not None:
        return push(git_root, *push_plan, commit_sha=commit_sha, pr_opt=should_pr, message=args.message)
    sys.stdout.write("[SKIPPED] Push skipped (--no-push)\n")
    return 0


def github_repo(destination: str) -> str | None:
    if destination.startswith("git@github.com:"):
        path = destination[len("git@github.com:"):]
    else:
        try:
            parsed = urlsplit(destination)
            if (parsed.scheme not in ("https", "ssh") or parsed.hostname != "github.com"
                    or parsed.port is not None or parsed.query or parsed.fragment):
                return None
        except ValueError:
            return None
        path = parsed.path.lstrip("/")
    if path.endswith(".git"):
        path = path[:-4]
    return path if re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", path) else None


def ensure_pr(git_root: Path, destination: str, remote: str, ref: str,
              base: str, commit_sha: str, message: str) -> int:
    repo = github_repo(destination)
    if not repo:
        sys.stderr.write(f"[PR-INCOMPLETE] {remote}/{ref} at {commit_sha}: push destination cannot be mapped to GitHub.\n")
        return 3
    if not shutil.which("gh"):
        sys.stderr.write(f"[PR-INCOMPLETE] {remote}/{ref} at {commit_sha}: gh CLI not found.\n")
        return 3

    def valid_url(url: object) -> bool:
        return isinstance(url, str) and bool(re.fullmatch(
            r"https://github\.com/" + re.escape(repo) + r"/pull/[1-9][0-9]*", url, re.IGNORECASE))

    try:
        result = subprocess.run(["gh", "pr", "list", "--repo", "github.com/" + repo, "--head", ref,
                                 "--base", base, "--state", "open", "--json", "url,headRepository"],
                                cwd=git_root, capture_output=True, text=True, timeout=30)
        if result.returncode:
            raise ValueError("gh could not list open PRs; check authentication and network")
        items = json.loads(result.stdout)
        if not isinstance(items, list):
            raise ValueError("invalid gh response")
        matching = [item for item in items if item.get("headRepository", {}).get("nameWithOwner", "").lower() == repo.lower()]
        if matching:
            url = matching[0]["url"]
            if not valid_url(url):
                raise ValueError("invalid PR URL")
            sys.stdout.write(f"[PR-EXISTS] {url}\n")
            return 0
        result = subprocess.run(["gh", "pr", "create", "--repo", "github.com/" + repo, "--head", ref,
                                 "--base", base, "--title", message.strip().splitlines()[0], "--body", message],
                                cwd=git_root, capture_output=True, text=True, timeout=30)
        url = result.stdout.strip()
        if result.returncode or not valid_url(url):
            raise ValueError("gh could not create PR; check authentication, permissions and network")
        sys.stdout.write(f"[PR] {url}\n")
        return 0
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError, AttributeError):
        sys.stderr.write(f"[PR-INCOMPLETE] {remote}/{ref} at {commit_sha}: gh PR operation failed; check authentication, permissions and network.\n")
        return 3


def wants_pr(git_root: Path, option: bool | None) -> bool:
    if option is not None:
        return option
    return run_git(["config", "--bool", "git-task-sync.autoPr"], git_root, ok=(0, 1)).stdout.strip() != "false"


def push(git_root: Path, destination: str, remote: str, ref: str, base: str, *,
         commit_sha: str, pr_opt: bool | None = None, message: str = "") -> int:
    run_git(["push", "--", destination, f"{commit_sha}:refs/heads/{ref}"], git_root,
            failure=f"Git push failed; local commit kept for retry with --retry-push {commit_sha}.")
    branch = run_git(["symbolic-ref", "--short", "-q", "HEAD"], git_root, ok=(0, 1)).stdout.strip()
    if branch and branch != ref:
        sys.stdout.write(f"[PUSHED] {remote}/{ref} (current branch {branch} -> pushed to {ref})\n")
    else:
        sys.stdout.write(f"[PUSHED] {remote}/{ref}\n")
    # The delivery already happened; bookkeeping after it must never mask that fact.
    # --no-deref keeps a symref like refs/remotes/origin/HEAD from redirecting the write
    # onto a local branch and discarding unpushed work.
    updated = run_git(["update-ref", "--no-deref", f"refs/remotes/{remote}/{ref}", commit_sha],
                      git_root, ok=(0, 1, 128))
    if updated.returncode:
        sys.stdout.write("- note: local remote-tracking ref was not updated; run `git fetch` to resync\n")

    # Determine whether to create PR
    should_pr = pr_opt

    if should_pr and ref not in ("main", "master", base):
        return ensure_pr(git_root, destination, remote, ref, base, commit_sha, message)
    if should_pr:
        sys.stdout.write("- note: PR skipped for primary branch\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        return sync(argv)
    except GitError as error:
        sys.stderr.write(f"Error: {error}\n")
        return 2


if __name__ == "__main__":
    sys.exit(main())
