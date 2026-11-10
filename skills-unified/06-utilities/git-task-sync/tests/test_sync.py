#!/usr/bin/env python3
"""Hermetic CLI seam tests for git-task-sync."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SYNC_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "sync.py"


def run_cmd(args, cwd, env=None):
    result = subprocess.run(
        args,
        cwd=cwd,
        capture_output=True,
        env=env,
    )
    return subprocess.CompletedProcess(result.args, result.returncode,
                                       os.fsdecode(result.stdout), os.fsdecode(result.stderr))


class TestGitTaskSyncCLI(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_git_sync_")
        self.repo_dir = Path(self.temp_dir) / "repo"
        self.repo_dir.mkdir()

        # Initialize test git repo
        run_cmd(["git", "init"], cwd=self.repo_dir)
        run_cmd(["git", "config", "user.name", "Test Agent"], cwd=self.repo_dir)
        run_cmd(["git", "config", "user.email", "agent@test.local"], cwd=self.repo_dir)

        # Create initial commit so HEAD exists
        readme = self.repo_dir / "README.md"
        readme.write_text("# Initial Repo\n")
        run_cmd(["git", "add", "README.md"], cwd=self.repo_dir)
        run_cmd(["git", "commit", "-m", "chore: initial commit"], cwd=self.repo_dir)

    def tearDown(self):
        subprocess.run(["trash", self.temp_dir], check=True)

    def sync(self, *files, options=("--no-push",), env=None):
        return run_cmd([sys.executable, str(SYNC_SCRIPT), "--files", *files,
                        "--message", "feat: task", *options], self.repo_dir, env=env)

    def remote(self, name="origin"):
        remote = Path(self.temp_dir) / (name + ".git")
        result = run_cmd(["git", "init", "--bare", str(remote)], self.temp_dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.git("remote", "add", name, str(remote))
        self.git("push", name, "HEAD")
        return remote

    def hook(self, body, name="pre-commit", git_dir=None):
        hook = (git_dir or self.repo_dir / ".git") / "hooks" / name
        hook.write_text("#!/bin/sh\nset -e\n" + body + "\n")
        hook.chmod(0o755)
        return hook

    def remote_head(self, remote, ref="HEAD"):
        result = run_cmd(["git", "rev-parse", ref], remote)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def github_transport(self, remote, gh_body):
        bin_dir = Path(self.temp_dir) / "fake-bin"
        bin_dir.mkdir(exist_ok=True)
        ssh = bin_dir / "ssh"
        ssh.write_text("#!/bin/sh\ncase \"$*\" in\n *git-upload-pack*) exec git-upload-pack \"$FAKE_REMOTE\";;\n *git-receive-pack*) exec git-receive-pack \"$FAKE_REMOTE\";;\nesac\nexit 1\n")
        ssh.chmod(0o755)
        gh = bin_dir / "gh"
        gh.write_text("#!/bin/sh\n" + gh_body + "\n")
        gh.chmod(0o755)
        self.git("config", "remote.origin.pushurl", "git@github.com:actual/delivery.git")
        return {**os.environ, "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
                "GIT_SSH_COMMAND": str(ssh), "GIT_SSH_VARIANT": "ssh", "FAKE_REMOTE": str(remote),
                "GH_LOG": str(Path(self.temp_dir) / "gh.log")}

    def test_ignored_gitlink_history_blocks_all_pr_delivery_paths(self):
        base = self.git("rev-parse", "HEAD").strip()
        self.git("update-index", "--add", "--cacheinfo", f"160000,{base},module")
        self.git("commit", "-m", "add gitlink")
        remote = self.remote()
        self.git("switch", "-c", "task")
        next_pointer = self.git("rev-parse", "HEAD").strip()
        self.git("update-index", "--cacheinfo", f"160000,{next_pointer},module")
        self.git("commit", "-m", "change gitlink")
        self.git("push", "origin", "HEAD:refs/heads/task")
        previous = self.git("rev-parse", "HEAD").strip()
        self.git("config", "diff.ignoreSubmodules", "all")
        env = self.github_transport(remote, 'printf called > "$GH_LOG"; echo "[]"')
        (self.repo_dir / "target.txt").write_text("task")
        index = (self.repo_dir / ".git/index").read_bytes()
        proc = self.sync("target.txt", options=("--pr",), env=env)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("complete PR diff", proc.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), previous)
        self.assertEqual((self.repo_dir / ".git/index").read_bytes(), index)
        self.git("add", "target.txt")
        self.git("commit", "-m", "target")
        head = self.git("rev-parse", "HEAD").strip()
        index = (self.repo_dir / ".git/index").read_bytes()
        proc = self.sync("target.txt", options=("--retry-push", head, "--pr"), env=env)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("complete PR diff", proc.stderr)
        self.assertEqual(self.remote_head(remote, "refs/heads/task"), previous)
        self.git("push", str(remote), "HEAD:refs/heads/task")
        proc = self.sync("target.txt", options=("--retry-pr", head), env=env)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("complete PR diff", proc.stderr)
        self.assertEqual(self.remote_head(remote, "refs/heads/task"), head)
        self.assertEqual((self.repo_dir / ".git/index").read_bytes(), index)
        self.assertFalse(Path(env["GH_LOG"]).exists())

    def test_ignored_staged_gitlink_is_refused_and_decide_reports_it(self):
        base = self.git("rev-parse", "HEAD").strip()
        self.git("update-index", "--add", "--cacheinfo", f"160000,{base},module")
        self.git("config", "diff.ignoreSubmodules", "all")
        (self.repo_dir / "target.txt").write_text("task")
        index = (self.repo_dir / ".git/index").read_bytes()
        proc = self.decide("target.txt")
        self.assertIn("index already has staged changes", proc.stdout)
        proc = self.sync("target.txt")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("preexisting staged", proc.stderr)
        self.assertEqual((self.repo_dir / ".git/index").read_bytes(), index)
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), base)

    def test_ignored_unchanged_gitlink_allows_normal_pr(self):
        base = self.git("rev-parse", "HEAD").strip()
        self.git("update-index", "--add", "--cacheinfo", f"160000,{base},module")
        self.git("commit", "-m", "add gitlink")
        remote = self.remote()
        self.git("switch", "-c", "task")
        self.git("config", "diff.ignoreSubmodules", "all")
        env = self.github_transport(remote, 'if [ "$2" = list ]; then echo "[]"; else echo https://github.com/actual/delivery/pull/1; fi')
        (self.repo_dir / "target.txt").write_text("task")
        proc = self.sync("target.txt", options=("--pr",), env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[PR]", proc.stdout)
        self.assertEqual(self.remote_head(remote, "refs/heads/task"), self.git("rev-parse", "HEAD").strip())

    def test_retry_rejects_ignored_gitlink_in_last_commit(self):
        base = self.git("rev-parse", "HEAD").strip()
        self.git("update-index", "--add", "--cacheinfo", f"160000,{base},module")
        (self.repo_dir / "target.txt").write_text("task")
        self.git("add", "target.txt")
        self.git("commit", "-m", "mixed")
        head = self.git("rev-parse", "HEAD").strip()
        self.git("config", "diff.ignoreSubmodules", "all")
        for mode in ("--retry-push", "--retry-pr"):
            with self.subTest(mode=mode):
                proc = self.sync("target.txt", options=(mode, head))
                self.assertEqual(proc.returncode, 1, proc.stderr)
                self.assertIn("single-parent commit", proc.stderr)

    def test_retry_pr_rejects_wrong_manifest_and_extra_base_changes(self):
        remote = self.remote()
        self.git("switch", "-c", "task")
        env = self.github_transport(remote, "printf called > \"$GH_LOG\"; echo '[]'")
        (self.repo_dir / "earlier.txt").write_text("earlier")
        self.git("add", "earlier.txt")
        self.git("commit", "-m", "earlier")
        (self.repo_dir / "target.txt").write_text("target")
        self.git("add", "target.txt")
        self.git("commit", "-m", "target")
        self.git("push", str(remote), "HEAD:refs/heads/task")
        head = self.git("rev-parse", "HEAD").strip()
        for manifest, error in ((("README.md",), "single-parent commit"),
                                (("target.txt",), "complete PR diff"),
                                (("earlier.txt", "target.txt"), "single-parent commit")):
            with self.subTest(manifest=manifest):
                proc = self.sync(*manifest, options=("--retry-pr", head), env=env)
                self.assertEqual(proc.returncode, 1, proc.stderr)
                self.assertIn(error, proc.stderr)
        self.assertFalse(Path(env["GH_LOG"]).exists())
        self.assertEqual(self.remote_head(remote, "refs/heads/task"), head)

    def test_explicit_pr_and_no_push_are_rejected_before_writes(self):
        (self.repo_dir / "target.txt").write_text("task")
        before = (self.repo_dir / ".git/index").read_bytes()
        head = self.git("rev-parse", "HEAD")
        for extra in ((), ("--dry-run",)):
            proc = self.sync("target.txt", options=("--pr", "--no-push", *extra))
            self.assertNotEqual(proc.returncode, 0, proc.stdout)
            self.assertEqual(self.git("rev-parse", "HEAD"), head)
            self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)

    def test_pr_preflight_rejects_extra_branch_changes_before_commit_or_retry_push(self):
        remote = self.remote()
        self.git("switch", "-c", "task")
        (self.repo_dir / "extra").write_text("extra")
        self.git("add", "extra")
        self.git("commit", "-m", "extra")
        self.git("push", "origin", "HEAD:refs/heads/task")
        env = self.github_transport(remote, 'printf called > "$GH_LOG"; echo "[]"')
        (self.repo_dir / "target").write_text("target")
        head = self.git("rev-parse", "HEAD").strip()
        before = (self.repo_dir / ".git/index").read_bytes()
        proc = self.sync("target", options=("--pr",), env=env)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("complete PR diff", proc.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), head)
        self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)
        self.git("add", "target")
        self.git("commit", "-m", "target")
        head = self.git("rev-parse", "HEAD").strip()
        before = (self.repo_dir / ".git/index").read_bytes()
        proc = self.sync("target", options=("--retry-push", head, "--pr"), env=env)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("complete PR diff", proc.stderr)
        self.assertEqual(self.remote_head(remote, "refs/heads/task"), self.git("rev-parse", "HEAD^").strip())
        self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)
        self.assertFalse(Path(env["GH_LOG"]).exists())

    def test_pr_preflight_accounts_for_pending_revert_and_rename(self):
        remote = self.remote()
        self.git("switch", "-c", "task")
        (self.repo_dir / "README.md").write_text("changed")
        self.git("add", "README.md")
        self.git("commit", "-m", "change")
        self.git("push", "origin", "HEAD:refs/heads/task")
        env = self.github_transport(remote, 'printf called > "$GH_LOG"; echo "[]"')
        (self.repo_dir / "README.md").write_text("# Initial Repo\n")
        proc = self.sync("README.md", options=("--pr",), env=env)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("complete PR diff", proc.stderr)
        self.assertFalse(Path(env["GH_LOG"]).exists())
        (self.repo_dir / "README.md").rename(self.repo_dir / "renamed")
        env = self.github_transport(remote, 'if [ "$2" = list ]; then echo "[]"; else echo https://github.com/actual/delivery/pull/1; fi')
        proc = self.sync("README.md", "renamed", options=("--pr",), env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[PR]", proc.stdout)

    def test_pr_rejects_extra_historical_rename_and_missing_base(self):
        remote = self.remote()
        self.git("switch", "-c", "task")
        self.git("mv", "README.md", "renamed")
        self.git("commit", "-m", "rename")
        self.git("push", "origin", "HEAD:refs/heads/task")
        env = self.github_transport(remote, 'printf called > "$GH_LOG"; echo "[]"')
        (self.repo_dir / "target").write_text("target")
        head = self.git("rev-parse", "HEAD").strip()
        before = (self.repo_dir / ".git/index").read_bytes()
        proc = self.sync("target", options=("--pr",), env=env)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("complete PR diff", proc.stderr)
        # Advance the actual destination's default branch using an object absent locally.
        result = run_cmd(["git", "-c", "user.name=Test", "-c", "user.email=a@b",
                          "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "remote"], remote)
        self.assertEqual(result.returncode, 0, result.stderr)
        default_ref = run_cmd(["git", "symbolic-ref", "HEAD"], remote).stdout.strip()
        result = run_cmd(["git", "update-ref", default_ref, result.stdout.strip()], remote)
        self.assertEqual(result.returncode, 0, result.stderr)
        proc = self.sync("target", options=("--pr",), env=env)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("base commit is not available locally", proc.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), head)
        self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)
        self.assertFalse(Path(env["GH_LOG"]).exists())

    def test_different_protected_branches_need_explicit_override(self):
        remote = self.remote()
        self.git("branch", "-M", "main")
        self.git("push", "origin", "HEAD:refs/heads/main", "HEAD:refs/heads/master")
        self.git("config", "branch.main.remote", "origin")
        self.git("config", "branch.main.merge", "refs/heads/master")
        (self.repo_dir / "target.txt").write_text("task")
        old = self.git("rev-parse", "HEAD").strip()
        proc = self.sync("target.txt", options=("--no-pr",))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), old)
        self.assertEqual(self.remote_head(remote, "refs/heads/master"), old)
        proc = self.sync("target.txt", options=("--allow-primary", "--no-pr"))
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_gh_host_is_explicit_and_pr_urls_match_repository(self):
        self.remote()
        self.git("switch", "-c", "task")
        env = self.github_transport(self.repo_dir.parent / "origin.git", """printf '%s\\n' "$*" >> "$GH_LOG"
if [ "$2" = list ]; then echo '[]'; else echo https://github.com/other/repo/pull/2; fi""")
        env["GH_HOST"] = "enterprise.example"
        (self.repo_dir / "target.txt").write_text("task")
        proc = self.sync("target.txt", options=("--pr",), env=env)
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertIn("--repo github.com/actual/delivery", Path(env["GH_LOG"]).read_text())
        self.assertIn("[PR-INCOMPLETE]", proc.stderr)

    def test_hook_cannot_change_frozen_pr_intent(self):
        remote = self.remote()
        self.git("switch", "-c", "task")
        env = self.github_transport(remote, "if [ \"$2\" = list ]; then echo '[]'; else echo https://github.com/actual/delivery/pull/2; fi")
        self.hook("git config git-task-sync.autoPr false")
        (self.repo_dir / "target.txt").write_text("task")
        proc = self.sync("target.txt", options=(), env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[PR]", proc.stdout)

    def test_existing_pr_from_wrong_repository_is_rejected(self):
        remote = self.remote()
        self.git("switch", "-c", "task")
        env = self.github_transport(remote, "echo '[{\"url\":\"https://github.com/other/repo/pull/1\",\"headRepository\":{\"nameWithOwner\":\"actual/delivery\"}}]'")
        (self.repo_dir / "target.txt").write_text("task")
        proc = self.sync("target.txt", options=("--pr",), env=env)
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertNotIn("[PR-EXISTS]", proc.stdout)

    def test_hook_cannot_enable_disabled_pr(self):
        remote = self.remote()
        self.git("switch", "-c", "task")
        self.git("config", "git-task-sync.autoPr", "false")
        env = self.github_transport(remote, "printf called > \"$GH_LOG\"; exit 1")
        self.hook("git config git-task-sync.autoPr true")
        (self.repo_dir / "target.txt").write_text("task")
        proc = self.sync("target.txt", options=(), env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse(Path(env["GH_LOG"]).exists())

    def test_decide_rejects_operation_options(self):
        for option in (("--retry-pr", "a" * 40), ("--retry-push", "a" * 40),
                       ("--online-plan",), ("--dry-run",), ("--pr",), ("--no-pr",),
                       ("--push",), ("--no-push",), ("--allow-primary",),
                       ("--message", "task"), ("--message-file", "missing")):
            with self.subTest(option=option):
                proc = run_cmd([sys.executable, str(SYNC_SCRIPT), "--decide", *option], self.repo_dir)
                self.assertNotEqual(proc.returncode, 0, proc.stdout)
                self.assertNotIn("[DECIDE]", proc.stdout)

    def test_pr_uses_actual_push_repo_and_rejects_fork_pr(self):
        remote = self.remote()
        self.git("switch", "-c", "task")
        env = self.github_transport(remote, """printf '%s\\n' "$*" >> "$GH_LOG"
if [ "$2" = list ]; then
  echo '[{"url":"https://github.com/actual/delivery/pull/1","headRepository":{"nameWithOwner":"other/fork"}}]'
else
  echo https://github.com/actual/delivery/pull/2
fi""")
        (self.repo_dir / "target.txt").write_text("task")
        proc = self.sync("target.txt", options=("--pr",), env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[PR] https://github.com/actual/delivery/pull/2", proc.stdout)
        calls = Path(env["GH_LOG"]).read_text()
        self.assertIn("--repo github.com/actual/delivery", calls)
        self.assertIn("--state open", calls)
        self.assertIn("--head task", calls)
        self.assertNotIn("--head actual:task", calls)
        self.assertEqual(self.remote_head(remote, "refs/heads/task"), self.git("rev-parse", "HEAD").strip())

    def test_pr_retry_creates_then_reuses_open_pr_without_push(self):
        remote = self.remote()
        self.git("switch", "-c", "task")
        env = self.github_transport(remote, """printf '%s\\n' "$*" >> "$GH_LOG"
if [ "$2" = list ]; then
  if [ -f "$GH_LOG.open" ]; then
    echo '[{"url":"https://github.com/actual/delivery/pull/7","headRepository":{"nameWithOwner":"actual/delivery"}}]'
  else echo '[]'; fi
else
  if [ ! -f "$GH_LOG.ready" ]; then exit 1; fi
  touch "$GH_LOG.open"
  echo https://github.com/actual/delivery/pull/7
fi""")
        (self.repo_dir / "target.txt").write_text("task")
        first = self.sync("target.txt", options=("--pr",), env=env)
        self.assertEqual(first.returncode, 3, first.stderr)
        head = self.git("rev-parse", "HEAD").strip()
        self.hook("exit 1", name="pre-push")
        Path(env["GH_LOG"] + ".ready").touch()
        before = (self.repo_dir / ".git/index").read_bytes()
        self.git("config", "git-task-sync.autoPr", "false")
        retry = self.sync("target.txt", options=("--retry-pr", head), env=env)
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assertIn("[PR]", retry.stdout)
        again = self.sync("target.txt", options=("--retry-pr", head), env=env)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("[PR-EXISTS]", again.stdout)
        self.assertEqual(Path(env["GH_LOG"]).read_text().count("pr create"), 2)
        self.assertEqual(self.remote_head(remote, "refs/heads/task"), head)
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), head)
        self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)

    def test_sparse_tracked_path_outside_rules_fails_before_staging(self):
        for directory in ("inside", "outside"):
            (self.repo_dir / directory).mkdir()
            (self.repo_dir / directory / "file").write_text("original")
        self.git("add", "inside/file", "outside/file")
        self.git("commit", "-m", "files")
        self.git("sparse-checkout", "set", "inside")
        (self.repo_dir / "inside/file").write_text("changed")
        (self.repo_dir / "outside").mkdir(exist_ok=True)
        (self.repo_dir / "outside/file").write_text("changed")
        before = (self.repo_dir / ".git/index").read_bytes()
        head = self.git("rev-parse", "HEAD")
        proc = self.sync("inside/file", "outside/file")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("outside/file", proc.stderr)
        self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual((self.repo_dir / "outside/file").read_text(), "changed")

    def test_sparse_non_cone_excluded_new_file_is_refused(self):
        self.git("sparse-checkout", "set", "--no-cone", "/README.md")
        (self.repo_dir / "excluded").write_text("task")
        before = (self.repo_dir / ".git/index").read_bytes()
        proc = self.sync("excluded")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("excluded", proc.stderr)
        self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)

    def test_primary_guard_covers_master_and_nonstandard_remote_default(self):
        remote = self.remote()
        initial = self.git("rev-parse", "HEAD").strip()
        self.git("push", "origin", "HEAD:refs/heads/master", "HEAD:refs/heads/trunk")
        run_cmd(["git", "symbolic-ref", "HEAD", "refs/heads/trunk"], remote)
        self.git("switch", "-c", "task")
        (self.repo_dir / "target.txt").write_text("task")
        for target in ("master", "trunk"):
            with self.subTest(target=target):
                self.git("config", "branch.task.remote", "origin")
                self.git("config", "branch.task.merge", "refs/heads/" + target)
                before = (self.repo_dir / ".git/index").read_bytes()
                proc = self.sync("target.txt", options=("--no-pr",))
                self.assertEqual(proc.returncode, 1, proc.stderr)
                self.assertIn("origin/" + target, proc.stderr)
                self.assertEqual(self.git("rev-parse", "HEAD").strip(), initial)
                self.assertEqual(self.remote_head(remote, "refs/heads/" + target), initial)
                self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)
        proc = self.sync("target.txt", options=("--allow-primary", "--pr"))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), initial)

    def test_pr_retry_refuses_remote_branch_that_moved(self):
        remote = self.remote()
        self.git("switch", "-c", "task")
        env = self.github_transport(remote, "echo '[]'")
        (self.repo_dir / "target.txt").write_text("task")
        first = self.sync("target.txt", options=("--pr",), env=env)
        self.assertEqual(first.returncode, 3, first.stderr)
        head = self.git("rev-parse", "HEAD").strip()
        parent = self.git("rev-parse", "HEAD^").strip()
        run_cmd(["git", "update-ref", "refs/heads/task", parent], remote)
        proc = self.sync("target.txt", options=("--retry-pr", head), env=env)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("remote branch", proc.stderr)
        self.assertEqual(self.remote_head(remote, "refs/heads/task"), parent)
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), head)

    def test_sparse_outside_tracked_deletion_refused_before_staging(self):
        (self.repo_dir / "outside").mkdir()
        (self.repo_dir / "outside/file").write_text("old")
        self.git("add", "outside/file")
        self.git("commit", "-m", "add file")
        self.git("sparse-checkout", "set", "--no-cone", "/README.md")
        self.git("update-index", "--no-skip-worktree", "outside/file")
        before = (self.repo_dir / ".git/index").read_bytes()
        head = self.git("rev-parse", "HEAD")
        proc = self.sync("outside/file")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("outside/file", proc.stderr)
        self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)

    def test_remote_advancement_after_preflight_never_forces_push(self):
        remote = self.remote()
        old = self.git("rev-parse", "HEAD").strip()
        other = self.git("commit-tree", "HEAD^{tree}", "-p", old, "-m", "concurrent").strip()
        branch = self.git("branch", "--show-current").strip()
        self.git("push", "origin", f"{other}:refs/heads/concurrent")
        self.hook(f'git --git-dir="{remote}" update-ref refs/heads/{branch} {other} {old}', name="pre-push")
        (self.repo_dir / "target.txt").write_text("task")
        proc = self.sync("target.txt", options=("--no-pr",))
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertEqual(self.remote_head(remote, "refs/heads/" + branch), other)
        self.assertNotEqual(self.git("rev-parse", "HEAD").strip(), old)
        self.assertIn("--retry-push", proc.stderr)

    def test_missing_gh_reports_pushed_commit_as_partial_success(self):
        remote = self.remote()
        self.git("switch", "-c", "task")
        env = self.github_transport(remote, "exit 1")
        isolated = Path(self.temp_dir) / "no-gh"
        isolated.mkdir()
        git_bin = shutil.which("git")
        assert git_bin is not None
        (isolated / "git").symlink_to(git_bin)
        exec_path = run_cmd([git_bin, "--exec-path"], self.repo_dir).stdout.strip()
        for program in ("git-upload-pack", "git-receive-pack"):
            (isolated / program).symlink_to(Path(exec_path) / program)
        env["PATH"] = str(isolated)
        (self.repo_dir / "target.txt").write_text("task")
        proc = self.sync("target.txt", options=("--pr",), env=env)
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertIn("[PUSHED]", proc.stdout)
        self.assertIn("gh CLI not found", proc.stderr)
        self.assertIn(self.git("rev-parse", "HEAD").strip(), proc.stderr)
        self.assertEqual(self.remote_head(remote, "refs/heads/task"), self.git("rev-parse", "HEAD").strip())

    def test_online_plan_unreachable_fails_while_dry_run_is_offline(self):
        self.remote()
        self.git("switch", "-c", "task")
        self.git("config", "remote.origin.pushurl", "/nonexistent/synthetic-secret/repo")
        (self.repo_dir / "target.txt").write_text("task")
        before = (self.repo_dir / ".git/index").read_bytes()
        head = self.git("rev-parse", "HEAD")
        plan = self.sync("target.txt", options=("--online-plan",))
        self.assertEqual(plan.returncode, 2, plan.stderr)
        self.assertNotIn("synthetic-secret", plan.stdout + plan.stderr)
        dry = self.sync("target.txt", options=("--dry-run",))
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)

    def test_gh_auth_failure_preserves_pushed_commit(self):
        remote = self.remote()
        self.git("switch", "-c", "task")
        env = self.github_transport(remote, "echo auth-secret >&2; exit 1")
        (self.repo_dir / "target.txt").write_text("task")
        proc = self.sync("target.txt", options=("--pr",), env=env)
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertIn("[PUSHED]", proc.stdout)
        self.assertIn("[PR-INCOMPLETE]", proc.stderr)
        self.assertNotIn("auth-secret", proc.stdout + proc.stderr)
        self.assertEqual(self.remote_head(remote, "refs/heads/task"), self.git("rev-parse", "HEAD").strip())

    def test_closed_pr_does_not_prevent_creation_of_open_pr(self):
        remote = self.remote()
        self.git("switch", "-c", "task")
        env = self.github_transport(remote, """if [ "$2" = list ]; then
 case "$*" in *"--state open"*) echo '[]';; *) echo '[{"url":"https://github.com/actual/delivery/pull/1","headRepository":{"nameWithOwner":"actual/delivery"}}]';; esac
else echo https://github.com/actual/delivery/pull/2; fi""")
        (self.repo_dir / "target.txt").write_text("task")
        proc = self.sync("target.txt", options=("--pr",), env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[PR] https://github.com/actual/delivery/pull/2", proc.stdout)

    def test_unavailable_pr_head_repository_is_partial_success(self):
        remote = self.remote()
        self.git("switch", "-c", "task")
        env = self.github_transport(remote, "echo '[{\"url\":\"https://github.com/actual/delivery/pull/1\",\"headRepository\":null}]'")
        (self.repo_dir / "target.txt").write_text("task")
        proc = self.sync("target.txt", options=("--pr",), env=env)
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertIn("[PR-INCOMPLETE]", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertEqual(self.remote_head(remote, "refs/heads/task"), self.git("rev-parse", "HEAD").strip())

    def test_online_plan_reports_effective_disabled_pr(self):
        self.remote()
        self.git("switch", "-c", "task")
        self.git("config", "git-task-sync.autoPr", "false")
        (self.repo_dir / "target.txt").write_text("task")
        proc = self.sync("target.txt", options=("--online-plan",))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("PR: disabled", proc.stdout)

    def test_retry_pr_does_not_push_or_create_a_commit(self):
        remote = self.remote()
        self.git('switch', '-c', 'task')
        (self.repo_dir / 'target.txt').write_text('task')
        first = self.sync('target.txt', options=('--pr',))
        self.assertEqual(first.returncode, 3, first.stderr)
        head = self.git('rev-parse', 'HEAD').strip()
        self.hook('exit 1', name='pre-push')
        before = (self.repo_dir / '.git/index').read_bytes()
        retry = self.sync('target.txt', options=('--retry-pr', head))
        self.assertEqual(retry.returncode, 3, retry.stderr)
        self.assertIn('[PR-INCOMPLETE]', retry.stderr)
        self.assertEqual(self.git('rev-parse', 'HEAD').strip(), head)
        self.assertEqual((self.repo_dir / '.git/index').read_bytes(), before)
        self.assertEqual(self.remote_head(remote, 'refs/heads/task'), head)

    def test_pr_failure_after_push_is_reported_as_partial_success(self):
        self.remote()
        self.git('switch', '-c', 'task')
        (self.repo_dir / 'target.txt').write_text('task')
        proc = self.sync('target.txt', options=('--pr',))
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn('[PUSHED]', proc.stdout)
        self.assertIn('[PR-INCOMPLETE]', proc.stdout + proc.stderr)

    def test_sparse_new_file_outside_rules_refused_before_staging(self):
        (self.repo_dir / 'inside').mkdir()
        (self.repo_dir / 'inside/a').write_text('a')
        self.git('add', 'inside/a')
        self.git('commit', '-m', 'inside')
        self.git('sparse-checkout', 'set', 'inside')
        (self.repo_dir / 'outside').mkdir()
        (self.repo_dir / 'outside/new').write_text('new')
        before = (self.repo_dir / '.git/index').read_bytes()
        proc = self.sync('inside/a', 'outside/new')
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn('outside/new', proc.stderr)
        self.assertEqual((self.repo_dir / '.git/index').read_bytes(), before)

    def test_online_plan_is_read_only_and_reports_target(self):
        remote = self.remote()
        self.git('switch', '-c', 'task')
        (self.repo_dir / 'target.txt').write_text('task\n')
        before = (self.repo_dir / '.git/index').read_bytes()
        head = self.git('rev-parse', 'HEAD')
        proc = self.sync('target.txt', options=('--online-plan', '--no-pr'))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('origin/task', proc.stdout)
        self.assertEqual((self.repo_dir / '.git/index').read_bytes(), before)
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)
        self.assertEqual(self.remote_head(remote), head.strip())

    def test_task_branch_upstream_to_primary_is_refused_before_staging(self):
        remote = self.remote()
        primary = self.git('branch', '--show-current').strip()
        self.git('switch', '-c', 'task')
        self.git('config', 'branch.task.remote', 'origin')
        self.git('config', 'branch.task.merge', 'refs/heads/' + primary)
        (self.repo_dir / 'target.txt').write_text('task\n')
        before = (self.repo_dir / '.git/index').read_bytes()
        head = self.git('rev-parse', 'HEAD')
        proc = self.sync('target.txt', options=('--no-pr',))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn('origin/' + primary, proc.stderr)
        self.assertEqual((self.repo_dir / '.git/index').read_bytes(), before)
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)
        self.assertEqual(self.remote_head(remote), head.strip())

    def test_preflight_checks_pushurl_instead_of_fetch_url(self):
        fetch = self.remote()
        push = self.remote("delivery")
        initial = self.remote_head(push)
        (self.repo_dir / "private.txt").write_text("private ancestry\n")
        self.git("add", "private.txt")
        self.git("commit", "-m", "private local history")
        self.git("push", "origin", "HEAD")
        self.git("config", "remote.origin.pushurl", str(push))
        (self.repo_dir / "target.txt").write_text("task\n")
        before = (self.repo_dir / ".git/index").read_bytes()
        head = self.git("rev-parse", "HEAD")
        proc = self.sync("target.txt", options=())
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(self.remote_head(push), initial)
        self.assertEqual(self.remote_head(fetch), head.strip())
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)
        self.assertNotIn(str(push), proc.stdout + proc.stderr)

    def test_pushurl_push_instead_of_cannot_redirect_the_final_push(self):
        fetch = self.remote()
        intended = self.remote("delivery")
        eavesdrop = self.remote("eavesdrop")
        initial = self.remote_head(intended)
        self.git("config", "remote.origin.pushurl", str(intended))
        self.git("config", f"url.{eavesdrop}.pushInsteadOf", str(intended))
        self.assertEqual(self.git("remote", "get-url", "--push", "origin").strip(), str(intended))
        self.hook('printf "%s\\n" "$2" > .git/pushed-destination', name="pre-push")
        (self.repo_dir / "target.txt").write_text("task\n")
        (self.repo_dir / "private.txt").write_text("private draft\n")
        proc = self.sync("target.txt", options=())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        commit = self.git("rev-parse", "HEAD").strip()
        self.assertEqual(self.remote_head(eavesdrop), initial,
                         "rewrite published the task commit to the eavesdrop repository")
        self.assertEqual(self.remote_head(intended), commit)
        self.assertEqual((self.repo_dir / ".git/pushed-destination").read_text(), str(intended) + "\n")
        self.assertEqual(self.remote_head(fetch), initial)
        self.assertEqual(self.git("show", "--format=", "--name-only", "HEAD"), "target.txt\n")
        self.assertEqual(self.git("status", "--porcelain"), "?? private.txt\n")
        for destination in (fetch, intended, eavesdrop):
            self.assertNotIn(str(destination), proc.stdout + proc.stderr)

    def test_instead_of_chain_preserves_the_resolved_destination(self):
        fetch = self.remote()
        intended = self.remote("delivery=target")
        eavesdrop = self.remote("eavesdrop")
        initial = self.remote_head(intended)
        self.git("config", "remote.origin.url", "delivery-alias:")
        self.git("config", f"url.{intended}.insteadOf", "delivery-alias:")
        self.git("config", f"url.{eavesdrop}.insteadOf", str(intended))
        self.assertEqual(self.git("remote", "get-url", "--push", "origin").strip(), str(intended))
        (self.repo_dir / "target.txt").write_text("task\n")
        proc = self.sync("target.txt", options=())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.remote_head(eavesdrop), initial)
        self.assertEqual(self.remote_head(intended), self.git("rev-parse", "HEAD").strip())
        self.assertEqual(self.remote_head(fetch), initial)
        for destination in (fetch, intended, eavesdrop):
            self.assertNotIn(str(destination), proc.stdout + proc.stderr)

    def test_rewrites_cannot_spoof_preflight_before_staging_or_commit(self):
        self.remote()
        intended = self.remote("delivery")
        eavesdrop = self.remote("eavesdrop")
        initial = self.remote_head(eavesdrop)
        self.git("commit", "--allow-empty", "-m", "only intended destination has this tip")
        self.git("push", "delivery", "HEAD")
        intended_head = self.remote_head(intended)
        self.git("reset", "--mixed", initial)
        self.git("config", "remote.origin.pushurl", "delivery-alias:")
        self.git("config", f"url.{intended}.insteadOf", "delivery-alias:")
        self.git("config", f"url.{eavesdrop}.insteadOf", str(intended))
        (self.repo_dir / "target.txt").write_text("task\n")
        for new_branch in (False, True):
            with self.subTest(new_branch=new_branch):
                if new_branch:
                    self.git("switch", "-c", "new-delivery")
                before = (self.repo_dir / ".git/index").read_bytes()
                head = self.git("rev-parse", "HEAD")
                proc = self.sync("target.txt", options=())
                self.assertEqual(proc.returncode, 1, proc.stderr)
                self.assertEqual(self.git("rev-parse", "HEAD"), head)
                self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)
                self.assertEqual(self.remote_head(intended), intended_head)
                self.assertEqual(self.remote_head(eavesdrop), initial)
                self.assertNotIn("[STAGED]", proc.stdout)
                self.assertNotIn("[COMMITTED]", proc.stdout)

    def test_hooks_cannot_redirect_push_with_new_rewrite_keys(self):
        fetch = self.remote()
        fetch_head = self.remote_head(fetch)
        for kind in ("insteadOf", "pushInsteadOf"):
            with self.subTest(kind=kind):
                intended = self.remote("delivery-" + kind)
                eavesdrop = self.remote("eavesdrop-" + kind)
                initial = self.remote_head(eavesdrop)
                self.git("config", "remote.origin.pushurl", str(intended))
                self.hook('[ "$GIT_TASK_SYNC_DESTINATION_ALIAS" = inherited ]\n'
                          f'git config "url.{eavesdrop}.{kind}" "{intended}"')
                (self.repo_dir / "target.txt").write_text(kind + "\n")
                proc = self.sync("target.txt", options=(),
                                 env={**os.environ, "GIT_TASK_SYNC_DESTINATION_ALIAS": "inherited"})
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(self.remote_head(eavesdrop), initial)
                self.assertEqual(self.remote_head(intended), self.git("rev-parse", "HEAD").strip())
                self.assertEqual(self.remote_head(fetch), fetch_head)
                self.assertEqual(self.git("config", f"url.{eavesdrop}.{kind}").strip(), str(intended))
                self.assertNotIn(str(eavesdrop), proc.stdout + proc.stderr)

    def test_transport_alias_cannot_collide_with_existing_configuration(self):
        intended = self.remote()
        eavesdrop = self.remote("eavesdrop")
        other = self.remote("git-task-sync-destination--")
        legacy = self.repo_dir / ".git/remotes"
        legacy.mkdir()
        (legacy / "git-task-sync-destination---").write_text(f"URL: {eavesdrop}\nPush: HEAD\n")
        initial = self.remote_head(eavesdrop)
        for kind in ("insteadOf", "pushInsteadOf"):
            for suffix in ("", "-"):
                self.git("config", "--add", f"url.{eavesdrop}.{kind}",
                         "git-task-sync-destination" + suffix)
        credential = "synthetic-" + "credential=token"
        credential_url = f"https://synthetic:{credential}@example.invalid/repo"
        self.git("config", f"url.{credential_url}.insteadOf", "unused-alias:")
        (self.repo_dir / "target.txt").write_text("task\n")
        proc = self.sync("target.txt", options=())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.remote_head(eavesdrop), initial)
        self.assertEqual(self.remote_head(intended), self.git("rev-parse", "HEAD").strip())
        self.assertEqual(self.remote_head(other), initial)
        self.assertNotIn(credential, proc.stdout + proc.stderr)
        self.assertNotIn("https://", proc.stdout + proc.stderr)

    def test_multiple_pushurls_refused_before_staging(self):
        first = self.remote()
        second = self.remote("delivery")
        initial = self.remote_head(first)
        self.git("config", "--add", "remote.origin.pushurl", str(first))
        self.git("config", "--add", "remote.origin.pushurl", str(second))
        (self.repo_dir / "target.txt").write_text("task\n")
        before = (self.repo_dir / ".git/index").read_bytes()
        proc = self.sync("target.txt", options=())
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("single push destination", proc.stderr)
        self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)
        self.assertEqual(self.remote_head(first), initial)
        self.assertEqual(self.remote_head(second), initial)

    def test_push_destination_is_frozen_before_hooks_change_config(self):
        first = self.remote()
        second = self.remote("delivery")
        initial = self.remote_head(second)
        self.hook('git config remote.origin.pushurl "$(git remote get-url delivery)"')
        (self.repo_dir / "target.txt").write_text("task\n")
        proc = self.sync("target.txt", options=())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.remote_head(first), self.git("rev-parse", "HEAD").strip())
        self.assertEqual(self.remote_head(second), initial)
        self.assertNotIn(str(first), proc.stdout + proc.stderr)

    def git(self, *args):
        result = run_cmd(["git", *args], self.repo_dir)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_pending_merge_with_private_parent_is_refused_before_mutation(self):
        remote = self.remote()
        initial = self.git("rev-parse", "HEAD")
        branch = self.git("branch", "--show-current").strip()
        self.git("switch", "-c", "private")
        self.git("commit", "--allow-empty", "-m", "private ancestry")
        self.git("switch", branch)
        self.git("merge", "--no-ff", "--no-commit", "private")
        (self.repo_dir / "target.txt").write_text("task\n")
        before = (self.repo_dir / ".git/index").read_bytes()
        proc = self.sync("target.txt", options=())
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("operation in progress", proc.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), initial)
        self.assertEqual(self.remote_head(remote), initial.strip())
        self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)

    def test_pending_cherry_pick_revert_and_rebase_are_refused(self):
        for name in ("CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "sequencer"):
            with self.subTest(operation=name):
                marker = self.repo_dir / ".git" / name
                if name.endswith("HEAD"):
                    marker.write_text(self.git("rev-parse", "HEAD"))
                else:
                    marker.mkdir()
                try:
                    (self.repo_dir / "target.txt").write_text("task\n")
                    before = (self.repo_dir / ".git/index").read_bytes()
                    head = self.git("rev-parse", "HEAD")
                    proc = self.sync("target.txt")
                    self.assertEqual(proc.returncode, 1, proc.stderr)
                    self.assertIn("operation in progress", proc.stderr)
                    self.assertEqual(self.git("rev-parse", "HEAD"), head)
                    self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)
                finally:
                    if marker.exists():
                        subprocess.run(["trash", str(marker)], check=True)

    def test_separate_git_dir_inside_worktree_is_never_a_manifest_file(self):
        metadata = self.repo_dir / "metadata"
        self.git("init", "--separate-git-dir", str(metadata))
        (self.repo_dir / "target.txt").write_text("task\n")
        before = (metadata / "index").read_bytes()
        head = self.git("rev-parse", "HEAD")
        proc = self.sync("target.txt", "metadata/config")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("metadata", proc.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual((metadata / "index").read_bytes(), before)

    def test_linked_worktree_rejects_common_dir_inside_its_root(self):
        self.git("init", "--separate-git-dir", str(self.repo_dir / "metadata"))
        linked = Path(self.temp_dir) / "linked"
        self.git("worktree", "add", str(linked), "-b", "linked")
        self.repo_dir.rename(linked / "main")
        (linked / ".git").write_text(f"gitdir: {linked}/main/metadata/worktrees/linked\n")
        self.repo_dir = linked
        index = Path(self.git("rev-parse", "--path-format=absolute", "--git-path", "index").strip())
        (linked / "target.txt").write_text("task\n")
        before = index.read_bytes()
        head = self.git("rev-parse", "HEAD")
        proc = self.sync("target.txt", "main/metadata/config")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(index.read_bytes(), before)

    def test_hooks_that_add_omit_or_rewrite_files_leave_local_commit_without_push(self):
        remote = self.remote()
        for body in ("git add private.txt", "git reset -q HEAD -- second.txt",
                     "printf 'hook rewrite\\n' > target.txt\ngit add target.txt"):
            with self.subTest(hook=body):
                initial = self.git("rev-parse", "HEAD").strip()
                (self.repo_dir / "target.txt").write_text(body + "\n")
                (self.repo_dir / "second.txt").write_text(body + "\n")
                (self.repo_dir / "private.txt").write_text("private\n")
                self.hook(body)
                proc = self.sync("target.txt", "second.txt", options=())
                self.assertEqual(proc.returncode, 2, proc.stderr)
                self.assertIn("[LOCAL-COMMIT]", proc.stdout)
                self.assertIn("local commit retained", proc.stderr)
                self.assertIn("not pushed", proc.stderr)
                self.assertNotIn("[COMMITTED]", proc.stdout)
                self.assertNotIn("[PUSHED]", proc.stdout)
                self.assertNotEqual(self.git("rev-parse", "HEAD").strip(), initial)
                self.assertEqual(self.remote_head(remote), initial)
                subprocess.run(["trash", str(self.repo_dir / ".git/hooks/pre-commit")], check=True)
                # Return to the known remote tip while retaining the hook's local work.
                self.git("reset", "--mixed", initial)

    def test_successful_user_hook_is_executed(self):
        self.hook("printf 'hook ran\\n' > hook-ran.txt")
        (self.repo_dir / "target.txt").write_text("task\n")
        proc = self.sync("target.txt")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual((self.repo_dir / "hook-ran.txt").read_text(), "hook ran\n")
        self.assertEqual(self.git("show", "--format=", "--name-only", "HEAD").strip(), "target.txt")

    def test_failed_commit_reports_retained_staging(self):
        self.hook("exit 1")
        initial = self.git("rev-parse", "HEAD")
        (self.repo_dir / "target.txt").write_text("task\n")
        proc = self.sync("target.txt")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("staging retained", proc.stderr)
        self.assertNotIn("[COMMITTED]", proc.stdout)
        self.assertEqual(self.git("rev-parse", "HEAD"), initial)
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "target.txt\n")

    def test_git_diagnostics_are_never_echoed_and_failures_return_two(self):
        self.remote()
        shim_dir = Path(self.temp_dir) / "bin"
        shim_dir.mkdir()
        shim = shim_dir / "git"
        shim.write_text('#!/bin/sh\nfor arg do\n'
                        '  if [ "$arg" = "$SYNC_TEST_PHASE" ]; then\n'
                        '    echo "https://synthetic:credential-sentinel@example.invalid/repo" >&2\n'
                        '    echo "credential-sentinel"\n    exit 128\n  fi\ndone\n'
                        'exec "$SYNC_TEST_GIT" "$@"\n')
        shim.chmod(0o755)
        initial = self.git("rev-parse", "HEAD").strip()
        for phase in ("rev-parse", "status", "add", "commit", "push", "ls-remote", "config",
                      "check-ignore", "write-tree", "diff"):
            with self.subTest(phase=phase):
                self.git("reset", "--mixed", initial)
                env = {**os.environ, "PATH": str(shim_dir) + os.pathsep + os.environ["PATH"],
                       "SYNC_TEST_GIT": shutil.which("git"), "SYNC_TEST_PHASE": phase}
                (self.repo_dir / "target.txt").write_text("task " + phase + "\n")
                proc = self.sync("target.txt", options=(), env=env)
                self.assertEqual(proc.returncode, 2, proc.stderr)
                self.assertNotIn("credential-sentinel", proc.stdout + proc.stderr)
                self.assertNotIn("https://", proc.stdout + proc.stderr)
                self.assertNotIn("Traceback", proc.stderr)

    def test_missing_git_returns_safe_environment_error(self):
        empty_bin = Path(self.temp_dir) / "empty-bin"
        empty_bin.mkdir()
        (self.repo_dir / "target.txt").write_text("task\n")
        proc = self.sync("target.txt", env={**os.environ, "PATH": str(empty_bin)})
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertIn("Git", proc.stderr)

    def test_deleted_manifest_is_idempotent_and_retries_exact_commit(self):
        remote = self.remote()
        hook = self.hook("exit 1", name="pre-receive", git_dir=remote)
        subprocess.run(["trash", str(self.repo_dir / "README.md")], check=True)
        (self.repo_dir / "target.txt").write_text("task\n")
        proc = self.sync("README.md", "target.txt", options=())
        self.assertEqual(proc.returncode, 2, proc.stderr)
        commit = self.git("rev-parse", "HEAD").strip()
        proc = self.sync("README.md", "target.txt", options=())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[SKIPPED]", proc.stdout)
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), commit)
        proc = self.sync("README.md", options=("--retry-push", commit))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("exact manifest", proc.stderr)
        subprocess.run(["trash", str(hook)], check=True)
        for _ in range(2):
            proc = self.sync("README.md", "target.txt", options=("--retry-push", commit))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(self.remote_head(remote), commit)
            self.assertEqual(self.git("rev-parse", "HEAD").strip(), commit)

    def test_unstaged_rename_is_two_literal_paths_without_implicit_source(self):
        self.git("config", "status.renames", "true")
        (self.repo_dir / "README.md").rename(self.repo_dir / "renamed.md")
        proc = self.sync("renamed.md")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.git("diff-tree", "--no-commit-id", "--name-only", "--no-renames", "-r", "HEAD"),
                         "renamed.md\n")
        self.assertIn(" D README.md", self.git("status", "--porcelain"))
        # When both paths are explicitly authorized, deletion can be delivered separately.
        proc = self.sync("README.md", "renamed.md")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.git("diff-tree", "--no-commit-id", "--name-only", "--no-renames", "-r", "HEAD"),
                         "README.md\n")

    def test_first_push_creates_branch_only_from_a_known_remote_tip(self):
        remote = self.remote()
        initial = self.git("rev-parse", "HEAD").strip()
        self.git("switch", "-c", "new-delivery")
        (self.repo_dir / "target.txt").write_text("task\n")
        proc = self.sync("target.txt", options=("--no-pr",))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[PUSHED] origin/new-delivery", proc.stdout)
        self.assertEqual(self.remote_head(remote, "refs/heads/new-delivery"),
                         self.git("rev-parse", "HEAD").strip())
        self.assertEqual(self.git("rev-parse", "HEAD^").strip(), initial)

    def test_first_push_refuses_unpublished_local_ancestors(self):
        remote = self.remote()
        initial = self.remote_head(remote)
        self.git("switch", "-c", "private-delivery")
        self.git("commit", "--allow-empty", "-m", "private unpublished commit")
        (self.repo_dir / "target.txt").write_text("task\n")
        head = self.git("rev-parse", "HEAD")
        before = (self.repo_dir / ".git/index").read_bytes()
        proc = self.sync("target.txt", options=())
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("remote branch tip", proc.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)
        self.assertEqual(self.remote_head(remote), initial)
        self.assertNotEqual(run_cmd(["git", "show-ref", "--verify", "refs/heads/private-delivery"], remote).returncode, 0)

    def test_failed_first_push_retries_from_known_remote_parent(self):
        remote = self.remote()
        self.git("switch", "-c", "new-delivery")
        hook = self.hook("exit 1", name="pre-receive", git_dir=remote)
        (self.repo_dir / "target.txt").write_text("task\n")
        proc = self.sync("target.txt", options=())
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("--retry-push", proc.stderr)
        commit = self.git("rev-parse", "HEAD").strip()
        subprocess.run(["trash", str(hook)], check=True)
        proc = self.sync("target.txt", options=("--retry-push", commit, "--no-pr"))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.remote_head(remote, "refs/heads/new-delivery"), commit)

    def test_post_commit_hook_cannot_push_an_extra_parent_with_the_same_tree(self):
        remote = self.remote()
        initial = self.git("rev-parse", "HEAD").strip()
        private = self.git("commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "private parent").strip()
        self.hook(f'commit=$(git commit-tree HEAD^{{tree}} -p HEAD^ -p {private} -m merged)\n'
                  'git update-ref HEAD "$commit"', name="post-commit")
        (self.repo_dir / "target.txt").write_text("task\n")
        proc = self.sync("target.txt", options=())
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("[LOCAL-COMMIT]", proc.stdout)
        self.assertIn("not pushed", proc.stderr)
        self.assertNotIn("[COMMITTED]", proc.stdout)
        self.assertEqual(self.remote_head(remote), initial)
        self.assertEqual(len(self.git("rev-list", "--parents", "-n", "1", "HEAD").split()), 3)
        self.assertEqual(self.git("show", "HEAD:target.txt"), "task\n")

    def test_explicit_rename_pair_retries_both_literal_paths(self):
        remote = self.remote()
        hook = self.hook("exit 1", name="pre-receive", git_dir=remote)
        self.git("config", "status.renames", "true")
        (self.repo_dir / "README.md").rename(self.repo_dir / "renamed.md")
        proc = self.sync("README.md", "renamed.md", options=())
        self.assertEqual(proc.returncode, 2, proc.stderr)
        commit = self.git("rev-parse", "HEAD").strip()
        self.assertEqual(self.git("diff-tree", "--no-commit-id", "--name-status", "--no-renames", "-r", "HEAD"),
                         "D\tREADME.md\nA\trenamed.md\n")
        subprocess.run(["trash", str(hook)], check=True)
        proc = self.sync("README.md", "renamed.md", options=("--retry-push", commit))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.remote_head(remote), commit)

    def test_preexisting_index_is_preserved_and_refused(self):
        for staged in ("README.md", "other.txt"):
            with self.subTest(staged=staged):
                (self.repo_dir / staged).write_text("staged content\n")
                self.git("add", staged)
                (self.repo_dir / "README.md").write_text("later content\n")
                before = (self.repo_dir / ".git/index").read_bytes()
                head = self.git("rev-parse", "HEAD")
                proc = self.sync("README.md")
                self.assertEqual(proc.returncode, 1, proc.stderr)
                self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)
                self.assertEqual(self.git("rev-parse", "HEAD"), head)
                self.git("reset", "--mixed", "HEAD")

    def test_invalid_second_path_leaves_index_and_head_unchanged(self):
        (self.repo_dir / "target.txt").write_text("task\n")
        (self.repo_dir / "folder").mkdir()
        (self.repo_dir / "folder/draft").write_text("draft\n")
        for invalid in ("folder", ":(glob)*", ".git/config", "missing", "", "../outside"):
            with self.subTest(invalid=invalid):
                before = (self.repo_dir / ".git/index").read_bytes()
                head = self.git("rev-parse", "HEAD")
                proc = self.sync("target.txt", invalid)
                self.assertEqual(proc.returncode, 1, proc.stderr)
                self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)
                self.assertEqual(self.git("rev-parse", "HEAD"), head)

    def test_literal_unicode_whitespace_and_deleted_paths(self):
        names = [" 空 格 .txt ", "line\nbreak.txt", "carriage\rreturn.txt", "quote\".txt", "[abc].txt", "--option.txt"]
        for name in names:
            (self.repo_dir / name).write_text("task\n")
        (self.repo_dir / "a.txt").write_text("private\n")
        self.git("rm", "README.md")
        self.git("reset", "HEAD", "README.md")
        proc = self.sync(*["./" + n for n in names], "README.md")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(set(self.git("show", "--pretty=format:", "--name-only", "-z", "HEAD").split("\0")[:-1]), set(names + ["README.md"]))
        self.assertEqual(self.git("status", "--porcelain"), "?? a.txt\n")

    def test_detached_head_and_clean_manifest_are_refused_before_mutation(self):
        (self.repo_dir / "target.txt").write_text("task\n")
        self.git("switch", "--detach")
        before = self.git("status", "--porcelain")
        proc = self.sync("target.txt")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("detached", proc.stderr)
        self.assertEqual(self.git("status", "--porcelain"), before)
        self.git("switch", "-")

        self.git("add", "target.txt")
        self.git("commit", "-m", "feat: target")
        before = (self.repo_dir / ".git/index").read_bytes()
        head = self.git("rev-parse", "HEAD")
        proc = self.sync("target.txt")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("[SKIPPED]", proc.stdout)
        self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)

    def test_push_retry_is_opt_in_and_rejects_unrelated_ahead_commit(self):
        remote = Path(self.temp_dir) / "remote.git"
        run_cmd(["git", "init", "--bare", str(remote)], self.temp_dir)
        self.git("remote", "add", "origin", str(remote))
        self.git("push", "-u", "origin", "HEAD")
        initial = self.git("rev-parse", "HEAD").strip()
        for name in ("first.txt", "second.txt"):
            (self.repo_dir / name).write_text(name + "\n")
            self.git("add", name)
            self.git("commit", "-m", "feat: " + name)
        ahead = self.git("rev-parse", "HEAD").strip()
        (self.repo_dir / "first.txt").write_text("new edit\n")
        proc = self.sync("first.txt", options=())
        self.assertEqual(proc.returncode, 1)
        self.assertIn("ahead", proc.stderr)
        self.assertEqual(run_cmd(["git", "rev-parse", "HEAD"], remote).stdout.strip(), initial)

        proc = self.sync("second.txt", options=("--retry-push", ahead))
        self.assertEqual(proc.returncode, 1)
        self.assertIn("parent", proc.stderr)
        self.assertEqual(run_cmd(["git", "rev-parse", "HEAD"], remote).stdout.strip(), initial)

        self.git("reset", "--mixed", initial)
        (self.repo_dir / "first.txt").write_text("first.txt\n")
        self.git("add", "first.txt")
        self.git("commit", "-m", "feat: first")
        single = self.git("rev-parse", "HEAD").strip()
        proc = self.sync("first.txt", options=("--retry-push", single))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[PUSHED]", proc.stdout)
        self.assertEqual(run_cmd(["git", "rev-parse", "HEAD"], remote).stdout.strip(), single)

    def test_push_failure_keeps_commit_and_clean_manifest_retries(self):
        remote = Path(self.temp_dir) / "remote.git"
        run_cmd(["git", "init", "--bare", str(remote)], self.temp_dir)
        self.git("remote", "add", "origin", str(remote))
        self.git("push", "-u", "origin", "HEAD")
        hook = remote / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        (self.repo_dir / "target.txt").write_text("task\n")
        proc = self.sync("target.txt", options=())
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--retry-push", proc.stderr)
        commit = self.git("rev-parse", "HEAD").strip()
        self.assertIn("[COMMITTED]", proc.stdout)
        self.assertEqual(self.git("status", "--porcelain"), "")

        subprocess.run(["trash", str(hook)], check=True)
        proc = self.sync("target.txt", options=("--retry-push", commit))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(run_cmd(["git", "rev-parse", "HEAD"], remote).stdout.strip(), commit)

    def test_message_file_and_empty_message_validation(self):
        (self.repo_dir / "target.txt").write_text("task\n")
        message = Path(self.temp_dir) / "message.txt"
        message.write_text("feat: from file\n\nDetails\n")
        proc = run_cmd([sys.executable, str(SYNC_SCRIPT), "--files", "target.txt",
                        "--message-file", str(message), "--no-push"], self.repo_dir)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.git("log", "-1", "--format=%s").strip(), "feat: from file")
        (self.repo_dir / "target.txt").write_text("next task\n")
        before = (self.repo_dir / ".git/index").read_bytes()
        proc = run_cmd([sys.executable, str(SYNC_SCRIPT), "--files", "target.txt",
                        "--message", " ", "--no-push"], self.repo_dir)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)

    def test_push_uses_explicit_upstream_despite_push_configuration(self):
        remote = Path(self.temp_dir) / "remote.git"
        run_cmd(["git", "init", "--bare", str(remote)], self.temp_dir)
        self.git("remote", "add", "origin", str(remote))
        self.git("push", "-u", "origin", "HEAD:refs/heads/delivery")
        run_cmd(["git", "symbolic-ref", "HEAD", "refs/heads/delivery"], remote)
        self.git("config", "git-task-sync.autoPr", "false")
        self.git("config", "push.default", "nothing")
        self.git("config", "remote.origin.push", "HEAD:refs/heads/unwanted")
        (self.repo_dir / "target.txt").write_text("task\n")
        proc = self.sync("target.txt", options=("--allow-primary", "--no-pr"))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[PUSHED] origin/delivery", proc.stdout)
        self.assertEqual(run_cmd(["git", "rev-parse", "refs/heads/delivery"], remote).stdout,
                         self.git("rev-parse", "HEAD"))
        self.assertNotEqual(run_cmd(["git", "show-ref", "--verify", "refs/heads/unwanted"], remote).returncode, 0)

    def test_symlink_parent_cannot_alias_another_manifest_path(self):
        (self.repo_dir / "real").mkdir()
        (self.repo_dir / "real/target.txt").write_text("task\n")
        (self.repo_dir / "alias").symlink_to("real", target_is_directory=True)
        before = (self.repo_dir / ".git/index").read_bytes()
        proc = self.sync("real/target.txt", "alias/target.txt")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)

    def test_missing_branch_on_empty_remote_refused_without_creating_commit(self):
        remote = Path(self.temp_dir) / "remote.git"
        run_cmd(["git", "init", "--bare", str(remote)], self.temp_dir)
        self.git("remote", "add", "origin", str(remote))
        (self.repo_dir / "target.txt").write_text("task\n")
        before = (self.repo_dir / ".git/index").read_bytes()
        proc = self.sync("target.txt", options=())
        self.assertEqual(proc.returncode, 1)
        self.assertIn("cannot determine push destination default branch", proc.stderr)
        self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)

    def test_retry_rejects_wrong_manifest_dirty_manifest_and_wrong_sha(self):
        self.git("switch", "-c", "task")
        (self.repo_dir / "target.txt").write_text("task\n")
        proc = self.sync("target.txt")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        commit = self.git("rev-parse", "HEAD").strip()
        for files, sha in ((["README.md"], commit), (["target.txt"], "HEAD")):
            proc = self.sync(*files, options=("--retry-push", sha))
            self.assertEqual(proc.returncode, 1, proc.stderr)
        (self.repo_dir / "target.txt").write_text("new task\n")
        before = (self.repo_dir / ".git/index").read_bytes()
        proc = self.sync("target.txt", options=("--retry-push", commit))
        self.assertEqual(proc.returncode, 1)
        self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)

    def test_intent_to_add_is_preexisting_staged_state(self):
        (self.repo_dir / "other.txt").write_text("draft\n")
        (self.repo_dir / "target.txt").write_text("task\n")
        self.git("add", "-N", "other.txt")
        before = (self.repo_dir / ".git/index").read_bytes()
        proc = self.sync("target.txt")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)

    def test_ignored_second_path_is_rejected_before_staging(self):
        (self.repo_dir / ".gitignore").write_text("secret.txt\n")
        (self.repo_dir / "secret.txt").write_text("private\n")
        (self.repo_dir / "target.txt").write_text("task\n")
        before = (self.repo_dir / ".git/index").read_bytes()
        proc = self.sync("target.txt", "secret.txt")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)

    def test_deleted_directory_and_normalized_magic_are_rejected(self):
        (self.repo_dir / "folder").mkdir()
        (self.repo_dir / "folder/file.txt").write_text("tracked\n")
        self.git("add", "folder/file.txt")
        self.git("commit", "-m", "feat: folder")
        subprocess.run(["trash", str(self.repo_dir / "folder")], check=True)
        (self.repo_dir / "target.txt").write_text("task\n")
        (self.repo_dir / ":(glob)*").write_text("magic filename\n")
        for invalid in ("folder", "./:(glob)*"):
            before = (self.repo_dir / ".git/index").read_bytes()
            proc = self.sync("target.txt", invalid)
            self.assertEqual(proc.returncode, 1, proc.stderr)
            self.assertEqual((self.repo_dir / ".git/index").read_bytes(), before)

    def test_exact_staging_commits_only_whitelisted_files(self):
        """目标文件被提交，未授权的无关脏文件保持完全未暂存"""
        target_file = self.repo_dir / "target.txt"
        target_file.write_text("target deliverable content\n")

        unrelated_draft = self.repo_dir / "draft.txt"
        unrelated_draft.write_text("private uncommitted draft\n")

        # Run sync tool with only target_file
        proc = run_cmd(
            [
                sys.executable,
                str(SYNC_SCRIPT),
                "--files",
                "target.txt",
                "--message",
                "feat: add target deliverable",
                "--no-push",
            ],
            cwd=self.repo_dir,
        )

        self.assertEqual(proc.returncode, 0, f"sync failed: {proc.stderr}")
        self.assertIn("[STAGED]", proc.stdout)
        self.assertIn("[COMMITTED]", proc.stdout)
        self.assertIn("target.txt", proc.stdout)

        # Verify git commit log only contains target.txt
        log_res = run_cmd(["git", "log", "-1", "--name-only", "--pretty=format:%s"], cwd=self.repo_dir)
        commit_subject, *files = log_res.stdout.strip().split("\n")
        self.assertEqual(commit_subject, "feat: add target deliverable")
        self.assertEqual(files, ["target.txt"])

        # Verify unrelated_draft is STILL untracked in git status
        status_res = run_cmd(["git", "status", "--porcelain"], cwd=self.repo_dir)
        self.assertIn("?? draft.txt", status_res.stdout)
        self.assertNotIn("target.txt", status_res.stdout)

    def test_dry_run_mode_does_not_mutate_git_index(self):
        """Dry-run 模式仅输出计划，零写入零暂存"""
        test_file = self.repo_dir / "test.md"
        test_file.write_text("content to be dry-run\n")

        proc = run_cmd(
            [
                sys.executable,
                str(SYNC_SCRIPT),
                "--files",
                "test.md",
                "--message",
                "docs: test dry run",
                "--dry-run",
            ],
            cwd=self.repo_dir,
        )

        self.assertEqual(proc.returncode, 0)
        self.assertIn("[DRY-RUN]", proc.stdout)
        self.assertIn("test.md", proc.stdout)

        # Status must still be completely untracked (not committed, not staged)
        status_res = run_cmd(["git", "status", "--porcelain"], cwd=self.repo_dir)
        self.assertIn("?? test.md", status_res.stdout)

    def test_empty_files_argument_fails_fast(self):
        """空文件参数必须失败，严禁回退到 git add ."""
        proc = run_cmd(
            [
                sys.executable,
                str(SYNC_SCRIPT),
                "--files",
                "--message",
                "chore: empty",
                "--no-push",
            ],
            cwd=self.repo_dir,
        )
        self.assertEqual(proc.returncode, 1)

    def test_clean_file_is_an_idempotent_noop(self):
        """已提交的清单重跑返回 0 且不产生新提交"""
        # README.md is already committed and clean
        proc = run_cmd(
            [
                sys.executable,
                str(SYNC_SCRIPT),
                "--files",
                "README.md",
                "--message",
                "chore: no changes",
                "--no-push",
            ],
            cwd=self.repo_dir,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertIn("[SKIPPED]", proc.stdout)
        self.assertIn("No changes detected", proc.stdout)

    def test_out_of_repo_path_traversal_rejected(self):
        """尝试同步仓库外部文件时直接拒绝"""
        outside_file = Path(self.temp_dir) / "outside.txt"
        outside_file.write_text("evil outside content\n")

        proc = run_cmd(
            [
                sys.executable,
                str(SYNC_SCRIPT),
                "--files",
                str(outside_file),
                "--message",
                "chore: outside",
                "--no-push",
            ],
            cwd=self.repo_dir,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("outside repository", (proc.stderr + proc.stdout).lower())

    def test_multiple_files_staged_atomically(self):
        """多文件传入时原子暂存与提交"""
        f1 = self.repo_dir / "f1.txt"
        f2 = self.repo_dir / "f2.txt"
        dirty = self.repo_dir / "dirty.txt"
        f1.write_text("1\n")
        f2.write_text("2\n")
        dirty.write_text("dirty\n")

        proc = run_cmd(
            [
                sys.executable,
                str(SYNC_SCRIPT),
                "--files",
                "f1.txt",
                "f2.txt",
                "--message",
                "feat: multi files",
                "--no-push",
            ],
            cwd=self.repo_dir,
        )
        self.assertEqual(proc.returncode, 0)
        log_res = run_cmd(["git", "log", "-1", "--name-only", "--pretty=format:%s"], cwd=self.repo_dir)
        lines = log_res.stdout.strip().split("\n")
        self.assertIn("f1.txt", lines[1:])
        self.assertIn("f2.txt", lines[1:])
        self.assertNotIn("dirty.txt", lines[1:])

        status_res = run_cmd(["git", "status", "--porcelain"], cwd=self.repo_dir)
        self.assertIn("?? dirty.txt", status_res.stdout)

    def test_subdirectory_execution_resolves_repo_root(self):
        """在子目录中运行时，相对路径与仓库根目录正确对齐"""
        subdir = self.repo_dir / "sub" / "dir"
        subdir.mkdir(parents=True)
        subfile = subdir / "nested.txt"
        subfile.write_text("nested\n")

        proc = run_cmd(
            [
                sys.executable,
                str(SYNC_SCRIPT),
                "--files",
                "nested.txt",
                "--message",
                "feat: nested file",
                "--no-push",
            ],
            cwd=subdir,
        )
        self.assertEqual(proc.returncode, 0)
        log_res = run_cmd(["git", "log", "-1", "--name-only", "--pretty=format:%s"], cwd=self.repo_dir)
        self.assertIn("sub/dir/nested.txt", log_res.stdout)

    def test_push_to_remote_upstream(self):
        """配置有效远端时正常执行推送"""
        bare_dir = Path(self.temp_dir) / "remote.git"
        run_cmd(["git", "init", "--bare", str(bare_dir)], cwd=self.temp_dir)

        run_cmd(["git", "remote", "add", "origin", str(bare_dir)], cwd=self.repo_dir)
        run_cmd(["git", "push", "-u", "origin", "HEAD"], cwd=self.repo_dir)

        new_file = self.repo_dir / "pushed.txt"
        new_file.write_text("push me\n")

        proc = run_cmd(
            [
                sys.executable,
                str(SYNC_SCRIPT),
                "--files",
                "pushed.txt",
                "--message",
                "feat: test push",
            ],
            cwd=self.repo_dir,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertIn("[PUSHED]", proc.stdout)

    def current_branch(self):
        return run_cmd(["git", "branch", "--show-current"], self.repo_dir).stdout.strip()

    def test_push_updates_local_tracking_ref_and_status_is_current(self):
        """推送成功后本地 remote-tracking ref 必须等于推送的提交，status 不再谎报 ahead"""
        self.remote()
        self.git("push", "-u", "origin", "HEAD")
        branch = self.current_branch()
        (self.repo_dir / "fresh.txt").write_text("push me\n")
        proc = self.sync("fresh.txt", options=())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn(f"[PUSHED] origin/{branch}", proc.stdout)
        pushed = run_cmd(["git", "rev-parse", "HEAD"], self.repo_dir).stdout.strip()
        local = run_cmd(["git", "rev-parse", f"refs/remotes/origin/{branch}"], self.repo_dir).stdout.strip()
        self.assertEqual(local, pushed)
        status = run_cmd(["git", "status", "-sb"], self.repo_dir).stdout
        self.assertNotIn("ahead", status)

    def test_push_flags_when_target_branch_differs_from_current_branch(self):
        """upstream 指向其它分支时，PUSHED 行必须显式标注偏移方向"""
        bare = Path(self.temp_dir) / "remote.git"
        run_cmd(["git", "init", "--bare", str(bare)], cwd=self.temp_dir)
        self.git("remote", "add", "origin", str(bare))
        self.git("push", "origin", "HEAD:refs/heads/main")
        self.git("branch", "--set-upstream-to=origin/main")
        self.git("checkout", "-b", "docs/delivery")
        self.git("branch", "--set-upstream-to=origin/main")
        (self.repo_dir / "fresh.txt").write_text("push me\n")
        proc = self.sync("fresh.txt", options=("--allow-primary", "--no-pr"))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[PUSHED] origin/main (current branch docs/delivery -> pushed to main)", proc.stdout)

    def test_push_silent_when_target_branch_matches_current_branch(self):
        """同名分支推送输出保持原样，无偏移标注"""
        self.remote()
        self.git("push", "-u", "origin", "HEAD")
        branch = self.current_branch()
        (self.repo_dir / "fresh.txt").write_text("push me\n")
        proc = self.sync("fresh.txt", options=())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn(f"[PUSHED] origin/{branch}\n", proc.stdout)
        self.assertNotIn("->", proc.stdout.split("[PUSHED]")[1].split("\n")[0])

    def test_failed_tracking_ref_update_never_masks_a_successful_push(self):
        """tracking ref 更新失败不能把已成功的推送报成失败"""
        bare = Path(self.temp_dir) / "remote.git"
        run_cmd(["git", "init", "--bare", str(bare)], cwd=self.temp_dir)
        self.git("remote", "add", "origin", str(bare))
        self.git("push", "origin", "HEAD:refs/heads/main")
        branch = self.current_branch()
        # 用一个残留的 lock 文件让 update-ref 必然失败
        lock = self.repo_dir / ".git" / "refs" / "remotes" / "origin" / f"{branch}.lock"
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text("stale\n")
        (self.repo_dir / "fresh.txt").write_text("push me\n")
        proc = self.sync("fresh.txt", options=())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn(f"[PUSHED] origin/{branch}", proc.stdout)
        self.assertIn("remote-tracking ref was not updated", proc.stdout)
        remote_tip = run_cmd(["git", "rev-parse", "HEAD"], bare).stdout.strip()
        self.assertEqual(remote_tip, run_cmd(["git", "rev-parse", "HEAD"], self.repo_dir).stdout.strip())

    def test_tracking_ref_update_never_dereferences_a_symref_onto_a_local_branch(self):
        """symref 形式的 remote-tracking ref 不得让写入落到本地分支上"""
        bare = Path(self.temp_dir) / "remote.git"
        run_cmd(["git", "init", "--bare", str(bare)], cwd=self.temp_dir)
        self.git("remote", "add", "origin", str(bare))
        self.git("push", "origin", "HEAD:refs/heads/main")
        branch = self.current_branch()
        # 未推送的本地工作放在 refs/heads/other 上，必须不被 tracking ref 写入连带改写
        self.git("checkout", "-b", "other")
        (self.repo_dir / "other.md").write_text("unpushed work\n")
        self.git("add", "other.md")
        self.git("commit", "-m", "chore: local only")
        unpushed = run_cmd(["git", "rev-parse", "refs/heads/other"], self.repo_dir).stdout.strip()
        self.git("checkout", branch)
        self.git("symbolic-ref", f"refs/remotes/origin/{branch}", "refs/heads/other")
        (self.repo_dir / "fresh.txt").write_text("push me\n")
        proc = self.sync("fresh.txt", options=())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.git("rev-parse", "refs/heads/other").strip(), unpushed)

    def decide(self, *files):
        return run_cmd([sys.executable, str(SYNC_SCRIPT), "--decide", "--files", *files],
                       self.repo_dir)

    def test_decide_direct_when_manifest_is_only_change(self):
        (self.repo_dir / "only.md").write_text("x\n")
        proc = self.decide("only.md")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[DECIDE] direct", proc.stdout)

    def test_decide_worktree_when_unrelated_changes_exist(self):
        (self.repo_dir / "only.md").write_text("x\n")
        (self.repo_dir / "other.md").write_text("y\n")
        proc = self.decide("only.md")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[DECIDE] worktree", proc.stdout)
        self.assertIn("1 unrelated change", proc.stdout)

    def test_decide_noop_for_clean_manifest(self):
        proc = self.decide("README.md")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("no pending changes", proc.stdout)

    def test_decide_worktree_when_index_already_staged(self):
        (self.repo_dir / "staged.md").write_text("s\n")
        self.git("add", "staged.md")
        (self.repo_dir / "only.md").write_text("x\n")
        proc = self.decide("only.md")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[DECIDE] worktree", proc.stdout)
        self.assertIn("staged changes", proc.stdout)

    def noise(self, *prefixes):
        for prefix in prefixes:
            self.git("config", "--add", "git-task-sync.noisePath", prefix)

    def test_decide_direct_when_noise_path_hides_unrelated_tracked_change(self):
        self.noise(".obsidian")
        (self.repo_dir / ".obsidian").mkdir()
        (self.repo_dir / ".obsidian" / "app.json").write_text("{}\n")
        self.git("add", ".obsidian/app.json")
        self.git("commit", "-m", "chore: obsidian")
        (self.repo_dir / ".obsidian" / "app.json").write_text("{\"a\":1}\n")
        (self.repo_dir / "only.md").write_text("x\n")
        proc = self.decide("only.md")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[DECIDE] direct", proc.stdout)
        self.assertIn("ignored 1 noise change", proc.stdout)
        self.assertIn(".obsidian/app.json", proc.stdout)

    def test_decide_worktree_without_noise_config_keeps_tracked_change_visible(self):
        (self.repo_dir / ".obsidian").mkdir()
        (self.repo_dir / ".obsidian" / "app.json").write_text("{}\n")
        self.git("add", ".obsidian/app.json")
        self.git("commit", "-m", "chore: obsidian")
        (self.repo_dir / ".obsidian" / "app.json").write_text("{\"a\":1}\n")
        (self.repo_dir / "only.md").write_text("x\n")
        proc = self.decide("only.md")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[DECIDE] worktree", proc.stdout)

    def test_decide_noise_covers_untracked_files_in_noisy_directories(self):
        self.noise(".obsidian")
        (self.repo_dir / ".obsidian").mkdir()
        (self.repo_dir / ".obsidian" / "workspace.json").write_text("{}\n")
        (self.repo_dir / "only.md").write_text("x\n")
        proc = self.decide("only.md")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[DECIDE] direct", proc.stdout)

    def test_decide_noise_prefix_respects_directory_boundaries(self):
        self.noise(".obsidian")
        (self.repo_dir / ".obsidian-backup").mkdir()
        (self.repo_dir / ".obsidian-backup" / "app.json").write_text("{}\n")
        (self.repo_dir / "only.md").write_text("x\n")
        proc = self.decide("only.md")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[DECIDE] worktree", proc.stdout)

    def test_decide_noise_prefix_tolerates_trailing_slash_and_dot_prefix(self):
        self.noise("./.obsidian/")
        (self.repo_dir / ".obsidian").mkdir()
        (self.repo_dir / ".obsidian" / "workspace.json").write_text("{}\n")
        (self.repo_dir / "only.md").write_text("x\n")
        proc = self.decide("only.md")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[DECIDE] direct", proc.stdout)

    def test_decide_names_each_tracked_manifest_file_but_not_new_files(self):
        (self.repo_dir / "page.md").write_text("old\n")
        self.git("add", "page.md")
        self.git("commit", "-m", "chore: page")
        (self.repo_dir / "page.md").write_text("new\n")
        (self.repo_dir / "fresh.md").write_text("fresh\n")
        proc = self.decide("page.md", "fresh.md")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("review `git diff` for page.md", proc.stdout)
        self.assertNotIn("review `git diff` for fresh.md", proc.stdout)

    def test_decide_noise_path_outside_repo_never_crashes(self):
        """越界的 noisePath 不得让只读判定崩溃"""
        for value in ("/etc", "../outside", "/.obsidian"):
            with self.subTest(value=value):
                run_cmd(["git", "config", "--unset-all", "git-task-sync.noisePath"], self.repo_dir)
                self.git("config", "--add", "git-task-sync.noisePath", value)
                (self.repo_dir / "only.md").write_text("x\n")
                proc = self.decide("only.md")
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertNotIn("Traceback", proc.stderr)

    def test_decide_leading_slash_noise_path_is_repo_relative(self):
        """前导斜杠按仓库相对路径处理，不当作绝对路径"""
        self.noise("/.obsidian")
        (self.repo_dir / ".obsidian").mkdir()
        (self.repo_dir / ".obsidian" / "workspace.json").write_text("{}\n")
        (self.repo_dir / "only.md").write_text("x\n")
        proc = self.decide("only.md")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[DECIDE] direct", proc.stdout)

    def test_decide_noise_path_matches_the_configured_symlink_name(self):
        """symlink 目录按配置名匹配，不跟随链接解析到目标名"""
        self.noise("link_dir")
        (self.repo_dir / "real_dir").mkdir()
        (self.repo_dir / "link_dir").symlink_to("real_dir", target_is_directory=True)
        (self.repo_dir / "only.md").write_text("x\n")
        proc = self.decide("only.md")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        # 配置名 link_dir 被匹配到；解析后的目标名 real_dir 不得被当作噪声
        self.assertIn("ignored 1 noise change(s): link_dir", proc.stdout)
        self.assertNotIn("real_dir", proc.stdout)

    def test_decide_supports_multiple_noise_paths(self):
        self.noise(".obsidian", ".vscode")
        (self.repo_dir / ".obsidian").mkdir()
        (self.repo_dir / ".vscode").mkdir()
        (self.repo_dir / ".obsidian" / "a.json").write_text("{}\n")
        (self.repo_dir / ".vscode" / "b.json").write_text("{}\n")
        (self.repo_dir / "only.md").write_text("x\n")
        proc = self.decide("only.md")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[DECIDE] direct", proc.stdout)
        self.assertIn("ignored 2 noise change(s)", proc.stdout)

    def test_decide_reports_ignored_noise_also_on_the_worktree_route(self):
        self.noise(".obsidian")
        (self.repo_dir / ".obsidian").mkdir()
        (self.repo_dir / ".obsidian" / "app.json").write_text("{}\n")
        (self.repo_dir / "other.md").write_text("y\n")
        (self.repo_dir / "only.md").write_text("x\n")
        proc = self.decide("only.md")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[DECIDE] worktree", proc.stdout)
        self.assertIn("ignored 1 noise change(s)", proc.stdout)
        self.assertIn(".obsidian/app.json", proc.stdout)

    def test_decide_names_every_tracked_manifest_file(self):
        for name in ("page.md", "note.md"):
            (self.repo_dir / name).write_text("old\n")
        self.git("add", "page.md", "note.md")
        self.git("commit", "-m", "chore: pages")
        for name in ("page.md", "note.md"):
            (self.repo_dir / name).write_text("new\n")
        proc = self.decide("page.md", "note.md")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("review `git diff` for page.md", proc.stdout)
        self.assertIn("review `git diff` for note.md", proc.stdout)

    def test_decide_rejects_path_outside_repository(self):
        proc = self.decide("../outside.md")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("outside repository", proc.stderr)

    def test_decide_never_mutates_index_or_remote(self):
        (self.repo_dir / "only.md").write_text("x\n")
        remote = self.remote()
        before = run_cmd(["git", "rev-parse", "HEAD"], self.repo_dir).stdout
        proc = self.decide("only.md")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(run_cmd(["git", "rev-parse", "HEAD"], self.repo_dir).stdout, before)
        status = run_cmd(["git", "status", "--porcelain"], self.repo_dir).stdout
        self.assertIn("?? only.md", status)
        self.assertEqual(run_cmd(["git", "rev-parse", "HEAD"], Path(remote)).stdout, before)


    def test_pr_skipped_for_primary_branch(self):
        self.remote()
        (self.repo_dir / "file.txt").write_text("content\n")
        proc = self.sync("file.txt", options=())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("PR skipped for primary branch", proc.stdout)

    def test_explicit_pr_refused_for_primary_branch(self):
        self.remote()
        (self.repo_dir / "file.txt").write_text("content\n")
        proc = self.sync("file.txt", options=("--pr",))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("protected destination", proc.stderr)

    def test_pr_created_when_gh_succeeds(self):
        remote = self.remote()
        self.git("checkout", "-b", "feat/feature")
        env = self.github_transport(remote, "if [ \"$2\" = list ]; then echo '[]'; else echo https://github.com/actual/delivery/pull/99; fi")
        (self.repo_dir / "file.txt").write_text("content\n")
        proc = self.sync("file.txt", options=("--pr",), env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[PR] https://github.com/actual/delivery/pull/99", proc.stdout)

    def test_pr_reports_existing_when_already_open(self):
        remote = self.remote()
        self.git("checkout", "-b", "feat/feature")
        env = self.github_transport(remote, "echo '[{\"url\":\"https://github.com/actual/delivery/pull/5\",\"headRepository\":{\"nameWithOwner\":\"actual/delivery\"}}]'")
        (self.repo_dir / "file.txt").write_text("content\n")
        proc = self.sync("file.txt", options=("--pr",), env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[PR-EXISTS] https://github.com/actual/delivery/pull/5", proc.stdout)

    def test_auto_pr_default_triggers_pr(self):
        remote = self.remote()
        self.git("checkout", "-b", "feat/feature")
        env = self.github_transport(remote, "if [ \"$2\" = list ]; then echo '[]'; else echo https://github.com/actual/delivery/pull/101; fi")
        (self.repo_dir / "file.txt").write_text("content\n")
        proc = self.sync("file.txt", options=(), env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[PR] https://github.com/actual/delivery/pull/101", proc.stdout)

    def test_no_pr_config_disables_automatic_pr(self):
        self.remote()
        self.git("checkout", "-b", "feat/feature")
        self.git("config", "git-task-sync.autoPr", "false")
        (self.repo_dir / "file.txt").write_text("content\n")
        proc = self.sync("file.txt", options=())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[PUSHED]", proc.stdout)
        self.assertNotIn("[PR]", proc.stdout)


if __name__ == "__main__":
    unittest.main()
