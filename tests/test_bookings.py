"""특별실 예약: empty periods only, one booking per period, and what happens when the timetable changes underneath.

The fictional sample school, with the clock pinned to Monday 8 March 2027.
"""
import sqlite3
import threading
import unittest
from datetime import date

from test_swaps import MON, NEXT_MON, SwapBase

DAYS = [MON[:8] + f'{d:02d}' for d in range(8, 13)]


class BookingTests(SwapBase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.server_mod.bookings.TODAY = date(2027, 3, 8)

    def setUp(self):
        super().setUp()
        self.sql("DELETE FROM rb_bookings; DELETE FROM rm_news; DELETE FROM settings WHERE key='roomBooking';")
        self.rooms = {r['name']: r for r in self.ok(self.client().get('/api/staff/data'))['rooms']}
        self.lab = self.rooms['과학실']['id']

    def sql(self, text):
        db = sqlite3.connect(self.db_path)
        db.executescript(text)
        db.commit()
        db.close()

    def ok(self, answer):
        self.assertEqual(answer[0], 200, answer[1])
        return answer[1]

    def board(self, c, iso=MON, room=None):
        return self.ok(c.get(f'/api/bookings/board?date={iso}&room={room or self.lab}'))['rooms'][0]['cells']

    def free(self, c, room=None, days=DAYS):
        """(date, period) of the empty periods of a room."""
        return [(d, x['p']) for d in days for x in self.board(c, d, room) if not x['lessons'] and not x['booking']]

    def book(self, c, iso, periods, **more):
        return c.post('/api/bookings/book', {'room': self.lab, 'date': iso, 'periods': periods, 'purpose': '동아리 실험', **more})

    def settings(self, **s):
        return self.ok(self.admin().post('/api/bookings/settings', {'settings': s}))

    def news(self, sid):
        db = sqlite3.connect(self.db_path)
        rows = db.execute('SELECT title, note FROM rm_news WHERE staff_id=?', (sid,)).fetchall()
        db.close()
        return rows

    def test_signed_in_people_only(self):
        self.assertEqual(self.client().get(f'/api/bookings/board?date={MON}')[0], 401)
        self.assertEqual(self.client().post('/api/bookings/book', {})[0], 401)

    def test_special_rooms_are_open_and_lessons_are_in_the_way(self):
        c = self.teacher('T001')
        names = {r['name'] for r in self.ok(c.get(f'/api/bookings/board?date={MON}'))['rooms']}
        self.assertEqual(names, {'과학실', '컴퓨터실', '음악실', '체육관'})
        taken = next((d, x['p']) for d in DAYS for x in self.board(c, d) if x['lessons'])
        status, out = self.book(c, taken[0], [taken[1]])
        self.assertEqual(status, 409)
        self.assertIn('수업', out['error'])

    def test_book_see_and_cancel(self):
        a, b = self.teacher('T001'), self.teacher('T002')
        d, p = self.free(a)[0]
        self.assertEqual(len(self.ok(self.book(a, d, [p]))['booked']), 1)
        cell = next(x for x in self.board(b, d) if x['p'] == p)['booking']
        self.assertEqual((cell['name'], cell['purpose'], cell['mine'], cell['waiting']), ('김가람', '동아리 실험', False, False))
        status, out = self.book(b, d, [p])
        self.assertEqual((status, '김가람 예약' in out['error']), (409, True))
        self.assertEqual(b.post('/api/bookings/cancel', {'id': cell['id']})[0], 403)
        self.assertEqual([x['id'] for x in self.ok(a.get('/api/bookings/mine'))['mine']], [cell['id']])
        self.ok(a.post('/api/bookings/cancel', {'id': cell['id']}))
        self.assertEqual(self.news('T001'), [], 'nobody is told about their own doing')
        self.ok(self.book(b, d, [p]))

    def test_two_people_at_the_same_moment(self):
        a, b = self.teacher('T001'), self.teacher('T002')
        d, p = self.free(a)[0]
        got, gate = [], threading.Barrier(2)

        def go(c):
            gate.wait()
            got.append(self.book(c, d, [p])[0])
        both = [threading.Thread(target=go, args=(c,)) for c in (a, b)]
        [t.start() for t in both]
        [t.join() for t in both]
        self.assertEqual(sorted(got), [200, 409])

    def test_weekly_repeat_skips_what_is_taken_and_says_so(self):
        a, b = self.teacher('T001'), self.teacher('T002')
        d, p = next(x for x in self.free(a) if x[0] == MON)
        self.ok(self.book(b, NEXT_MON, [p]))
        out = self.ok(self.book(a, d, [p], until='2027-03-29'))
        self.assertEqual([x['date'] for x in out['booked']], ['2027-03-08', '2027-03-22', '2027-03-29'])
        self.assertEqual(len(out['skipped']), 1)
        self.assertIn('이나래 예약', out['skipped'][0]['text'])
        second = out['booked'][1]['id']
        self.assertEqual(self.ok(a.post('/api/bookings/cancel', {'id': second, 'series': True}))['count'], 2, 'from that week on')
        self.assertEqual([x['date'] for x in self.ok(a.get('/api/bookings/mine'))['mine']], [MON])

    def test_wrong_input(self):
        c = self.teacher('T001')
        p = self.free(c)[0][1]
        for more in ({'date': '2027-03-05'}, {'date': '2028-03-06'}, {'date': 'x'}, {'periods': []}, {'periods': [99]}, {'periods': [True]}, {'periods': 'all'},
                     {'purpose': ' '}, {'purpose': 'x' * 61}, {'room': self.rooms['행정실']['id']}, {'room': None}, {'until': '2027-03-01'}, {'date': '2027-03-14'}):
            self.assertEqual(c.post('/api/bookings/book', {'room': self.lab, 'date': MON, 'periods': [p], 'purpose': '실험', **more})[0], 400, more)

    def test_settings_choose_rooms_and_limits(self):
        c = self.teacher('T001')
        self.assertEqual(c.post('/api/bookings/settings', {'settings': {'ahead': 5}})[0], 403)
        self.settings(rooms=[self.lab], ahead=7, weekly=1)
        self.assertEqual(len(self.ok(c.get(f'/api/bookings/board?date={MON}'))['rooms']), 1)
        free = self.free(c)
        self.ok(self.book(c, *[free[0][0], [free[0][1]]]))
        status, out = self.book(c, free[1][0], [free[1][1]])
        self.assertEqual((status, '한 주에 1번까지' in out['error']), (409, True))
        self.assertEqual(self.book(c, '2027-03-22', [1])[0], 400)
        admin = self.admin()
        for bad in ({'ahead': 0}, {'weekly': True}, {'rooms': 'all'}, {'approval': 'x'}, {'other': 1}, {}):
            self.assertEqual(admin.post('/api/bookings/settings', {'settings': bad})[0], 400, bad)

    def test_the_teacher_in_charge_may_be_asked(self):
        self.settings(approval='manager')
        a, boss = self.teacher('T001'), self.teacher('T006')         # T006 is in charge of 과학실
        d, p = self.free(a)[0]
        self.assertTrue(self.ok(self.book(a, d, [p]))['waiting'])
        self.assertIn('확인해 주세요', self.news('T006')[0][0])
        ask = self.ok(boss.get('/api/bookings/mine'))['waiting']
        self.assertEqual(len(ask), 1)
        self.assertEqual(a.post('/api/bookings/accept', {'id': ask[0]['id']})[0], 403)
        self.ok(boss.post('/api/bookings/accept', {'id': ask[0]['id']}))
        self.assertIn('확인되었습니다', self.news('T001')[0][0])
        self.assertFalse(self.ok(a.get('/api/bookings/mine'))['mine'][0]['waiting'])
        d2, p2 = self.free(boss)[0]
        self.assertFalse(self.ok(self.book(boss, d2, [p2]))['waiting'], 'the one in charge asks nobody')

    def test_a_swap_that_brings_a_lesson_tells_the_owner_once_and_keeps_the_booking(self):
        a, admin = self.teacher('T001'), self.admin()
        # A 과학 lesson and a lesson of the same class that can change places with it, at a period the lab is free.
        free = set(self.free(a))
        found = None
        for d in DAYS:
            for x in self.board(a, d):
                for les in x['lessons']:
                    q = f'/api/swaps/candidates?date={d}&period={x["p"]}&cls={les["c"]}&teacher={self.key(les["t"])}&direct=1'
                    status, out = admin.get(q)
                    hit = [s for s in out.get('swaps', []) if (s['date'], s['period']) in free] if status == 200 else []
                    if hit:
                        found = (d, x['p'], les, hit[0])
                        break
                if found:
                    break
            if found:
                break
        self.assertIsNotNone(found)
        d, p, les, other = found
        self.ok(self.book(a, other['date'], [other['period']]))
        bundle = self.ok(admin.post('/api/swaps/item/add', {'direct': True, 'item': {'type': 'swap', 'date': d, 'period': p, 'cls': les['c'], 'teacher': self.key(les['t']),
                                                            'date2': other['date'], 'period2': other['period'], 'teacher2': other['teacher']}}))['bundle']
        self.ok(admin.post('/api/swaps/publish', {'bundleId': bundle['id'], 'reason': '시험'}))
        told = [n for n in self.news('T001') if '수업이 생겼습니다' in n[0]]
        self.assertEqual(len(told), 1)
        self.assertIn('과학실', told[0][1])
        mine = self.ok(a.get('/api/bookings/mine'))['mine']
        self.assertEqual([(m['date'], m['clash']) for m in mine], [(other['date'], True)])
        self.ok(admin.post('/api/swaps/revoke', {'bundleId': bundle['id'], 'note': ''}))
        self.assertFalse(self.ok(a.get('/api/bookings/mine'))['mine'][0]['clash'])

    def key(self, name):
        return next(p['id'] for p in self.ok(self.client().get('/api/staff/data'))['staff'] if p['name'] == name)

    def event(self, admin, **item):
        return self.ok(admin.post('/api/staff/admin/save', {'kind': 'event', 'item': {'end': '', **item}}))

    def test_after_school_saturday_and_vacation(self):
        c, admin = self.teacher('T001'), self.admin()
        sat = '2027-03-13'
        cells = {x['label']: x for x in self.board(c, MON)}
        self.assertEqual(cells['방과 후 1']['lessons'], [])
        self.assertEqual(self.ok(self.book(c, MON, [101]))['booked'][0]['period'], 101)
        self.assertEqual(self.ok(c.get('/api/bookings/mine'))['mine'][0]['label'], '방과 후 1')
        self.ok(self.book(c, sat, [1, 102]))
        self.assertEqual(self.book(c, '2027-03-14', [101])[0], 400)
        # a vacation: the periods with lessons are empty; a holiday inside it is closed and a repeat jumps over it
        try:
            self.event(admin, title='봄방학', category='방학', start='2027-03-15', end='2027-03-26')
            self.event(admin, title='개교기념일', category='휴업일', start='2027-03-22')
            self.event(admin, title='3학년 휴업', category='휴업일', start='2027-03-10', note='대상: 3학년')
            busy = next(x['p'] for x in self.board(c, MON) if x['lessons'])
            self.assertEqual([x for x in self.board(c, '2027-03-15') if x['lessons']], [])
            out = self.ok(self.book(c, '2027-03-15', [busy], until='2027-03-29'))
            self.assertEqual([x['date'] for x in out['booked']], ['2027-03-15'])
            self.assertIn('개교기념일', out['skipped'][0]['text'])
            self.assertIn('수업', out['skipped'][1]['text'])
            day = self.ok(c.get(f'/api/bookings/board?date=2027-03-22&room={self.lab}'))
            self.assertEqual((day['closed'], day['canBook']), ('개교기념일', False))
            self.assertEqual(self.ok(c.get('/api/bookings/board?date=2027-03-10'))['off'], '')
            # the vacation is called off: the lesson is back under the booking and its owner is told
            spring = next(e for e in self.ok(c.get('/api/staff/data'))['events'] if e['title'] == '봄방학')
            self.assertEqual([n for n in self.news('T001') if '수업이 생겼습니다' in n[0]], [])
            self.ok(admin.post('/api/staff/admin/delete', {'kind': 'event', 'id': spring['id']}))
            self.assertEqual(len([n for n in self.news('T001') if '수업이 생겼습니다' in n[0]]), 1)
        finally:
            for e in self.ok(c.get('/api/staff/data'))['events']:
                if e['title'] in ('봄방학', '개교기념일', '3학년 휴업'):
                    self.ok(admin.post('/api/staff/admin/delete', {'kind': 'event', 'id': e['id']}))
        # settings: a slot in use stays, a new one gets its own number, Saturday can be closed
        post = lambda **s: admin.post('/api/bookings/settings', {'settings': s})
        self.assertEqual(post(after=[])[0], 400)
        self.assertEqual(post(after=[{'name': '방과 후', 'time': '25:00'}])[0], 400)
        got = self.ok(post(saturday=False, after=[{'id': 101, 'name': '동아리', 'time': '17:30'}, {'id': 102, 'name': '방과 후 2', 'time': ''}, {'id': 0, 'name': '저녁', 'time': ''}]))
        self.assertEqual([a['id'] for a in got['settings']['after']], [101, 102, 103])
        self.assertEqual(self.ok(c.get(f'/api/bookings/board?date={sat}'))['closed'], '토요일')
        self.assertEqual({x['label'] for x in self.board(c, MON) if x['booking']}, {'동아리'})

    def test_feature_off_and_a_teacher_who_leaves(self):
        a, admin = self.teacher('T016'), self.admin()
        d, p = self.free(a)[-1]
        self.ok(self.book(a, d, [p]))
        self.ok(admin.post('/api/features', {'features': {'booking': 'off'}}))
        self.assertEqual(a.get('/api/bookings/mine')[0], 404)
        self.ok(admin.post('/api/features', {'features': {'booking': 'on'}}))
        db = sqlite3.connect(self.db_path)
        db.execute("INSERT INTO rb_bookings VALUES('old','r','2020-03-02',1,'T016','백지안','지난 일','','ok',0,'')")
        db.commit()
        db.close()
        self.ok(admin.post('/api/staff/admin/delete', {'kind': 'staff', 'id': 'T016'}))
        type(self).signed_in.pop('T016')
        db = sqlite3.connect(self.db_path)
        left = db.execute('SELECT staff_id, name, date FROM rb_bookings').fetchall()
        db.close()
        self.assertEqual([(x[0].startswith('T016#'), x[1], x[2]) for x in left], [(True, '백지안', '2020-03-02')])


if __name__ == '__main__':
    unittest.main()
