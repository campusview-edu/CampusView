"""Automatic tests for 1.2.7: version shown everywhere, refusing a second server on the same port,
the first-setup checklist, the view-password button in the admin menu and the darker 3D textures.

Standard library only:  python -m unittest discover -s tests -v
"""
import json
import re
import socket
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_staff import REPO, Base  # noqa: E402


class VersionApi(Base):
    def test_version_is_open_even_with_view_lock(self):
        a = self.admin()
        self.assertEqual(a.post('/api/view-lock', {'enabled': True, 'password': 'view-password'})[0], 200)
        try:
            status, out = self.client().get('/api/version')
            self.assertEqual(status, 200)
            self.assertEqual(out['name'], 'CampusView')
            self.assertIn('version', out)
        finally:
            a.post('/api/view-lock', {'enabled': False})

    def test_running_elsewhere_finds_campusview(self):
        found = self.server_mod.running_elsewhere(self.port)
        self.assertIsNotNone(found)
        self.assertIn('version', found)

    def test_running_elsewhere_free_port(self):
        s = socket.socket()
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
        s.close()
        self.assertIsNone(self.server_mod.running_elsewhere(port, timeout=.5))

    def test_running_elsewhere_other_program(self):
        s = socket.socket()
        s.bind(('127.0.0.1', 0))
        s.listen(1)
        try:
            self.assertEqual(self.server_mod.running_elsewhere(s.getsockname()[1], timeout=.5), {})
        finally:
            s.close()

    def test_second_server_cannot_share_port_on_windows(self):
        import os
        self.assertEqual(self.server_mod.Server.allow_reuse_address, os.name != 'nt')


class SetupSteps(Base):
    def test_needs_admin(self):
        self.admin()
        self.assertEqual(self.client().get('/api/setup-steps')[0], 401)
        self.assertEqual(self.client().post('/api/setup-steps', {'hidden': True}, csrf='')[0], 401)

    def test_rooms_are_counted_as_the_draft_counts_them(self):
        spec = (REPO / 'design-kit/engine/spec.js').read_text(encoding='utf8')
        self.assertIn('const NONROOM = /' + self.server_mod.setup.NOT_A_ROOM.pattern + '/;', spec, 'one rule on both sides')
        names = [('classroom', '1-1'), ('other', '도서관'), ('office', '행정실'), ('other', '승강기'), ('restroom', '화장실 2'), ('stairs', '계단'), ('corridor', '복도'), ('door', '문')]
        a = self.admin()
        with self.httpd.store.connect() as db:
            was = tuple(db.execute('SELECT revision, payload FROM state WHERE id=1').fetchone())
            state = {**json.loads(was[1]), 'interiors': {'x:1': [{'type': t, 'name': n} for t, n in names]}}
            db.execute('UPDATE state SET revision=9, payload=? WHERE id=1', (json.dumps(state),))
            db.commit()
            try:
                self.assertTrue(a.get('/api/setup-steps')[1]['facts']['map'].endswith('실 3개'))
            finally:
                db.execute('UPDATE state SET revision=?, payload=? WHERE id=1', was)
                db.commit()

    def test_auto_and_marked_steps(self):
        a = self.admin()
        status, out = a.get('/api/setup-steps')
        self.assertEqual(status, 200, out)
        self.assertEqual(out['steps'][:5], ['admin', 'brand', 'features', 'map', 'staff'])
        self.assertFalse(out['done']['staff'])  # the fictional sample staff do not count
        self.assertTrue(out['done']['admin'])
        self.assertFalse(out['done']['lan'])  # tests listen on 127.0.0.1 only
        self.assertEqual(out['port'], self.port)

        status, out = a.post('/api/setup-steps', {'step': 'brand', 'done': True})
        self.assertEqual(status, 200, out)
        self.assertTrue(out['done']['brand'])
        status, out = a.post('/api/setup-steps', {'step': 'brand', 'done': False})
        self.assertFalse(out['done']['brand'])

        self.assertEqual(a.post('/api/view-lock', {'enabled': True, 'password': 'view-password'})[0], 200)
        try:
            self.assertTrue(a.get('/api/setup-steps')[1]['done']['lock'])
        finally:
            a.post('/api/view-lock', {'enabled': False})
        self.assertFalse(a.get('/api/setup-steps')[1]['done']['lock'])

    def test_hidden_flag(self):
        a = self.admin()
        self.assertTrue(a.post('/api/setup-steps', {'hidden': True})[1]['hidden'])
        self.assertTrue(a.get('/api/setup-steps')[1]['hidden'])
        self.assertFalse(a.post('/api/setup-steps', {'hidden': False})[1]['hidden'])

    def test_rejects_bad_bodies(self):
        a = self.admin()
        for body in ({}, {'step': 'nope', 'done': True}, {'step': 'brand', 'done': 'yes'},
                     {'hidden': 1}, {'hidden': True, 'step': 'brand'}, {'step': 'brand'}):
            self.assertEqual(a.post('/api/setup-steps', body)[0], 400, body)

    def test_needs_csrf(self):
        a = self.admin()
        self.assertNotEqual(a.post('/api/setup-steps', {'hidden': True}, csrf='wrong')[0], 200)

    def test_setup_js_is_served(self):
        status, out = self.client().get('/setup.js')
        self.assertEqual(status, 200)
        self.assertIn(b'CampusSetup', out)


class Static(unittest.TestCase):
    def read(self, rel):
        return (REPO / rel).read_text(encoding='utf-8')

    def test_setup_js_loads_after_home_js(self):
        html = self.read('app/web/index.html')
        self.assertLess(html.index('home.js?v='), html.index('setup.js?v='))
        self.assertIn('id="hint3d"', html)

    def test_build_lists_setup_js(self):
        self.assertIn("'setup.js'", self.read('build/build.ps1'))

    def test_installer_closes_running_server(self):
        iss = self.read('build/installer.iss')
        self.assertIn('function PrepareToInstall', iss)
        self.assertIn('server\\server.py', iss)
        self.assertIn('PACKAGE-INFO.json', iss)

    def test_admin_menu_has_view_password_button(self):
        home = self.read('app/web/home.js')
        self.assertIn('id="adminToLock"', home)
        self.assertIn("openSettings('lock')", home)

    def test_lock_page_shows_version(self):
        self.assertIn('/api/version', self.read('app/web/lock.js'))
        self.assertIn('id="version"', self.read('app/web/lock.html'))

    def test_manuals_match(self):
        self.assertEqual(self.read('docs/manual.html'), self.read('app/launchers/MANUAL-KO.html'))
        self.assertIn('(1.2.7)', self.read('docs/manual.html'))
        self.assertIn('(1.2.8)', self.read('docs/manual.html'))

    def test_textures_have_contrast(self):
        def lum(hexcolor):
            r, g, b = (int(hexcolor[i:i + 2], 16) for i in (1, 3, 5))
            return .2126 * r + .7152 * g + .0722 * b

        for name in ('floor_class_tile', 'floor_corridor_tile', 'floor_office_tile', 'wall_paint_tile'):
            svg = self.read(f'app/web/props/textures/{name}.svg')
            colors = {c.lower() for c in re.findall(r'#[0-9a-fA-F]{6}', svg)}
            spread = max(map(lum, colors)) - min(map(lum, colors))
            self.assertGreater(spread, 30, name)


if __name__ == '__main__':
    unittest.main()
