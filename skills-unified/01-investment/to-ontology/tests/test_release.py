import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ReleasePackageTest(unittest.TestCase):
    def test_acceptance_script_passes(self):
        result = subprocess.run([sys.executable, str(ROOT / 'scripts/acceptance.py')],
                                cwd=ROOT, text=True, capture_output=True, timeout=300)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('0 failure(s)', result.stdout)
        self.assertNotIn('FAIL', result.stdout)

    def test_skill_description_and_links(self):
        text = (ROOT / 'SKILL.md').read_text(encoding='utf-8')
        _, frontmatter, body = text.split('---\n', 2)
        description = next(line for line in frontmatter.splitlines() if line.startswith('description:'))
        self.assertTrue(description.split(':', 1)[1].strip().startswith('产业链本体图谱'))
        for branch in ('构建', '扩展', '审核', '可视化'):
            self.assertIn(branch, body)
        self.assertIn('何时不用', body)
        for heading in ('何时使用', '何时不用', '十步', '参考'):
            self.assertIn(heading, body)

    def test_relative_links_in_docs_exist(self):
        for name in ('SKILL.md', 'README.md'):
            text = (ROOT / name).read_text(encoding='utf-8')
            for target in re.findall(r'\]\(([^)#]+\.md)\)', text):
                self.assertTrue((ROOT / target).is_file(), f'{name} links missing {target}')


if __name__ == '__main__':
    unittest.main()
