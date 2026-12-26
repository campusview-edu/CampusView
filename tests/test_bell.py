"""Automatic tests for 수업 전 알림: a notice that exists only in the minutes before a teacher's own lesson.

The fictional sample school's timetable, with the clock pinned to Monday 8 March 2027. Standard library only:
    python -m unittest discover -s tests -v
"""
import http.client
import json
import unittest
from datetime import datetime

from test_covers import CoverBase


class Bell(CoverBase):
    def setUp(self):
        super().setUp()
        for table in ('rm_bell', 'rm_news', 'rm_items'):
            self.run_sql(f'DELETE FROM {table}')
        self.t = self.teacher('T004')          # Monday period 1 with 1-1, from 08:40
        self.at(8, 36)

    def tearDown(self):
        self.server_mod.reminders.NOW = None

    def at(self, hour, minute, day=8):
        self.server_mod.reminders.NOW = datetime(2027, 3, day, hour, minute)

    def me(self, c=None):
        status, out = (c or self.t).get('/api/reminders/me')
        self.assertEqual(status, 200, out)
        return out

    def on(self, minutes=5, c=None):
        status, out = (c or self.t).post('/api/reminders/bell', {'minutes': minutes})
        self.assertEqual(status, 200, out)
        return out

    def titles(self, c=None):
        return [a['title'] for a in self.me(c)['alerts'] if a['when'] == '곧 수업']

    def test_off_until_the_teacher_turns_it_on_and_only_for_them(self):
        self.assertEqual(self.titles(), [])
        self.assertEqual(self.me()['bell'], {'minutes': 0, 'choices': [0, 3, 5, 10], 'ready': True})
        out = self.on()
        self.assertEqual(out['bell']['minutes'], 5)
        found = [a for a in out['alerts'] if a['when'] == '곧 수업']
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0]['title'].startswith('1교시 1-1 '), found)
        self.assertEqual((found[0]['dateText'], found[0]['news'], found[0]['acked']), ('08:40 시작', True, False))
        self.assertNotIn('바뀐', found[0]['note'])
        self.assertEqual(self.titles(self.teacher('T005')), [])
        self.on(0)
        self.assertEqual(self.titles(), [])

    def test_only_in_the_minutes_before_it_starts(self):
        self.on(3)
        for minute, shown in ((36, 0), (37, 1), (39, 1), (40, 0), (41, 0)):
            self.at(8, minute)
            self.assertEqual(len(self.titles()), shown, minute)
        self.at(8, 39, day=7)           # Sunday
        self.assertEqual(self.titles(), [])

    def test_confirming_closes_it_for_this_lesson_only(self):
        out = self.on()
        key = next(a['key'] for a in out['alerts'] if a['when'] == '곧 수업')
        self.assertRegex(key, r'^[0-9a-f]{20}$')
        status, out = self.t.post('/api/reminders/ack', {'keys': [key]})
        self.assertEqual((status, [a for a in out['alerts'] if a['when'] == '곧 수업']), (200, []))
        self.assertEqual(self.titles(), [])
        self.at(8, 36, day=15)
        self.assertEqual(len(self.titles()), 1)

    def test_a_cover_moves_the_notice_to_the_teacher_who_goes_in(self):
        other = next(k for k in self.free() if k != 'T004')
        c = self.teacher(other)
        self.on()
        self.on(5, c)
        self.assertEqual(self.titles(c), [])
        self.publish(other)
        self.assertEqual(self.titles(), [])
        mine = [a for a in self.me(c)['alerts'] if a['when'] == '곧 수업']
        self.assertTrue(mine[0]['title'].startswith('1교시 1-1 '))
        self.assertIn('교체·보강으로 바뀐 수업입니다.', mine[0]['note'])

    def test_no_notice_on_days_without_lessons(self):
        self.on()
        check = self.server_mod.hours
        keep = check.staff.records
        event = {'title': '가상', 'start': '2027-03-08', 'end': '2027-03-08', 'note': ''}
        try:
            for category, shown in (('휴업일', 0), ('방학', 0), ('시험', 0), ('행사', 1)):
                check.staff.records = lambda db, kind, c=category: [{**event, 'category': c}] if kind == 'event' else keep(db, kind)
                self.assertEqual(len(self.titles()), shown, category)
        finally:
            check.staff.records = keep

    def test_a_day_that_follows_another_weekday(self):
        self.on(10)
        self.run_sql("INSERT OR REPLACE INTO settings VALUES('hoursCheck', ?)",
                     json.dumps({'overrides': [{'date': '2027-03-09', 'grades': [], 'kind': 'as', 'weekday': 0}]}))
        self.at(8, 36, day=9)           # a Tuesday held as a Monday
        self.assertTrue(self.titles()[0].startswith('1교시 1-1 '))

    def test_without_times_or_timetable_it_says_so(self):
        self.on()
        self.run_sql("UPDATE settings SET value=json_set(value, '$.times', json('[]')) WHERE key='timetable'")
        try:
            me = self.me()
            self.assertEqual((me['bell']['ready'], [a for a in me['alerts'] if a['when'] == '곧 수업']), (False, []))
        finally:
            self.a.post('/api/timetable/settings', {'settings': {'times': ['08:40', '09:40', '10:40', '11:40', '13:30', '14:30', '15:30', '16:30']}})
        self.assertTrue(self.me()['bell']['ready'])

    def test_bad_choices_and_who_may_choose(self):
        for bad in (None, True, 4, -5, '5', [5], 1000):
            status, _ = self.t.post('/api/reminders/bell', {'minutes': bad})
            self.assertEqual(status, 400, bad)
        self.assertEqual(self.client().post('/api/reminders/bell', {'minutes': 5})[0], 401)

    def agent_week(self, c=None):
        """/api/agent/timetable as 업무데스크 오르빗 asks for it, for one teacher."""
        code = (c or self.t).post('/api/reminders/code', {})[1]['code']

        def ask(method, path, body=None, token=''):
            conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
            try:
                conn.request(method, path, json.dumps(body) if body is not None else None,
                             {'Content-Type': 'application/json', 'Origin': f'http://127.0.0.1:{self.port}', **({'Authorization': 'Bearer ' + token} if token else {})})
                r = conn.getresponse()
                return r.status, json.loads(r.read())
            finally:
                conn.close()
        self.assertEqual(ask('GET', '/api/agent/timetable')[0], 401)
        token = ask('POST', '/api/agent/connect', {'code': code, 'name': 'PC'})[1]['token']
        status, out = ask('GET', '/api/agent/timetable', token=token)
        self.assertEqual(status, 200, out)
        return out

    def test_the_own_week_for_orbit_has_nobody_else_in_it(self):
        out = self.agent_week()
        self.assertEqual((out['ready'], len(out['week']), len(out['dates']), out['times'][0]), (True, out['days'], out['days'] * 2, '08:40'))
        self.assertEqual((out['dates'][0]['date'], out['dates'][out['days']]['date']), ('2027-03-08', '2027-03-15'))
        first = out['week'][0][0]
        self.assertEqual((first['period'], first['classes'], first['changed']), (1, ['1-1'], False))
        self.assertEqual(out['dates'][0]['lessons'], out['week'][0])
        with self.httpd.store.connect() as db:
            names = {p['name'] for p in self.server_mod.reminders.directory(db)}
        text = json.dumps(out, ensure_ascii=False)
        self.assertGreater(len(names), 5)
        self.assertEqual([n for n in names if n in text], [])
        self.assertNotIn('T0', text)

    def test_the_own_week_follows_covers_holidays_and_sunday(self):
        other = next(k for k in self.free() if k != 'T004')
        c = self.teacher(other)
        self.publish(other)
        mine, theirs = self.agent_week(), self.agent_week(c=c)
        self.assertEqual(mine['week'][0][0]['period'], 1)                         # every week as before
        self.assertNotIn(1, [x['period'] for x in mine['dates'][0]['lessons']])   # not on this Monday
        got = next(x for x in theirs['dates'][0]['lessons'] if x['period'] == 1)
        self.assertEqual((got['classes'], got['changed']), (['1-1'], True))
        self.assertIn(1, [x['period'] for x in mine['dates'][mine['days']]['lessons']])
        check = self.server_mod.hours
        keep = check.staff.records
        event = {'title': '가상', 'start': '2027-03-15', 'end': '2027-03-15', 'note': '', 'category': '휴업일'}
        try:
            check.staff.records = lambda db, kind: [event] if kind == 'event' else keep(db, kind)
            out = self.agent_week()
            day = next(d for d in out['dates'] if d['date'] == '2027-03-15')
            self.assertEqual((day['off'], day['lessons']), (True, []))
            self.assertFalse(out['dates'][0]['off'])
        finally:
            check.staff.records = keep
        self.at(9, 0, day=14)                       # a Sunday shows the week that comes
        self.assertEqual(self.agent_week()['dates'][0]['date'], '2027-03-15')

    def test_the_tray_already_in_use_gets_it(self):
        self.on()
        code = self.t.post('/api/reminders/code', {})[1]['code']

        def agent(method, path, body=None, token=''):
            conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
            conn.request(method, path, json.dumps(body) if body is not None else None,
                         {'Content-Type': 'application/json', 'Origin': f'http://127.0.0.1:{self.port}', **({'Authorization': 'Bearer ' + token} if token else {})})
            r = conn.getresponse()
            out = json.loads(r.read())
            conn.close()
            self.assertEqual(r.status, 200, out)
            return out
        token = agent('POST', '/api/agent/connect', {'code': code, 'name': '가상 PC'})['token']
        found = [a for a in agent('GET', '/api/agent/me', token=token)['alerts'] if a['when'] == '곧 수업']
        self.assertEqual(len(found), 1)
        out = agent('POST', '/api/agent/ack', {'keys': [found[0]['key']]}, token)
        self.assertEqual([a for a in out['alerts'] if a['when'] == '곧 수업'], [])

    def test_the_wish_goes_with_the_teacher(self):
        self.on()
        with self.httpd.store.connect() as db:
            self.server_mod.staff.release(db, 'T004')
            self.assertIsNone(db.execute("SELECT 1 FROM rm_bell WHERE staff_id='T004'").fetchone())
            db.rollback()


if __name__ == '__main__':
    unittest.main()
