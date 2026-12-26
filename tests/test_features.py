"""Tests for the per-school "사용할 기능" setting and the new home screen file.

Run with the rest:  python -m unittest discover -s tests -v
"""
import http.client
import json
import unittest

from test_staff import INITIAL, REPO, Base


class Features(Base):
    def test_defaults(self):
        status, out = self.client().get('/api/features')
        self.assertEqual(status, 200, out)
        self.assertEqual(out['features'], {'seats': 'on', 'staff': 'on', 'printers': 'on', 'assets': 'on', 'cctv': 'staff', 'timetable': 'on', 'reminders': 'on', 'booking': 'on', 'faults': 'on', 'collect': 'on', 'loans': 'on', 'proctor': 'on', 'duties': 'on', 'minimum': 'off'})
        self.assertEqual(out['choices']['cctv'], ['staff', 'all', 'picked', 'admin', 'off'])

    def test_only_admin_can_change(self):
        status, _ = self.client().post('/api/features', {'features': {'staff': 'off'}}, csrf='')
        self.assertIn(status, (401, 403))
        self.assertEqual(self.client().get('/api/features')[1]['features']['staff'], 'on')

    def test_admin_change_is_merged_and_kept(self):
        a = self.admin()
        status, out = a.post('/api/features', {'features': {'staff': 'off', 'cctv': 'admin'}})
        self.assertEqual(status, 200, out)
        status, out = a.post('/api/features', {'features': {'printers': 'off'}})
        self.assertEqual(status, 200, out)
        seen = self.client().get('/api/features')[1]['features']
        self.assertEqual(seen, {'seats': 'on', 'staff': 'off', 'printers': 'off', 'assets': 'on', 'cctv': 'admin', 'timetable': 'on', 'reminders': 'on', 'booking': 'on', 'faults': 'on', 'collect': 'on', 'loans': 'on', 'proctor': 'on', 'duties': 'on', 'minimum': 'off'})
        a.post('/api/features', {'features': {'staff': 'on', 'printers': 'on', 'cctv': 'staff'}})

    def test_bad_values_are_refused(self):
        a = self.admin()
        for bad in ({}, {'unknown': 'on'}, {'staff': 'admin'}, {'cctv': 'yes'}, {'seats': True}, [], 'on', None):
            with self.subTest(bad=bad):
                status, _ = a.post('/api/features', {'features': bad})
                self.assertEqual(status, 400)
        self.assertEqual(self.client().get('/api/features')[1]['features']['cctv'], 'staff')

    def test_turning_off_keeps_data(self):
        a = self.admin()
        before = self.client().get('/api/staff/data')[1]['staff']
        a.post('/api/features', {'features': {'staff': 'off'}})
        self.assertEqual(self.client().get('/api/staff/data')[1]['staff'], before)
        a.post('/api/features', {'features': {'staff': 'on'}})


class CameraAccess(Base):
    """CCTV 위치는 볼 수 있는 사람에게만 나가고, 받지 못한 창이 저장해 지우는 일도 없어야 합니다."""
    def put(self, c, state, revision, **headers):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
        body = {k: state[k] for k in ('schema', 'cameras', 'structure', 'interiors')}
        conn.request('PUT', '/api/state', json.dumps(body).encode(), {
            'Cookie': '; '.join(f'{k}={v}' for k, v in c.cookies.items()), 'Content-Type': 'application/json',
            'Origin': f'http://127.0.0.1:{self.port}', 'X-CSRF-Token': c.csrf, 'If-Match': str(revision), **headers})
        res = conn.getresponse()
        out = json.loads(res.read())
        conn.close()
        return res.status, out

    def seen(self, c):
        state = c.get('/api/state')[1]
        self.assertEqual(state['camerasHidden'], not state['cameras'])
        self.assertEqual(b'CCTV-001' in c.get('/data.js')[1], bool(state['cameras']))
        return bool(state['cameras'])

    def test_each_choice_decides_what_the_server_sends(self):
        a, guest = self.admin(), self.client()
        self.set_initial()
        teacher, status, out = self.staff_login('T002', INITIAL, new='camera-pass-1')
        self.assertEqual(status, 200, out)
        try:
            for choice, want in (('staff', (False, True, True)), ('all', (True, True, True)), ('admin', (False, False, True)), ('off', (False, False, True))):
                with self.subTest(choice=choice):
                    self.assertEqual(a.post('/api/features', {'features': {'cctv': choice}})[0], 200)
                    self.assertEqual((self.seen(guest), self.seen(teacher), self.seen(a)), want)
        finally:
            a.post('/api/features', {'features': {'cctv': 'staff'}})

    def test_same_revision_is_sent_again_after_login(self):
        a, guest = self.admin(), self.client()
        rev = guest.get('/api/state')[1]['revision']
        self.assertEqual(guest.get(f'/api/state?since={rev}&cameras=hidden')[0], 204)
        self.assertEqual(guest.get(f'/api/state?since={rev}')[1]['cameras'], [], 'a window that still holds them after logout')
        self.assertEqual(a.get(f'/api/state?since={rev}')[0], 204)
        self.assertTrue(a.get(f'/api/state?since={rev}&cameras=hidden')[1]['cameras'])

    def test_window_without_cameras_cannot_erase_them(self):
        a = self.admin()
        full, masked = a.get('/api/state')[1], self.client().get('/api/state')[1]
        rev, extra = full['revision'], {**full['cameras'][0], 'id': 'CCTV-900', 'number': 900}
        self.assertEqual(self.put(a, masked, rev, **{'X-Campus-Cameras': 'hidden'})[0], 412)
        self.assertEqual(self.put(a, masked, rev)[0], 412, 'a window opened before this version')
        self.assertEqual(self.put(a, {**masked, 'cameras': [extra]}, rev)[0], 412)
        self.assertEqual(a.get('/api/state')[1]['cameras'], full['cameras'])
        status, out = self.put(a, {**full, 'cameras': []}, rev, **{'X-Campus-Cameras': 'full'})
        self.assertEqual(status, 200, out)      # 관리자가 정말로 모두 지우는 것은 됩니다
        self.assertEqual(self.put(a, full, out['revision'], **{'X-Campus-Cameras': 'full'})[0], 200)


class HomeScreenFile(Base):
    def test_home_js_is_served_and_loaded_last(self):
        status, body = self.client().get('/home.js')
        self.assertEqual(status, 200)
        self.assertIn(b'CampusHome', body)
        html = (REPO / 'app/web/index.html').read_text(encoding='utf-8')
        self.assertIn('home.js', html)
        self.assertGreater(html.index('home.js'), html.index('staff.js'), 'home.js must load after the other screens')

    def test_build_checks_home_js(self):
        self.assertIn("'home.js'", (REPO / 'build/build.ps1').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
