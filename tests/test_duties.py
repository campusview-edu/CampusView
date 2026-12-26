"""당번표: which days count, the musts, even numbers, changes by hand, trades between teachers, notices, who sees what.

The fictional sample school, with the clock pinned to Monday 8 March 2027.
"""
import io
import json
import random
import sqlite3
import time
import unittest
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

from test_swaps import SwapBase

POOL = ['T002', 'T003', 'T004', 'T005', 'T006']
PLAN = {'from': '2027-03-15', 'to': '2027-04-09', 'weekdays': [0, 1, 2, 3, 4], 'unit': 'day', 'spots': [{'name': '식당', 'need': 1}], 'start': '12:20', 'end': '13:00',
        'periods': [], 'gap': 1, 'who': POOL, 'off': [], 'days': {}}


class Duties(SwapBase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.server_mod.duties.TODAY = date(2027, 3, 8)

    def setUp(self):
        super().setUp()
        self.server_mod.duties.TODAY = date(2027, 3, 8)
        self.server_mod.reminders.NOW = datetime(2027, 3, 8, 9, 0)
        for t in ('du_tables', 'du_seats', 'du_asks', 'du_acks', 'rm_news'):
            self.sql(f'DELETE FROM {t}')

    def sql(self, text, *args):
        db = sqlite3.connect(self.db_path)
        rows = db.execute(text, args).fetchall()
        db.commit()
        db.close()
        return rows

    def ok(self, answer):
        self.assertEqual(answer[0], 200, answer[1])
        return answer[1]

    def make(self, c, **plan):
        return self.ok(c.post('/api/duties/create', {'name': '급식 지도', 'plan': {**PLAN, **plan}}))

    def do(self, c, x, action, **more):
        return c.post('/api/duties/' + action, {'id': x['id'], 'rev': x['rev'], **more})

    def opened(self, c, seed=1, **plan):
        x = self.make(c, **plan)
        x = self.ok(self.do(c, x, 'assign', again=True, seed=seed))
        return self.ok(self.do(c, x, 'publish'))

    def held(self, x):
        return [(r['turn'], s['who']) for r in x['rows'] for spot in r['spots'] for s in spot if s['who']]

    def news(self, sid):
        return self.sql("SELECT title, note FROM rm_news WHERE staff_id=? AND tag LIKE 'dut%' ORDER BY rowid", sid)

    def test_even_numbers_with_days_in_between(self):
        c = self.teacher('T001')
        x = self.ok(self.do(c, self.make(c, spots=[{'name': '식당', 'need': 1}, {'name': '복도', 'need': 1}]), 'assign', again=True, seed=3))
        held = self.held(x)
        self.assertEqual((len(x['rows']), len(held), x['gaps'], x['bad']), (20, 40, 0, 0))
        self.assertEqual(len(held), len(set(held)))                          # nobody twice on one day
        self.assertEqual({p['count'] for p in x['people']}, {8})
        self.assertEqual(x, self.ok(c.get('/api/duties/table?id=' + x['id'])) | {'told': 0})
        # one a day for five people: nobody two days running
        x = self.ok(self.do(c, self.make(c), 'assign', again=True, seed=3))
        for p in POOL:
            days = sorted(date.fromisoformat(t) for t, w in self.held(x) if w == p)
            self.assertTrue(all((b - a).days > 1 for a, b in zip(days, days[1:])), (p, days))

    def test_the_musts_hold_and_too_few_people_leave_empty_seats(self):
        c = self.teacher('T001')
        off = [{'who': p, 'weekday': 0} for p in POOL] + [{'who': 'T002', 'from': '2027-03-15', 'to': '2027-04-02'}]
        x = self.ok(self.do(c, self.make(c, off=off), 'assign', again=True, seed=1))
        self.assertEqual(x['gaps'], 4)                                       # the Mondays
        self.assertTrue(all(t >= '2027-04-05' for t, w in self.held(x) if w == 'T002'))
        counts = {p['id']: p['count'] for p in x['people']}
        self.assertEqual(sorted(counts.values()), [3, 3, 3, 3, 4])           # T002 catches up in the last week
        code, out = self.do(c, x, 'publish')
        self.assertEqual((code, '빈자리가 4곳' in out['error']), (409, True))
        self.assertTrue(self.ok(self.do(c, x, 'publish', gaps=True))['open'])

    def test_teaching_in_the_period_and_another_duty_at_the_same_hour(self):
        c = self.teacher('T001')
        teaching = {(r[0], r[1]) for r in self.sql("SELECT s.teacher_id, s.day FROM tt_slots s JOIN tt_versions v ON v.id=s.version_id WHERE v.status='current' AND s.period IN (3,4)")}
        self.assertTrue(any(w in POOL for w, _ in teaching))
        first = self.opened(c, periods=[3, 4])
        for t, w in self.held(first):
            self.assertNotIn((w, date.fromisoformat(t).weekday()), teaching)
        x = self.ok(self.do(c, self.make(c, start='12:40', end='13:10'), 'assign', again=True, seed=1))
        self.assertFalse(set(self.held(x)) & set(self.held(first)))
        x = self.ok(self.do(c, self.make(c, start='08:00', end='08:30', who=['T002']), 'assign', again=True, seed=1))
        self.assertEqual(x['gaps'], 0)                                       # another hour does not clash

    def test_holidays_fall_out_and_single_days_can_be_changed(self):
        a, c = self.admin(), self.teacher('T001')
        self.ok(a.post('/api/staff/admin/save', {'kind': 'event', 'item': {'title': '재량휴업일', 'category': '휴업일', 'start': '2027-03-17', 'end': '2027-03-17'}}))
        x = self.make(c)
        self.assertEqual([(o['date'], o['why']) for o in x['out']], [('2027-03-17', '재량휴업일')])
        x = self.ok(self.do(c, x, 'day', date='2027-03-17', on=True))
        self.assertIn('2027-03-17', [r['turn'] for r in x['rows']])
        x = self.ok(self.do(c, x, 'day', date='2027-03-18', on=False))
        self.assertEqual(x['out'], [{'date': '2027-03-18', 'why': '직접 뺌'}])
        x = self.ok(self.do(c, x, 'day', date='2027-03-20', on=True))        # a Saturday event
        self.assertIn('2027-03-20', [r['turn'] for r in x['rows']])
        self.assertEqual(self.do(c, x, 'day', date='2027-05-20', on=True)[0], 400)
        self.sql("DELETE FROM staff_records WHERE kind='event' AND payload LIKE '%재량휴업일%'")

    def test_a_week_at_a_time(self):
        c = self.teacher('T001')
        x = self.ok(self.do(c, self.make(c, unit='week', gap=1), 'assign', again=True, seed=1))
        self.assertEqual([(r['turn'], len(r['days'])) for r in x['rows']], [('2027-03-15', 5), ('2027-03-22', 5), ('2027-03-29', 5), ('2027-04-05', 5)])
        self.assertEqual(sorted(p['count'] for p in x['people']), [0, 1, 1, 1, 1])
        x = self.ok(self.do(c, x, 'save', plan={**x['plan'], 'unit': 'day'}))
        self.assertEqual(x['held'], 0)                                       # a week is not a day
        x = self.opened(c, unit='week')
        self.assertEqual(self.do(c, x, 'save', plan={**x['plan'], 'unit': 'day'})[0], 400)

    def test_by_hand_filling_up_and_starting_over_in_the_middle(self):
        c, b = self.teacher('T001'), self.teacher('T002')
        x = self.opened(c)
        turn, spot = x['rows'][1]['turn'], x['spots'][0]['id']
        was = x['rows'][1]['spots'][0][0]['who']
        other = next(p for p in POOL if p != was)
        self.sql('DELETE FROM rm_news')
        found = self.ok(c.get(f'/api/duties/options?id={x["id"]}&turn={turn}&spot={spot}&n=0'))['people']
        self.assertNotIn(was, [p['id'] for p in found])
        self.assertEqual(self.do(b, x, 'put', turn=turn, spot=spot, n=0, who=other)[0], 403)
        x = self.ok(self.do(c, x, 'put', turn=turn, spot=spot, n=0, who=other))
        self.assertEqual(x['told'], 2)
        self.assertEqual([len(self.news(p)) for p in (was, other)], [1, 1])
        self.assertEqual(self.do(c, {**x, 'rev': 1}, 'put', turn=turn, spot=spot, n=0, who='')[0], 409)
        # someone from outside the list, put there by hand, stays when only the gaps are filled
        x = self.ok(self.do(c, x, 'put', turn=turn, spot=spot, n=0, who='T010'))
        x = self.ok(self.do(c, x, 'put', turn=x['rows'][4]['turn'], spot=spot, n=0, who=''))
        x = self.ok(self.do(c, x, 'assign', again=False, seed=1))
        self.assertEqual((x['gaps'], x['rows'][1]['spots'][0][0]['who']), (0, 'T010'))
        # two weeks on: what has begun is not touched by a new draw, and the numbers still count it
        self.server_mod.duties.TODAY = date(2027, 3, 24)
        before = [t for t in self.held(x) if t[0] < '2027-03-24']
        x = self.ok(self.do(c, x, 'save', plan={**x['plan'], 'who': POOL[1:]}))
        self.assertTrue(x['dropped'])
        x = self.ok(self.do(c, x, 'assign', again=True, seed=9))
        self.assertEqual([t for t in self.held(x) if t[0] < '2027-03-24'], before)
        self.assertNotIn('T002', [w for t, w in self.held(x) if t >= '2027-03-24'])
        self.assertEqual(self.do(c, x, 'put', turn='2027-03-15', spot=spot, n=0, who='')[0], 400)
        self.assertEqual(self.do(c, x, 'day', date='2027-03-15', on=False)[0], 400)

    def test_teachers_trade_between_themselves(self):
        c, b, d = self.teacher('T001'), self.teacher('T002'), self.teacher('T003')
        x = self.opened(c)
        mine = {w: t for t, w in reversed(self.held(x))}
        self.assertEqual(b.post('/api/duties/ask', {'id': x['id'], 'turn': mine['T003'], 'to': 'T003'})[0], 409)      # not mine
        found = self.ok(b.get(f'/api/duties/partners?id={x["id"]}&turn={mine["T002"]}'))['people']
        self.assertEqual({p['id'] for p in found}, set(POOL) - {'T002'})
        self.assertIn(mine['T003'], [k['turn'] for p in found if p['id'] == 'T003' for k in p['backs']])
        self.sql('DELETE FROM rm_news')
        self.ok(b.post('/api/duties/ask', {'id': x['id'], 'turn': mine['T002'], 'to': 'T003', 'back': mine['T003']}))
        self.assertIn('바꿔 달라는', self.news('T003')[0][0])
        a = self.ok(d.get('/api/duties/mine'))['asks'][0]
        self.assertEqual(self.ok(c.get('/api/duties/mine'))['asks'], [])
        self.assertEqual(c.post('/api/duties/answer', {'ask': a['id'], 'yes': True})[0], 404)
        self.assertEqual(b.post('/api/duties/answer', {'ask': a['id'], 'yes': True})[0], 404)       # nobody accepts for someone else
        self.assertTrue(self.ok(d.post('/api/duties/answer', {'ask': a['id'], 'yes': True}))['done'])
        now = dict(self.held(self.ok(c.get('/api/duties/table?id=' + x['id']))))
        self.assertEqual((now[mine['T002']], now[mine['T003']]), ('T003', 'T002'))
        self.assertEqual([len(self.news(p)) for p in ('T001', 'T002')], [1, 1])
        # a request that the table has overtaken cannot be accepted
        x = self.ok(c.get('/api/duties/table?id=' + x['id']))
        self.ok(b.post('/api/duties/ask', {'id': x['id'], 'turn': mine['T003'], 'to': 'T004'}))
        aid = self.ok(b.get('/api/duties/list'))['asks'][0]['id']
        self.ok(self.do(c, x, 'put', turn=mine['T003'], spot=x['spots'][0]['id'], n=0, who=''))
        self.assertEqual(self.teacher('T004').post('/api/duties/answer', {'ask': aid, 'yes': True})[0], 409)
        self.assertEqual(self.ok(b.get('/api/duties/list'))['asks'], [])

    def test_saying_no_and_taking_back(self):
        c, b, d = self.teacher('T001'), self.teacher('T002'), self.teacher('T003')
        x = self.opened(c)
        turn = next(t for t, w in self.held(x) if w == 'T002')
        for who, told in ((d, 1), (b, 0)):
            self.sql('DELETE FROM rm_news')
            self.ok(b.post('/api/duties/ask', {'id': x['id'], 'turn': turn, 'to': 'T003'}))
            aid = self.ok(d.get('/api/duties/mine'))['asks'][0]['id']
            self.assertFalse(self.ok(who.post('/api/duties/answer', {'ask': aid, 'yes': False}))['done'])
            self.assertEqual(len(self.news('T002')), told)
            self.assertEqual(self.news('T003'), [])                          # nothing left to answer
        self.assertEqual(dict(self.held(self.ok(c.get('/api/duties/table?id=' + x['id']))))[turn], 'T002')

    def test_drafts_are_private_and_the_open_table_is_for_signed_in_staff(self):
        c, b = self.teacher('T001'), self.teacher('T002')
        x = self.ok(self.do(c, self.make(c), 'assign', again=True, seed=1))
        self.assertEqual(b.get('/api/duties/table?id=' + x['id'])[0], 404)
        self.assertEqual(self.ok(b.get('/api/duties/list'))['tables'], [])
        self.assertEqual(self.ok(b.get('/api/duties/mine'))['duties'], [])
        self.assertEqual(self.ok(self.admin().get('/api/duties/table?id=' + x['id']))['canManage'], True)
        self.ok(self.do(c, x, 'publish'))
        seen = self.ok(b.get('/api/duties/table?id=' + x['id']))
        self.assertNotIn('plan', seen)
        self.assertNotIn('T00', json.dumps(seen['rows']))                    # names, no codes and no reasons
        self.assertEqual(len(self.ok(b.get('/api/duties/mine'))['duties']), 4)
        self.assertEqual(self.client().get('/api/duties/list')[0], 401)
        x = self.ok(c.get('/api/duties/table?id=' + x['id']))
        self.assertEqual(self.do(b, x, 'delete')[0], 403)
        self.ok(self.do(c, x, 'delete'))
        self.assertIn('없어졌습니다', self.news('T002')[-1][0])

    def test_the_day_before_and_the_day_itself(self):
        c, b = self.teacher('T001'), self.teacher('T002')
        self.opened(c, **{'from': '2027-03-15', 'to': '2027-03-15', 'who': ['T002']})
        self.sql('DELETE FROM rm_news')
        rem, du = self.server_mod.reminders, self.server_mod.duties

        def told(*at):
            rem.NOW, du.TODAY = datetime(*at), date(*at[:3])
            return [a for a in self.ok(b.get('/api/reminders/me'))['alerts'] if a.get('about') == 'duties']
        self.assertEqual(told(2027, 3, 11, 9), [])
        self.assertEqual(told(2027, 3, 12, 7), [])
        friday = told(2027, 3, 12, 8)                                        # Monday's duty is told on Friday
        self.assertEqual((friday[0]['title'], friday[0]['note']), ('3월 15일(월) 급식 지도 당번입니다', '3월 15일(월) 12:20~13:00 식당'))
        self.ok(b.post('/api/reminders/ack', {'keys': [friday[0]['key']]}))
        self.assertEqual(told(2027, 3, 12, 9), [])
        self.assertEqual(told(2027, 3, 15, 8)[0]['title'], '오늘 급식 지도 당번입니다')
        self.assertEqual(told(2027, 3, 15, 13), [])                          # over
        rem.NOW, du.TODAY = datetime(2027, 3, 8, 9), date(2027, 3, 8)

    def test_the_next_table_goes_on_with_the_numbers(self):
        c = self.teacher('T001')
        x = self.opened(c, **{'to': '2027-03-17'})                           # three days for five people
        had = {w for _, w in self.held(x)}
        y = self.ok(c.post('/api/duties/create', {'name': '4월', 'from': x['id'], 'plan': {**PLAN, 'from': '2027-04-05', 'to': '2027-04-06'}}))
        y = self.ok(self.do(c, y, 'assign', again=True, seed=1))
        self.assertEqual({w for _, w in self.held(y)}, set(POOL) - had)
        self.assertEqual(self.teacher('T002').post('/api/duties/create', {'name': 'x', 'from': x['id'], 'plan': PLAN})[0], 400)

    def test_bad_input(self):
        c = self.teacher('T001')
        for plan in ({'weekdays': []}, {'to': '2027-03-01'}, {'to': '2029-03-01'}, {'spots': []}, {'spots': [{'name': 'a', 'need': 11}]}, {'spots': [{'name': 'a', 'need': 1}] * 2}, {'end': ''},
                     {'end': '12:00'}, {'unit': 'x'}, {'gap': 99}, {'periods': [0]}, {'off': [{'who': 'T002'}]}, {'days': {'2027-03-15': 1}}, {'who': 'T002'}, {'weekdays': [True]}):
            self.assertEqual(c.post('/api/duties/create', {'name': 'x', 'plan': {**PLAN, **plan}})[0], 400, plan)
        x = self.make(c, who=['T002', 'nobody', 'T002'])
        self.assertEqual(x['plan']['who'], ['T002'])
        self.assertEqual(self.do(c, x, 'publish')[0], 400)
        self.assertEqual(self.do(c, self.make(c, who=[]), 'assign', again=True)[0], 400)

    def test_excel(self):
        c = self.teacher('T001')
        x = self.opened(c)
        with self.httpd.store.connect() as con:
            blob = self.server_mod.duties.export_xlsx(con, con.execute('SELECT * FROM du_tables').fetchone())
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            text = z.read('xl/worksheets/sheet1.xml').decode()
        self.assertIn('급식 지도 당번표', text)
        self.assertIn(x['rows'][0]['spots'][0][0]['name'], text)

    def test_a_deleted_teacher_leaves_coming_seats_empty(self):
        c = self.teacher('T001')
        x = self.opened(c)
        self.server_mod.duties.TODAY = date(2027, 3, 24)
        with self.httpd.store.connect() as con:
            self.server_mod.duties.release(con, 'T004', 'T004#x')
            con.commit()
        left = self.sql("SELECT turn, staff_id, name FROM du_seats WHERE staff_id LIKE 'T004%'")
        self.assertTrue(left and all(t < '2027-03-24' and s == 'T004#x' for t, s, _ in left))
        self.assertNotIn('T004', json.loads(self.sql('SELECT plan FROM du_tables')[0][0])['who'])
        self.assertTrue(self.ok(c.get('/api/duties/table?id=' + x['id']))['gaps'])


class Fill(unittest.TestCase):
    """The numbers themselves, against a brute force on small cases, and the time on a large one."""

    def board(self, days, people, may):
        class B:
            pass
        import importlib.util
        spec = importlib.util.spec_from_file_location('duties_alone', Path(__file__).resolve().parent.parent / 'app/server/duties.py')
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        m.TODAY = date(2027, 1, 1)
        b = m.Board.__new__(m.Board)
        turns = [(date(2027, 3, 1) + timedelta(days=k)).isoformat() for k in range(days)]
        b.turns, b.pool, b.at, b.before = {t: [t] for t in turns}, people, {}, dict.fromkeys(people, 0)
        b.plan = {'gap': 2, 'unit': 'day'}
        b.why_not = lambda who, turn, without=(): '' if who in may[turn] and not any(s[0] == turn and p == who and s not in without for s, p in b.at.items()) else 'x'
        return m, b, turns

    def test_as_even_as_it_can_be(self):
        import itertools
        for seed in range(40):
            rnd = random.Random(seed)
            people = list('abc')
            turns = [(date(2027, 3, 1) + timedelta(days=k)).isoformat() for k in range(7)]
            may = {t: rnd.sample(people, rnd.randint(1, 3)) for t in turns}
            m, b, _ = self.board(7, people, may)
            b.seats = [(t, 's', 0) for t in turns]
            m.fill(b, True, seed)
            got = sorted(b.counts().values())
            best = min((sum(n * n for n in (pick.count(p) for p in people)) for pick in itertools.product(*(may[t] for t in turns))))
            self.assertEqual(sum(n * n for n in got), best, (seed, got))
            self.assertTrue(all(b.at[s] in may[s[0]] for s in b.seats))

    def test_a_year_for_a_large_school_is_quick(self):
        rnd = random.Random(1)
        people = [f'p{k}' for k in range(120)]
        turns = [(date(2027, 3, 1) + timedelta(days=k)).isoformat() for k in range(200)]
        m, b, _ = self.board(200, people, {t: set(rnd.sample(people, 70)) for t in turns})
        b.seats = [(t, 's', n) for t in turns for n in range(6)]
        at = time.time()
        m.fill(b, True, 1)
        self.assertLess(time.time() - at, 8)
        self.assertEqual(set(b.counts().values()), {10})


if __name__ == '__main__':
    unittest.main()
