"""홈 정리: everyone keeps their own home, only names are stored, and the web and server agree on the parts."""
import re
import sqlite3
import unittest
from pathlib import Path

from test_swaps import SwapBase

WEB = Path(__file__).resolve().parents[1] / 'app' / 'web'
HOME = {'order': ['collect', 'deadlines'], 'hidden': ['events'], 'links': ['fault', 'booking']}


class Homes(SwapBase):
    def setUp(self):
        super().setUp()
        db = sqlite3.connect(self.db_path)
        db.execute('DELETE FROM hm_prefs')
        db.commit()
        db.close()

    def test_each_login_keeps_its_own(self):
        one, two, boss = self.teacher('T004'), self.teacher('T005'), self.admin()
        self.assertIsNone(one.get('/api/home')[1]['home'])
        self.assertEqual(one.post('/api/home', {'home': HOME}), (200, {'home': HOME}))
        elsewhere = self.staff_login('T004', 'swap-password-T004')[0]
        self.assertEqual(elsewhere.get('/api/home')[1]['home'], HOME, 'another PC')
        self.assertIsNone(two.get('/api/home')[1]['home'])
        self.assertIsNone(boss.get('/api/home')[1]['home'])
        self.assertEqual(boss.post('/api/home', {'home': {**HOME, 'links': []}})[0], 200)
        self.assertEqual(one.get('/api/home')[1]['home'], HOME)
        self.assertEqual(one.post('/api/home', {'home': None}), (200, {'home': None}))
        self.assertIsNone(one.get('/api/home')[1]['home'])
        self.assertEqual(boss.get('/api/home')[1]['home']['links'], [])

    def test_only_short_lists_of_names(self):
        t = self.teacher('T004')
        for bad in ({**HOME, 'order': 'x'}, {**HOME, 'hidden': ['<b>']}, {**HOME, 'links': ['a' * 21]}, {**HOME, 'links': ['fault', 'fault']}, {'order': []}, [], 'x',
                    {**HOME, 'links': [c * 2 for c in 'abcdefghi']}, {**HOME, 'order': [1]}):
            self.assertEqual(t.post('/api/home', {'home': bad})[0], 400, bad)
        self.assertIsNone(t.get('/api/home')[1]['home'])

    def test_signed_in_only(self):
        guest = self.client()
        self.assertEqual((guest.get('/api/home')[1]['signedIn'], guest.post('/api/home', {'home': HOME})[0]), (False, 401))
        t = self.teacher('T004')
        self.assertEqual(t.post('/api/home', {'home': HOME}, csrf='wrong')[0], 403)

    def test_the_web_uses_names_the_server_takes(self):
        parts = re.findall(r"^    \['(\w+)', '(\w+)'", (WEB / 'homeset.js').read_text(encoding='utf-8'), re.M)
        home = (WEB / 'home.js').read_text(encoding='utf-8')
        links = re.findall(r"\{ k: '([a-z]+)'|nav\('\w+', '(\w+)'", home)
        self.assertEqual((len(parts), len(links)), (10, 18))
        names = [k for k, _ in parts], [a or b for a, b in links]
        for group in names:
            self.assertEqual(len(set(group)), len(group))
            self.assertTrue(all(re.fullmatch(r'[a-zA-Z]{2,20}', k) for k in group))
        everything = ''.join(p.read_text(encoding='utf-8') for p in WEB.glob('*.js') if p.name != 'homeset.js')
        for _, box in parts:
            self.assertRegex(everything, rf"""id="{box}"|\.id = '{box}'""")


if __name__ == '__main__':
    unittest.main()
