"""화면 길라잡이 (guide.js) and the menus it walks through."""
import re
import unittest

from test_staff import REPO

WEB = REPO / 'app/web'


def read(name):
    return (WEB / name).read_text(encoding='utf-8')


class Guide(unittest.TestCase):
    def test_every_place_it_points_at_exists(self):
        """A renamed id must not leave a guide that skips steps in silence."""
        js = read('guide.js')
        everything = ''.join(p.read_text(encoding='utf-8') for p in WEB.glob('*.js') if p.name != 'guide.js') + read('index.html')
        targets = re.findall(r"at: \[(.*?)\]", js, re.S)
        self.assertGreater(len(targets), 15)
        for t in targets:
            for sel in re.findall(r"'([^']+)'|\"([^\"]+)\"", t):
                for i in re.findall(r'#([A-Za-z][\w-]*)', sel[0] or sel[1]):
                    self.assertRegex(everything, rf"""id=["'`]?{i}\b|id: ?'{i}'|['"`]{i}['"`]""", i)

    def test_served_packaged_and_offered_per_role(self):
        self.assertIn("'guide.js'", (REPO / 'build/build.ps1').read_text(encoding='utf-8'))
        self.assertIn('/guide.js', (REPO / 'app/server/server.py').read_text(encoding='utf-8'))
        html = read('index.html')
        self.assertGreater(html.index('guide.js'), html.index('home.js'))
        js = read('guide.js')
        for role in ('guest', 'staff', 'admin'):
            self.assertRegex(js, rf'\b{role}\b')
        self.assertIn('data-guide', read('home.js'))


class Menus(unittest.TestCase):
    def test_no_school_specific_monitor_names(self):
        self.assertIn('list="monitors"', read('index.html'))

    def test_cctv_list_has_its_own_address(self):
        self.assertIn('#cctv', read('home.js'))


if __name__ == '__main__':
    unittest.main()
