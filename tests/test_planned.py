"""Automatic tests for a timetable confirmed ahead of time: it waits for its 기준일 and then turns by itself.

Only the fictional sample school is used. Standard library only:  python -m unittest discover -s tests -v
"""
import json
import sqlite3
import threading
import unittest
from datetime import date, datetime

from test_staff import INITIAL
from test_timetable import TimetableBase, workbook

HEAD = ['교사', '요일', '교시', '반', '과목']
MON, NEXT_MON = '2027-03-15', '2027-03-22'       # the new timetable starts on Wednesday 17 March
START = '2027-03-17'


class Planned(TimetableBase):
    def setUp(self):
        super().setUp()
        self.at(date(2027, 3, 9))
        if not hasattr(type(self), 'clean'):
            with self.httpd.store.connect() as db:
                type(self).clean = [tuple(r) for r in db.execute('SELECT * FROM tt_slots')], [tuple(r) for r in db.execute('SELECT * FROM tt_versions')]
        db = sqlite3.connect(self.db_path)
        db.executescript('DELETE FROM tt_slots; DELETE FROM tt_versions; DELETE FROM rm_news; DELETE FROM sw_bundles; DELETE FROM sw_changes; DELETE FROM rb_bookings;')
        for table, rows in zip(('tt_slots', 'tt_versions'), type(self).clean):
            db.executemany(f"INSERT INTO {table} VALUES({','.join('?' * len(rows[0]))})", rows)
        db.commit()
        db.close()
        self.httpd.store.attempts = {}
        self.a = self.admin()

    def at(self, day):
        m = self.server_mod
        m.timetable.TODAY = m.swaps.TODAY = m.bookings.TODAY = m.hours.TODAY = m.duties.TODAY = day
        m.swaps.NOW = datetime(day.year, day.month, day.day, 7)

    def ok(self, answer):
        self.assertEqual(answer[0], 200, answer[1])
        return answer[1]

    def draft(self, *lessons):
        rows = [HEAD] + [list(x) for x in lessons or (('김가람', '목', '1', '1-1', '국어'), ('김가람', '월', '2', '1-1', '국어'))]
        return self.ok(self.upload(self.a, workbook(('목록', rows, []))))['draft']['version']['id']

    def confirm(self, vid, day=START, label='새 시간표', **more):
        return self.a.post('/api/timetable/confirm', {'versionId': vid, 'baseDate': day, 'label': label, **more})

    def plan(self, *lessons, **more):
        vid = self.draft(*lessons)
        self.ok(self.confirm(vid, **more))
        return vid

    def data(self):
        return self.client().get('/api/timetable/data')[1]

    def news(self):
        db = sqlite3.connect(self.db_path)
        rows = db.execute("SELECT staff_id, title, note FROM rm_news WHERE tag='timetable' AND acked=0").fetchall()
        db.close()
        return {r[0]: r[1:] for r in rows}

    def test_it_waits_and_turns_by_itself(self):
        before = self.data()
        vid = self.plan()
        data = self.data()
        self.assertEqual((data['version'], data['slots']), (before['version'], before['slots']))
        self.assertEqual((data['next']['version']['id'], data['next']['version']['baseDate'], len(data['next']['slots'])), (vid, START, 2))
        self.assertTrue(data['next']['changed']['teacher'])
        self.assertEqual(self.standard_rows()['rev'], before['version']['id'])
        told = self.news()
        self.assertEqual(told['T001'][0], '3월 17일부터 내 시간표가 바뀝니다')
        self.assertIn('그날까지는 지금 시간표', told['T001'][1])
        m = self.manage()
        self.assertEqual((m['planned']['id'], m['current']['id'], m['draft']), (vid, before['version']['id'], None))
        self.assertNotIn(vid, [v['id'] for v in m['versions']])

        self.at(date(2027, 3, 16))
        self.assertEqual(self.data()['version']['id'], before['version']['id'])
        self.at(date(2027, 3, 18))                          # the server was off on the 17th
        data = self.data()
        self.assertEqual((data['version']['id'], data['version']['status']), (vid, 'current'))
        self.assertNotIn('next', data)
        self.assertEqual(self.news()['T001'][0], '내 시간표가 바뀌었습니다')
        m = self.manage()
        self.assertEqual([v['status'] for v in m['versions']], ['current', 'past'])
        self.assertEqual([x['action'] for x in m['log'][:2]], ['예약한 시간표 시작', '예약 확정'])

    def test_turning_happens_once(self):
        self.plan()
        self.at(date(2027, 3, 17))
        clients = [self.client() for _ in range(8)]
        threads = [threading.Thread(target=c.get, args=('/api/timetable/data',)) for c in clients]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(sum(x['action'] == '예약한 시간표 시작' for x in self.manage()['log'][:9]), 1)
        self.assertEqual(len(self.manage()['versions']), 2)

    def test_a_post_can_be_the_first_request_of_the_day(self):
        vid = self.plan()
        draft = self.draft(('김가람', '화', '1', '1-1', '국어'))
        self.at(date(2027, 3, 17))
        self.ok(self.confirm(draft, day='2027-03-17', label='고친 시간표'))
        self.assertEqual([v['id'] for v in self.manage()['versions'][:2]], [draft, vid])

    def test_an_older_plan_is_compared_with_the_one_it_follows(self):
        vid = self.plan()
        later = self.draft(('김가람', '화', '3', '1-1', '국어'))
        self.ok(self.confirm(later, day='2027-03-09', label='이번 주만'))         # a newer id comes into use before it
        self.assertEqual(self.data()['next']['version']['id'], vid)
        self.at(date(2027, 3, 17))
        data = self.data()
        self.assertEqual(data['version']['id'], vid)
        self.assertEqual(data['changed']['previous'], later)
        self.assertEqual(sorted(data['changed']['class']), ['1-1|0|2', '1-1|1|3', '1-1|3|1'])

    def test_one_plan_at_a_time(self):
        first = self.plan()
        second = self.draft(('박나래', '월', '1', '1-1', '수학'), ('김가람', '월', '2', '1-1', '국어'))
        status, out = self.confirm(second)
        self.assertEqual(status, 409, out)
        self.assertIn('3월 17일부터 쓰기로 예약한 「새 시간표」', out['error'])
        self.assertEqual(self.manage()['planned']['id'], first)
        self.ok(self.confirm(second, day='2027-03-18', replace=True))
        m = self.manage()
        self.assertEqual((m['planned']['id'], m['planned']['baseDate'], m['draft']), (second, '2027-03-18', None))

    def test_a_replaced_plan_tells_who_is_back_to_normal(self):
        rows = [r for r in self.standard_rows()['rows']]
        same = [r for r in rows]
        moved = [r for r in rows if not (r[0] == '김가람' and r is next(x for x in rows if x[0] == '김가람'))]
        full = ['교사', '요일', '교시', '반', '과목', '블록', '구분']
        def send(lessons):
            return self.ok(self.upload(self.a, workbook(('목록', [full] + lessons, []))))['draft']['version']['id']
        self.ok(self.confirm(send(moved)))
        self.assertEqual(set(self.news()), {'T001'})
        self.ok(self.confirm(send(same), replace=True))
        self.assertEqual(self.news()['T001'][0], '예정된 새 시간표가 고쳐졌습니다')

    def test_taking_a_plan_back(self):
        vid = self.plan()
        self.assertEqual(self.a.post('/api/timetable/unplan', {'versionId': vid + 5})[0], 404)
        self.assertEqual(self.client().post('/api/timetable/unplan', {'versionId': vid})[0], 401)
        other = self.draft()
        self.assertEqual(self.a.post('/api/timetable/unplan', {'versionId': vid})[0], 409)
        self.ok(self.a.post('/api/timetable/discard', {'versionId': other}))
        self.ok(self.a.post('/api/timetable/unplan', {'versionId': vid}))
        m = self.manage()
        self.assertEqual((m['planned'], m['draft']['version']['id'], m['draft']['version']['baseDate']), (None, vid, None))
        self.assertEqual(self.news()['T001'][0], '예정된 새 시간표가 취소되었습니다')
        self.at(date(2027, 3, 18))
        self.assertNotEqual(self.data()['version']['id'], vid)

    def test_dates(self):
        vid = self.draft()
        self.assertEqual(self.confirm(vid, day='2029-03-02')[0], 400)
        self.ok(self.confirm(vid, day='2027-03-09'))        # today: at once, as before
        self.assertEqual(self.data()['version']['id'], vid)

    def test_first_timetable_of_a_school(self):
        db = sqlite3.connect(self.db_path)
        db.executescript('DELETE FROM tt_slots; DELETE FROM tt_versions;')
        db.commit()
        db.close()
        vid = self.plan()
        data = self.data()
        self.assertEqual((data['version'], data['next']['version']['id']), (None, vid))
        self.assertEqual(self.news()['T001'][0], '새 시간표가 나왔습니다')
        self.assertIn('2027-03-17부터 쓰기로 예약', self.ok(self.a.get('/api/setup-steps'))['facts']['timetable'])
        self.at(date(2027, 3, 17))
        self.assertEqual(self.data()['version']['id'], vid)

    def test_swaps_and_bookings_follow_the_date(self):
        self.plan(('김가람', '월', '1', '1-1', '한문'), ('박나래', '월', '2', '1-1', '일본어'))
        plan = self.server_mod.swaps.build_plan
        with self.httpd.store.connect() as db:
            p = plan(db)[0]
            self.assertGreater(len(p.day(MON)), 10)
            self.assertGreater(len(p.day('2027-03-16')), 10)
            self.assertEqual(p.day('2027-03-17'), [])
            self.assertEqual([x['subject'] for x in p.day(NEXT_MON)], ['한문', '일본어'])
            self.assertEqual(self.server_mod.swaps.base(db, '2027-03-16')[0]['status'], 'current')
            self.assertEqual(self.server_mod.swaps.base(db, START)[0]['status'], 'planned')
            hours = self.server_mod.hours.versions(db)
            self.assertEqual((len(hours), hours[-1][0]), (2, START))
        self.set_initial()
        c, status, out = self.staff_login('T001', INITIAL, new='planned-pass')
        if status != 200:
            c, status, out = self.staff_login('T001', 'planned-pass')
        self.assertEqual(status, 200, out)
        found = self.ok(c.get(f'/api/swaps/candidates?date={NEXT_MON}&period=1&cls=1-1&teacher=T001'))
        self.assertEqual((found['lesson']['subject'], [x['subject'] for x in found['swaps']]), ('한문', ['일본어']))

    def swap(self, iso):
        """A cover recorded and approved on that Monday's first lesson of 1-1; returns (before, after) staff ids."""
        x = next(r for r in self.data()['slots'] if (r['d'], r['c'], r['k']) == (0, '1-1', '수업') and r['tid'])
        q = f'date={iso}&period={x["p"]}&cls=1-1&teacher={x["tid"]}&direct=1'
        cover = self.ok(self.a.get('/api/swaps/candidates?' + q))['covers'][0]
        out = self.ok(self.a.post('/api/swaps/item/add', {'direct': True, 'item': {'type': 'cover', 'cls': '1-1', 'date': iso, 'period': x['p'], 'teacher': x['tid'], 'cover': cover['key']}}))
        self.ok(self.a.post('/api/swaps/publish', {'bundleId': out['bundle']['id'], 'reason': '출장'}))
        return x['tid'], cover['key']

    def told(self, tag):
        db = sqlite3.connect(self.db_path)
        rows = db.execute('SELECT staff_id, title FROM rm_news WHERE tag=? AND acked=0', (tag,)).fetchall()
        db.close()
        return dict(rows)

    def test_approved_swaps_that_no_longer_fit_are_told(self):
        near, far = self.swap(MON), self.swap(NEXT_MON)
        vid = self.draft()
        out = self.ok(self.confirm(vid))
        self.assertEqual(out['lostSwaps'], 1)                       # 22 March; the one on the 15th is before the change
        self.assertEqual(self.told('swap:lost'), dict.fromkeys(far, '승인된 교체가 새 시간표와 맞지 않아 빠졌습니다'))
        self.assertEqual(len(self.ok(self.client().get(f'/api/swaps/week?start={MON}'))['changes']), 1)
        self.assertEqual(self.ok(self.client().get(f'/api/swaps/week?start={NEXT_MON}'))['changes'], [])
        self.assertEqual(len(self.ok(self.a.get('/api/swaps/manage'))['stale']), 1)
        self.assertEqual(self.ok(self.a.post('/api/timetable/unplan', {'versionId': vid}))['lostSwaps'], 0)
        self.assertEqual(set(self.told('swap:back')), set(far))
        self.assertEqual(len(self.ok(self.client().get(f'/api/swaps/week?start={NEXT_MON}'))['changes']), 1)

    def test_a_past_week_shows_the_timetable_of_that_week(self):
        self.swap(MON)
        monday = [x for x in self.data()['slots'] if x['d'] == 0]
        self.plan()
        self.assertEqual(self.ok(self.client().get(f'/api/swaps/week?start={MON}'))['old'], {})
        self.at(date(2027, 3, 18))
        week = self.ok(self.client().get(f'/api/swaps/week?start={MON}'))
        self.assertEqual(sorted(week['old']), [MON, '2027-03-16'])
        self.assertEqual(week['old'][MON], monday)
        self.assertEqual(len(week['changes']), 1, 'the cover of that Monday is still shown')
        self.assertEqual(self.ok(self.client().get(f'/api/swaps/week?start={NEXT_MON}'))['old'], {})

    def test_a_correction_with_an_earlier_day_hides_the_wrong_one(self):
        self.at(date(2027, 3, 20))
        wrong = self.draft(('김가람', '월', '1', '1-1', '틀림'))
        self.ok(self.confirm(wrong, day='2027-03-15'))
        right = self.draft(('김가람', '월', '1', '1-1', '맞음'))
        self.ok(self.confirm(right, day='2027-03-10'))
        with self.httpd.store.connect() as db:
            self.assertEqual([(d, r['id']) for d, r in self.server_mod.timetable.line(db)][1:], [('2027-03-10', right)])
            self.assertEqual([v[0] for v in self.server_mod.hours.versions(db)][1:], ['2027-03-10'])
            self.assertEqual(self.server_mod.swaps.build_plan(db)[0].day(NEXT_MON)[0]['subject'], '맞음')

    def test_a_timetable_confirmed_early_before_this_version_stays_in_use(self):
        db = sqlite3.connect(self.db_path)
        db.execute("UPDATE tt_versions SET base_date='2027-04-01', since=NULL WHERE status='current'")
        vid = db.execute("INSERT INTO tt_versions(status,label,source,file_name,layouts,base_date,notes,names,created_at,created_by,confirmed_at) "
                         "VALUES('past','옛 시간표','기타','','[]','2027-03-02','[]','{}','2020-01-01T00:00:00+00:00','x','2020-01-01T00:00:00+00:00')").lastrowid
        db.commit()
        db.close()
        with self.httpd.store.connect() as db:
            weeks = self.server_mod.swaps.Weeks(db)
            self.assertEqual(weeks.row('2027-03-09')['status'], 'current')
            self.assertEqual(weeks.row('2027-03-08')['id'], vid)

    def test_duties_and_exams_use_the_timetable_of_the_day(self):
        self.plan(('김가람', '월', '4', '1-1', '한문'), ('박나래', '화', '4', '1-1', '일본어'))
        duties, proctor = self.server_mod.duties, self.server_mod.proctor
        plan = {'from': MON, 'to': '2027-03-23', 'weekdays': [0, 1], 'unit': 'day', 'spots': [], 'start': '', 'end': '', 'periods': [4], 'who': [], 'off': [], 'carry': {}, 'skip': []}
        with self.httpd.store.connect() as db:
            now = {x['teacher_id'] for x in db.execute("SELECT s.teacher_id FROM tt_slots s JOIN tt_versions v ON v.id=s.version_id WHERE v.status='current' AND s.day=0 AND s.period=4") if x['teacher_id']}
            turns, duties.calendar = duties.calendar, lambda db, p: ({MON: [MON], NEXT_MON: [NEXT_MON]}, [])
            try:
                board = duties.Board(db, {'id': 'x'}, plan)
            finally:
                duties.calendar = turns
            self.assertEqual({who for who, d in board.teaching if d == MON}, now)
            self.assertEqual({who for who, d in board.teaching if d == NEXT_MON}, {'T001'})
            self.assertEqual(proctor.people_of(db, NEXT_MON)['T001']['lessons'], {(1, '한문')})
            self.assertNotEqual(proctor.people_of(db)['T001']['lessons'], {(1, '한문')})

    def hours(self, vid, hours):
        return self.a.post('/api/timetable/hours', {'versionId': vid, 'hours': hours})

    def test_periods_and_times_change_with_the_timetable(self):
        was = self.manage()['settings']
        vid = self.draft(('김가람', '월', '9', '1-1', '국어'))
        d = self.manage()['draft']
        self.assertEqual((d['canConfirm'], d['outsideCount']), (False, 1))
        self.assertEqual(self.confirm(vid)[0], 409)
        new = {'days': 5, 'defaultPeriods': 9, 'periods': {}, 'times': ['09:10', '10:10'], 'length': 45}
        self.ok(self.hours(vid, new))
        self.assertTrue(self.manage()['draft']['canConfirm'])
        self.ok(self.confirm(vid))
        m, data = self.manage(), self.data()
        self.assertEqual((m['settings'], m['planned']['hours']), (was, new))         # nothing changes before the day
        self.assertEqual((data['settings']['times'], data['next']['settings']['times']), (was['times'], new['times']))
        week = self.ok(self.client().get(f'/api/swaps/week?start={MON}'))
        self.assertEqual(sorted(week['hours']), ['2027-03-17', '2027-03-18', '2027-03-19', '2027-03-20', '2027-03-21'])
        with self.httpd.store.connect() as db:
            m = self.server_mod
            self.assertEqual(m.bookings.periods_on(db, NEXT_MON), 9)
            self.assertEqual(m.timetable.settings_on(db, '2027-03-16')['times'], was['times'])
            self.assertEqual(m.swaps.first_lesson(db, [{'date': NEXT_MON, 'period': 1}], 'lesson'), NEXT_MON + 'T09:10')
            self.assertEqual(m.swaps.first_lesson(db, [{'date': MON, 'period': 1}], 'lesson'), f'{MON}T{was["times"][0]}')
        self.assertEqual(self.hours(vid, {**new, 'defaultPeriods': 7})[0], 409)         # would leave the 9th lesson outside
        self.assertEqual(self.manage()['planned']['hours'], new)

        fixed = self.draft(('김가람', '월', '8', '1-1', '국어'))                          # a corrected file for the same day
        self.ok(self.confirm(fixed, replace=True))
        self.assertEqual(self.manage()['planned']['hours'], new)

        self.at(date(2027, 3, 17))
        s = self.manage()['settings']
        self.assertEqual({k: s[k] for k in new}, new)
        self.assertEqual({k: s[k] for k in s if k not in new}, {k: was[k] for k in was if k not in new})
        week = self.ok(self.client().get(f'/api/swaps/week?start={MON}'))
        self.assertEqual({d: h['times'] for d, h in week['hours'].items()}, {MON: was['times'], '2027-03-16': was['times']})
        self.ok(self.a.post('/api/timetable/settings', {'settings': {k: was[k] for k in new}}))

    def test_hours_of_a_draft(self):
        self.assertEqual(self.hours(1, None)[0], 404)                                  # the current one uses the school's settings
        vid = self.draft()
        self.assertEqual(self.client().post('/api/timetable/hours', {'versionId': vid, 'hours': None})[0], 401)
        self.assertEqual(self.hours(vid, {'visibility': 'staff'})[0], 400)
        self.assertEqual(self.hours(vid, {'times': ['25:00']})[0], 400)
        s = self.manage()['settings']
        same = {k: s[k] for k in ('days', 'defaultPeriods', 'periods', 'times', 'length')}
        self.ok(self.hours(vid, same))
        self.assertIsNone(self.manage()['draft']['version']['hours'])
        self.ok(self.hours(vid, {**same, 'length': 40}))
        again = self.draft()                                                            # a corrected file keeps what was written
        self.assertEqual(self.manage()['draft']['version']['hours']['length'], 40)
        self.ok(self.hours(again, None))
        self.assertIsNone(self.manage()['draft']['version']['hours'])
        self.ok(self.hours(again, {**same, 'length': 40}))
        self.ok(self.confirm(again, day='2027-03-09'))
        self.assertEqual(self.manage()['settings']['length'], 40)
        self.ok(self.a.post('/api/timetable/settings', {'settings': same}))


if __name__ == '__main__':
    unittest.main()
