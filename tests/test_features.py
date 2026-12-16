"""Tests for the per-school "사용할 기능" setting and the new home screen file.

Run with the rest:  python -m unittest discover -s tests -v
"""
import unittest

from test_staff import REPO, Base


class Features(Base):
    def test_defaults_keep_todays_behaviour(self):
        status, out = self.client().get('/api/features')
        self.assertEqual(status, 200, out)
        self.assertEqual(out['features'], {'seats': 'on', 'staff': 'on', 'printers': 'on', 'assets': 'on', 'cctv': 'all', 'timetable': 'on', 'reminders': 'on'})
        self.assertEqual(out['choices']['cctv'], ['all', 'admin', 'off'])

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
        self.assertEqual(seen, {'seats': 'on', 'staff': 'off', 'printers': 'off', 'assets': 'on', 'cctv': 'admin', 'timetable': 'on', 'reminders': 'on'})
        a.post('/api/features', {'features': {'staff': 'on', 'printers': 'on', 'cctv': 'all'}})

    def test_bad_values_are_refused(self):
        a = self.admin()
        for bad in ({}, {'unknown': 'on'}, {'staff': 'admin'}, {'cctv': 'yes'}, {'seats': True}, [], 'on', None):
            with self.subTest(bad=bad):
                status, _ = a.post('/api/features', {'features': bad})
                self.assertEqual(status, 400)
        self.assertEqual(self.client().get('/api/features')[1]['features']['cctv'], 'all')

    def test_turning_off_keeps_data(self):
        a = self.admin()
        before = self.client().get('/api/staff/data')[1]['staff']
        a.post('/api/features', {'features': {'staff': 'off'}})
        self.assertEqual(self.client().get('/api/staff/data')[1]['staff'], before)
        a.post('/api/features', {'features': {'staff': 'on'}})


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
