"""시험 감독 배정: the two musts, the shoulds and their reasons, moves by hand, who sees what, and who is told.

The fictional sample school, with the clock pinned to Monday 8 March 2027. The exam is a made-up one.
"""
import base64
import io
import json
import sqlite3
import threading
import time
import unittest
import zipfile
from datetime import date

from test_staff import Base
from test_swaps import SwapBase
from test_timetable import sheets_of

D1, D2 = '2027-04-26', '2027-04-27'


def periods(*subjects, halls=1):
    return [{'no': k + 1, 'start': f'{9 + k:02d}:00', 'end': f'{9 + k:02d}:50', 'halls': halls, 'subjects': s} for k, s in enumerate(subjects)]


def places(*names, need=1):
    return [{'id': 'r' + n.replace('-', ''), 'name': n, 'cls': n, 'grade': int(n[0]), 'need': need} for n in names]


class Kit:
    def sql(self, text, *args):
        db = sqlite3.connect(self.db_path)
        rows = db.execute(text, args).fetchall()
        db.commit()
        db.close()
        return rows

    def ok(self, answer):
        self.assertEqual(answer[0], 200, answer[1])
        return answer[1]

    def make(self, c, days=None, rooms=None, name='1차 지필평가', **plan):
        days = days or [{'id': 'd1', 'date': D1, 'periods': periods({'1': '국어', '2': '수학'}, {'1': '영어', '2': '과학'}, {})}]
        x = self.ok(c.post('/api/proctor/create', {'name': name, 'days': days, 'places': rooms or places('1-1', '1-2', '1-3', '2-1', '2-2', '2-3')}))
        return self.save(c, x, **plan) if plan else x

    def save(self, c, x, **plan):
        rules = {**x['plan']['rules'], **plan.pop('rules', {})}
        return self.ok(c.post('/api/proctor/save', {'id': x['id'], 'rev': x['rev'], 'plan': {**x['plan'], **plan, 'rules': rules}}))

    def do(self, c, x, action, **more):
        return c.post('/api/proctor/' + action, {'id': x['id'], 'rev': x['rev'], **more})

    def musts(self, x):
        """Nobody twice at the same time, nobody at a time they are off."""
        at = [(s['day'], s['no'], s['who']) for s in x['seats'] if s['who']]
        self.assertEqual(len(at), len(set(at)))
        off = {(o['day'], o['no'], o['who']) for o in x['plan']['off']}
        for d, n, w in at:
            self.assertFalse({(d, n, w), (d, 0, w)} & off)
        self.assertEqual([s for s in x['seats'] if s['bad']], [])

    def news(self, sid):
        return self.sql("SELECT title, note FROM rm_news WHERE staff_id=? AND tag LIKE 'proctor:%'", sid)


class Proctor(Kit, SwapBase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.server_mod.proctor.TODAY = date(2027, 3, 8)

    def setUp(self):
        super().setUp()
        for t in ('px_exams', 'px_duties', 'px_before', 'rm_news'):
            self.sql(f'DELETE FROM {t}')
        self.a = self.admin()

    def grant(self, cap, *who):
        self.ok(self.a.post('/api/grants', {'cap': cap, 'rules': [{'type': 'person', 'who': w} for w in who]}))

    # ---- who
    def test_who_may_do_and_see_what(self):
        self.assertEqual(self.client().get('/api/proctor/list')[0], 401)
        self.assertEqual(self.client().post('/api/proctor/create', {'name': 'x'})[0], 401)
        x, t = self.make(self.a, off=[{'who': 'T005', 'day': 'd1', 'no': 3, 'note': '병원'}]), self.teacher('T002')
        x = self.ok(self.do(self.a, x, 'assign'))
        self.assertEqual(self.ok(t.get('/api/proctor/list')), {'canManage': False, 'exams': []}, 'a draft is for its officers only')
        self.assertEqual(t.get(f'/api/proctor/exam?id={x["id"]}')[0], 404)
        self.assertEqual(t.get(f'/api/proctor/export.xlsx?id={x["id"]}')[0], 404)
        for path in (f'/api/proctor/options?id={x["id"]}&seat={x["seats"][0]["seat"]}', '/api/proctor/before.xlsx'):
            self.assertEqual(t.get(path)[0], 403)
        for action in ('save', 'assign', 'put', 'swap', 'pin', 'confirm', 'hide', 'delete', 'before', 'create'):
            self.assertEqual(self.do(t, x, action)[0], 403, action)
        self.assertEqual(self.a.post('/api/proctor/create', {'name': 'x'}, csrf='wrong')[0], 403)
        for cap in ('maker', 'timetable'):
            self.grant(cap, 'T002')
            self.assertTrue(self.ok(t.get('/api/proctor/list'))['canManage'])
            self.assertEqual(t.post('/api/proctor/create', {'name': 'x'}, csrf='wrong')[0], 403)
            self.ok(t.get(f'/api/proctor/exam?id={x["id"]}'))
            self.grant(cap)
        x = self.ok(self.do(self.a, x, 'confirm'))
        seen = self.ok(t.get(f'/api/proctor/exam?id={x["id"]}'))
        self.assertFalse(seen['canManage'])
        self.assertNotIn('병원', json.dumps(seen, ensure_ascii=False), 'who asked for time off is not for everybody')
        self.assertNotIn('T005', json.dumps(seen, ensure_ascii=False))

    def test_wrong_input(self):
        x = self.make(self.a)
        ok_day = {'id': 'd1', 'date': D1, 'periods': periods({})}
        bad = [{'days': 'x'}, {'days': [1]}, {'days': [{**ok_day, 'date': '4월'}]}, {'days': [ok_day, {**ok_day, 'id': 'd2'}]},
               {'days': [{**ok_day, 'periods': periods({}) * 2}]}, {'days': [{**ok_day, 'periods': [{'no': 1, 'start': '10:00', 'end': '09:00'}]}]},
               {'days': [{**ok_day, 'periods': [{'no': 1, 'start': '09:00', 'end': '10:00'}, {'no': 2, 'start': '09:30', 'end': '10:30'}]}]},
               {'days': [{**ok_day, 'periods': [{'no': 1, 'start': '9시', 'end': '10:00'}]}]}, {'days': [{**ok_day, 'periods': [{'no': True, 'start': '09:00', 'end': '10:00'}]}]},
               {'days': [{**ok_day, 'periods': periods({}, halls=99)}]}, {'places': places('1-1') * 2}, {'places': [{'name': ''}]}, {'places': places('1-1', need=9)},
               {'places': [{'name': 'a', 'need': '1'}]}, {'who': {'T001': 'yes'}}, {'who': []}, {'off': [{'who': ['T001'], 'day': 'd1', 'no': 1}]}, {'off': [{'who': 'T001', 'day': 'd1', 'no': [1]}]},
               {'rules': {'maxRun': 0}}, {'rules': {'fair': 1}}, {'rules': {'other': 1}}, {'rules': {'since': '언제'}}, {'rules': []},
               {'places': [{'name': f'방{n}', 'need': 5} for n in range(120)], 'days': [{**ok_day, 'periods': periods(*[{}] * 4)}]}]
        for more in bad:
            plan = {**x['plan'], **more}
            self.assertEqual(self.do(self.a, x, 'save', plan=plan)[0], 400, more)
        self.assertEqual(self.do(self.a, x, 'save', plan=None)[0], 400)
        for body in ({}, {'name': ''}, {'name': 'x' * 41}, {'name': 3}, {'name': 'x', 'days': {}}):
            self.assertEqual(self.a.post('/api/proctor/create', body)[0], 400, body)
        self.assertEqual(self.a.post('/api/proctor/create', {'name': 'x', 'from': 'none'})[0], 404)
        self.assertEqual(self.a.post('/api/proctor/other', {})[0], 404)
        self.assertEqual(self.a.post('/api/proctor/assign', {'id': ['x'], 'rev': 1})[0], 404)
        seat = x['seats'][0]['seat']
        self.assertEqual(self.do(self.a, x, 'put', seat=seat, who='nobody')[0], 400)
        self.assertEqual(self.do(self.a, x, 'put', seat=[1], who='T001')[0], 404)
        self.assertEqual(self.do(self.a, x, 'pin', seat=seat, pin=True)[0], 400, 'an empty seat cannot be pinned')
        self.assertEqual(self.do(self.a, x, 'assign', seed='x')[0], 400)
        self.assertEqual(self.do(self.a, x, 'confirm')[0], 400, 'nothing to confirm')
        self.assertEqual(self.a.get('/api/proctor/options?id=' + x['id'])[0], 404)
        for file in ('', '!!', base64.b64encode(b'not excel').decode(), 5):
            self.assertEqual(self.a.post('/api/proctor/before', {'file': file})[0], 400)
        self.assertEqual(self.ok(self.a.get('/api/proctor/exam?id=' + x['id']))['rev'], x['rev'], 'nothing was changed by any of it')

    # ---- the plan
    def test_a_grade_without_a_subject_has_no_exam_then(self):
        x = self.make(self.a, [{'id': 'd1', 'date': D1, 'periods': periods({'1': '국어'}, {}, halls=2)}])
        count = lambda no: len([s for s in x['seats'] if s['no'] == no])
        self.assertEqual((count(1), count(2)), (3 + 2, 6 + 2), 'no subject written at all: every room')
        listed = self.ok(self.a.get('/api/proctor/list'))
        self.assertEqual(listed['classes'], ['1-1', '1-2', '1-3', '2-1', '2-2', '2-3', '3-1', '3-2', '3-3'])
        self.assertEqual(listed['times'][0], {'start': '08:40', 'end': '09:30'})
        self.assertEqual((listed['exams'][0]['seats'], listed['exams'][0]['gaps'], listed['exams'][0]['state']), (13, 13, 'draft'))

    def test_changing_the_plan_keeps_what_still_fits(self):
        x = self.ok(self.do(self.a, self.make(self.a), 'assign', seed=1))
        was = {s['seat']: s['who'] for s in x['seats']}
        days = [{**x['plan']['days'][0], 'date': D2}]
        y = self.save(self.a, x, days=days, places=x['plan']['places'][1:])
        self.assertEqual(y['dropped'], 3)
        self.assertEqual({s['seat']: s['who'] for s in y['seats']}, {k: v for k, v in was.items() if '|r11|' not in k}, 'a moved day keeps its people')
        z = self.ok(self.do(self.a, y, 'save', name=' 1차(변경) ', plan=y['plan']))
        self.assertEqual((z['name'], z['dropped']), ('1차(변경)', 0))
        z = self.ok(self.a.post('/api/proctor/create', {'name': '2차', 'from': y['id']}))
        self.assertEqual((z['plan']['places'], z['plan']['days'], z['name']), (y['plan']['places'], [], '2차'))

    # ---- the assignment
    def test_a_grade_without_exams_that_day_has_its_lessons(self):
        # 26 April 2027 is a Monday. Grade 3 has no exam at all on it; grade 2 only misses the third period.
        days = [{'id': 'd1', 'date': D1, 'periods': periods({'1': '국어', '2': '수학'}, {'1': '영어', '2': '과학'}, {'1': '사회'})}]
        x = self.make(self.a, days=days)
        times = self.server_mod.proctor.minute
        with self.httpd.store.connect() as db:
            s, plan = self.server_mod.timetable.settings(db), self.server_mod.swaps.build_plan(db)[0]
            held = [(v['teacherId'], times(s['times'][v['period'] - 1]), v['grade']) for v in plan.day(D1) if v['teacherId'] and v['kind'] == '수업']
        busy = lambda grade: {t for t, at, g in held if g == grade and at < 9 * 60 + 50 and at + s['length'] > 9 * 60}      # during the first exam period
        self.assertTrue(busy(3) and busy(2) - busy(3))
        seat = next(v['seat'] for v in x['seats'] if v['no'] == 1)
        options = lambda: {p['id']: p['why'] for p in self.ok(self.a.get(f'/api/proctor/options?id={x["id"]}&seat={seat}'))['people']}
        why = options()
        for t in busy(3):
            self.assertRegex(why[t], r'^\d교시 3-\d 수업$', t)
        for t in busy(2) - busy(3):
            self.assertNotIn('수업', why[t])
        x = self.ok(self.do(self.a, x, 'assign', seed=3))
        self.assertFalse({v['who'] for v in x['seats'] if v['no'] == 1} & busy(3))
        x = self.save(self.a, x, rules={'lessons': False})
        self.assertFalse([w for w in options().values() if '수업' in w])
        # A plan kept before this rule existed is read with it on.
        self.sql("UPDATE px_exams SET plan=json_remove(plan, '$.rules.lessons')")
        self.assertTrue([w for w in options().values() if '수업' in w])

    def test_musts_hold_and_the_same_seed_gives_the_same_result(self):
        days = [{'id': 'd1', 'date': D1, 'periods': periods({'1': '국어', '2': '수학'}, {'1': '영어', '2': '과학'}, {'1': '사회', '2': '국어'})},
                {'id': 'd2', 'date': D2, 'periods': periods({'1': '수학', '2': '영어'}, {'1': '과학', '2': '사회'})}]
        off = [{'who': 'T001', 'day': 'd1', 'no': 0}, {'who': 'T002', 'day': 'd2', 'no': 1}, {'who': 'T004', 'day': 'd1', 'no': 2, 'note': '출장'}]
        x = self.make(self.a, days, off=off, who={'T003': False, 'T010': True})
        one = self.ok(self.do(self.a, x, 'assign', seed=7))
        self.musts(one)
        self.assertEqual(one['gaps'], 0)
        self.assertNotIn('T003', {s['who'] for s in one['seats']})
        two = self.ok(self.do(self.a, one, 'assign', seed=7))
        self.assertEqual([s['who'] for s in one['seats']], [s['who'] for s in two['seats']])
        # Nobody needs to break a wish here, and the load is even.
        self.assertEqual([s['soft'] for s in one['seats'] if s['soft']], [])
        load = [p['count'] for p in one['people'] if p['in'] and p['id'] not in ('T001', 'T002', 'T004')]
        self.assertLessEqual(max(load) - min(load), 1, load)
        self.assertEqual(self.ok(self.do(self.a, two, 'assign'))['gaps'], 0)

    def test_people_on_leave_and_people_who_do_not_teach_stay_out(self):
        self.sql("UPDATE staff SET payload=json_set(payload,'$.active',json('false')) WHERE id='T017'")
        self.sql("UPDATE staff SET payload=json_set(payload,'$.position','교사(휴직)') WHERE id='T016'")
        try:
            x = self.ok(self.do(self.a, self.make(self.a), 'assign'))
            people = {p['id']: p for p in x['people']}
            self.assertFalse({'T016', 'T017'} & set(people))
            self.assertEqual((people['T010']['in'], people['T001']['in']), (False, True))
            self.assertEqual({p['name'] for p in x['people'] if p['name'].startswith('이나래')}, {'이나래(수학)', '이나래(음악)'}, 'two people with one name')
        finally:
            self.sql("UPDATE staff SET payload=json_set(payload,'$.active',json('true')) WHERE id='T017'")
            self.sql("UPDATE staff SET payload=json_set(payload,'$.position','교사') WHERE id='T016'")

    def only(self, x, *ids):
        return {p['id']: p['id'] in ids for p in x['people']}

    def test_too_few_people_leave_seats_empty(self):
        x = self.make(self.a, rooms=places('1-1', '1-2', '1-3', need=2))
        x = self.ok(self.do(self.a, self.save(self.a, x, who=self.only(x, 'T001', 'T005', 'T017')), 'assign'))
        self.musts(x)
        self.assertEqual(x['gaps'], 3 * 7 - 9)
        self.assertEqual({s['seat'][-1] for s in x['seats'] if s['who']}, {'0'}, 'every room gets its first supervisor before a second')
        status, out = self.do(self.a, x, 'confirm')
        self.assertEqual((status, '빈자리가 12곳' in out['error']), (409, True))
        self.assertEqual(self.ok(self.do(self.a, x, 'confirm', gaps=True))['state'], 'open')
        nobody = self.save(self.a, self.make(self.a), who=self.only(x))
        self.assertEqual(self.do(self.a, nobody, 'assign')[0], 400)

    def test_each_wish_is_reported_and_can_be_turned_off(self):
        # Two people for two rooms, three periods in a row: 이나래(T002) has 1-1, both teach what is examined.
        days = [{'id': 'd1', 'date': D1, 'periods': periods({'1': '수학'}, {'1': '수학'}, {'1': '수학'}, halls=0)}]
        x = self.make(self.a, days, places('1-1', '1-2'))
        x = self.ok(self.do(self.a, self.save(self.a, x, who=self.only(x, 'T002', 'T004')), 'assign'))
        self.assertEqual(x['gaps'], 0)
        where = {s['who']: {t['room'] for t in x['seats'] if t['who'] == s['who']} for s in x['seats']}
        self.assertEqual(where, {'T002': {'r12'}, 'T004': {'r11'}}, 'each stays out of their own class')
        soft = {s['who']: ' '.join(s['soft']) for s in x['seats'] if s['no'] == 2}
        self.assertIn('자기 과목 시험 시간(수학)', soft['T002'])
        self.assertIn('3교시 연속(기준 2교시)', soft['T004'])
        moved = self.ok(self.do(self.a, x, 'swap', seat='d1|1|r11|0', other='d1|1|r12|0'))
        self.assertEqual({s['who']: '담임 반' in s['soft'] for s in moved['seats'] if s['no'] == 1}, {'T002': True, 'T004': True})
        calm = self.save(self.a, moved, rules={'homeroom': False, 'subject': False, 'run': False})
        self.assertEqual([s['soft'] for s in calm['seats']], [[]] * 6)
        self.assertEqual(self.save(self.a, calm, rules={'run': True, 'maxRun': 3})['seats'][0]['soft'], [])

    def test_roles_and_seats_outside_the_rooms(self):
        c = self.admin()
        day = {'id': 'd1', 'date': D1, 'periods': [{'no': 1, 'start': '09:00', 'end': '09:50', 'subjects': {}, 'halls': 1, 'roams': 2, 'studies': 1}]}
        x = self.make(c, [day], [{'id': 'a', 'name': '1-1', 'cls': '1-1', 'grade': 1, 'need': 2}, {'id': 'b', 'name': '1-2', 'cls': '1-2', 'grade': 1, 'need': 1}])
        self.assertEqual({k: v[0] for k, v in x['raw'].items()}, {'main': 2, 'sub': 1, 'hall': 1, 'roam': 2, 'study': 1})
        x = self.ok(self.do(c, x, 'assign', seed=1))
        self.musts(x)
        self.assertEqual(x['gaps'], 0)
        self.assertEqual(sorted(d['place'] for p in x['people'] for d in p['duties']), ['1-1(부)', '1-1(정)', '1-2', '복도', '순회', '순회', '자습'])
        x = self.ok(self.do(c, x, 'confirm'))
        who = next(s['who'] for s in x['seats'] if s['seat'].endswith('|a|1'))
        self.assertIn('1-1(부)', self.news(who)[0][1])
        status, blob = c.get('/api/proctor/export.xlsx?id=' + x['id'])
        text = str(sheets_of(blob)[0]['rows'])
        for word in ('정 ', '부 ', '순회', '자습', '복도'):
            self.assertIn(word, text)
        for key in ('roams', 'studies'):
            bad = {**day, 'periods': [{**day['periods'][0], key: 21}]}
            self.assertEqual(c.post('/api/proctor/save', {'id': x['id'], 'rev': x['rev'], 'plan': {**x['plan'], 'days': [bad]}})[0], 400)

    def test_an_exam_confirmed_before_these_seats_existed_stays_confirmed(self):
        c = self.admin()
        x = self.ok(self.do(c, self.ok(self.do(c, self.make(c), 'assign', seed=1)), 'confirm'))
        plan = json.loads(self.sql('SELECT plan FROM px_exams WHERE id=?', x['id'])[0][0])
        del plan['limits'], plan['rules']['weights']                      # as an older version wrote it
        self.sql('UPDATE px_exams SET plan=? WHERE id=?', json.dumps(plan, ensure_ascii=False), x['id'])
        x = self.ok(c.get('/api/proctor/exam?id=' + x['id']))
        self.assertEqual(x['state'], 'open')
        self.assertEqual(self.save(c, x)['state'], 'open')

    def test_the_school_decides_how_much_a_kind_of_duty_counts(self):
        c = self.admin()
        x = self.make(c, rules={'weights': {'hall': 50, 'sub': 0}})
        self.assertEqual(x['plan']['rules']['weights'], {'main': 100, 'sub': 0, 'hall': 50, 'roam': 100, 'study': 100})
        x = self.ok(self.do(c, x, 'assign', seed=1))
        minutes = {p['id']: p['minutes'] for p in x['people']}
        for p in x['people']:
            self.assertEqual(p['minutes'], sum(25 if d['place'] == '복도' else 50 for d in p['duties']))
        self.assertTrue(any(v % 50 for v in minutes.values()), 'somebody has one corridor')
        x = self.ok(self.do(c, x, 'confirm'))
        x = self.save(c, x, rules={'weights': {'hall': 80}})
        self.assertEqual(x['state'], 'changed', 'the added-up minutes come from what was confirmed')
        x = self.ok(self.do(c, x, 'confirm'))
        self.assertEqual((x['state'], x['told']), ('open', 0))
        for bad in ({'hall': 201}, {'hall': -1}, {'hall': '50'}, {'door': 1}, [1]):
            plan = {**x['plan'], 'rules': {**x['plan']['rules'], 'weights': bad}}
            self.assertEqual(c.post('/api/proctor/save', {'id': x['id'], 'rev': x['rev'], 'plan': plan})[0], 400, bad)

    def test_conditions_of_one_person(self):
        c = self.admin()
        x = self.make(c, rooms=[{**r, 'need': 2} for r in places('1-1', '1-2', '1-3', '2-1')], limits={'T004': {'max': 1, 'sub': True}, 'T005': {'max': 0, 'sub': False}, 'gone': {'max': 1}})
        self.assertEqual(x['plan']['limits'], {'T004': {'max': 1, 'sub': True}})
        for seed in range(4):
            x = self.ok(self.do(c, x, 'assign', seed=seed))
            mine = [s for s in x['seats'] if s['who'] == 'T004']
            self.assertLessEqual(len(mine), 1)
            self.assertFalse([s for s in mine if s['seat'].endswith('|0') and '|r' in s['seat']], 'enough others for 정감독')
            self.musts(x)
        free = [s for s in x['seats'] if s['who'] != 'T004' and s['no'] not in {m['no'] for m in mine}]
        for s in free[:3]:
            got = self.do(c, x, 'put', seat=s['seat'], who='T004')
            if got[0] == 200:
                x = got[1]
        over = [s for s in x['seats'] if s['who'] == 'T004']
        self.assertGreater(len(over), 1)
        self.assertTrue(all(any('많아도 1교시' in w for w in s['soft']) for s in over), 'by hand it is allowed and said')
        for bad in ({'T004': {'max': -1}}, {'T004': {'max': 1, 'sub': 1}}, {'T004': 3}, [1]):
            self.assertEqual(c.post('/api/proctor/save', {'id': x['id'], 'rev': x['rev'], 'plan': {**x['plan'], 'limits': bad}})[0], 400, bad)

    def test_people_who_are_not_here_that_day(self):
        c, wd = self.admin(), str(date.fromisoformat(D1).weekday())
        self.assertEqual(c.post('/api/swaps/presence', {'people': {'T004': {wd: []}, 'T005': {wd: [1, 1]}}})[0], 200)
        self.addCleanup(self.sql, "DELETE FROM settings WHERE key='presence'")
        x = self.make(c)
        self.assertEqual(len(x['part']), 2)
        for seed in range(3):
            x = self.ok(self.do(c, x, 'assign', seed=seed))
            self.assertFalse([s for s in x['seats'] if s['who'] == 'T004' or s['who'] == 'T005' and s['no'] > 1])
        out = self.ok(c.get(f"/api/proctor/options?id={x['id']}&seat={x['seats'][0]['seat'].replace('|', '%7C')}"))
        self.assertEqual(next(p['why'] for p in out['people'] if p['id'] == 'T004'), '학교에 없는 시간')

    def test_a_long_break_ends_a_run(self):
        days = [{'id': 'd1', 'date': D1, 'periods': [{'no': n, 'start': s, 'end': e, 'halls': 1, 'subjects': {}} for n, s, e in ((1, '09:00', '09:50'), (2, '10:00', '10:50'), (3, '13:00', '13:50'))]}]
        x = self.make(self.a, days, [{'name': '강당', 'need': 0}])
        x = self.ok(self.do(self.a, self.save(self.a, x, who=self.only(x, 'T017')), 'assign'))
        self.assertEqual([(s['who'], s['soft']) for s in x['seats']], [('T017', [])] * 3)

    def test_earlier_exams_and_the_file_make_the_load_even(self):
        first = self.make(self.a, [{'id': 'd1', 'date': '2027-03-22', 'periods': periods({}, {}, halls=0)}], places('1-1', '1-2'), name='진단평가')
        first = self.ok(self.do(self.a, self.save(self.a, first, who=self.only(first, 'T001', 'T005'), rules={'homeroom': False}), 'assign'))
        four = ('T001', 'T005', 'T017', 'T018')
        days = [{'id': 'd1', 'date': D1, 'periods': periods({}, {}, halls=0)}]
        x = self.save(self.a, y := self.make(self.a, days, places('1-1', '1-2')), who=self.only(y, *four))
        self.assertEqual({p['before'] for p in x['people']}, {0}, 'a draft counts for nothing')
        self.ok(self.do(self.a, first, 'confirm'))
        x = self.ok(self.do(self.a, x, 'assign'))
        self.assertEqual({p['id']: (p['before'], p['minutes']) for p in x['people'] if p['id'] in four}, {'T001': (100, 0), 'T005': (100, 0), 'T017': (0, 100), 'T018': (0, 100)})
        # what was done before CampusView, from the form
        rows = self.server_mod.devices.read_xlsx(self.a.get('/api/proctor/before.xlsx')[1])
        self.assertEqual(rows[1], ['교직원코드', '이름', '누적 감독(분)'])
        write = lambda *lines: base64.b64encode(self.server_mod.timetable.write_xlsx([{'name': 's', 'rows': [['교직원코드', '이름', '누적 감독(분)'], *map(list, lines)]}])).decode()
        self.assertEqual(self.ok(self.a.post('/api/proctor/before', {'file': write(('T017', '', '1,000'), ('', '오하람', '900분'), ('T001', '김가람', ''))}))['before'], 2)
        x = self.ok(self.do(self.a, x, 'assign'))
        self.assertEqual({p['id']: p['total'] for p in x['people'] if p['id'] in four}, {'T001': 200, 'T005': 200, 'T017': 1000, 'T018': 900})
        for lines, text in ((('', '이나래', '10'), '교직원코드가 필요'), (('', '없는사람', '10'), '명렬에 없습니다'), (('T001', '', '많음'), '읽을 수 없'), (('T001', '', '-5'), '읽을 수 없')):
            status, out = self.a.post('/api/proctor/before', {'file': write(('T001', '', '5') if lines[0] != 'T001' else ('T002', '', '5'), lines)})
            self.assertEqual((status, text in out['error']), (400, True), out)
        self.assertEqual(self.a.post('/api/proctor/before', {'file': write(('T001', '', '5'), ('T001', '', '6'))})[0], 400)
        # counted from a chosen day, or not at all
        later = self.save(self.a, x, rules={'since': '2027-04-01'})
        self.assertEqual({p['before'] for p in later['people']}, {0})
        self.assertEqual(self.ok(self.a.post('/api/proctor/before', {'clear': True}))['before'], 0)

    def test_an_exam_of_last_school_year_is_not_added(self):
        old = self.make(self.a, [{'id': 'd1', 'date': '2027-02-10', 'periods': periods({}, halls=0)}], places('1-1'), name='작년 시험')
        self.ok(self.do(self.a, self.ok(self.do(self.a, old, 'assign')), 'confirm'))
        self.assertEqual({p['before'] for p in self.make(self.a)['people']}, {0})
        self.assertEqual(self.sql('SELECT COUNT(*) FROM rm_news'), [(0,)], 'nobody is told about what is over')

    # ---- by hand
    def test_moves_by_hand_and_pins(self):
        x = self.ok(self.do(self.a, self.make(self.a, off=[{'who': 'T001', 'day': 'd1', 'no': 1, 'note': '연수'}]), 'assign', seed=3))
        seat = lambda x, k: next(s for s in x['seats'] if s['seat'] == k)
        key = 'd1|1|r11|0'
        opts = self.ok(self.a.get(f'/api/proctor/options?id={x["id"]}&seat={key}'))
        people = {p['id']: p for p in opts['people']}
        self.assertIn('빼 달라고 한 시간(연수)', people['T001']['why'])
        self.assertEqual(people['T010']['why'], '감독에서 뺀 선생님')
        self.assertIn('담임 반', people['T002']['soft'])
        status, out = self.do(self.a, x, 'put', seat=key, who='T001')
        self.assertEqual((status, '연수' in out['error']), (409, True))
        free = next(p for p in opts['people'] if not p['why'] and not p['from'])
        y = self.ok(self.do(self.a, x, 'put', seat=key, who=free['id']))
        self.assertEqual(seat(y, key)['who'], free['id'])
        busy = next(s for s in y['seats'] if s['no'] == 1 and s['who'] and s['seat'] != key)
        z = self.ok(self.do(self.a, y, 'put', seat=key, who=busy['who']))
        self.assertEqual((seat(z, key)['who'], seat(z, busy['seat'])['who']), (busy['who'], free['id']), 'someone from next door trades places')
        self.musts(z)
        z = self.ok(self.do(self.a, z, 'pin', seat=key, pin=True))
        self.assertEqual(self.do(self.a, z, 'put', seat=key, who='')[0], 409)
        self.assertEqual(self.do(self.a, z, 'swap', seat=key, other='d1|2|r11|0')[0], 409)
        again = self.ok(self.do(self.a, z, 'assign', seed=99))
        self.assertEqual((seat(again, key)['who'], seat(again, key)['pin']), (busy['who'], True))
        self.musts(again)
        # the pinned person asks for that hour off afterwards: shown, not silently changed, and not to be confirmed
        late = self.save(self.a, again, off=[{'who': busy['who'], 'day': 'd1', 'no': 1}])
        self.assertIn('빼 달라고 한 시간', seat(late, key)['bad'])
        self.assertEqual(self.do(self.a, late, 'assign')[0], 400)
        self.assertEqual(self.do(self.a, late, 'confirm')[0], 400)
        loose = self.ok(self.do(self.a, late, 'pin', seat=key, pin=False))
        loose = self.ok(self.do(self.a, loose, 'assign'))
        self.musts(loose)
        empty = self.ok(self.do(self.a, loose, 'put', seat=key, who=''))
        self.assertEqual((seat(empty, key)['who'], empty['gaps']), ('', 1))

    def test_a_trade_that_would_put_someone_in_two_places_is_refused(self):
        x = self.ok(self.do(self.a, self.make(self.a), 'assign', seed=1))
        both = next(p for p in x['people'] if p['count'] >= 2)
        a, b = [s for s in x['seats'] if s['who'] == both['id']][:2]
        other = next(s for s in x['seats'] if s['no'] == b['no'] and s['seat'] != b['seat'])
        swaps = self.ok(self.a.get(f'/api/proctor/options?id={x["id"]}&seat={a["seat"]}'))['swaps']
        self.assertIn('그 시간에', swaps[other['seat']])
        self.assertEqual(self.do(self.a, x, 'swap', seat=a['seat'], other=other['seat'])[0], 409)
        good = next(k for k, why in swaps.items() if not why)
        self.musts(self.ok(self.do(self.a, x, 'swap', seat=a['seat'], other=good)))

    # ---- confirmed
    def test_confirming_tells_each_teacher_and_later_only_those_it_touches(self):
        x = self.ok(self.do(self.a, self.make(self.a), 'assign', seed=5))
        having = {s['who'] for s in x['seats']}
        x = self.ok(self.do(self.a, x, 'confirm'))
        self.assertEqual((x['told'], x['state']), (len(having), 'open'))
        for sid in ('T001', 'T002', 'T010'):
            self.assertEqual(len(self.news(sid)), int(sid in having), sid)
        t = self.teacher('T002')
        mine = [s for s in x['seats'] if s['who'] == 'T002']
        if mine:
            self.assertIn('4월 26일(월)', self.news('T002')[0][1])
        self.assertEqual(len(self.ok(t.get('/api/proctor/mine'))['duties']), len(mine))
        self.sql('DELETE FROM rm_news')
        same = self.ok(self.do(self.a, x, 'confirm'))
        self.assertEqual((same['told'], self.sql('SELECT COUNT(*) FROM rm_news')), (0, [(0,)]))
        a = same['seats'][0]
        opts = self.ok(self.a.get(f'/api/proctor/options?id={x["id"]}&seat={a["seat"]}'))['people']
        new = next(p for p in opts if not p['why'] and not p['from'])
        y = self.ok(self.do(self.a, same, 'put', seat=a['seat'], who=new['id']))
        self.assertEqual(y['state'], 'changed')
        self.assertEqual(self.ok(t.get(f'/api/proctor/exam?id={x["id"]}'))['seats'][0]['name'], a['name'], 'the others still see what was confirmed')
        self.assertEqual(self.ok(self.do(self.a, y, 'confirm'))['told'], 2)
        self.assertEqual({r[0] for r in self.sql('SELECT staff_id FROM rm_news')}, {a['who'], new['id']})
        self.assertEqual(self.ok(t.get(f'/api/proctor/exam?id={x["id"]}'))['seats'][0]['name'], new['name'])

    def test_two_exams_at_the_same_hour_do_not_share_people(self):
        x = self.ok(self.do(self.a, self.make(self.a), 'assign'))
        self.ok(self.do(self.a, x, 'confirm'))
        rooms = [{'name': '3-1', 'cls': '3-1', 'grade': 3}]
        late = [{'id': 'd1', 'date': D1, 'periods': [{'no': 1, 'start': '09:20', 'end': '10:30', 'halls': 1, 'subjects': {}}]}]
        y = self.ok(self.do(self.a, self.make(self.a, late, rooms, name='모의평가'), 'assign'))
        busy = {s['who'] for s in x['seats'] if s['no'] in (1, 2)}
        self.assertEqual({s['who'] for s in y['seats']} & busy, set())
        opts = self.ok(self.a.get(f'/api/proctor/options?id={y["id"]}&seat={y["seats"][0]["seat"]}'))['people']
        self.assertIn('1차 지필평가', next(p for p in opts if p['id'] in busy)['why'])

    def test_taking_back_and_deleting(self):
        x = self.ok(self.do(self.a, self.ok(self.do(self.a, self.make(self.a), 'assign')), 'confirm'))
        t = self.teacher('T002')
        back = self.ok(self.do(self.a, x, 'hide'))
        self.assertEqual((back['state'], back['gaps']), ('draft', 0))
        self.assertEqual(self.ok(t.get('/api/proctor/list'))['exams'], [])
        self.assertEqual({r[0] for r in self.sql('SELECT title FROM rm_news')}, {'시험 감독이 없어졌습니다'})
        self.assertEqual(self.ok(self.do(self.a, back, 'delete'))['exams'], [])
        self.assertEqual(self.sql('SELECT COUNT(*) FROM px_duties'), [(0,)])
        self.assertEqual(self.do(self.a, back, 'assign')[0], 404)

    # ---- together
    def test_two_officers_at_once(self):
        x = self.ok(self.do(self.a, self.make(self.a), 'assign'))
        b, gate, got = self.admin(), threading.Barrier(2), []
        a, c = x['seats'][0], x['seats'][1]

        def go(who):
            gate.wait()
            got.append(self.do(who, x, 'swap', seat=a['seat'], other=c['seat'])[0])
        both = [threading.Thread(target=go, args=(w,)) for w in (self.a, b)]
        [t.start() for t in both]
        [t.join() for t in both]
        self.assertEqual(sorted(got), [200, 409])
        self.assertEqual(self.do(self.a, x, 'assign')[0], 409, 'an old screen changes nothing')

    # ---- the file
    def test_the_file_has_both_tables(self):
        x = self.ok(self.do(self.a, self.make(self.a), 'assign'))
        read = lambda c: zipfile.ZipFile(io.BytesIO(c.get(f'/api/proctor/export.xlsx?id={x["id"]}')[1]))
        z = read(self.a)
        self.assertIn('고사실별', z.read('xl/workbook.xml').decode())
        rooms, people = (z.read(f'xl/worksheets/sheet{n}.xml').decode() for n in (1, 2))
        self.assertIn(x['seats'][0]['name'], rooms)
        self.assertIn('paperSize="9"', rooms)
        self.assertIn('누적(분)', people)
        x = self.ok(self.do(self.a, x, 'confirm'))
        self.assertNotIn('누적(분)', read(self.teacher('T002')).read('xl/worksheets/sheet2.xml').decode())

    # ---- the school around it
    def test_feature_off_and_a_teacher_who_leaves(self):
        x = self.make(self.a, off=[{'who': 'T022', 'day': 'd1', 'no': 1}], limits={'T022': {'max': 9}})
        x = self.save(self.a, x, who=self.only(x, 'T022', 'T001', 'T005'), rules={'lessons': False})
        self.ok(self.do(self.a, self.ok(self.do(self.a, x, 'assign')), 'confirm', gaps=True))
        self.ok(self.a.post('/api/features', {'features': {'proctor': 'off'}}))
        self.assertEqual((self.a.get('/api/proctor/list')[0], self.a.post('/api/proctor/create', {'name': 'x'})[0]), (404, 404))
        self.assertEqual(self.client().get('/api/proctor/list')[0], 401)
        self.ok(self.a.post('/api/features', {'features': {'proctor': 'on'}}))
        self.sql("INSERT INTO px_duties VALUES('old',1,'d|1|r|0','2020-04-01',1,'09:00','09:50',50,'1-1','T022','노을빛',0)")
        self.sql("INSERT INTO px_before VALUES('T022',300,'2027-03-08')")
        self.assertGreater(self.sql("SELECT COUNT(*) FROM px_duties WHERE staff_id='T022' AND date>'2027'")[0][0], 1)
        self.ok(self.a.post('/api/staff/admin/delete', {'kind': 'staff', 'id': 'T022'}))
        left = self.sql("SELECT staff_id, name, date FROM px_duties WHERE name='노을빛'")
        self.assertEqual([(s.startswith('T022#'), d) for s, _, d in left], [(True, '2020-04-01')], 'what is over keeps the name')
        self.assertEqual(self.sql('SELECT COUNT(*) FROM px_before'), [(0,)])
        now = self.ok(self.a.get('/api/proctor/exam?id=' + x['id']))
        self.assertGreater(now['gaps'], 0)
        self.assertNotIn('T022', json.dumps(now))

    def test_a_hundred_teachers_in_time_and_others_are_served_meanwhile(self):
        people = [(f'P{n:03d}', json.dumps({'name': f'가상{n:03d}', 'subject': ('국어', '수학', '영어', '과학', '사회')[n % 5], 'homeroom': f'{n // 10 + 1}-{n % 10 + 1}' if n < 30 else '', 'active': True}, ensure_ascii=False)) for n in range(100)]
        db = sqlite3.connect(self.db_path)
        db.executemany("INSERT INTO staff VALUES(?,?,NULL,NULL,NULL,NULL,'','')", people)
        db.commit()
        db.close()
        try:
            subjects = [{'1': '국어', '2': '수학', '3': '영어'}, {'1': '과학', '2': '사회', '3': '국어'}, {'1': '수학', '2': '영어', '3': '과학'}, {'1': '사회', '2': '국어', '3': '수학'}]
            days = [{'id': f'd{k}', 'date': f'2027-04-{26 + k}', 'periods': periods(*subjects, halls=3)} for k in range(4)]
            x = self.make(self.a, days, places(*(f'{g}-{c}' for g in (1, 2, 3) for c in range(1, 11))))
            x = self.save(self.a, x, who={p['id']: p['id'].startswith('P') for p in x['people']})
            slow, done = [], threading.Event()

            def others():
                c = self.client()
                while not done.is_set():
                    begin = time.monotonic()
                    self.assertEqual(c.get('/api/version')[0], 200)
                    slow.append(time.monotonic() - begin)
                    time.sleep(.02)
            watch = threading.Thread(target=others)
            watch.start()
            begin = time.monotonic()
            x = self.ok(self.do(self.a, x, 'assign', seed=1))
            took = time.monotonic() - begin
            done.set()
            watch.join()
            self.musts(x)
            load = [p['count'] for p in x['people'] if p['in']]
            print(f'\n  {len(x["seats"])} seats, {took:.1f}s, other requests at most {max(slow):.2f}s, {min(load)}~{max(load)} periods each, broken wishes {sum(len(s["soft"]) for s in x["seats"])}')
            self.assertLess(took, 10)
            self.assertLess(max(slow), 1.5)
            self.assertGreater(len(slow), 10)
            self.assertEqual((x['gaps'], len(load)), (0, 100))
            self.assertLessEqual(max(load) - min(load), 1)
            self.assertEqual([s['soft'] for s in x['seats'] if s['soft']], [])
        finally:
            self.sql("DELETE FROM staff WHERE id LIKE 'P%'")


class EmptySchool(Kit, Base):
    def test_no_staff_no_timetable(self):
        for t in ('staff', 'staff_records', 'tt_versions', 'tt_slots'):
            self.sql(f'DELETE FROM {t}')
        self.sql("DELETE FROM settings WHERE key IN ('timetable','staffSchool')")
        a = self.admin()
        out = self.ok(a.get('/api/proctor/list'))
        self.assertEqual((out['exams'], out['classes'], len(out['times'])), ([], [], 12))
        x = self.ok(a.post('/api/proctor/create', {'name': '첫 시험'}))
        self.assertEqual((x['seats'], x['people'], x['gaps']), ([], [], 0))
        self.assertEqual(self.do(a, x, 'assign')[0], 400)
        x = self.save(a, x, days=[{'date': D1, 'periods': periods({})}], places=[{'name': '1-1'}])
        self.assertEqual((len(x['seats']), self.do(a, x, 'assign')[0], self.do(a, x, 'confirm')[0]), (2, 400, 400))
        self.assertEqual(a.get(f'/api/proctor/export.xlsx?id={x["id"]}')[0], 200)
        self.assertEqual(a.get('/api/proctor/before.xlsx')[0], 200)
        self.assertEqual(self.ok(a.get('/api/proctor/mine'))['duties'], [])


if __name__ == '__main__':
    unittest.main()
