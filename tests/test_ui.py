"""화면 규약(docs/UI-GUIDE.md): ui.css writes spacing, type size and radius through its variables only."""
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WEB = REPO / 'app' / 'web'
TOKENS = re.compile(r'^(padding|margin|gap|row-gap|column-gap|font-size|border-radius)(-[a-z-]+)?$')


class UiRules(unittest.TestCase):
    def test_spacing_type_and_radius_use_tokens(self):
        css = re.sub(r'/\*.*?\*/', '', (WEB / 'ui.css').read_text(encoding='utf-8'), flags=re.S)
        bad = []
        for prop, value in re.findall(r'([a-z-]+)\s*:\s*([^;{}]+)', css):
            if TOKENS.match(prop):
                bad += [f'{prop}: {value}' for n in re.findall(r'(?<![\w-])(\d+(?:\.\d+)?)(?:px|rem|em)', value) if float(n) > 2]
        self.assertEqual(bad, [])

    def test_every_token_used_is_defined(self):
        css = (WEB / 'ui.css').read_text(encoding='utf-8')
        self.assertEqual(set(re.findall(r'var\((--[\w-]+)', css)) - set(re.findall(r'(--[\w-]+)\s*:', css)), set())

    def test_new_files_are_served_and_smoke_tested(self):
        server = (REPO / 'app/server/server.py').read_text(encoding='utf-8')
        build = (REPO / 'build/build.ps1').read_text(encoding='ascii')
        for src in re.findall(r'(?:src|href)="([\w.-]+\.(?:js|css))', (WEB / 'index.html').read_text(encoding='utf-8')):
            self.assertIn(src, server)
            self.assertIn(f"'{src}'", build)

    def test_map3d_is_wired_into_the_map_page(self):
        index = (WEB / 'index.html').read_text(encoding='utf-8')
        app = (WEB / 'app.js').read_text(encoding='utf-8')
        for needle in ('id="view3d"', 'id="stage3d"', 'id="gl3d"', 'src="map3d.js'):
            self.assertIn(needle, index)
        self.assertIn('Map3D.open()', app)
        self.assertIn('Map3D.close()', app)

    def test_both_copies_of_the_manual_match(self):
        self.assertEqual((REPO / 'docs/manual.html').read_text(encoding='utf-8'), (REPO / 'app/launchers/MANUAL-KO.html').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
