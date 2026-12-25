"""Automatic tests for 시수 점검 (hours.py) and 시간표 만들기 (maker.py), on the fictional sample school's timetable."""
import base64
import io
import shutil
import sqlite3
import tempfile
import time
import unittest
import zipfile
from datetime import date
from pathlib import Path

from test_staff import INITIAL, REPO, Base, stage


class PlanningBase(Base):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='campusview-plan-test-'))
        stage(cls.tmp)
        shutil.copy(REPO / 'schools/sample/timetable-seed.json', cls.tmp / 'server')
        cls.start()
        cls.server_mod.hours.TODAY = date(2027, 4, 12)

    def setUp(self):
        super().setUp()
        db = sqlite3.connect(self.db_path)
        db.executescript("DELETE FROM staff_records WHERE kind='event'; DELETE FROM mk_state; DELETE FROM settings WHERE key='hoursCheck'; "
                         "DELETE FROM sw_bundles; DELETE FROM sw_changes;")
        db.commit()
        db.close()
        self.a = self.admin()

    def event(self, start, title, category, end='', note=''):
        status, out = self.a.post('/api/staff/admin/save', {'kind': 'event', 'item': {'start': start, 'end': end, 'title': title, 'category': category, 'note': note}})
        self.assertEqual(status, 200, out)

    def staff(self, sid):
        self.set_initial()
        c, status, out = self.staff_login(sid, INITIAL, new='planning-pass')
        if status != 200:
            c, status, out = self.staff_login(sid, 'planning-pass')
        self.assertEqual(status, 200, out)
        return c


class Hours(PlanningBase):
    def report(self, **settings):
        status, out = self.a.post('/api/hours/settings', {'settings': {'from': '2027-04-05', 'to': '2027-04-18', 'weeks': 2, **settings}})
        self.assertEqual(status, 200, out)
        return out

    def row(self, r, cls='1-1', subject='국어'):
        return next(x for x in r['rows'] if (x['cls'], x['subject']) == (cls, subject))

    def days(self, r, grade=1):
        return next(d for d in r['days'] if d['grade'] == grade)

    def test_two_plain_weeks_meet_the_target(self):
        r = self.report()
        x = self.row(r)
        self.assertEqual((x['done'], x['left'], x['diff']), (x['weekly'], x['weekly'], 0))
        self.assertEqual(r['short'], 0)
        self.assertEqual(self.days(r)['schoolDays'], 10)
        self.assertIn('공휴일', r['warnings'][0])
        self.assertTrue(any(x['cls'] == '1-1' and x['subject'] == '창체' and x['total'] == 4 for x in r['rows']))   # whole-grade time

    def test_holiday_exam_and_grade_event(self):
        self.event('2027-04-07', '재량휴업일', '휴업일')
        self.event('2027-04-13', '1학기 중간고사', '시험', note='대상: 1학년')
        r = self.report()
        one, two = self.days(r, 1), self.days(r, 2)
        self.assertEqual((one['schoolDays'], one['lessonDays'], one['noLesson']), (9, 8, 1))
        self.assertEqual((two['schoolDays'], two['lessonDays'], two['noLesson']), (9, 9, 0))
        self.assertEqual(one['byWeekday'], [2, 1, 1, 2, 2])
        self.assertGreater(r['short'], 0)

    def test_break_ceremony_is_a_school_day_to_check(self):
        self.event('2027-04-16', '여름방학식', '방학')
        r = self.report()
        self.assertEqual(self.days(r)['schoolDays'], 10)
        self.assertEqual([c['date'] for c in r['check']], ['2027-04-16'])

    def test_overrides_win(self):
        self.event('2027-04-07', '재량휴업일', '휴업일')
        r = self.report(overrides=[{'date': '2027-04-07', 'kind': 'as', 'weekday': 4, 'grades': [], 'note': '금요일 수업'},
                                   {'date': '2027-04-12', 'kind': 'nolesson', 'grades': [3], 'note': ''}])
        self.assertEqual(self.days(r, 1)['byWeekday'], [2, 2, 1, 2, 3])
        self.assertEqual(self.days(r, 3)['byWeekday'], [1, 2, 1, 2, 3])

    def test_typed_target_and_swapped_lesson(self):
        db = sqlite3.connect(self.db_path)
        db.row_factory = sqlite3.Row
        x = db.execute("SELECT * FROM tt_slots WHERE cls='1-1' AND subject='국어' AND day=0").fetchone()
        db.execute("INSERT INTO sw_bundles VALUES(1,'approved',1,'a','a','','[]','t','t','t','t','t','a','')")
        db.execute('INSERT INTO sw_changes VALUES(1,0,?,?,?,1,?,?,?,?,?,?,?)', ('2027-04-12', x['period'], '1-1', x['teacher_id'], x['teacher'], '국어', '', '노을빛', '자율', '교체'))
        db.commit()
        db.close()
        r = self.report(targets={'1|국어': 5})
        row = self.row(r)
        self.assertEqual((row['target'], row['auto'], row['total']), (5, False, row['weekly'] * 2 - 1))
        self.assertEqual(self.row(r, subject='자율')['total'], 1)

    def test_who_may_look_and_change(self):
        self.report()
        self.assertEqual(self.client().get('/api/hours/report')[0], 401)
        t = self.staff('T001')
        status, out = t.get('/api/hours/report')
        self.assertEqual((status, out['canManage']), (200, False))
        self.assertEqual(t.post('/api/hours/settings', {'settings': {}})[0], 403)
        status, blob = self.a.get('/api/hours/export.xlsx')
        self.assertEqual((status, blob[:2]), (200, b'PK'))

    def test_bad_settings(self):
        for bad in ({'from': '2027-05-01', 'to': '2027-04-01'}, {'to': '2029-01-01'}, {'weeks': 0}, {'offCategories': ['시험'], 'noLessonCategories': ['시험']},
                    {'targets': {'국어': 3}}, {'targets': {'1|국어': -1}}, {'overrides': [{'date': 'x', 'kind': 'off'}]}, {'overrides': [{'date': '2027-04-07', 'kind': 'as'}]}, {'zzz': 1}):
            with self.subTest(bad=bad):
                self.assertEqual(self.a.post('/api/hours/settings', {'settings': bad})[0], 400)


class Maker(PlanningBase):
    def run_maker(self, seconds=4):
        status, out = self.a.post('/api/maker/start', {'seconds': seconds})
        self.assertEqual(status, 200, out)
        for _ in range(200):
            time.sleep(0.1)
            run = self.a.get('/api/maker/run')[1]['run']
            if not run['running']:
                self.assertEqual(run['error'], '')
                return self.a.get('/api/maker/data')[1]
        self.fail('the run did not end')

    def start_from_current(self, **rules):
        status, out = self.a.post('/api/maker/from-current', {})
        self.assertEqual((status, out['errors']), (200, []), out)
        if rules:
            plan = out['plan']
            plan['rules'].update(rules)
            status, out = self.a.post('/api/maker/save', {'plan': plan})
            self.assertEqual(status, 200, out)
        return out

    def check_no_overlap(self, data):
        seen, per_day = set(), {}
        for x in data['result']['items']:
            for k in range(x['size']):
                slot = (x['day'], x['period'] + k)
                keys = [('c', c) for c in x['classes']] + [('t', y['key']) for y in x['lessons']] + [('r', y['room']) for y in x['lessons'] if y['room']]
                for key in keys:
                    self.assertNotIn((key, slot), seen)
                    seen.add((key, slot))
                    if key[0] == 't':
                        per_day[(key, x['day'])] = per_day.get((key, x['day']), 0) + 1
        self.assertLessEqual(max(per_day.values()), data['plan']['rules']['maxDay'])
        for f in data['plan']['fixed']:
            for c in data['classes']:
                if f['cls'] == c or not f['cls'] and f['grade'] in (0, int(c.split('-')[0])):
                    self.assertNotIn((('c', c), (f['day'], f['period'])), seen)

    def test_sample_school_is_solved_and_becomes_a_draft(self):
        off = [{'type': 'dept', 'who': '학생안전부', 'day': 3, 'period': 4}]
        self.start_from_current(off=off)
        data = self.run_maker(8)
        self.assertEqual(data['result']['missing'], [])
        self.check_no_overlap(data)
        safety = {p['id'] for p in self.a.get('/api/staff/data')[1]['staff'] if p['dept'] == '학생안전부'}
        self.assertFalse([x for x in data['result']['items'] if (x['day'], x['period']) == (3, 4) and safety & {y['key'] for y in x['lessons']}])
        status, out = self.a.post('/api/maker/draft', {})
        self.assertEqual(status, 200, out)
        self.assertEqual((out['draft']['clashCount'], out['draft']['outsideCount']), (0, 0))
        self.assertEqual(out['draft']['slotCount'], 318)                # as many cells as the timetable it was read from
        self.assertEqual(self.a.get('/api/timetable/data')[1]['version']['label'], '샘플고 기본 시간표(가상)')   # nothing confirmed by itself

    def test_pins_stay_and_moves_by_hand_are_checked(self):
        self.start_from_current()
        items = self.run_maker(5)['result']['items']
        pinned = items[0]
        self.assertEqual(self.a.post('/api/maker/pin', {'id': pinned['id'], 'pin': True})[0], 200)
        self.assertEqual(self.a.post('/api/maker/move', {'id': pinned['id'], 'day': 0, 'period': 1})[0], 409)
        after = self.run_maker(5)
        self.assertTrue(any((x['sig'], x['day'], x['period'], x['pin']) == (pinned['sig'], pinned['day'], pinned['period'], True) for x in after['result']['items']))
        moved = 0
        for x in after['result']['items'][5:25]:
            options = self.a.post('/api/maker/options', {'id': x['id']})[1]['options']
            good = [o for o in options if o['kind'] != 'no' and (o['day'], o['period']) != (x['day'], x['period'])]
            bad = next(o for o in options if o['kind'] == 'no')
            self.assertEqual(self.a.post('/api/maker/move', {'id': x['id'], 'day': bad['day'], 'period': bad['period']})[0], 409)
            if good:
                status, out = self.a.post('/api/maker/move', {'id': x['id'], 'day': good[0]['day'], 'period': good[0]['period']})
                self.assertEqual(status, 200, out)
                moved += 1
                break
        self.assertEqual(moved, 1)
        self.check_no_overlap(self.a.get('/api/maker/data')[1])

    def test_double_lessons_keep_together_and_off_lunch(self):
        plan = {'rows': [{'classes': ['1-1'], 'subject': '미술', 'teacher': '신우주', 'hours': 3, 'run': 2, 'group': ''}], 'fixed': [],
                'rules': {'maxDay': 6, 'maxRun': 3, 'lunchAfter': 4, 'useRooms': True, 'off': []}}
        self.assertEqual(self.a.post('/api/maker/save', {'plan': plan})[0], 200)
        items = self.run_maker(2)['result']['items']
        self.assertEqual(sorted(x['size'] for x in items), [1, 2])
        self.assertNotEqual(next(x['period'] for x in items if x['size'] == 2), 4)
        self.assertNotEqual(items[0]['day'], items[1]['day'])

    def test_impossible_plans_say_why(self):
        base = {'fixed': [], 'rules': {'maxDay': 2, 'maxRun': 3, 'lunchAfter': 4, 'useRooms': True, 'off': []}}
        row = {'classes': ['1-1'], 'subject': '국어', 'teacher': '김가람', 'hours': 11, 'run': 1, 'group': ''}
        out = self.a.post('/api/maker/save', {'plan': {**base, 'rows': [row]}})[1]
        self.assertIn('김가람 선생님: 수업이 11시간인데', out['errors'][0])
        self.assertEqual(self.a.post('/api/maker/start', {'seconds': 2})[0], 400)
        self.assertEqual(self.a.post('/api/maker/draft', {})[0], 409)

    def test_excel_goes_out_and_comes_back(self):
        plan = self.start_from_current()['plan']
        blob = self.a.get('/api/maker/template.xlsx')[1]
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(blob)))
        status, out = self.a.post('/api/maker/upload', {'file': base64.b64encode(blob).decode()})
        self.assertEqual(status, 200, out)
        self.assertEqual(out['plan']['rows'], plan['rows'])

    def current_at(self, where, args, change):
        """Change the confirmed timetable for one test and put it back afterwards."""
        db = sqlite3.connect(self.db_path)
        before = db.execute('SELECT * FROM tt_slots').fetchall()

        def back():
            db = sqlite3.connect(self.db_path)
            db.execute('DELETE FROM tt_slots')
            db.executemany(f'INSERT INTO tt_slots VALUES({",".join("?" * len(before[0]))})', before)
            db.commit()
            db.close()
        self.addCleanup(back)
        self.assertGreater(db.execute(f'UPDATE tt_slots SET {change} WHERE {where}', args).rowcount, 0)
        db.commit()
        db.close()

    def test_double_lessons_are_read_back_from_the_timetable(self):
        out = self.start_from_current()
        doubles = [r for r in out['plan']['rows'] if r['run'] > 1]
        self.assertTrue(doubles)
        self.assertIn(f'이어서 하는 수업 {len(doubles)}줄', out['notes'][0])
        data = self.run_maker(5)
        self.assertEqual(data['result']['missing'], [])
        self.check_no_overlap(data)
        for r in doubles:
            sizes = [x['size'] for x in data['result']['items'] if any((y['subject'], y['teacher'], y['classes']) == (r['subject'], r['teacher'], r['classes']) for y in x['lessons'])]
            self.assertIn(r['run'], sizes)
        self.assertEqual(self.a.get('/api/maker/data')[1].get('notes', []), [])

    def test_how_lessons_stand_becomes_a_run(self):
        parts = self.server_mod.maker._parts
        self.assertEqual(parts({(0, 1), (0, 2)}, 4), ([(2, 2)], True))
        self.assertEqual(parts({(0, 1), (0, 2), (2, 3)}, 4), ([(3, 2)], True))
        self.assertEqual(parts({(0, 1), (0, 3), (2, 3)}, 4), ([(3, 1)], True))
        self.assertEqual(parts({(0, 1), (0, 2), (1, 1), (2, 1)}, 4), ([(2, 2), (2, 1)], True))
        self.assertEqual(parts({(0, 4), (0, 5)}, 4), ([(2, 1)], False))                 # over lunch: two lessons, but say so
        self.assertEqual(parts({(0, 4), (0, 5)}, 3), ([(2, 2)], True))
        self.assertEqual(parts({(0, p) for p in range(1, 6)}, 0), ([(5, 1)], False))

    def test_group_names_longer_than_a_letter_are_renamed(self):
        before = {r['group'] for r in self.start_from_current()['plan']['rows']} - {''}
        name = sorted(before)[0]
        self.current_at('block=?', (name,), "block='선1'")
        out = self.start_from_current()
        self.assertEqual(len({r['group'] for r in out['plan']['rows']} - {''}), len(before))
        self.assertTrue(any('선1 → ' in n for n in out['notes']))
        letters = self.server_mod.maker._group_letters
        self.assertEqual(letters({(2, 'A'), (2, 'A1'), (2, 'a-2'), (3, '나1')}), {'A': 'A', 'A1': 'A1', 'a-2': 'B', '나1': '나1'})
        with self.assertRaises(ValueError):
            letters({(2, f'선{i}') for i in range(27)})

    def test_teachers_who_are_not_officers_are_kept_out(self):
        self.assertEqual(self.client().get('/api/maker/data')[0], 401)
        t = self.staff('T001')
        self.assertEqual(t.get('/api/maker/data')[0], 403)
        self.assertEqual(t.post('/api/maker/start', {})[0], 403)


if __name__ == '__main__':
    unittest.main()
