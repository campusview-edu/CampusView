"""Automatic tests for 하루 비우기, 선택군 전체 바꾸기, 근무 조건 and the monthly list of covers. Fictional sample school, clock pinned to 8 March 2027."""
import json
import sqlite3
import unittest
from datetime import date

from test_swaps import MON, NEXT_MON, TUE, SwapBase
from test_timetable import sheets_of

THU, NEXT_TUE = '2027-03-11', '2027-03-16'
GROUP = {'date': TUE, 'period': 3, 'cls': '3-1', 'teacher': 'T007'}          # 3학년 선택군 A: T007, T014, T015 in 3-1, 3-2 and 3-3


class DayBase(SwapBase):
    def setUp(self):
        super().setUp()
        self.server_mod.hours.TODAY = date(2027, 3, 8)
        self.sql("DELETE FROM settings WHERE key IN ('presence','swaps','hoursCheck')")
        self.sql('DELETE FROM sw_lines')
        self.sql('DELETE FROM rm_news')
        self.a = self.admin()

    def sql(self, text, *args):
        db = sqlite3.connect(self.db_path)
        db.row_factory = sqlite3.Row
        rows = [dict(r) for r in db.execute(text, args)]
        db.commit()
        db.close()
        return rows

    def base_slots(self, **where):
        rows = self.sql("SELECT s.* FROM tt_slots s JOIN tt_versions v ON v.id=s.version_id WHERE v.status='current'")
        return [r for r in rows if all(r[k] == v for k, v in where.items())]

    def day(self, c, iso=TUE, **more):
        status, out = c.get(f'/api/swaps/day?date={iso}' + ''.join(f'&{k}={v}' for k, v in more.items()))
        self.assertEqual(status, 200, out)
        return out

    def wishes(self, out):
        items = []
        for r in out['rows']:
            if r['pick']:
                x = r['covers' if r['pick']['type'] == 'cover' else 'swaps'][r['pick']['at']]
                items.append({'type': r['pick']['type'], **{k: r['lesson'][k] for k in ('date', 'period', 'cls', 'teacher')},
                              **({'cover': x['key']} if r['pick']['type'] == 'cover' else {'date2': x['date'], 'period2': x['period'], 'teacher2': x['teacher']})})
        return items

    def busiest(self, day=1):
        """A teacher with ordinary lessons only, and many of them, on that weekday."""
        mine = {}
        for s in self.base_slots(day=day):
            if s['teacher_id']:
                mine.setdefault(s['teacher_id'], []).append(s)
        return max((k for k, v in mine.items() if all(s['kind'] == '수업' for s in v)), key=lambda k: (len(mine[k]), k)), mine

    def news(self, who):
        return [r['note'] for r in self.sql('SELECT * FROM rm_news WHERE staff_id=?', who)]


class ClearDay(DayBase):
    def test_every_lesson_gets_a_proposal_that_can_be_sent_as_it_is(self):
        who, mine = self.busiest()
        t = self.teacher(who)
        out = self.day(t)
        self.assertEqual([(r['lesson']['period'], r['lesson']['cls']) for r in out['rows']], sorted((s['period'], s['cls']) for s in mine[who]))
        self.assertGreater(len(out['rows']), 2)
        self.assertEqual(self.sql('SELECT * FROM sw_bundles'), [], 'looking stores nothing')
        items = self.wishes(out)
        self.assertEqual(len(items), len(out['rows']))
        status, got = t.post('/api/swaps/day/add', {'items': items})
        self.assertEqual(status, 200, got)
        self.assertEqual(len(got['bundle']['items']), len(items))
        self.assertEqual(self.day(t, bundle=got['bundle']['id'])['rows'], [], 'nothing of the day is left')
        self.assertEqual(t.post('/api/swaps/send', {'bundleId': got['bundle']['id'], 'reason': '출장(가상)'})[1]['bundle']['status'], 'asked')

    def test_nothing_is_moved_into_the_time_away(self):
        who, _ = self.busiest()
        t = self.teacher(who)
        for r in self.day(t)['rows']:
            self.assertFalse([x for x in r['swaps'] if x['date'] == TUE])
        some = self.day(t, **{'from': 1, 'to': 3})
        self.assertTrue(some['rows'])
        for r in some['rows']:
            self.assertLessEqual(r['lesson']['period'], 3)
            self.assertFalse([x for x in r['swaps'] if x['date'] == TUE and x['period'] <= 3])

    def test_proposals_avoid_a_third_lesson_in_a_row_and_people_who_are_away(self):
        who, _ = self.busiest()
        t = self.teacher(who)
        for first in ('same', 'swap'):
            out = self.day(t, first=first)
            for r in out['rows']:
                if r['pick']:
                    x = r['covers' if r['pick']['type'] == 'cover' else 'swaps'][r['pick']['at']]
                    self.assertFalse(x['run'] or x['away'])
                    if first == 'same' and any(c['sameSubject'] and not c['run'] for c in r['covers']):
                        self.assertTrue(x['sameSubject'])
        free = {c['key'] for r in out['rows'] for c in r['covers']} | {x['teacher'] for r in out['rows'] for x in r['swaps']}
        free = {k for k in free if k.startswith('T')}
        self.assertEqual(self.a.post('/api/swaps/presence', {'people': {k: {'1': []} for k in free}})[0], 200)
        out = self.day(t)
        self.assertFalse([r for r in out['rows'] if r['pick']], 'nobody is here: left to the teacher')
        self.assertTrue(all(c['away'] for r in out['rows'] for c in r['covers'] if c['key'] in free))

    def test_a_run_ends_at_lunch_and_the_school_sets_its_length(self):
        c = self.teacher('T004')
        long = lambda: {x['key']: x['run'] for x in self.candidates(c, MON, 1, '1-1', 'T004')['covers']}
        self.assertTrue(all(v == 0 or v >= 3 for v in long().values()))
        self.assertEqual(self.a.post('/api/swaps/settings', {'settings': {'maxRun': 2}})[0], 200)
        two = long()
        held = {s['teacher_id'] for s in self.base_slots(day=0, period=2)}
        self.assertEqual({k for k, v in two.items() if v}, {k for k in two if k in held})
        self.a.post('/api/swaps/settings', {'settings': {'maxRun': 0}})
        self.assertFalse(any(long().values()))
        for bad in (1, 7, True, '3', None):
            self.assertEqual(self.a.post('/api/swaps/settings', {'settings': {'maxRun': bad}})[0], 400, bad)

    def test_one_that_does_not_fit_stores_none(self):
        who, _ = self.busiest()
        t = self.teacher(who)
        items = self.wishes(self.day(t))
        status, out = t.post('/api/swaps/day/add', {'items': [items[0], items[0]]})
        self.assertEqual(status, 400, out)
        self.assertEqual(self.sql('SELECT * FROM sw_bundles'), [])
        for bad in (None, [], {}, items * 50, [None]):
            self.assertEqual(t.post('/api/swaps/day/add', {'items': bad})[0], 400)

    def test_who_may_clear_whose_day(self):
        who, _ = self.busiest()
        t = self.teacher(who)
        other = self.day(t, teacher='T004', direct=1)
        self.assertTrue(all(r['lesson']['teacher'] == who for r in other['rows']), 'a teacher sees only their own day')
        out = self.day(self.a, teacher=who, direct=1)
        self.assertTrue(out['rows'])
        status, got = self.a.post('/api/swaps/day/add', {'direct': True, 'items': self.wishes(out)})
        self.assertEqual(status, 200, got)
        self.assertEqual(self.a.post('/api/swaps/publish', {'bundleId': got['bundle']['id'], 'reason': '연수(가상)'})[0], 200)
        self.assertEqual(self.client().get(f'/api/swaps/day?date={TUE}')[0], 401)
        self.assertEqual(t.post('/api/swaps/day/add', {'direct': True, 'items': self.wishes(out)})[0], 403)
        for q in ('date=2027-3-9', f'date={TUE}&from=5&to=2', f'date={TUE}&from=0', 'date=2027-03-01'):
            self.assertEqual(t.get('/api/swaps/day?' + q)[0], 400, q)

    def test_a_day_off_is_not_offered(self):
        c = self.teacher('T004')
        before = {x['date'] for x in self.candidates(c, MON, 1, '1-1', 'T004')['swaps']}
        self.assertIn(TUE, before)
        self.sql("INSERT INTO staff_records VALUES('event','dayoff',?,NULL,'','')", json.dumps({'title': '재량휴업일', 'start': TUE, 'end': TUE, 'category': '휴업일'}))
        self.addCleanup(self.sql, "DELETE FROM staff_records WHERE id='dayoff'")
        self.assertEqual({x['date'] for x in self.candidates(c, MON, 1, '1-1', 'T004')['swaps']}, before - {TUE})


class Groups(DayBase):
    def partners(self, c=None):
        return self.candidates(c or self.teacher('T007'), *(GROUP[k] for k in ('date', 'period', 'cls', 'teacher')))

    def test_one_lesson_of_a_group_can_be_covered_for_all_its_classes(self):
        t, out = self.teacher('T007'), self.partners()
        self.assertEqual((out['lesson']['block'], out['lesson']['classes'], out['swaps']), ('A', ['3-1', '3-2', '3-3'], []))
        cover = next(x for x in out['covers'] if x['key'].startswith('T') and not x['run'])
        status, got = t.post('/api/swaps/item/add', {'item': {'type': 'cover', **GROUP, 'cover': cover['key']}})
        self.assertEqual(status, 200, got)
        bid = got['bundle']['id']
        self.assertEqual([r['cls'] for r in got['bundle']['rows']], ['3-1', '3-2', '3-3'])
        t.post('/api/swaps/send', {'bundleId': bid, 'reason': '출장(가상)'})
        self.assertEqual(self.teacher(cover['key']).post('/api/swaps/answer', {'bundleId': bid, 'itemId': got['bundle']['items'][0]['id'], 'answer': 'yes'})[0], 200)
        self.assertTrue(self.a.post('/api/swaps/approve', {'bundleIds': [bid]})[1]['results'][0]['ok'])
        self.assertEqual(self.a.get('/api/hours/report')[0], 200)
        self.assertEqual({x['key']: x['covered'] for x in self.candidates(self.teacher('T004'), MON, 1, '1-1', 'T004')['covers']}.get(cover['key'], 1), 1, 'three classes, one period')
        told = [x for x in self.news(cover['key']) if '새로 맡은' in x]
        self.assertEqual(len(told), 1)
        self.assertIn('3-1, 3-2, 3-3', told[0])

    def test_a_swap_of_one_line_is_refused(self):
        t = self.teacher('T007')
        y = next(s for s in self.base_slots(cls='3-1', day=2) if s['kind'] == '수업' and s['teacher_id'])
        for item in ({'type': 'swap', **GROUP, 'date2': '2027-03-10', 'period2': y['period'], 'teacher2': y['teacher_id']},
                     {'type': 'group', 'date': MON, 'period': 1, 'cls': '1-1', 'teacher': 'T004', 'date2': TUE, 'period2': 1},
                     {'type': 'group', **GROUP, 'date2': THU, 'period2': 5}, {'type': 'group', **GROUP, 'date2': TUE, 'period2': 3}, {'type': 'group', **GROUP}):
            status, out = t.post('/api/swaps/item/add', {'item': item})
            self.assertEqual(status, 400, out)

    def everyone_agrees(self, x):
        t = self.teacher('T007')
        status, got = t.post('/api/swaps/item/add', {'item': {'type': 'group', **GROUP, 'date2': x['date'], 'period2': x['period']}})
        self.assertEqual(status, 200, got)
        bid, item = got['bundle']['id'], got['bundle']['items'][0]
        self.assertEqual(len(item['people']), x['people'])
        self.assertEqual({p['id'] for p in item['parties']}, {p['id'] for p in item['people']} - {'T007'})
        t.post('/api/swaps/send', {'bundleId': bid, 'reason': '행사(가상)'})
        for p in item['parties']:
            status, out = self.teacher(p['id']).post('/api/swaps/answer', {'bundleId': bid, 'itemId': item['id'], 'answer': 'yes'})
            self.assertEqual(status, 200, out)
        self.assertEqual(out['bundle']['status'], 'agreed')
        return bid, item

    def test_the_whole_group_moves_and_comes_back(self):
        found = self.partners()['groups']
        self.assertTrue(found, 'the sample school has a time the group can move to')
        x = found[0]
        bid, item = self.everyone_agrees(x)
        self.sql('DELETE FROM rm_news')
        self.assertTrue(self.a.post('/api/swaps/approve', {'bundleIds': [bid]})[1]['results'][0]['ok'])
        week = self.week()
        cells = {(c['date'], c['period'], c['cls']): c['lines'] for c in week['changes']}
        self.assertEqual(len(cells), 6)
        self.assertEqual({n['id'] for n in cells[(x['date'], x['period'], '3-2')]['after']}, {'T007', 'T014', 'T015'})
        self.assertEqual({n['block'] for n in cells[(x['date'], x['period'], '3-2')]['after']}, {'A'})
        self.assertNotIn('A', {n['block'] for n in cells[(TUE, 3, '3-2')]['after']})
        for p in item['people']:
            self.assertEqual(len(self.news(p['id'])), 1, p)
        self.assertIn('3-1, 3-2, 3-3 ', self.news('T014')[0])
        # Everybody is where the plan says: busy at the new time, free at the old one.
        with self.httpd.store.connect() as db:
            plan = self.server_mod.swaps.build_plan(db)[0]
            self.assertTrue(plan.busy(x['date'], x['period'], 'T014'))
            self.assertFalse(plan.busy(TUE, 3, 'T014'))
            for d, p in ((TUE, 3), (x['date'], x['period'])):
                self.assertEqual(plan.clashes(d, p), [])
        for path in ('form.xlsx', 'bundle'):
            self.assertEqual(self.a.get(f'/api/swaps/{path}?id={bid}')[0], 200)
        self.assertEqual(self.a.get('/api/hours/report')[0], 200)
        self.assertEqual(self.a.post('/api/swaps/revoke', {'bundleId': bid, 'note': ''})[0], 200)
        self.assertEqual((self.week()['changes'], self.sql('SELECT * FROM sw_lines')), ([], []))
        self.assertTrue(any('원래대로' in x for x in self.news('T014')))

    def test_every_offer_can_really_be_put_in(self):
        for x in self.partners()['groups']:
            with self.subTest(at=(x['date'], x['period'])):
                status, out = self.a.post('/api/swaps/item/add', {'direct': True, 'item': {'type': 'group', **GROUP, 'date2': x['date'], 'period2': x['period']}})
                self.assertEqual(status, 200, out)
                self.assertEqual(self.a.post('/api/swaps/discard', {'bundleId': out['bundle']['id']})[0], 200)

    def test_a_cell_that_changed_meanwhile_is_not_half_moved(self):
        x = self.partners()['groups'][0]
        bid, item = self.everyone_agrees(x)
        c = next(c for c in item['cells'] if (c['date'], c['period']) == (x['date'], x['period']) and not c['before'][0]['block'])
        key = c['before'][0]['id']
        busy = {s['teacher_id'] for s in self.base_slots(day=date.fromisoformat(c['date']).weekday(), period=c['period'])}
        other = next(f'T{n:03}' for n in range(1, 21) if f'T{n:03}' not in busy)
        got = self.a.post('/api/swaps/item/add', {'direct': True, 'item': {'type': 'cover', 'date': c['date'], 'period': c['period'], 'cls': c['cls'], 'teacher': key, 'cover': other}})[1]
        self.assertEqual(self.a.post('/api/swaps/publish', {'bundleId': got['bundle']['id'], 'reason': '병행(가상)'})[0], 200)
        result = self.a.post('/api/swaps/approve', {'bundleIds': [bid]})[1]['results'][0]
        self.assertFalse(result['ok'])
        self.assertIn('그사이 바뀌었습니다', result['error'])

    def test_somebody_who_leaves_is_not_in_the_cells_any_more(self):
        x = self.partners()['groups'][0]
        bid, _ = self.everyone_agrees(x)
        self.a.post('/api/swaps/approve', {'bundleIds': [bid]})
        with self.httpd.store.connect() as db:
            self.server_mod.staff.release(db, 'T014')
            left = [r['lines'] for r in db.execute('SELECT lines FROM sw_lines')] + [r['items'] for r in db.execute('SELECT items FROM sw_bundles')]
            plan = self.server_mod.swaps.build_plan(db)[0]
            plan.day(TUE)
            stale = plan.stale
            db.rollback()
        self.assertFalse([t for t in left if '"T014"' in t])
        self.assertEqual(stale, {}, 'the approved move still fits')


class Presence(DayBase):
    def test_only_the_officer_sees_and_changes_it(self):
        t = self.teacher('T004')
        self.assertEqual((t.get('/api/swaps/presence')[0], t.post('/api/swaps/presence', {'people': {}})[0]), (403, 403))
        status, out = self.a.post('/api/swaps/presence', {'people': {'T008': {'0': [], '1': [1, 4]}}})
        self.assertEqual(status, 200, out)
        self.assertEqual((out['people'][0]['id'], out['people'][0]['days']), ('T008', {'0': [], '1': [1, 4]}))
        for bad in (None, {'T999': {}}, {'T008': {'9': []}}, {'T008': {'0': [4, 1]}}, {'T008': {'0': [0, 3]}}, {'T008': {'0': [1]}}, {'T008': []}, {'T008': {'0': [True, 2]}}):
            self.assertEqual(self.a.post('/api/swaps/presence', {'people': bad})[0], 400, bad)

    def test_part_of_a_day(self):
        here = self.server_mod.presence.here
        rules = {'T1': {'1': [2, 4], '2': []}}
        self.assertEqual([here(rules, 'T1', TUE, p) for p in (1, 2, 4, 5)], [False, True, True, False])
        self.assertEqual((here(rules, 'T1', TUE, 4, 5), here(rules, 'T1', '2027-03-10', 1), here(rules, 'T1', MON, 1), here(rules, 'T2', TUE, 1)), (False, False, True, True))


class Monthly(DayBase):
    def test_covers_by_month(self):
        who = {}
        for iso, period, cls, key in ((MON, 1, '1-1', 'T004'), (NEXT_MON, 1, '1-1', 'T004'), ('2027-04-05', 1, '1-1', 'T004')):
            c = next(x for x in self.a.get(f'/api/swaps/candidates?date={iso}&period={period}&cls={cls}&teacher={key}&direct=1')[1]['covers'] if x['key'] == who.get('key', x['key']))
            who = c
            out = self.a.post('/api/swaps/item/add', {'direct': True, 'item': {'type': 'cover', 'date': iso, 'period': period, 'cls': cls, 'teacher': key, 'cover': c['key']}})[1]
        self.assertEqual(self.a.post('/api/swaps/publish', {'bundleId': out['bundle']['id'], 'reason': '병가 비밀(가상)'})[0], 200)
        status, blob = self.a.get('/api/swaps/covers.xlsx?from=2027-03-02&to=2027-04-30')
        self.assertEqual(status, 200)
        book = sheets_of(blob)
        months, detail = book[0]['rows'], book[1]['rows']
        self.assertEqual(months[1], ['선생님', '3월', '4월', '합계'])
        self.assertEqual((months[2], months[3]), ([who['name'], '2', '1', '3'], ['모두', '2', '1', '3']))
        self.assertEqual(len(detail), 5)
        self.assertNotIn('병가', str(book))
        self.assertEqual(self.teacher('T004').get('/api/swaps/covers.xlsx')[0], 403)
        for bad in ('from=2027-04-01&to=2027-03-01', 'from=2025-01-01&to=2027-03-01', 'from=x'):
            self.assertEqual(self.a.get('/api/swaps/covers.xlsx?' + bad)[0], 400)


class Several(DayBase):
    def officer(self, sid='T021'):
        self.assertEqual(self.a.post('/api/grants', {'cap': 'timetable', 'rules': [{'type': 'person', 'who': sid}]})[0], 200)
        self.addCleanup(self.a.post, '/api/grants', {'cap': 'timetable', 'rules': []})
        return self.teacher(sid)

    def test_a_school_trip(self):
        away = ['T004', 'T005', 'T007', 'T014']
        c = self.officer()
        out = self.day(c, direct=1, teacher='&teacher='.join(away))
        self.assertEqual({(r['lesson']['teacher'], r['lesson']['period']) for r in out['rows']},
                         {(s['teacher_id'], s['period']) for s in self.base_slots(day=1) if s['teacher_id'] in away and s['kind'] in ('수업', '블록')})
        for r in out['rows']:
            self.assertFalse({x['key'] for x in r['covers']} & set(away), 'nobody on the trip covers')
            self.assertFalse({x['teacher'] for x in r['swaps']} & set(away), 'nor teaches then by an exchange')
            self.assertFalse([x for x in r['swaps'] + r['groups'] if x['date'] == TUE], 'the whole day is empty')
        items = self.wishes(out)
        self.assertGreater(len(items), 8)
        got = c.post('/api/swaps/day/add', {'direct': True, 'items': items})
        self.assertEqual(got[0], 200, got[1])
        done = c.post('/api/swaps/publish', {'bundleId': got[1]['bundle']['id'], 'reason': '체험학습 인솔(가상)'})
        self.assertEqual((done[0], done[1]['bundle']['status']), (200, 'approved'), done[1])
        left = [r for r in self.day(c, direct=1, teacher='&teacher='.join(away))['rows']]
        self.assertEqual(len(left), len(out['rows']) - len(items))
        many = '&teacher='.join(f'X{n}' for n in range(31))
        self.assertEqual(self.a.get(f'/api/swaps/day?date={TUE}&direct=1&teacher={many}')[0], 400)
        self.assertEqual(self.day(c, direct=1)['rows'], [], 'nobody chosen')

    def test_the_daily_officer_makes_the_timetable_and_changes_lessons(self):
        c = self.officer()
        me = c.get('/api/swaps/me')[1]
        self.assertTrue(me['canManage'])
        for path in ('manage', 'presence', 'history'):
            self.assertEqual(c.get('/api/swaps/' + path)[0], 200, path)
        data = c.get('/api/timetable/data')[1]
        self.assertEqual((data['canManage'], data['canMake']), (True, True))
        t = self.teacher('T004')
        self.assertEqual((t.get('/api/swaps/history')[0], t.get('/api/swaps/history.xlsx')[0]), (403, 403))
        self.assertFalse(t.get('/api/swaps/me')[1]['canManage'])

    def test_a_lesson_that_is_over_is_not_proposed_for_an_exchange(self):
        out = self.day(self.a, THU, direct=1, first='swap', teacher='&teacher='.join(['T004', 'T005', 'T006', 'T008', 'T010']))
        self.assertTrue([x for r in out['rows'] for x in r['swaps'] if x['date'] < TUE], 'the officer may still write down what was done')
        self.server_mod.swaps.TODAY = date(2027, 3, 10)
        self.addCleanup(setattr, self.server_mod.swaps, 'TODAY', date(2027, 3, 8))
        out = self.day(self.a, THU, direct=1, first='swap', teacher='&teacher='.join(['T004', 'T005', 'T006', 'T008', 'T010']))
        picks = [r['swaps'][r['pick']['at']]['date'] for r in out['rows'] if r['pick'] and r['pick']['type'] == 'swap']
        self.assertTrue(picks)
        self.assertGreaterEqual(min(picks), '2027-03-10')

    def test_the_daily_officer_is_told_and_approves(self):
        c, t = self.officer(), self.teacher('T004')
        x = self.day(t, MON)['rows'][0]
        cover = next(v for v in x['covers'] if v['key'].startswith('T') and v['key'] not in ('T021',))
        got = t.post('/api/swaps/item/add', {'item': {'type': 'cover', **{k: x['lesson'][k] for k in ('date', 'period', 'cls', 'teacher')}, 'cover': cover['key']}})[1]['bundle']
        self.assertEqual(t.post('/api/swaps/send', {'bundleId': got['id'], 'reason': '연수(가상)'})[0], 200)
        self.assertEqual(self.teacher(cover['key']).post('/api/swaps/answer', {'bundleId': got['id'], 'itemId': got['items'][0]['id'], 'answer': 'yes'})[0], 200)
        self.assertTrue(self.news('T021'))
        self.assertTrue(c.post('/api/swaps/approve', {'bundleIds': [got['id']]})[1]['results'][0]['ok'])

    def test_the_month_shows_every_step(self):
        def put(*items):
            for i in items:
                status, out = self.a.post('/api/swaps/item/add', {'direct': True, 'item': i})
                self.assertEqual(status, 200, out)
            status, done = self.a.post('/api/swaps/publish', {'bundleId': out['bundle']['id'], 'reason': '병가 비밀(가상)'})
            self.assertEqual(status, 200, done)
            return out['bundle']['id']
        cell = {'date': MON, 'period': 1, 'cls': '1-1'}
        two = [x['key'] for x in self.a.get(f'/api/swaps/candidates?date={MON}&period=1&cls=1-1&teacher=T004&direct=1')[1]['covers']][:2]
        month = lambda m='2027-03': self.a.get('/api/swaps/history?month=' + m)[1]
        first = put({'type': 'cover', **cell, 'teacher': 'T004', 'cover': two[0]})
        second = put({'type': 'cover', **cell, 'teacher': two[0], 'cover': two[1]})
        rows = month()['rows']
        self.assertEqual([(r['date'], r['period'], r['cls'], [s['bundle'] for s in r['steps']], r['back']) for r in rows], [(MON, 1, ['1-1'], [first, second], False)])
        name = {p['id']: p['name'] for p in self.a.get('/api/swaps/presence')[1]['people']}
        self.assertEqual([p['name'] for p in rows[0]['path']], [name['T004'], name[two[0]], name[two[1]]], 'A → B → C')
        put({'type': 'cover', **cell, 'teacher': two[1], 'cover': 'T004'})
        rows = month()['rows']
        self.assertEqual((len(rows), len(rows[0]['steps']), rows[0]['back']), (1, 3, True), 'back where it began, and still told')
        q = self.a.get(f"/api/swaps/candidates?date={TUE}&period=3&cls=3-1&teacher=T007&direct=1")[1]['groups'][0]
        moved = put({'type': 'group', **GROUP, 'date2': q['date'], 'period2': q['period']})
        rows = month()['rows'][1:]
        self.assertEqual({c for r in rows for c in r['cls']}, {'3-1', '3-2', '3-3'})
        status, blob = self.a.get('/api/swaps/history.xlsx?month=2027-03')
        self.assertEqual(status, 200)
        sheet = sheets_of(blob)[0]['rows']
        self.assertIn('2027년 3월 바뀐 수업', sheet[0][0])
        self.assertIn('선택군 A', str(sheet))
        self.assertEqual(sheet[1][4:8], ['1번째 변경', '2번째 변경', '3번째 변경', '마지막 수업'])
        self.assertIn('제자리로 돌아옴', str(sheet[2]))
        self.assertNotIn('병가', str(sheet) + json.dumps(month(), ensure_ascii=False))
        self.assertEqual(month('2027-04')['rows'], [])
        self.assertEqual(self.a.post('/api/swaps/revoke', {'bundleId': moved, 'note': ''})[0], 200)
        self.assertEqual((len(month()['rows']), [u['bundle'] for u in month()['undone']]), (1, [moved]))
        self.assertIn('선택군 A', str(sheets_of(self.a.get('/api/swaps/history.xlsx?month=2027-03')[1])[1]['rows']))
        lines = [next(x['key'] for x in self.a.get(f"/api/swaps/candidates?date={TUE}&period=3&cls=3-1&teacher={t}&direct=1")[1]['covers'][k:]) for k, t in enumerate(('T007', 'T014'))]
        put({'type': 'cover', **GROUP, 'cover': lines[0]}, {'type': 'cover', **GROUP, 'teacher': 'T014', 'cover': lines[1]})
        group = [r for r in month()['rows'] if r['date'] == TUE]
        self.assertEqual({r['path'][0]['name'] for r in group}, {name['T007'], name['T014']}, 'two lines of one 선택군 are two stories')
        self.assertEqual({(len(r['cls']) > 1, len(r['steps'])) for r in group}, {(True, 1)})
        for bad in ('x', '2027-13', '2027-3'):
            self.assertEqual(self.a.get('/api/swaps/history?month=' + bad)[0], 400, bad)


if __name__ == '__main__':
    unittest.main()
