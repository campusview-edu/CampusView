"""최성보(minimum.py): lessons a student may miss, and the dates told to the teachers. No student data, fictional school only."""
import unittest
from datetime import date, datetime

from test_staff import INITIAL
from test_timetable import TimetableBase


class Minimum(TimetableBase):
    def setUp(self):
        super().setUp()
        self.a = self.admin()
        self.set_initial()
        self.addCleanup(self.clean)
        self.at(date(2027, 3, 8))
        self.ok(self.a.post('/api/features', {'features': {'minimum': 'on'}}))

    def clean(self):
        self.a.post('/api/grants', {'cap': 'minimum', 'rules': []})
        self.a.post('/api/features', {'features': {'minimum': 'off', 'timetable': 'on'}})
        with self.httpd.store.connect() as db:
            db.execute("DELETE FROM settings WHERE key IN ('minimum','minimumSent')")
            db.execute("DELETE FROM rm_news WHERE tag LIKE 'minimum:%'")
            db.commit()
        self.at(None)

    def at(self, day, hour=9):
        m = self.server_mod
        m.staff.TODAY = m.timetable.TODAY = m.swaps.TODAY = m.hours.TODAY = day
        m.reminders.NOW = datetime(day.year, day.month, day.day, hour) if day else None

    def ok(self, answer):
        self.assertEqual(answer[0], 200, answer[1])
        return answer[1]

    def teacher(self, sid):
        c, status, out = self.staff_login(sid, INITIAL, new='minimum-pass-1')
        if status != 200:
            c, status, out = self.staff_login(sid, 'minimum-pass-1')
        self.assertEqual(status, 200, out)
        return c

    def news(self, sid=None):
        with self.httpd.store.connect() as db:
            rows = [dict(r) for r in db.execute("SELECT staff_id,title,note,until FROM rm_news WHERE tag LIKE 'minimum:%' AND acked=0")]
        return [r for r in rows if sid in (None, r['staff_id'])]

    def steps(self, **changes):
        """The school's steps with some of them changed: middle={'date': …}."""
        now = self.ok(self.a.get('/api/minimum/data'))['settings']['steps']
        return self.a.post('/api/minimum/settings', {'settings': {'steps': [{**x, **changes.get(x['id'], {})} for x in now]}})

    def test_limits_follow_the_counted_lessons(self):
        m = self.server_mod.minimum
        self.assertEqual([m.limit(n, [2, 3]) for n in (48, 49, 50, 51, 2, 0)], [16, 16, 16, 17, 0, 0])
        self.assertEqual((m.limit(60, [1, 1]), m.limit(100, [70, 100])), (0, 30))
        out = self.ok(self.a.get('/api/minimum/data'))
        counted = {(x['cls'], x['subject']): x['total'] for x in self.ok(self.a.get('/api/hours/report'))['rows']}
        self.assertTrue(out['rows'])
        for x in out['rows']:
            self.assertEqual((x['total'], x['limit']), (counted[x['cls'], x['subject']], x['total'] // 3), x)
            self.assertNotIn(x['subject'], ('자율', '진로', '동아리', '창체'))
        self.assertEqual({x['cls'].split('-')[0] for x in out['rows']}, {'1', '2', '3'})
        self.assertTrue(all(x['teachers'] for x in out['rows'] if x['subject'] == '국어'))

    def test_a_lesson_for_every_grade_still_has_its_teacher(self):
        with self.httpd.store.connect() as db:
            m = self.server_mod
            row = m.timetable.version(db, status='current')
            one = db.execute("SELECT rowid AS r, cls, grade FROM tt_slots WHERE version_id=? AND teacher_id='T006' AND kind='수업' LIMIT 1", (row['id'],)).fetchone()
            db.execute("UPDATE tt_slots SET cls='', grade=0, subject='공동수업(가상)' WHERE rowid=?", (one['r'],))
            who = m.minimum.taught(db)[0]
            self.assertEqual({c for (c, s), people in who.items() if s == '공동수업(가상)' and people == {'T006'}}, set(m.timetable.known_classes(db)))
            db.rollback()

    def test_subject_kinds(self):
        g = self.server_mod.minimum.guess
        for grade, name, kind in ((1, '공통국어1', 'common'), (1, '국어', 'common'), (1, '통합 과학2', 'common'), (1, '한국사1', 'common'), (1, '체육1', 'choice'),
                                  (1, '정보', 'choice'), (2, '국어', 'choice'), (2, '문학', 'choice'), (2, '공통수학2', 'common'), (1, '중국어', 'choice'), (1, '사회와 문화', 'choice')):
            self.assertEqual(g(grade, name), kind, (grade, name))
        first = next(x for x in self.ok(self.a.get('/api/minimum/data'))['subjects'] if x['kind'] == 'common')
        key = f'{first["grade"]}|{first["subject"]}'
        out = self.ok(self.a.post('/api/minimum/settings', {'settings': {'kinds': {key: 'skip'}, 'attend': [3, 4], 'grades': [first['grade']]}}))
        self.assertFalse([x for x in out['rows'] if x['subject'] == first['subject']])
        self.assertTrue(out['rows'] and all(x['limit'] == x['total'] // 4 and x['cls'].startswith(str(first['grade'])) for x in out['rows']))

    def test_who_may_look_and_change(self):
        self.assertEqual(self.client().get('/api/minimum/data')[0], 401)
        t = self.teacher('T002')
        seen = self.ok(t.get('/api/minimum/data'))
        self.assertFalse(seen['canManage'] or 'counts' in seen or 'exams' in seen)
        self.assertTrue(any(x['mine'] for x in seen['rows']))
        self.assertEqual(t.post('/api/minimum/settings', {'settings': {'score': 50}})[0], 403)
        self.assertEqual(self.client().post('/api/minimum/settings', {'settings': {'score': 50}})[0], 401)
        self.ok(self.a.post('/api/grants', {'cap': 'minimum', 'rules': [{'type': 'person', 'who': 'T002'}]}))
        self.assertEqual(self.ok(t.post('/api/minimum/settings', {'settings': {'score': 50}}))['settings']['score'], 50)
        self.assertEqual(t.post('/api/minimum/settings', {'settings': {'score': 60}}, csrf='wrong')[0], 403)
        self.assertEqual(t.post('/api/timetable/settings', {'settings': {}})[0], 403)        # this right and no other

    def test_bad_settings_are_refused(self):
        step = {'id': 'a', 'name': '점검', 'date': '2027-04-01', 'days': [7], 'to': ['common'], 'note': '', 'on': True}
        for bad in (None, [], {'students': []}, {'attend': [2]}, {'attend': [4, 3]}, {'attend': [0, 3]}, {'attend': [2, True]}, {'score': 101}, {'score': '40'}, {'grades': []}, {'grades': [0]},
                    {'grades': 1}, {'kinds': {'국어': 'common'}}, {'kinds': {'1|국어': 'x'}}, {'kinds': []}, {'steps': [step, step]}, {'steps': [step] * 13}, {'steps': ['a']},
                    *({'steps': [{**step, **x}]} for x in ({'name': ' '}, {'date': '2027-02-30'}, {'date': None}, {'days': []}, {'days': [61]}, {'days': [1, 2, 3, 4]}, {'to': []},
                                                           {'to': ['students']}, {'to': [[]]}, {'note': 'x' * 201}, {'note': 3}, {'on': 'yes'}, {'id': '../'}))):
            self.assertEqual(self.a.post('/api/minimum/settings', {'settings': bad})[0], 400, bad)

    def test_each_notice_goes_once_to_the_right_teachers(self):
        self.ok(self.steps(middle={'date': '2027-04-20', 'to': ['teachers']}, prevent={'date': '2027-04-20', 'to': ['homeroom']}))
        self.ok(self.a.get('/api/features'))
        self.assertEqual(self.news(), [])                                   # too early
        self.at(date(2027, 4, 13), 7)
        self.a.get('/api/features')
        self.assertEqual(self.news(), [])                                   # not before the morning
        self.at(date(2027, 4, 13), 8)
        self.a.get('/api/features')
        rooms = {p['id'] for p in self.a.get('/api/staff/data')[1]['staff'] if p.get('homeroom')}
        got = self.news()
        self.assertEqual({r['staff_id'] for r in got if '예방지도' in r['title']}, rooms)
        middle = [r for r in got if '중간' in r['title']]
        self.assertEqual({r['staff_id'] for r in middle}, {x for people in self.taught().values() for x in people})
        self.assertEqual((middle[0]['title'], middle[0]['note'][:12]), ('최성보 학기 중간 점검: 7일 뒤', '4월 20일(화). N'))
        # answered notices do not come back, and the next one comes on the day itself
        with self.httpd.store.connect() as db:
            db.execute("UPDATE rm_news SET acked=1 WHERE tag LIKE 'minimum:%'")
            db.commit()
        self.at(date(2027, 4, 15))
        self.a.get('/api/features')
        self.assertEqual(self.news(), [])
        self.at(date(2027, 4, 20))
        self.a.get('/api/features')
        self.assertTrue(self.news() and all(r['title'].endswith('오늘') for r in self.news()))
        self.assertIn('minimum', {x.get('about') for x in self.ok(self.teacher(middle[0]['staff_id']).get('/api/reminders/me'))['alerts']})
        # a day that has passed is not told late; another date is told anew
        with self.httpd.store.connect() as db:
            db.execute("DELETE FROM rm_news WHERE tag LIKE 'minimum:%'")
            db.commit()
        self.ok(self.steps(middle={'date': '2027-04-19'}, prevent={'date': '2027-04-23'}))
        self.a.get('/api/features')
        self.assertEqual({r['title'] for r in self.news()}, {'최성보 예방지도 시작: 3일 뒤'})

    def taught(self):
        with self.httpd.store.connect() as db:
            m = self.server_mod.minimum
            grades = m.settings(db)['grades']
            return {k: v for k, v in m.taught(db)[0].items() if int(k[0].split('-')[0]) in grades}

    def test_nothing_is_sent_while_the_feature_is_off(self):
        self.ok(self.steps(middle={'date': '2027-03-08'}))
        for off in ('minimum', 'timetable'):
            self.ok(self.a.post('/api/features', {'features': {'minimum': 'on', 'timetable': 'on', off: 'off'}}))
            with self.httpd.store.connect() as db:
                db.execute("DELETE FROM settings WHERE key='minimumSent'")
                db.execute("DELETE FROM rm_news WHERE tag LIKE 'minimum:%'")
                db.commit()
            self.a.get('/api/features')
            self.assertEqual(self.news(), [], off)

    def test_the_officer_is_told_and_the_excel_prints(self):
        self.ok(self.a.post('/api/grants', {'cap': 'minimum', 'rules': [{'type': 'person', 'who': 'T010'}]}))
        out = self.ok(self.steps(finish={'date': '2027-03-09', 'to': ['officer']}))
        self.assertEqual(out['counts']['finish'], 1)
        self.a.get('/api/features')
        self.assertEqual([r['staff_id'] for r in self.news()], ['T010'])
        status, blob = self.a.get('/api/minimum/export.xlsx')
        self.assertEqual(status, 200)
        rows = self.server_mod.timetable.read_workbook(blob)[0]['rows']
        self.assertEqual(rows[1], ['학급', '과목', '구분', '학기 시수', '한 시수', '결석 한도', '선생님'])
        self.assertEqual(len(rows) - 2, len(out['rows']))


if __name__ == '__main__':
    unittest.main()
