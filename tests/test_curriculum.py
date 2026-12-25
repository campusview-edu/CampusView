"""편제표 (curriculum.py): reading forms by their headings, 과목군·분반, the 시수표 skeleton, the comparison and the sheets for the
departments; and what maker.py does with shared lessons, given 선택군 times and lines without a teacher. Fictional data only."""
import base64
import sqlite3
import unittest

from test_planning import PlanningBase, REPO

FILE = REPO / 'schools/sample/files/curriculum.xlsx'


def b64(blob):
    return base64.b64encode(blob).decode()


class Curriculum(PlanningBase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cur, cls.tt, cls.maker = cls.server_mod.curriculum, cls.server_mod.timetable, cls.server_mod.maker

    def ask(self, action, data=None, status=200):
        code, out = self.a.post('/api/maker/curriculum/' + action, data or {})
        self.assertEqual(code, status, out)
        return out

    def ready(self, term=1):
        self.ask('settings', {'year': 2027, 'term': term, 'size': 28, 'split': 2})
        return self.ask('upload', {'file': b64(FILE.read_bytes()), 'fileName': '편제표.xlsx'})

    def current(self):
        status, out = self.a.post('/api/maker/from-current', {})
        self.assertEqual(status, 200, out)
        return out

    def sheet(self, *rows):
        return [{'name': '편제표', 'rows': [list(r) for r in rows]}]

    # ---------------------------------------------------------------- reading
    def test_sample_file(self):
        out = self.ready()
        grades = {g['grade']: g for g in out['curriculum']['grades']}
        self.assertEqual(sorted(grades), [1, 2, 3])
        self.assertEqual((grades[1]['fixedHours'], grades[1]['choiceHours'], grades[1]['creative']), (32, 0, 2))
        self.assertEqual(grades[3]['choiceHours'], 2)
        self.assertEqual(self.ready(term=2)['curriculum']['pools'][0]['names'], ['A', 'B', 'C'])

    def test_the_timetable_agrees_with_the_sample(self):
        self.ready()
        out = self.current()
        self.assertEqual(out['curriculum']['check']['bad'], [])
        self.assertEqual(out['curriculum']['check']['warn'], [])

    def test_other_forms(self):
        read = self.cur.read_sheets
        # 단위 form: spaces in headings, 'a군/4학점/택3', 대문자 묶음, a total row, broken formulas, a line without a name
        got = read(self.sheet(['고등학교 교육과정 편제'], ['2026학년도 입학생'], ['구 분', '교과 (군)', '과 목', '운영 단위', '1학년', '1학년', '2학년', '2학년'],
                              ['', '', '', '', '1학기', '2학기', '1학기 (선택군)', '2학기'],
                              ['학교 지정', '국어', '국어*', '8', '4', '4', '', ''], ['', '', '문학', '4', '', '', '4.0', '#VALUE!'], ['', '', '', '2', '', '', '2', ''],
                              ['학생 선택', '사회', '세계사', '4', '', '', 'a군/4학점/택3', 'A/2/1'], ['교과 학점 소계', '', '', '', '4', '4', '계산보류', '']))
        self.assertEqual(got['admission'], 2026)
        self.assertEqual([(e['grade'], e['term'], e['kind'], e['area'], e['subject'], e['hours'], e['pool'], e['pick']) for e in got['entries']],
                         [(1, 1, 'fixed', '국어', '국어', 4, '', 0), (1, 2, 'fixed', '국어', '국어', 4, '', 0), (2, 1, 'fixed', '국어', '문학', 4, '', 0),
                          (2, 1, 'choice', '사회', '세계사', 4, 'a', 3), (2, 2, 'choice', '사회', '세계사', 2, 'A', 1)])
        self.assertTrue(any('이름이 비어' in n for n in got['notes']))
        self.assertTrue(any('알아보지 못한 칸 1개' in n for n in got['notes']))
        # numbers under 선택 with 택2 in 비고; 중학교 form counting lessons a term
        got = read(self.sheet(['구분', '교과', '과목', '3학년', '3학년', '비고'], ['', '', '', '1학기', '2학기', ''],
                              ['선택', '사회', '정치', '3', '', '택2'], ['선택', '사회', '경제', '3', '', '택2'], ['선택', '과학', '화학', '2', '', '택1']))
        self.assertEqual([(e['pool'], e['pick']) for e in got['entries']], [('a', 2), ('a', 2), ('b', 1)])
        got = read(self.sheet(['교과(군)', '과목', '1학년', '1학년'], ['', '', '1학기', '2학기'], ['국어', '국어', '68', '68'], ['수학', '수학', '51', '68'], ['창의적 체험활동', '창의적 체험활동', '51', '51']))
        self.assertEqual([e['hours'] for e in got['entries']], [4, 4, 3, 4])
        self.assertEqual(got['creative'], {(1, 1): 3, (1, 2): 3})
        with self.assertRaisesRegex(ValueError, '간단 양식'):
            read(self.sheet(['이름', '부서'], ['홍길동', '교무부']))

    def test_admission_year_fills_only_its_grade(self):
        self.ask('settings', {'year': 2027, 'term': 1, 'size': 28, 'split': 2})
        blob = self.tt.write_xlsx([{'name': 'a', 'rows': [['2026학년도 입학생'], ['과목', '1학년', '1학년', '2학년', '2학년'], ['', '1학기', '2학기', '1학기', '2학기'], ['국어', '4', '4', '3', '3']]}])
        self.assertEqual([g['grade'] for g in self.ask('upload', {'file': b64(blob)})['curriculum']['grades']], [2])
        self.assertEqual([g['grade'] for g in self.ask('upload', {'file': b64(blob), 'grade': 1})['curriculum']['grades']], [1, 2])
        self.ask('upload', {'file': b64(blob), 'grade': 3}, 400)
        self.assertEqual([g['grade'] for g in self.ask('remove', {'grade': 1})['curriculum']['grades']], [2])

    def test_flat_form_and_pasted_answer(self):
        self.ask('settings', {'year': 2027, 'term': 1, 'size': 28, 'split': 2})
        out = self.ask('upload', {'text': '네, 옮겼습니다.\n```csv\n학년,학기,구분,교과,과목,주당시수,선택묶음,고르는 수\n1,1,지정,국어,공통국어1,4,,\n2,1,선택,과학,물리학,4,a,2\n2,1,선택,과학,화학,4,a,2\n```'})
        self.assertEqual([(g['fixedHours'], g['choiceHours']) for g in out['curriculum']['grades']], [(4, 0), (0, 8)])
        table = '| 학년 | 학기 | 구분 | 교과 | 과목 | 주당시수 | 선택묶음 | 고르는 수 |\n|---|---|---|---|---|---|---|---|\n| 3 | 1 | 지정 | 수학 | 미적분 | 5 | | |'
        self.assertEqual(len(self.ask('upload', {'text': table})['curriculum']['grades']), 3)
        self.ask('upload', {'text': '표가 없는 답'}, 400)
        blob = self.a.get('/api/maker/curriculum/template.xlsx')[1]
        self.assertEqual(self.ask('upload', {'file': b64(blob)})['curriculum']['grades'][1]['choiceHours'], 12)

    # ---------------------------------------------------------------- 과목군
    def test_split_levels_the_groups(self):
        people = [('물리학', 60), ('화학', 58), ('생명과학', 55), ('지구과학', 27), ('세계사', 26), ('경제', 20), ('정치', 15)]
        rooms, seats = self.cur.split(people, 3, 28)
        self.assertEqual({k: sum(v) for k, v in rooms.items()}, {'물리학': 3, '화학': 3, '생명과학': 2, '지구과학': 1, '세계사': 1, '경제': 1, '정치': 1})
        self.assertEqual(rooms['물리학'], [1, 1, 1])
        self.assertAlmostEqual(sum(seats), 261, delta=2)
        self.assertLess(max(seats) - min(seats), 15)

    def pool(self, auto=True):
        out = self.ready(term=2)
        p = next(x for x in out['curriculum']['pools'] if x['grade'] == 2)
        subjects = [{'subject': s['subject'], 'people': n, 'rooms': [0, 0, 0]} for s, n in zip(p['subjects'], (27, 27, 27, 27, 27, 27, 27, 27, 0, 27))]
        return self.ask('pool', {'key': p['key'], 'names': ['가', '나', '다'], 'subjects': subjects, 'auto': auto}), p

    def test_pool_to_rows_keeps_teachers(self):
        out, p = self.pool()
        saved = next(x for x in out['curriculum']['pools'] if x['grade'] == 2)
        self.assertEqual([sum(s['rooms'][i] for s in saved['subjects']) for i in range(3)], [3, 3, 3])
        out = self.ask('fill')
        rows = out['plan']['rows']
        mine = [r for r in rows if r['group'] in ('가', '나', '다')]
        self.assertEqual((len(mine), {r['hours'] for r in mine}, {len(r['classes']) for r in mine}), (9, {4}, {3}))
        self.assertTrue(any('교사를 적지 않은 줄' in e for e in out['errors']))
        self.assertTrue(any('3학년 묶음 A' in n for n in out['notes']))
        for i, r in enumerate(rows):
            r['teacher'] = f'선생{i}'
        self.assertEqual(self.a.post('/api/maker/save', {'plan': {**out['plan'], 'rows': rows}})[0], 200)
        again = self.ask('fill')['plan']['rows']
        self.assertEqual({(r['subject'], r['group'], tuple(r['classes'])): r['teacher'] for r in again}, {(r['subject'], r['group'], tuple(r['classes'])): r['teacher'] for r in rows})
        self.ask('pool', {'key': p['key'], 'names': ['가', '가', '다'], 'subjects': []}, 400)
        self.ask('pool', {'key': 'x', 'names': ['가'], 'subjects': []}, 400)

    # ---------------------------------------------------------------- departments
    def test_sheets_go_out_and_come_back(self):
        self.ready()
        self.ask('fill')
        status, blob = self.a.get('/api/maker/curriculum/areas.xlsx')
        self.assertEqual(status, 200)
        sheets = {s['name']: s['rows'] for s in self.tt.read_workbook(blob)}
        self.assertIn('작성 안내', sheets)
        self.assertEqual({r[1] for r in sheets['사회'][2:]}, {'사회', '역사', '윤리'})
        rows = [[(c, 1) for c in self.maker.COLUMNS]] + [[(v, 2) for v in (r[0], r[1], '문하율', r[3], r[4], r[5])] for r in sheets['사회'][2:]]
        one = b64(self.tt.write_xlsx([{'name': '사회', 'rows': rows}]))
        status, out = self.a.post('/api/maker/upload', {'file': one, 'merge': True})
        self.assertEqual(status, 200, out)
        done = {r['subject'] for r in out['plan']['rows'] if r['teacher']}
        self.assertEqual(done, {'사회', '역사', '윤리'})
        self.assertIn('국어', {r['subject'] for r in out['plan']['rows']})
        status, out = self.a.post('/api/maker/upload', {'file': b64(blob), 'merge': True})       # an old empty copy wipes nothing out
        self.assertEqual({r['subject'] for r in out['plan']['rows'] if r['teacher']}, done)

    def test_notice_and_averages(self):
        self.ready()
        plan = self.current()['plan']
        plan['slots'] = [{'grade': 3, 'group': 'A', 'at': [[1, 3], [3, 5]]}, {'grade': 2, 'group': 'B', 'at': [[1, 3]]}]
        status, out = self.a.post('/api/maker/save', {'plan': plan})
        self.assertEqual(status, 200, out)
        text = self.a.get('/api/maker/curriculum/notice')[1]['text']
        self.assertIn('3학년 A: 화3 목5', text)
        self.assertIn('2학년 B와 3학년 A: 화3', text)
        areas = {a['area']: a for a in out['curriculum']['check']['areas']}
        self.assertEqual(areas['수학']['hours'], 48)
        self.assertGreater(areas['수학']['average'], 8)

    def test_check_finds_what_differs(self):
        self.ready()
        plan = self.current()['plan']
        plan['rows'] = [r for r in plan['rows'] if not (r['classes'] == ['1-2'] and r['subject'] == '음악')]
        next(r for r in plan['rows'] if r['classes'] == ['1-1'] and r['subject'] == '국어')['hours'] = 4
        plan['rows'].append({'classes': ['2-1'], 'subject': '연극', 'teacher': '신우주', 'hours': 1, 'run': 1, 'group': ''})
        bad = self.a.post('/api/maker/save', {'plan': plan})[1]['curriculum']['check']['bad']
        self.assertEqual(sorted(bad), ['1학년 국어: 편제표는 주 5시간인데 시수표는 4시간입니다 (1-1)', '1학년 음악: 편제표는 주 2시간인데 시수표에 없습니다 (1-2)',
                                       '2학년 연극: 편제표의 이 학기에 없는 과목입니다 (2-1)'])

    # ---------------------------------------------------------------- the search
    def problem(self, rows, slots=()):
        plan = self.maker.clean_plan({'rows': rows, 'fixed': [], 'slots': list(slots), 'rules': {}})
        db = sqlite3.connect(self.db_path)
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        return self.maker.Problem(db, plan)

    ROW = staticmethod(lambda s, t, h, g='가', run=1: {'classes': ['2-1', '2-2'], 'subject': s, 'teacher': t, 'hours': h, 'run': run, 'group': g})

    def test_lesson_shared_by_two_teachers(self):
        R = self.ROW
        p = self.problem([R('물리', '김하나', 3), R('화학', '이두리', 2), R('화학', '박세찬', 1)])
        self.assertEqual(p.errors, [])
        self.assertEqual([sorted(x['teacher'] for x in u['lessons']) for u in p.units], [['김하나', '이두리'], ['김하나', '이두리'], ['김하나', '박세찬']])
        s = self.maker.solve(p, 1)
        self.assertEqual(len({w // p.P for w in s.where}), 3)                 # the three hours of the group fall on three days
        self.maker.restore(p, self.maker.result_of(p, s))
        p = self.problem([R('물리', '김하나', 4), R('화학', '이두리', 2), R('화학', '박세찬', 1)])
        self.assertEqual(sorted(u['size'] for u in p.units), [1] * 7)          # does not add up: stays apart as before

    def test_given_times_are_kept(self):
        R = self.ROW
        slots = [{'grade': 2, 'group': '가', 'at': [[0, 1], [0, 2], [3, 4]]}]
        p = self.problem([R('물리', '김하나', 3), R('화학', '이두리', 3)], slots)
        self.assertEqual(p.errors, [])
        s = self.maker.solve(p, 1)
        self.assertEqual(sorted(s.where), [0, 1, 3 * p.P + 3])
        self.assertTrue(self.problem([R('물리', '김하나', 4)], slots).errors)

    def test_bad_requests(self):
        self.assertEqual(self.a.post('/api/maker/curriculum/nope', {})[0], 404)
        self.assertEqual(self.client().post('/api/maker/curriculum/fill', {})[0], 401)
        self.assertEqual(self.client().get('/api/maker/curriculum/notice')[0], 401)
        self.ask('fill', {}, 400)
        self.ask('settings', {'year': 2027, 'term': 3, 'size': 28, 'split': 2}, 400)
        self.assertEqual(self.a.get('/api/maker/curriculum/areas.xlsx')[0], 400)


if __name__ == '__main__':
    unittest.main()
