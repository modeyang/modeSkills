#!/usr/bin/env python3
"""Black-box tests: no network or live GitLab access."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / "scripts/setup.sh"


class SetupTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.repo = self.base / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "feature/test", str(self.repo)], check=True)
        subprocess.run(["git", "remote", "add", "origin", "https://user:secret@git.example/group/sub/project.git"], cwd=self.repo, check=True)
        bin_dir = self.base / "bin"
        bin_dir.mkdir()
        fake = bin_dir / "glab"
        fake.write_text('''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["CALLS"], "a") as f: f.write(json.dumps(args) + "\\n")
if args == ["--version"]: print("glab test")
elif args[:2] == ["auth", "status"]: sys.exit(int(os.getenv("AUTH_FAIL", "0")))
elif "/labels" in " ".join(args) and "POST" not in args:
    if os.getenv("QUERY_FAIL"): sys.exit(1)
    print(json.dumps([{"name": "needs-triage"}]))
elif "POST" in args:
    if "name=ready-for-agent" in args and os.getenv("CREATE_FAIL"): sys.exit(1)
    print("{}")
else: print(json.dumps({"default_branch": "stable"}))
''')
        fake.chmod(0o755)
        self.env = dict(os.environ, PATH=str(bin_dir) + os.pathsep + os.environ['PATH'], CALLS=str(self.base / 'calls'))

    def setup_run(self, *args, **env):
        return subprocess.run(['bash', str(SETUP), *args], cwd=self.repo, env=dict(self.env, **env), capture_output=True, text=True)

    def calls(self):
        return [json.loads(line) for line in (self.base / 'calls').read_text().splitlines()]

    def test_online_target_and_idempotence(self):
        result = self.setup_run()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('secret', result.stdout + result.stderr)
        self.assertIn('origin/stable', (self.repo / 'docs/agents/gitlab-workflow.md').read_text())
        calls = self.calls()
        self.assertIn(['auth', 'status', '--hostname', 'git.example'], calls)
        api = [c for c in calls if c[0] == 'api']
        self.assertTrue(all(c[1:3] == ['--hostname', 'git.example'] and 'projects/group%2Fsub%2Fproject' in c[3] for c in api))
        self.assertFalse(any('name=needs-triage' in c for c in api))
        before = (self.repo / 'AGENTS.md').read_text()
        self.assertEqual(self.setup_run('--skip-labels', '--skip-auth-check', '--default-branch', 'stable').returncode, 0)
        self.assertEqual(before, (self.repo / 'AGENTS.md').read_text())

    def test_changelog_created_and_existing_content_preserved(self):
        changelog = self.repo / 'CHANGELOG.md'
        args = ('--skip-labels', '--skip-auth-check', '--default-branch', 'stable')
        result = self.setup_run(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(changelog.read_text(),
                         '# 项目变更记录\n\n记录需求、实现、验证状态、限制及 Issue/PR 链接。\n')
        self.assertFalse((self.repo / 'CHANGELOGS.md').exists())
        changelog.write_text('# 项目变更记录\n\nexisting entry\n')
        result = self.setup_run(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(changelog.read_text(), '# 项目变更记录\n\nexisting entry\n')

    def test_legacy_changelogs_is_preserved_and_reported(self):
        legacy = self.repo / 'CHANGELOGS.md'
        legacy.write_text('# CHANGELOGS\n\nlegacy entry\n')
        result = self.setup_run('--skip-labels', '--skip-auth-check', '--default-branch', 'stable')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(legacy.read_text(), '# CHANGELOGS\n\nlegacy entry\n')
        self.assertIn('Preserved legacy CHANGELOGS.md', result.stdout)
        self.assertTrue((self.repo / 'CHANGELOG.md').is_file())

    def test_changelog_unsafe_destinations_fail_before_writes(self):
        changelog = self.repo / 'CHANGELOG.md'
        outside = self.base / 'outside.md'
        outside.write_text('keep me\n')
        for kind in ('symlink', 'directory'):
            with self.subTest(kind=kind):
                if kind == 'symlink':
                    changelog.symlink_to(outside)
                else:
                    changelog.mkdir()
                result = self.setup_run('--skip-labels', '--skip-auth-check', '--default-branch', 'stable')
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('Symlink' if kind == 'symlink' else 'not a regular file', result.stderr)
                self.assertEqual(outside.read_text(), 'keep me\n')
                self.assertFalse((self.repo / 'docs').exists())
                if kind == 'symlink':
                    changelog.unlink()
                else:
                    changelog.rmdir()

    def test_legacy_changelogs_unsafe_destinations_fail_before_writes(self):
        legacy = self.repo / 'CHANGELOGS.md'
        outside = self.base / 'outside-legacy.md'
        outside.write_text('keep me too\n')
        legacy.symlink_to(outside)
        result = self.setup_run('--skip-labels', '--skip-auth-check', '--default-branch', 'stable')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Symlink', result.stderr)
        self.assertEqual(outside.read_text(), 'keep me too\n')
        self.assertFalse((self.repo / 'docs').exists())
        self.assertFalse((self.repo / 'CHANGELOG.md').exists())

    def test_existing_docs_glossary_map_and_steering(self):
        (self.repo / 'docs/agents').mkdir(parents=True)
        doc = self.repo / 'docs/agents/domain.md'
        doc.write_text('custom\n')
        (self.repo / 'GLOSSARY-MAP.md').write_text('map\n')
        (self.repo / 'AGENTS.md').write_text('# Rules\n\n## Agent skills\n\ncustom rules\n')
        result = self.setup_run('--skip-labels', '--skip-auth-check', '--default-branch', 'stable')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(doc.read_text(), 'custom\n')
        self.assertFalse((self.repo / 'GLOSSARY.md').exists())
        text = (self.repo / 'AGENTS.md').read_text()
        self.assertIn('custom rules', text)
        self.assertIn('docs/agents/gitlab-workflow.md', text)

    def test_symlink_escape_rejected_before_writes(self):
        outside = self.base / 'outside'
        outside.mkdir()
        (self.repo / 'docs').symlink_to(outside, target_is_directory=True)
        result = self.setup_run('--skip-labels', '--skip-auth-check', '--default-branch', 'stable')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Symlink', result.stderr)
        self.assertEqual(list(outside.iterdir()), [])

    def test_auth_failure_never_falls_back(self):
        result = self.setup_run(AUTH_FAIL='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual([c for c in self.calls() if c[0] == 'auth'], [['auth', 'status', '--hostname', 'git.example']])
        self.assertFalse(any(c[0] == 'api' for c in self.calls()))

    def test_partial_failure_and_query_failure(self):
        result = self.setup_run(CREATE_FAIL='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('created before failure: needs-info', result.stderr)
        self.assertFalse((self.repo / 'docs').exists())
        result = self.setup_run(QUERY_FAIL='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('no labels created', result.stderr)

    def test_no_default_branch_does_not_use_current(self):
        result = self.setup_run('--skip-labels', '--skip-auth-check')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('--default-branch', result.stderr)
        self.assertFalse((self.repo / 'docs').exists())

    def test_invalid_remote_does_not_expose_credentials(self):
        subprocess.run(['git', 'remote', 'set-url', 'origin', 'bad://user:secret@host/repo'], cwd=self.repo, check=True)
        result = self.setup_run('--skip-labels', '--skip-auth-check', '--default-branch', 'main')
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('secret', result.stderr + result.stdout)


if __name__ == '__main__':
    unittest.main()
