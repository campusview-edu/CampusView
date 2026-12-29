"""선택과목 수업군 편성 (elective.py, elective_solve.py, elective_check.py): the survey, the plans, the check of every
student, adopting into the 시수표, and who may ask. Fictional data only: the students are made up numbers."""
import base64
import io
import json
import random
import sqlite3
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

import test_trial
from test_planning import PlanningBase
from test_staff import REPO, load

solve = load('campus_elective_solve_for_tests', REPO / 'app/server/elective_solve.py')
check = load('campus_elective_check_for_tests', REPO / 'app/server/elective_check.py')

SIX = ['물리학', '화학', '생명과학', '지구과학', '세계사', '윤리', '지리', '경제', '정치', '문학', '심리학']
THREE = ['일본어', '중국어', '프랑스어', '미술창작', '음악연주', '체육탐구', '정보']


def b64(blob):
    return base64.b64encode(blob).decode()


def form(six=SIX, three=THREE, pick6=6, pick3=3, fixed=(('국어', 4),)):
    rows = ['학년,학기,구분,교과,과목,주당시수,선택묶음,고르는 수']
    rows += [f'2,1,지정,{s},{s},{h},,' for s, h in fixed]
    rows += [f'2,1,선택,탐구,{s},3,a,{pick6}' for s in six]
    rows += [f'2,1,선택,생활,{s},2,b,{pick3}' for s in three]
    return '\n'.join(rows)


def survey(people, six=SIX, three=THREE, pick6=6, pick3=3, seed=7, names=False):
    """A pasted table: made-up numbers and picks, with some subjects more wanted than others."""
    rng = random.Random(seed)
    heads = ['번호'] + (['이름'] if names else []) + [f'묶음 a 선택{i + 1}' for i in range(pick6)] + [f'묶음 b 선택{i + 1}' for i in range(pick3)]
    rows = [heads]
    for n in range(people):
        def choose(pool, k, lean):
            left, out = list(range(len(pool))), []
            while len(out) < k:
                i = rng.choices(left, [lean[i] for i in left])[0]
                left.remove(i)
                out.append(pool[i])
            return out
        lean6 = [1.6, 1.4, 1.5, 0.8, 1.0, 1.2, 0.7, 1.1, 0.6, 1.3, 0.9]
        rows.append([f'2{n + 1:04d}'] + ([f'가상이름{n}'] if names else []) + choose(six, pick6, (lean6 * 3)[:len(six)])
                    + choose(three, pick3, [1.0] * len(three)))
    return '\n'.join('\t'.join(r) for r in rows)


class Elective(PlanningBase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tt, cls.maker, cls.elective = cls.server_mod.timetable, cls.server_mod.maker, cls.server_mod.elective

    def ask(self, action, data=None, status=200, who=None):
        code, out = (who or self.a).post('/api/maker/elective/' + action, data or {})
        self.assertEqual(code, status, out)
        return out

    def view(self, grade=2):
        code, out = self.a.get(f'/api/maker/elective/{grade}')
        self.assertEqual(code, 200, out)
        return out

    def ready(self, text=None):
        self.assertEqual(self.a.post('/api/maker/curriculum/settings', {'year': 2027, 'term': 1, 'size': 28, 'split': 2})[0], 200)
        code, out = self.a.post('/api/maker/curriculum/upload', {'text': text or form()})
        self.assertEqual(code, 200, out)

    def run_search(self, seconds=30, **more):
        self.ask('start', {'grade': 2, 'seconds': seconds, 'cap': 28, **more})
        for _ in range(int(seconds * 10) + 300):
            run = self.a.get('/api/maker/elective/run')[1]['run']
            if not run['running']:
                self.assertEqual(run['error'], '')
                return self.view()
            time.sleep(0.1)
        self.fail('the search did not end')

    def stored(self):
        db = sqlite3.connect(self.db_path)
        try:
            return json.loads(db.execute("SELECT value FROM mk_state WHERE key='elective'").fetchone()[0])
        finally:
            db.close()

    def students_of(self, entry):
        return entry['survey']['students']

    # ---------------------------------------------------------------- the whole way
    def test_three_hundred_students_to_a_timetable_draft(self):
        self.ready()
        v = self.view()
        self.assertEqual([(p['pick'], ''.join(p['names'])) for p in v['pools']], [(6, 'ABCDEF'), (3, 'GHI')])
        self.assertEqual(self.ask('upload', {'grade': 2, 'text': survey(300)})['count'], 300)
        began = time.monotonic()
        v = self.run_search()
        took = time.monotonic() - began
        r = v['result']
        print(f'\n300 students, 택6+택3: {len(r["plans"])} plans in {took:.1f}s', flush=True)
        self.assertEqual(r['status'], 'ok')
        self.assertGreaterEqual(len(r['plans']), 2)
        for i, p in enumerate(r['plans']):
            self.assertEqual((p['checked'], p['rejected'] if 'rejected' in p else 0), (300, 0))
            self.assertLessEqual(p['largest'], 28)
            self.assertGreater(p['smallest'], 0)
            if i:
                self.assertGreater(p['moved'], 0)             # not the same plan under other names
        # the check again, from what is saved, with nothing of the solver's
        entry = self.stored()['2027:1:2']
        kept = [{'key': p['key'], 'label': p['label'], 'names': p['names'], 'cap': 28, 'teachers': {}} for p in v['pools']]
        for plan in entry['result']['plans']:
            self.assertEqual(check.verify(kept, self.students_of(entry), plan), [])

        fp = r['fp']
        self.ask('adopt', {'grade': 2, 'plan': 7, 'fp': fp}, 400)
        self.ask('adopt', {'grade': 2, 'plan': 0, 'fp': 'old'}, 409)
        v = self.ask('adopt', {'grade': 2, 'plan': 0, 'fp': fp})
        self.assertEqual((v['adopted']['index'], v['adopted']['matches']), (0, True))
        data = self.a.get('/api/maker/data')[1]
        pools = {p['pool']: p for p in data['curriculum']['pools']}
        self.assertEqual(''.join(pools['a']['names']), 'ABCDEF')
        for s in pools['a']['subjects']:
            self.assertEqual(s['people'], next(x['people'] for x in v['subjects'][pools['a']['key']] if x['subject'] == s['subject']))

        code, blob = self.a.get('/api/maker/elective/assignment/2.xlsx')
        self.assertEqual(code, 200)
        sheets = {s['name']: s['rows'] for s in self.tt.read_workbook(blob)}
        self.assertEqual(sheets['학생별 배정'][0], ['번호'] + [f'{n}군' for n in 'ABCDEFGHI'])
        self.assertEqual(len(sheets['학생별 배정']), 301)
        self.assertEqual(sum(int(r[3]) for r in sheets['반별 명단'][1:]), 300 * 9)

        # into the 시수표, teachers written, then the ordinary search and draft
        code, out = self.a.post('/api/maker/curriculum/fill', {})
        self.assertEqual(code, 200, out)
        rows = out['plan']['rows']
        opened = sum(sum(s['rooms']) for p in pools.values() for s in p['subjects'])
        self.assertEqual(len([r for r in rows if r['group']]), opened)
        n = 0
        for row in rows:
            if row['group'] or row['classes'][0].startswith('2-'):
                n += 1
                row['teacher'] = f'선생{n:02d}'
        plan = {**out['plan'], 'rows': [r for r in rows if r['classes'][0].startswith('2-')], 'fixed': [], 'slots': []}
        self.assertEqual(self.a.post('/api/maker/save', {'plan': plan})[0], 200)
        self.assertEqual(self.a.post('/api/maker/start', {'seconds': 8})[0], 200)
        while self.a.get('/api/maker/run')[1]['run']['running']:
            time.sleep(0.2)
        data = self.a.get('/api/maker/data')[1]
        self.assertEqual(data['result']['missing'], [], data['errors'])
        code, out = self.a.post('/api/maker/draft', {})
        self.assertEqual(code, 200, out)
        self.assertEqual(out['draft']['clashCount'], 0)

        # teachers now known: the next plans are checked against them, and adopting again keeps what it can
        v = self.view()
        self.assertIn('물리학', v['teachers']['checked'])
        self.assertIsNone(v['result'])
        self.assertTrue(v['oldResult'])
        self.assertTrue(v['adopted']['matches'])
        self.ask('adopt', {'grade': 2, 'plan': 0, 'fp': fp}, 409)
        v = self.run_search()
        self.assertEqual(v['result']['status'], 'ok')
        v = self.ask('adopt', {'grade': 2, 'plan': 0, 'fp': v['result']['fp']})
        self.assertEqual(v['adopted']['teachers'], opened)
        self.assertGreater(v['adopted']['kept'], opened // 3)

        # hand-changed numbers no longer match the 배정표
        key, p = pools['a']['key'], pools['a']
        subjects = [{'subject': s['subject'], 'people': s['people'], 'rooms': [0] * 6} for s in p['subjects']]
        self.assertEqual(self.a.post('/api/maker/curriculum/pool', {'key': key, 'names': p['names'], 'subjects': subjects})[0], 200)
        self.assertFalse(self.view()['adopted']['matches'])
        self.assertEqual(self.a.get('/api/maker/elective/assignment/2.xlsx')[0], 400)

    # ---------------------------------------------------------------- too few plans
    def small(self, six, pick, combos):
        self.ready(form(six=six, three=[], pick6=pick))
        heads = ['번호'] + [f'선택{i + 1}' for i in range(pick)]
        rows, n = [heads], 0
        for combo, people in combos:
            for _ in range(people):
                n += 1
                rows.append([str(100 + n), *combo])
        self.ask('upload', {'grade': 2, 'text': '\n'.join('\t'.join(r) for r in rows)})

    def test_impossible(self):
        self.small(['물리학', '화학', '윤리'], 2, [(('물리학', '화학'), 5), (('화학', '윤리'), 5), (('물리학', '윤리'), 5)])
        r = self.run_search(10)['result']
        self.assertEqual((r['status'], r['proven'], r['plans']), ('none', True, []))
        stuck = next(iter(r['pools'].values()))['stuck']
        self.assertEqual(len(stuck['pairs']), 3)
        self.assertEqual(stuck['pairs'][0]['students'], 5)
        self.assertGreater(stuck['left'], 0)
        more = [x for x in r['suggestions'] if x['kind'] == 'rooms' and x['count'] >= 1]
        self.assertTrue(more, r['suggestions'])
        x = more[0]
        after = self.run_search(10, rooms={x['key']: {x['subject']: x['value']}})['result']
        self.assertTrue(after['plans'])
        self.ask('adopt', {'grade': 2, 'plan': 0, 'fp': r['fp']}, 409)

    def test_only_one(self):
        self.small(['물리학', '화학'], 2, [(('물리학', '화학'), 20)])
        r = self.run_search(10)['result']
        self.assertEqual((r['status'], r['proven'], len(r['plans'])), ('one', True, 1))

    def test_too_few_sections_says_so_and_how(self):
        self.small(['물리학', '화학', '윤리', '지리'], 2, [(('물리학', '화학'), 40), (('윤리', '지리'), 20)])
        r = self.run_search(10, rooms={})['result']
        if r['status'] != 'ok':
            self.assertTrue(r['suggestions'])
        r = self.run_search(10, rooms={self.view()['pools'][0]['key']: {'물리학': 1}})['result']
        self.assertEqual((r['status'], r['proven']), ('none', True))
        self.assertIn('물리학', next(iter(r['pools'].values()))['reasons'][0])

    # ---------------------------------------------------------------- uploads
    def test_bad_uploads_store_nothing(self):
        self.ready()
        self.ask('clear', {'grade': 2})
        good = survey(5).split('\n')

        def bad(lines, *words):
            out = self.ask('upload', {'grade': 2, 'text': '\n'.join(lines)}, 400)
            for w in words:
                self.assertIn(w, out['error'])
            self.assertIsNone(self.view()['survey'])
        cells = good[1].split('\t')
        bad([good[0], '\t'.join([cells[0], '물리', *cells[2:]])], '2번째 줄', '「물리」', '「물리학」인가요')
        bad([good[0], '\t'.join(cells[:-1])], '2번째 줄', '3과목을 골라야 하는데 2과목')
        bad([good[0], '\t'.join([cells[0], cells[2], *cells[2:]])], '두 번')
        bad([good[0], good[1], good[2], good[1]], '4번째 줄', '2번째 줄과 겹칩니다')
        out = self.ask('upload', {'grade': 2, 'text': '\n'.join([good[0], '\t'.join(['홍길동', *cells[1:]])])}, 400)
        self.assertNotIn('홍길동', out['error'])
        bad(['아무 표', '1\t2'], '번호')
        bad([good[0]], '한 명도')
        bad([good[0]] + [good[1].replace(cells[0], str(n)) for n in range(1, 1503)], '1500명')
        self.ask('upload', {'grade': 2, 'text': 'x' * 400001}, 400)
        self.ask('upload', {'grade': 2, 'text': '번호\t선택1\n"' + 'x' * 200000}, 400)
        self.ask('upload', {'grade': 2, 'file': '!!!'}, 400)
        self.ask('upload', {'grade': 2, 'file': b64(b'not a workbook')}, 400)
        self.ask('upload', {'grade': 2, 'file': b64(b'0' * (2 * 1024 * 1024 + 1))}, 400)
        self.ask('upload', {'grade': 9, 'text': good[0]}, 400)
        self.ask('upload', {'grade': 1, 'text': '\n'.join(good)}, 400)          # no 고르는 과목 in this grade
        self.ask('start', {'grade': 2}, 400)
        self.ask('nope', {'grade': 2}, 404)
        self.assertEqual(self.a.get('/api/maker/elective/template/1.xlsx')[0], 400)
        self.assertEqual(self.a.get('/api/maker/elective/assignment/2.xlsx')[0], 400)
        self.assertEqual(self.a.get('/api/maker/elective/nope')[0], 404)

    def test_template_filled_and_uploaded(self):
        self.ready()
        code, blob = self.a.get('/api/maker/elective/template/2.xlsx')
        self.assertEqual(code, 200)
        sheet = self.tt.read_workbook(blob)[0]
        heads = sheet['rows'][1]
        self.assertEqual((heads[0], heads[1], heads[-1], len(heads)), ('번호', '묶음 a 선택1', '묶음 b 선택3', 10))
        lines = [r.split('\t') for r in survey(30).split('\n')[1:]]
        filled = self.tt.write_xlsx([{'name': '수요조사', 'rows': [[('안내', 7)], [(c, 1) for c in heads]] + [[(v, 2) for v in r] for r in lines]}])
        self.assertEqual(self.ask('upload', {'grade': 2, 'file': b64(filled)})['count'], 30)

    def test_names_are_never_kept(self):
        self.ready()
        out = self.ask('upload', {'grade': 2, 'text': survey(120, names=True)})
        self.assertTrue(out['namesSkipped'])
        r = self.run_search(10)['result']
        self.assertTrue(r['plans'])
        self.ask('adopt', {'grade': 2, 'plan': 0, 'fp': r['fp']})
        blob = self.a.get('/api/maker/elective/assignment/2.xlsx')[1]
        z = zipfile.ZipFile(io.BytesIO(blob))
        self.assertNotIn('가상이름', ''.join(z.read(n).decode() for n in z.namelist()))
        for path in self.db_path.parent.glob(self.db_path.name + '*'):
            self.assertNotIn('가상이름'.encode(), path.read_bytes(), path.name)
            self.assertNotIn(json.dumps('가상이름')[1:-1].encode(), path.read_bytes(), path.name)

    def test_a_pool_without_a_number_of_picks_is_not_guessed(self):
        self.assertEqual(self.a.post('/api/maker/curriculum/settings', {'year': 2027, 'term': 1, 'size': 28, 'split': 2})[0], 200)
        self.assertEqual(self.a.post('/api/maker/curriculum/upload', {'text': form(six=['물리학', '화학', '윤리'], three=[], pick6='')})[0], 200)
        self.assertFalse(self.view()['pools'][0]['decided'])
        self.assertIn('몇 과목', self.ask('upload', {'grade': 2, 'text': '번호\t선택1\n1\t화학'}, 400)['error'])

    def test_backup_holds_the_survey(self):
        self.ready()
        self.ask('upload', {'grade': 2, 'text': survey(12)})
        folder = Path(tempfile.mkdtemp(dir=self.tmp))
        made = self.server_mod.backups.make(self.db_path, folder)
        db = sqlite3.connect(folder / made['name'])
        try:
            kept = json.loads(db.execute("SELECT value FROM mk_state WHERE key='elective'").fetchone()[0])
        finally:
            db.close()
        self.assertEqual(len(kept['2027:1:2']['survey']['students']), 12)

    # ---------------------------------------------------------------- while it runs, and who may ask
    def test_nothing_else_changes_during_a_search(self):
        self.ready()
        self.ask('upload', {'grade': 2, 'text': survey(12)})
        run = self.maker.run_for(self.httpd.store)
        run.update(running=True, kind='elective', stop=False)
        try:
            self.assertEqual(self.a.post('/api/maker/curriculum/fill', {})[0], 409)
            self.assertEqual(self.a.post('/api/maker/start', {'seconds': 5})[0], 409)
            self.ask('clear', {'grade': 2}, 409)
            self.ask('start', {'grade': 2}, 409)
            self.assertFalse(self.a.get('/api/maker/run')[1]['run']['running'])         # the 시간표 screen is not told
            self.assertEqual(self.a.post('/api/maker/stop', {})[0], 200)
            self.assertFalse(run['stop'])
            self.ask('stop')
            self.assertTrue(run['stop'])
        finally:
            run.update(self.maker.IDLE_RUN)

    def test_stop_ends_the_search(self):
        self.ready()
        self.ask('upload', {'grade': 2, 'text': survey(300)})
        self.ask('start', {'grade': 2, 'seconds': 180, 'cap': 28})
        self.ask('stop')
        for _ in range(300):
            if not self.a.get('/api/maker/elective/run')[1]['run']['running']:
                break
            time.sleep(0.1)
        else:
            self.fail('it did not stop')
        self.assertTrue(self.view()['result']['stopped'])

    def test_who_may_ask(self):
        self.ready()
        nobody = self.client()
        for path in ('2', 'run', 'template/2.xlsx', 'assignment/2.xlsx'):
            self.assertEqual(nobody.get('/api/maker/elective/' + path)[0], 401, path)
        for action in ('upload', 'start', 'stop', 'adopt', 'clear'):
            self.assertEqual(nobody.post('/api/maker/elective/' + action, {'grade': 2})[0], 401, action)
        t = self.staff('T001')
        self.assertEqual(t.get('/api/maker/elective/2')[0], 403)
        self.ask('upload', {'grade': 2, 'text': survey(3)}, 403, who=t)
        self.assertEqual(self.a.post('/api/grants', {'cap': 'maker', 'rules': [{'type': 'person', 'who': 'T001'}]})[0], 200)
        try:
            self.assertEqual(t.get('/api/maker/elective/2')[0], 200)
            self.ask('upload', {'grade': 2, 'text': survey(3)}, who=t)
            self.assertEqual(t.post('/api/maker/elective/clear', {'grade': 2}, csrf='wrong')[0], 403)
        finally:
            self.a.post('/api/grants', {'cap': 'maker', 'rules': []})


class Trial(test_trial.Base):
    """A trial school takes no student data."""

    def test_the_trial_school_is_refused(self):
        b = self.browser()
        b.enter('admin')
        csrf = b.admin_csrf()
        self.assertEqual(b.get('/api/maker/data')[0], 200)
        for path in ('2', 'run', 'template/2.xlsx', 'assignment/2.xlsx'):
            status, out = b.get('/api/maker/elective/' + path)
            self.assertEqual(status, 403, path)
        for action in ('upload', 'start', 'stop', 'adopt', 'clear'):
            status, out = b.post('/api/maker/elective/' + action, {'grade': 2, 'text': '번호\n1'}, csrf)
            self.assertEqual(status, 403, (action, out))


class Checker(unittest.TestCase):
    """The check must catch what a wrong solver could hand it."""
    pools = [{'key': 'p', 'label': '묶음 a', 'names': ['A', 'B'], 'cap': 2, 'teachers': {}}]
    students = [{'no': '1', 'picks': {'p': ['물리', '화학']}}, {'no': '2', 'picks': {'p': ['물리', '화학']}}]
    good = {'p': {'rooms': {'물리': [1, 0], '화학': [0, 1]}, 'seats': {'1': [['물리', 1], ['화학', 1]], '2': [['물리', 1], ['화학', 1]]}}}

    def plan(self, **change):
        out = json.loads(json.dumps(self.good))
        out['p'].update(change)
        return out

    def test_what_it_catches(self):
        self.assertEqual(check.verify(self.pools, self.students, self.good), [])
        seats = self.good['p']['seats']
        for wrong in ({'seats': {'1': seats['1']}},                                              # a student left out
                      {'seats': {**seats, '2': [['물리', 1], ['물리', 1]]}},                        # not what was picked
                      {'seats': {**seats, '2': [['화학', 1], ['물리', 1]]}},                        # not in that group
                      {'seats': {**seats, '2': [['물리', 2], ['화학', 1]]}},                        # no such 반
                      {'rooms': {'물리': [1], '화학': [0, 1]}}):
            with self.subTest(wrong=wrong):
                self.assertTrue(check.verify(self.pools, self.students, self.plan(**wrong)))
        self.assertTrue(check.verify([{**self.pools[0], 'cap': 1}], self.students, self.good))            # over the 정원
        self.assertTrue(check.verify([{**self.pools[0], 'names': ['A', 'A']}], self.students, self.good))
        two = self.plan(rooms={'물리': [2, 0], '화학': [0, 1]})
        self.assertTrue(check.verify([{**self.pools[0], 'teachers': {'물리': ['김']}}], self.students, two))  # one teacher, two 반
        self.assertEqual(check.verify([{**self.pools[0], 'teachers': {'물리': ['김', '이']}}], self.students, two), [])


class Solver(unittest.TestCase):
    def test_a_student_who_cannot_be_seated_is_found_at_once(self):
        k = 12
        left = [[1] * (k - 1) + [0] for _ in range(k)]          # twelve picks, eleven groups with room
        began = time.monotonic()
        self.assertIsNone(next(solve._ways(tuple(range(k)), left, left, k), None))
        self.assertLess(time.monotonic() - began, 1)

    def test_teachers_limit_the_layout(self):
        picks = [[0, 1]] * 20 + [[0, 2]] * 20
        p = solve.Problem(2, ['물리', '화학', '윤리'], [2, 1, 1], 20, picks, {0: ['김']})
        out = solve.solve(p, 3)
        self.assertTrue(out['found'])
        for x, _ in out['found']:
            self.assertEqual(sorted(x[0]), [1, 1])                  # one teacher: the two 반 stand at different times

    def test_same_layout_under_other_names(self):
        self.assertEqual(solve.canonical([[1, 0], [0, 1]]), solve.canonical([[0, 1], [1, 0]]))
        self.assertEqual(solve.distance([[1, 0], [0, 1]], [[0, 1], [1, 0]], 2), 0)


if __name__ == '__main__':
    unittest.main()
