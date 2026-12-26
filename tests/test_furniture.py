"""실 내부 구조도(가구 배치): 저장 검증, 관리자 전용 저장, 그림 파일 제공. 가상의 샘플 학교만 쓴다."""
import re
import sys
import unittest
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_staff import Base, REPO, load  # noqa: E402

ROOM = 'B|1|room-1'
ITEM = {'id': 'f1', 'kind': 'desk_student', 'x': 10, 'y': 20, 'w': 12.5, 'd': 8, 'rot': 90}


class Validation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dev = load('devices_furniture', REPO / 'app/server/devices.py')

    def test_accepts_a_valid_item(self):
        self.assertEqual(self.dev.clean_furniture([ITEM]), [ITEM])

    def test_rejects_bad_input(self):
        for bad in ({**ITEM, 'kind': '../../etc'}, {**ITEM, 'rot': 45}, {**ITEM, 'rot': True}, {**ITEM, 'x': 101}, {**ITEM, 'w': 0},
                    {**ITEM, 'id': 'A B'}, {**ITEM, 'x': 'a'}, 'text'):
            with self.assertRaises(ValueError, msg=bad):
                self.dev.clean_furniture([bad])
        with self.assertRaises(ValueError):
            self.dev.clean_furniture([ITEM, ITEM])
        with self.assertRaises(ValueError):
            self.dev.clean_furniture([{**ITEM, 'id': f'i{n}'} for n in range(301)])

    def test_every_kind_has_a_drawing(self):
        for kind in self.dev.FURNITURE:
            self.assertTrue((REPO / 'app/web/props/icons/top' / f'{kind}.svg').is_file(), kind)
        drawn = {p.stem for p in (REPO / 'app/web/props/icons/top').glob('*.svg')}
        self.assertEqual(drawn, set(self.dev.FURNITURE))


class Api(Base):
    def test_save_is_admin_only_and_public_can_read(self):
        public = self.client()
        self.assertEqual(public.post('/api/devices/furniture', {'room': ROOM, 'items': [ITEM]}, csrf='')[0], 401)
        admin = self.admin()
        status, out = admin.post('/api/devices/furniture', {'room': ROOM, 'items': [ITEM]})
        self.assertEqual(status, 200, out)
        self.assertEqual(out['rooms'][ROOM], [ITEM])
        status, out = public.get('/api/devices/furniture')
        self.assertEqual(status, 200)
        self.assertEqual(out['rooms'][ROOM], [ITEM])
        self.assertEqual(out['kinds']['desk_student']['name'], '학생 책상')
        self.assertEqual(admin.post('/api/devices/furniture', {'room': ROOM, 'items': [{**ITEM, 'kind': 'nope'}]})[0], 400)
        self.assertEqual(admin.post('/api/devices/furniture', {'room': 'bad room', 'items': []})[0], 400)
        status, out = admin.post('/api/devices/furniture', {'room': ROOM, 'items': []})
        self.assertNotIn(ROOM, out['rooms'])

    def test_the_font_is_kept_by_the_browser(self):
        with urllib.request.urlopen(f'http://127.0.0.1:{self.port}/fonts/SUIT-Variable.woff2?v=2') as r:
            self.assertEqual(r.headers['Content-Type'], 'font/woff2')
            self.assertIn('immutable', r.headers['Cache-Control'])
        self.assertEqual(self.client().get('/fonts/SUIT-LICENSE.txt')[0], 404)

    def test_props_are_served_only_from_known_folders(self):
        c = self.client()
        status, body = c.get('/props/icons/top/desk_student.svg')
        self.assertEqual(status, 200)
        self.assertTrue(body.startswith(b'<svg'))
        for bad in ('/props/icons/top/nope.svg', '/props/../server/server.py', '/props/icons/top/desk_student.png', '/props/other/x.svg', '/props/icons/top/%2e%2e/a.svg'):
            self.assertEqual(c.get(bad)[0], 404, bad)


if __name__ == '__main__':
    unittest.main()
