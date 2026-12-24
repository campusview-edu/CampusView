"""Design kit: every sample school keeps the same room count in input, 2D and 3D."""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[1] / 'design-kit'
NODE = shutil.which('node')


def node_version():
    if not NODE:
        return (0, 0)
    m = re.match(r'v(\d+)\.(\d+)', subprocess.run([NODE, '-v'], capture_output=True, text=True).stdout)
    return (int(m[1]), int(m[2])) if m else (0, 0)


@unittest.skipUnless(node_version() >= (22, 15), 'Node 22.15+ required')
class DesignKitTest(unittest.TestCase):
    def run_tool(self, *args):
        r = subprocess.run([NODE, *map(str, args)], capture_output=True, text=True, encoding='utf-8', timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def test_sample_counts_match(self):
        out = self.run_tool(KIT / 'tools/check.mjs')
        for n in (40, 24, 16, 7):
            self.assertIn(f'입력 {n} · 도면 {n} · 3D {n}실', out)

    def test_campusview_backup_opens_as_is(self):
        # 8 floors, basements, two touching blocks (L-shape), bridge, duplicate and long names
        out = self.run_tool(KIT / 'tools/check.mjs', KIT / 'schools/campus-export.json')
        self.assertIn('입력 10 · 도면 10 · 3D 10실', out)
        self.assertNotIn('겹쳐', out)
        self.assertNotIn('빠집니다', out)

    def test_presets_match_repository_samples(self):
        self.run_tool(KIT / 'tools/sync-presets.mjs', '--check')

    def test_prompt_example_passes(self):
        out = self.run_tool(KIT / 'tools/check.mjs', KIT / 'PROMPT.md')
        self.assertIn('입력 14 · 도면 14 · 3D 14실', out)
        self.assertNotIn('보정', out)

    def test_broken_input_survives(self):
        self.run_tool(KIT / 'tools/check.mjs', '--fuzz', 60)


if __name__ == '__main__':
    unittest.main()
