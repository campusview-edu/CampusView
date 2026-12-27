"""새 학년 안내 (newyear.py): the checklist by recipient, 올해 연수, missing guides. Fictional sample school only."""
import unittest
from datetime import date

from test_staff import INITIAL, Base


class NewYear(Base):
    signed_in = {}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.signed_in = {}

    def setUp(self):
        super().setUp()
        self.staff = self.server_mod.staff
        self.addCleanup(setattr, self.staff, 'TODAY', self.staff.TODAY)
        self.at(date(2027, 2, 15))
        self.a = self.admin()
        for kind, key in (('course', 'courses'), ('onboarding', 'onboarding')):
            for i in self.a.get('/api/staff/data')[1][key]:
                if i['title'].startswith('시험'):
                    self.a.post('/api/staff/admin/delete', {'kind': kind, 'id': i['id']})

    def at(self, day):
        """Both the day and the stamp of a tick."""
        self.staff.TODAY = day
        now = self.staff.now
        self.addCleanup(setattr, self.staff, 'now', now)
        self.staff.now = lambda: f'{day.isoformat()}T03:00:00+00:00'

    def teacher(self, sid):
        if sid not in self.signed_in:
            self.httpd.store.attempts = {}
            self.set_initial()
            c, status, out = self.staff_login(sid, INITIAL, new=f'newyear-pass-{sid}')
            self.assertEqual(status, 200, out)
            self.signed_in[sid] = c
        return self.signed_in[sid]

    def save(self, kind, **item):
        status, out = self.a.post('/api/staff/admin/save', {'kind': kind, 'item': item})
        self.assertEqual(status, 200, out)
        return out['id']

    def me(self, c):
        return c.get('/api/staff/session')[1]

    def tick(self, c, item, done=True):
        status, out = c.post('/api/staff/progress', {'itemId': item, 'done': done})
        self.assertEqual(status, 200, out)
        return out

    def person(self, test):
        return next(p for p in self.a.get('/api/staff/data')[1]['staff'] if p['active'] and test(p))

    def test_what_is_due_soon_depends_on_who_it_is_for(self):
        head = self.person(lambda p: '부장' in p['position'] and not p['homeroom'])
        room = self.person(lambda p: p['homeroom'] and '부장' not in p['position'])
        for who in ('', 'new', 'homeroom', 'head'):
            self.save('onboarding', title=f'시험 {who}', who=who, date='2027-02-17')
        self.save('onboarding', title='시험 먼 날', date='2027-03-20')
        h, r = self.teacher(head['id']), self.teacher(room['id'])
        self.assertEqual((self.me(h)['soon'], self.me(r)['soon']), (2, 2))
        self.assertEqual((self.tick(r, '@new')['fresh'], self.me(r)['soon']), (True, 3))
        self.assertEqual((self.tick(r, '@new', False)['fresh'], self.me(r)['soon']), (False, 2))

    def test_ticks_start_again_with_the_school_year_but_not_for_everyday_items(self):
        c = self.teacher('T002')
        usual = self.save('onboarding', title='시험 프린터')
        rooms = self.save('onboarding', title='시험 담임', who='homeroom')
        course = self.save('course', title='시험 연수', due='2027-03-31')
        for i in (usual, rooms, course):
            self.tick(c, i)
        self.assertLessEqual({usual, rooms, course}, set(self.me(c)['done']))
        self.at(date(2028, 1, 20))                                   # still the same school year
        self.assertLessEqual({usual, rooms, course}, set(self.me(c)['done']))
        self.at(date(2028, 2, 10))
        done = set(self.me(c)['done'])
        self.assertIn(usual, done)
        self.assertNotIn(rooms, done)
        self.assertEqual(self.a.get('/api/staff/admin/courses')[1]['courses'], [])       # last year's: only its new day is missing
        self.save('course', id=course, title='시험 연수', due='2028-03-31')
        self.assertNotIn(course, self.me(c)['done'])
        self.assertTrue(self.a.get('/api/staff/admin/courses')[1]['courses'][0]['left'])

    def test_january_ticks_for_the_coming_year_stay(self):
        self.at(date(2027, 1, 20))
        c = self.teacher('T002')
        course = self.save('course', title='시험 미리', due='2027-03-31')
        self.tick(c, course)
        self.at(date(2027, 2, 20))
        self.assertIn(course, self.me(c)['done'])

    def test_a_certificate_counts_without_a_tick(self):
        c = self.teacher('T003')
        with self.httpd.store.connect() as db:
            db.execute("INSERT OR REPLACE INTO tr_collections VALUES('c1','연수(가상)','','',0,'','','T001','2027-02-01','2027-02-01')")
            db.execute("INSERT OR REPLACE INTO tr_courses VALUES('k1','c1',?,'시험 개인정보','T001','2027-02-01')", (self.server_mod.training.course_key('시험 개인정보'),))
            db.execute("INSERT OR REPLACE INTO tr_courses VALUES('k2','c1','다른','다른','T001','2027-02-01')")
            db.execute("INSERT OR REPLACE INTO tr_files VALUES('f1','c1','T003','가','d','p','n.pdf',1,'2027-02-10T03:00:00+00:00')")
            db.execute("INSERT OR REPLACE INTO tr_file_courses VALUES('f1','k2',0)")
            db.commit()
        same = self.save('course', title='시험 개인정보', due='2027-03-31', collection='c1')
        other = self.save('course', title='시험 목록에 없는 연수', due='2027-03-31', collection='c1')
        self.assertEqual(self.me(c)['proof'], [other])               # the file was for another course of the list
        with self.httpd.store.connect() as db:
            db.execute("INSERT OR REPLACE INTO tr_file_courses VALUES('f1','k1',1)")
            db.commit()
        self.assertEqual(set(self.me(c)['proof']), {same, other})
        left = {x['id']: [p['id'] for p in x['left']] for x in self.a.get('/api/staff/admin/courses')[1]['courses']}
        self.assertNotIn('T003', left[same])
        self.assertIn('T004', left[same])

    def test_only_the_administrator_sees_who_is_left_and_writes(self):
        c = self.teacher('T002')
        self.assertIn(c.get('/api/staff/admin/courses')[0], (401, 403))
        for path in ('presets', 'guide-skip'):
            self.assertIn(c.post('/api/staff/admin/' + path, {'ids': []})[0], (401, 403))
        self.assertEqual(c.post('/api/staff/progress', {'itemId': 'nothing', 'done': True})[0], 400)
        for bad in ({'title': '시험'}, {'title': '시험', 'due': '2027-03-31', 'who': 'x'}, {'title': '시험', 'due': '2027-03-31', 'collection': 'nope'}):
            self.assertEqual(self.a.post('/api/staff/admin/save', {'kind': 'course', 'item': bad})[0], 400, bad)

    def test_usual_items_come_back_once_and_only_when_asked(self):
        presets = self.staff.newyear.PRESETS
        self.assertEqual(self.a.post('/api/staff/admin/presets', {})[1]['added'], 0)
        self.a.post('/api/staff/admin/delete', {'kind': 'onboarding', 'id': presets[0][0]})
        out = self.a.post('/api/staff/admin/presets', {})[1]
        self.assertEqual(out['added'], 1)
        self.assertLessEqual({p[0] for p in presets}, {i['id'] for i in out['onboarding']})

    def test_missing_guides_go_away_when_written_or_not_needed(self):
        gaps = lambda out: {g['id'] for g in out['guideGaps'] if not g['skip']}
        out = self.a.get('/api/staff/data')[1]
        self.assertIn('grading', gaps(out))
        rid = self.save('guide', category='학교 규정', title='우리 학교 학업 성적 관리 규정')
        self.assertNotIn('grading', gaps(self.a.get('/api/staff/data')[1]))
        self.a.post('/api/staff/admin/delete', {'kind': 'guide', 'id': rid})
        self.assertNotIn('daily', gaps(self.a.post('/api/staff/admin/guide-skip', {'ids': ['daily']})[1]))
        self.assertEqual(self.a.post('/api/staff/admin/guide-skip', {'ids': ['zzz']})[0], 400)
        self.assertIn('daily', gaps(self.a.post('/api/staff/admin/guide-skip', {'ids': []})[1]))


if __name__ == '__main__':
    unittest.main()
