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


if __name__ == '__main__':
    unittest.main()
