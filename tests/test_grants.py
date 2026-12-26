"""권한(grants.py): rights given to 부장교사, 직위, 부서 or one person. Fictional sample school only."""
import json
import unittest

from test_staff import INITIAL, Base


class Grants(Base):
    def setUp(self):
        super().setUp()
        self.a = self.admin()
        self.set_initial()
        people = {p['id']: p for p in self.a.get('/api/grants')[1]['staff']}
        self.assertIn('T002', people)

    def tearDown(self):
        for cap in ('maker', 'timetable', 'cctv'):
            self.a.post('/api/grants', {'cap': cap, 'rules': []})
        self.a.post('/api/features', {'features': {'cctv': 'staff'}})

    def teacher(self, sid):
        c, status, out = self.staff_login(sid, INITIAL, new='grant-pass-1')
        if status != 200:
            c, status, out = self.staff_login(sid, 'grant-pass-1')
        self.assertEqual(status, 200, out)
        return c

    def give(self, cap, *rules):
        status, out = self.a.post('/api/grants', {'cap': cap, 'rules': [{'type': t, 'who': w} for t, w in rules]})
        self.assertEqual(status, 200, out)
        return next(c for c in out['caps'] if c['id'] == cap)

    def move(self, sid, **fields):
        """Change someone's 부서·직위 in the stored staff list."""
        with self.httpd.store.connect() as db:
            p = json.loads(db.execute('SELECT payload FROM staff WHERE id=?', (sid,)).fetchone()['payload'])
            old = {k: p.get(k, '') for k in fields}
            db.execute('UPDATE staff SET payload=? WHERE id=?', (json.dumps({**p, **fields}, ensure_ascii=False), sid))
            db.commit()
        return old

    def test_only_the_administrator_sees_and_gives_rights(self):
        t = self.teacher('T002')
        for c, status in ((self.client(), 401), (t, 401)):
            self.assertEqual(c.get('/api/grants')[0], status)
            self.assertEqual(c.post('/api/grants', {'cap': 'maker', 'rules': [{'type': 'person', 'who': 'T002'}]})[0], status)
        self.give('timetable', ('person', 'T002'))
        self.assertEqual(t.post('/api/grants', {'cap': 'cctv', 'rules': []})[0], 401)

    def test_unknown_names_are_refused(self):
        for bad in ({'cap': 'root', 'rules': []}, {'cap': 'maker', 'rules': 'all'}, {'cap': 'maker', 'rules': [{'type': 'dept', 'who': '없는 부서'}]},
                    {'cap': 'maker', 'rules': [{'type': 'person', 'who': 'NOPE'}]}, {'cap': 'maker', 'rules': [{'type': 'all', 'who': ''}]},
                    {'cap': 'maker', 'rules': [{'type': 'person', 'who': 3}]}, {'cap': 'maker', 'rules': [{'type': 'head', 'who': 'x'}]}):
            with self.subTest(bad=bad):
                self.assertEqual(self.a.post('/api/grants', bad)[0], 400)

    def test_cameras_follow_head_teacher_department_and_person(self):
        old = self.move('T002', dept='교무부', position='교사')
        t, guest = self.teacher('T002'), self.client()
        try:
            self.assertEqual(self.a.post('/api/features', {'features': {'cctv': 'picked'}})[0], 200)

            def sees(c):
                state = c.get('/api/state')[1]
                self.assertEqual(c.get('/api/features')[1]['seesCameras'], bool(state['cameras']))
                self.assertEqual(b'CCTV-001' in c.get('/data.js')[1], bool(state['cameras']))
                return bool(state['cameras'])
            self.assertEqual((sees(t), sees(guest), sees(self.a)), (False, False, True))
            for rule in (('dept', '교무부'), ('position', '교사'), ('person', 'T002')):
                with self.subTest(rule=rule):
                    self.give('cctv', rule)
                    self.assertEqual((sees(t), sees(guest)), (True, False))
            self.give('cctv', ('dept', '교무부'))
            self.move('T002', dept='다른 부서')
            self.assertFalse(sees(t))                          # moved away: the right is gone without touching the setting
            self.give('cctv', ('head', ''))
            self.assertFalse(sees(t))
            self.move('T002', position='교무부장')
            self.assertTrue(sees(t))
        finally:
            self.move('T002', **old)

    def test_maker_prepares_but_does_not_confirm(self):
        t = self.teacher('T002')
        self.assertEqual(t.get('/api/maker/data')[0], 403)
        self.give('maker', ('person', 'T002'))
        seen = t.get('/api/timetable/data')[1]
        self.assertEqual((seen['canMake'], seen['canManage']), (True, False))
        status, out = t.get('/api/maker/data')
        self.assertEqual(status, 200, out)
        plan = out['plan']
        self.assertEqual(t.post('/api/maker/save', {'plan': plan}, csrf='wrong')[0], 403)
        status, out = t.post('/api/maker/save', {'plan': plan})
        self.assertEqual(status, 200, out)
        self.assertGreater(out['ready']['staff'], 0)
        for path in ('/api/timetable/settings', '/api/timetable/confirm', '/api/timetable/import', '/api/timetable/discard'):
            self.assertEqual(t.post(path, {'settings': {}})[0], 403, path)
        self.assertEqual(t.get('/api/timetable/manage')[0], 403)
        self.give('timetable', ('head', ''), ('person', 'T002'))
        self.assertTrue(t.get('/api/timetable/data')[1]['canManage'])
        self.assertEqual(t.get('/api/timetable/manage')[0], 200)

    def test_a_maker_cannot_replace_the_officers_draft(self):
        maker, tt = self.server_mod.maker, self.server_mod.timetable
        with self.httpd.store.connect() as db:
            tt._store_version(db, [], 'draft', 'NEIS', 'NEIS 내보내기', '', [], [], 'admin:x')
            result = {'missing': [], 'items': []}
            maker._save(db, 'result', result)
            with self.assertRaises(LookupError):
                maker._to_draft(None, db, 'T002', False)
            db.rollback()
            db.execute("DELETE FROM tt_versions WHERE status='draft'")
            db.commit()

    def test_timetable_people_are_one_list_with_the_earlier_setting(self):
        self.assertEqual(self.a.post('/api/timetable/settings', {'settings': {'managers': ['T005']}})[0], 200)
        cap = next(c for c in self.a.get('/api/grants')[1]['caps'] if c['id'] == 'timetable')
        self.assertEqual([(r['type'], r['who']) for r in cap['rules']], [('person', 'T005')])
        self.give('timetable', ('head', ''))
        self.assertEqual(self.a.get('/api/timetable/manage')[1]['settings']['managers'], [])

    def test_a_removed_code_takes_no_right_along(self):
        self.give('maker', ('person', 'T003'), ('head', ''))
        self.give('timetable', ('person', 'T003'))
        with self.httpd.store.connect() as db:
            self.server_mod.staff.release(db, 'T003', None)
            db.commit()
        caps = {c['id']: [(r['type'], r['who']) for r in c['rules']] for c in self.a.get('/api/grants')[1]['caps']}
        self.assertEqual((caps['maker'], caps['timetable']), ([('head', '')], []))


if __name__ == '__main__':
    unittest.main()
