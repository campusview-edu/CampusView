"""기기 대여: never more units than there are on any day, who may take a device back, and one notice a day.

The fictional sample school, with the clock pinned to Monday 8 March 2027.
"""
import sqlite3
import threading
import unittest
import urllib.request
from datetime import date, datetime, timedelta

from test_swaps import SwapBase
from test_trial import ADMIN, Base

TODAY = '2027-03-08'


class LoanTests(SwapBase):
    def setUp(self):
        super().setUp()
        self.day(TODAY)
        self.addCleanup(setattr, self.server_mod.reminders, 'NOW', None)
        self.sql("DELETE FROM ln_loans; DELETE FROM rm_news; DELETE FROM assets; DELETE FROM asset_history; DELETE FROM fx_tickets;"
                 "DELETE FROM settings WHERE key IN ('loans','grants','features');")
        self.a = self.admin()
        self.tab = self.asset(name='태블릿 보관함', kind='태블릿·단말기', qty=28)
        self.pc = self.asset(name='대여용 노트북', kind='노트북')

    def day(self, iso, hour=9):
        self.server_mod.reminders.NOW = datetime.fromisoformat(iso) + timedelta(hours=hour)

    def sql(self, text):
        db = sqlite3.connect(self.db_path)
        db.executescript(text)
        db.commit()
        db.close()

    def rows(self, text, *args):
        db = sqlite3.connect(self.db_path)
        out = db.execute(text, args).fetchall()
        db.close()
        return out

    def ok(self, answer):
        self.assertEqual(answer[0], 200, answer[1])
        return answer[1]

    def asset(self, **more):
        return self.ok(self.a.post('/api/devices/assets', {'qty': 1, 'status': '보관', 'b': 'main', 'f': 1, 'room': '정보실', **more}))['id']

    def borrow(self, c, item=None, first=TODAY, last=TODAY, **more):
        return c.post('/api/loans/borrow', {'item': item or self.pc, 'qty': 1, 'from': first, 'to': last, 'purpose': '발표 수업', **more})

    def left(self, c, first, last=None, item=None):
        return next(x['left'] for x in self.ok(c.get(f'/api/loans/free?from={first}&to={last or first}'))['items'] if x['id'] == (item or self.tab))

    def loans(self, c):
        return self.ok(c.get('/api/loans/list'))['loans']

    def news(self, c):
        return [x['title'] for x in self.ok(c.get('/api/reminders/me'))['alerts'] if x.get('news')]

    def settings(self, **s):
        return self.ok(self.a.post('/api/loans/settings', {'settings': s}))

    # ---------------------------------------------------------------- who
    def test_signed_in_people_only_and_in_their_own_name(self):
        out = self.client()
        self.assertEqual([out.get('/api/loans/list')[0], out.get(f'/api/loans/free?from={TODAY}&to={TODAY}')[0], self.borrow(out)[0]], [401, 401, 401])
        t = self.teacher('T001')
        self.assertEqual(t.post('/api/loans/borrow', {}, csrf='wrong')[0], 403)
        self.assertEqual(self.borrow(self.a)[0], 403)           # the administrator account is not a teacher
        self.assertFalse(self.ok(self.a.get('/api/loans/list'))['canBorrow'])
        made = self.ok(self.borrow(t, who='다른 사람', staff_id='T002'))['loans'][0]
        self.assertEqual((made['who'], made['mine'], made['state'], made['place']), ('김가람', True, 'out', '본관 1층 정보실'))
        self.assertEqual(self.loans(self.teacher('T002')), [])
        self.assertEqual([x['who'] for x in self.loans(self.a)], ['김가람'])

    # ---------------------------------------------------------------- how many
    def test_the_busiest_day_of_the_period_decides(self):
        a, b = self.teacher('T001'), self.teacher('T002')
        self.ok(self.borrow(a, self.tab, '2027-03-08', '2027-03-09', qty=20))
        self.ok(self.borrow(b, self.tab, '2027-03-11', '2027-03-12', qty=15))
        self.assertEqual([self.left(a, d) for d in ('2027-03-08', '2027-03-09', '2027-03-10', '2027-03-11', '2027-03-13')], [8, 8, 28, 13, 28])
        self.assertEqual(self.left(a, '2027-03-08', '2027-03-12'), 8, 'the two loans never meet, so they are not added up')
        status, out = self.borrow(a, self.tab, '2027-03-09', '2027-03-11', qty=9)
        self.assertEqual((status, '8대만' in out['error']), (409, True))
        self.ok(self.borrow(a, self.tab, '2027-03-09', '2027-03-11', qty=8))
        self.assertEqual([self.left(a, d) for d in ('2027-03-09', '2027-03-10', '2027-03-11')], [0, 20, 5])
        status, out = self.borrow(b, self.tab, '2027-03-09', '2027-03-09')
        self.assertEqual((status, '모두 빌려' in out['error']), (409, True))

    def test_many_people_at_the_same_moment(self):
        people = [self.teacher(f'T00{n}') for n in (1, 2, 4, 5)]
        got, gate = [], threading.Barrier(len(people))

        def go(c):
            gate.wait()
            got.append(self.borrow(c, self.tab, qty=10)[0])
        all_of_them = [threading.Thread(target=go, args=(c,)) for c in people]
        [t.start() for t in all_of_them]
        [t.join() for t in all_of_them]
        self.assertEqual(sorted(got), [200, 200, 409, 409])
        self.assertEqual(self.rows('SELECT SUM(qty) FROM ln_loans'), [(20,)])

    def test_a_late_loan_keeps_its_units(self):
        a, b = self.teacher('T001'), self.teacher('T002')
        self.ok(self.borrow(a))
        self.day('2027-03-10')
        self.assertEqual((self.loans(a)[0]['state'], self.loans(a)[0]['late']), ('late', 2))
        self.assertEqual(self.borrow(b, first='2027-03-10', last='2027-03-10')[0], 409)
        self.assertEqual(self.left(b, '2027-03-11', item=self.pc), 1, 'it is expected back by tomorrow')
        self.ok(a.post('/api/loans/return', {'id': self.loans(a)[0]['id']}))
        self.ok(self.borrow(b, first='2027-03-10', last='2027-03-10'))

    def test_fewer_units_than_are_lent(self):
        a = self.teacher('T001')
        self.ok(self.borrow(a, self.tab, qty=20))
        self.ok(self.a.post('/api/devices/assets', {'id': self.tab, 'name': '태블릿 보관함', 'kind': '태블릿·단말기', 'qty': 5, 'status': '보관'}))
        self.assertEqual(self.left(a, TODAY), 0)
        self.assertEqual(self.borrow(a, self.tab)[0], 409)

    # ---------------------------------------------------------------- input
    def test_wrong_input(self):
        t = self.teacher('T001')
        for more in ({'item': 'x'}, {'item': None}, {'item': ['x']}, {'qty': 0}, {'qty': -3}, {'qty': True}, {'qty': 1.5}, {'qty': '2'}, {'purpose': ' '}, {'purpose': 'x' * 61}, {'purpose': None},
                     {'from': '2027-03-07'}, {'from': 'x'}, {'from': None}, {'to': '20270308'}, {'to': '2027-03-07'}, {'to': '2027-03-22'}, {'from': '2027-04-08', 'to': '2027-04-08'}):
            status, out = t.post('/api/loans/borrow', {'item': self.pc, 'qty': 1, 'from': TODAY, 'to': TODAY, 'purpose': '수업', **more})
            self.assertEqual(status, 400, more)
        self.assertEqual(self.rows('SELECT * FROM ln_loans'), [])
        self.ok(self.borrow(t, last='2027-03-21'))               # 14 days with both ends
        self.ok(self.borrow(t, self.tab, '2027-04-07', '2027-04-20'))
        for q in ('', '?from=2027-03-09&to=2027-03-08', '?from=2027-03-08&to=x'):
            self.assertEqual(t.get('/api/loans/free' + q)[0], 400, q)
        for bad in ({}, {'id': 5}, {'id': 'x'}):
            self.assertEqual(t.post('/api/loans/return', bad)[0], 404)
        self.assertEqual((t.get('/api/loans/x')[0], t.post('/api/loans/x', {})[0]), (404, 404))

    def test_a_limit_of_open_loans(self):
        t = self.teacher('T001')
        self.server_mod.loans.MAX_OPEN = 2
        self.addCleanup(setattr, self.server_mod.loans, 'MAX_OPEN', 50)
        self.ok(self.borrow(t, self.tab))
        self.ok(self.borrow(t, self.tab))
        self.assertEqual(self.borrow(t, self.tab)[0], 400)

    # ---------------------------------------------------------------- which devices
    def test_stored_devices_or_the_schools_own_choice(self):
        t = self.teacher('T001')
        used, bad = self.asset(name='1학년 태블릿', kind='태블릿·단말기', qty=30, status='사용'), self.asset(name='고장난 것', kind='노트북', status='고장')
        names = lambda: {x['name']: (x['left'], x['problem']) for x in self.ok(t.get(f'/api/loans/free?from={TODAY}&to={TODAY}'))['items']}
        self.assertEqual(names(), {'태블릿 보관함': (28, ''), '대여용 노트북': (1, '')})
        self.assertEqual(self.borrow(t, used)[0], 400)
        self.assertEqual([t.get('/api/loans/settings')[0], t.post('/api/loans/settings', {'settings': {'days': 3}})[0]], [403, 403])
        out = self.settings(items=[used, bad, 'gone'], days=3, ahead=0)
        self.assertEqual((sorted(out['settings']['items']), {d['name'] for d in out['devices'] if d['on']}), (sorted([used, bad]), {'1학년 태블릿', '고장난 것'}))
        self.assertEqual(names(), {'1학년 태블릿': (30, ''), '고장난 것': (0, '고장')})
        self.assertEqual([self.borrow(t, bad)[0], self.borrow(t, self.pc)[0], self.borrow(t, used, last='2027-03-11')[0], self.borrow(t, used, '2027-03-09', '2027-03-09')[0]], [400] * 4)
        self.ok(self.borrow(t, used, last='2027-03-10'))
        for wrong in ({}, None, {'x': 1}, {'items': 'all'}, {'items': [1]}, {'days': 0}, {'days': True}, {'ahead': -1}, {'ahead': 201}):
            self.assertEqual(self.a.post('/api/loans/settings', {'settings': wrong})[0], 400, wrong)
        self.settings(items=None)
        self.assertEqual(set(names()), {'태블릿 보관함', '대여용 노트북'})

    def test_a_device_reported_broken_or_deleted_while_it_is_lent(self):
        t, b = self.teacher('T001'), self.teacher('T002')
        self.ok(self.borrow(t, last='2027-03-09'))
        self.ok(self.borrow(b, first='2027-03-11', last='2027-03-11'))
        self.ok(t.post('/api/faults/report', {'target': self.pc, 'what': '화면이 나오지 않습니다.'}))
        self.assertEqual([x['problem'] for x in self.loans(self.a)], ['점검 필요', '점검 필요'])
        self.assertEqual(self.borrow(b, first='2027-03-12', last='2027-03-12')[0], 400)
        self.ok(self.a.post('/api/devices/assets/delete', {'id': self.pc}))
        mine = self.loans(t)[0]
        self.assertEqual((mine['name'], mine['problem'], mine['place']), ('대여용 노트북', '기기 목록에서 지워짐', '본관 1층 정보실'))
        self.day('2027-03-09')
        self.assertEqual(len(self.news(t)), 1)
        self.ok(t.post('/api/loans/return', {'id': mine['id']}))
        self.assertEqual(self.loans(t)[0]['problem'], '')

    def test_the_device_itself_never_changes(self):
        t = self.teacher('T001')
        before = self.rows('SELECT * FROM assets'), self.rows('SELECT * FROM asset_history')
        self.ok(self.borrow(t))
        self.ok(t.post('/api/loans/return', {'id': self.loans(t)[0]['id']}))
        self.assertEqual((self.rows('SELECT * FROM assets'), self.rows('SELECT * FROM asset_history')), before)

    # ---------------------------------------------------------------- back
    def test_who_takes_it_back(self):
        t, other, keeper = self.teacher('T001'), self.teacher('T002'), self.teacher('T004')
        lid = self.ok(self.borrow(t, last='2027-03-09'))['id']
        self.assertEqual(other.post('/api/loans/return', {'id': lid})[0], 403)
        self.ok(self.a.post('/api/grants', {'cap': 'faults', 'rules': [{'type': 'person', 'who': 'T004'}]}))
        seen = self.ok(keeper.get('/api/loans/list'))
        self.assertEqual((seen['runs'], [x['id'] for x in seen['loans']]), (True, [lid]))
        out = self.ok(keeper.post('/api/loans/return', {'id': lid}))
        self.assertEqual((out['cancelled'], out['loans'][0]['state'], out['loans'][0]['returned'], out['loans'][0]['by']), (False, 'back', TODAY, '최라온'))
        self.assertEqual(self.news(t), ['빌린 기기를 돌려받았습니다'])
        self.assertEqual(t.post('/api/loans/return', {'id': lid})[0], 404)
        self.ok(self.borrow(other))

    def test_calling_it_off_before_the_first_day_leaves_no_record(self):
        t = self.teacher('T001')
        lid = self.ok(self.borrow(t, first='2027-03-10', last='2027-03-10'))['id']
        self.assertEqual(self.loans(t)[0]['state'], 'soon')
        self.assertTrue(self.ok(self.a.post('/api/loans/return', {'id': lid}))['cancelled'])
        self.assertEqual((self.loans(self.a), self.news(t)), ([], ['기기 대여가 취소되었습니다']))

    # ---------------------------------------------------------------- notices
    def test_one_notice_on_the_day_and_one_a_day_after(self):
        t = self.teacher('T001')
        lid = self.ok(self.borrow(t, last='2027-03-09'))['id']
        self.assertEqual(self.news(t), [])
        self.day('2027-03-09')
        self.assertEqual(self.news(t), ['오늘은 빌린 기기를 돌려주는 날입니다'])
        key = self.ok(t.get('/api/reminders/me'))['alerts'][0]['key']
        self.ok(t.post('/api/reminders/ack', {'keys': [key]}))
        self.day('2027-03-09', 15)
        self.assertEqual(self.news(t), [], 'read once, not told again that day')
        self.day('2027-03-10')
        self.assertEqual(self.news(t), ['빌린 기기를 돌려주세요(1일 지남)'])
        self.day('2027-03-11')
        self.assertEqual(self.news(t), ['빌린 기기를 돌려주세요(2일 지남)'], 'an unread one is replaced')
        self.ok(t.post('/api/loans/return', {'id': lid}))
        self.day('2027-03-12')
        self.assertEqual(self.news(t), [])

    def test_the_tray_hears_it_and_two_readers_get_one_notice(self):
        t = self.teacher('T001')
        code = self.ok(t.post('/api/reminders/code', {}))['code']
        token = self.ok(self.client().post('/api/agent/connect', {'code': code, 'name': 'PC'}))['token']
        self.ok(self.borrow(t))
        self.assertEqual(self.news(t), [], 'a loan of one day is not told the moment it is made')
        self.day(TODAY, 15)
        gate = threading.Barrier(2)

        def read(path, **headers):
            gate.wait()
            urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{self.port}{path}', headers=headers)).read()
        both = [threading.Thread(target=read, args=('/api/agent/me',), kwargs={'Authorization': f'Bearer {token}'}) for _ in range(2)]
        [x.start() for x in both]
        [x.join() for x in both]
        self.assertEqual(self.rows("SELECT title FROM rm_news WHERE staff_id='T001'"), [('오늘은 빌린 기기를 돌려주는 날입니다',)])

    # ---------------------------------------------------------------- the rest
    def test_feature_off(self):
        t = self.teacher('T001')
        self.ok(self.borrow(t))
        self.day(TODAY, 16)
        for f in ('loans', 'assets'):
            self.ok(self.a.post('/api/features', {'features': {f: 'off'}}))
            self.assertEqual((t.get('/api/loans/list')[0], self.borrow(t)[0], self.a.get('/api/loans/settings')[0]), (404, 404, 404), f)
            self.assertEqual(self.news(t), [])
            self.ok(self.a.post('/api/features', {'features': {f: 'on'}}))
        self.assertEqual((len(self.loans(t)), len(self.news(t))), (1, 1))

    def test_a_teacher_who_leaves(self):
        t = self.teacher('T016')
        self.ok(self.borrow(t))
        self.ok(self.borrow(t, self.tab, '2027-03-10', '2027-03-10', qty=28))
        # a new year's list without them says what they still have (not what is only booked)
        import base64
        blob = self.server_mod.devices.write_xlsx([{'name': '명렬', 'rows': [['이름', '부서'], ['새로온', '새해부']]}])
        missing = self.ok(self.a.post('/api/staff/admin/import', {'file': base64.b64encode(blob).decode()}))['missing']
        self.assertEqual({p['id']: len(p['borrowed']) for p in missing if p['borrowed']}, {'T016': 1})
        self.ok(self.a.post('/api/staff/admin/delete', {'kind': 'staff', 'id': 'T016'}))
        type(self).signed_in.pop('T016')
        [left] = self.loans(self.a)
        self.assertEqual((left['who'], left['state'], left['mine']), ('백지안', 'out', False))
        self.assertTrue(self.rows('SELECT staff_id FROM ln_loans')[0][0].startswith('T016#'))
        self.ok(self.a.post('/api/loans/return', {'id': left['id']}))


class OtherSchools(Base):
    def test_a_school_with_nothing_in_it(self):
        b = self.browser()
        b.enter('guest')
        b.post('/api/trial/leave', {})
        self.assertEqual(b.post('/api/setup', ADMIN)[0], 200)
        status, out = b.get('/api/loans/list')
        self.assertEqual((status, out['loans'], out['items']), (200, [], 0))
        now = date.today().isoformat()
        self.assertEqual(b.get(f'/api/loans/free?from={now}&to={now}')[1]['items'], [])
        self.assertEqual(b.get('/api/loans/settings')[1]['devices'], [])
        self.assertEqual(b.post('/api/loans/settings', {'settings': {'items': []}}, b.admin_csrf())[0], 200)

    def test_the_trial_school_has_loans_to_try(self):
        b = self.browser()
        b.enter('teacher')
        out = b.get('/api/loans/list')[1]
        self.assertEqual(([(x['qty'], x['state']) for x in out['loans']], out['items']), ([(1, 'out')], 1))


if __name__ == '__main__':
    unittest.main()
