"""Automatic tests for 보강 누적과 순서: how often each teacher covered this semester, and the order teachers are offered in.

The fictional sample school's timetable, with the clock pinned to Monday 8 March 2027. Standard library only:
    python -m unittest discover -s tests -v
"""
import json
import sqlite3
import threading
import unittest
from datetime import date

from test_staff import Base
from test_swaps import MON, NEXT_MON, TUE, SwapBase

DEFAULT = ['subject', 'count', 'today', 'week', 'grade']


class CoverBase(SwapBase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.server_mod.hours.TODAY = date(2027, 3, 8)

    def setUp(self):
        super().setUp()
        self.run_sql("DELETE FROM settings WHERE key IN ('hoursCheck','swaps')")
        self.a = self.admin()

    def run_sql(self, sql, *args):
        db = sqlite3.connect(self.db_path)
        db.execute(sql, args)
        db.commit()
        db.close()

    def lesson(self, iso=MON, period=1, cls='1-1', teacher='T004'):
        return {'date': iso, 'period': period, 'cls': cls, 'teacher': teacher}

    def publish(self, cover, **where):
        """The officer puts one cover straight in; returns the bundle id."""
        status, out = self.a.post('/api/swaps/item/add', {'direct': True, 'item': {'type': 'cover', **self.lesson(), **where, 'cover': cover}})
        self.assertEqual(status, 200, out)
        bid = out['bundle']['id']
        status, out = self.a.post('/api/swaps/publish', {'bundleId': bid, 'reason': '출장(가상)'})
        self.assertEqual(status, 200, out)
        return bid

    def covers(self, iso=TUE, period=6, cls='1-1', teacher='T004'):
        status, out = self.a.get(f'/api/swaps/candidates?date={iso}&period={period}&cls={cls}&teacher={teacher}&direct=1')
        self.assertEqual(status, 200, out)
        return out

    def counts(self, **where):
        return {x['key']: x['covered'] for x in self.covers(**where)['covers'] if x['covered']}

    def free(self, n=3, **where):
        """Teachers free at Monday 1 for 1-1 and Tuesday 6 for 1-1."""
        first = {x['key'] for x in self.covers(MON, 1)['covers']}
        found = [x['key'] for x in self.covers(**where)['covers'] if x['key'] in first and x['key'].startswith('T')]
        self.assertGreaterEqual(len(found), n)
        return found

    def order(self, keys):
        return self.a.post('/api/swaps/settings', {'settings': {'coverOrder': keys}})

    def report(self):
        status, out = self.a.get('/api/hours/report')
        self.assertEqual(status, 200, out)
        return {t['key']: t for t in out['teachers']}


class Counting(CoverBase):
    def test_only_approved_covers_count_and_taking_back_removes_them(self):
        b, c = self.free()[:2]
        self.assertEqual(self.counts(), {})
        teacher = self.teacher('T004')
        out = teacher.post('/api/swaps/item/add', {'item': {'type': 'cover', **self.lesson(), 'cover': b}})[1]
        bid = out['bundle']['id']
        self.assertEqual(teacher.post('/api/swaps/send', {'bundleId': bid, 'reason': '출장(가상)'})[0], 200)
        self.assertEqual(self.counts(), {}, 'asked is not approved')
        self.assertEqual(teacher.post('/api/swaps/cancel', {'bundleId': bid})[0], 200)
        self.assertEqual(self.counts(), {}, 'a cancelled request does not count')
        bid = self.publish(b, until=NEXT_MON)
        self.assertEqual(self.counts(), {b: 2}, 'one period is one cover')
        self.assertEqual(self.a.post('/api/swaps/revoke', {'bundleId': bid, 'note': '시험'})[0], 200)
        self.assertEqual(self.counts(), {})
        self.publish(c)
        self.assertEqual(self.counts(), {c: 1})

    def test_a_cover_covered_again_counts_only_for_the_last_teacher(self):
        b, c = self.free()[:2]
        self.publish(b)
        self.publish(c, teacher=b)
        self.assertEqual(self.counts(), {c: 1})
        self.publish('T004', teacher=c)
        self.assertEqual(self.counts(), {}, 'the lesson is back with its own teacher')
        self.assertEqual(self.report()['T004']['covers'], 0)

    def test_plain_swaps_do_not_count(self):
        c = self.teacher('T004')
        p = next(x for x in self.candidates(c, MON, 1, '1-1', 'T004')['swaps'] if x['teacherId'])
        item = {'type': 'swap', **self.lesson(), 'date2': p['date'], 'period2': p['period'], 'teacher2': p['teacher']}
        bid = self.a.post('/api/swaps/item/add', {'direct': True, 'item': item})[1]['bundle']['id']
        self.assertEqual(self.a.post('/api/swaps/publish', {'bundleId': bid, 'reason': '교체(가상)'})[0], 200)
        self.assertEqual(self.counts(), {})

    def test_the_semester_of_the_hours_check_decides(self):
        b = self.free()[0]
        self.publish(b, until=NEXT_MON)
        self.assertEqual(self.a.post('/api/hours/settings', {'settings': {'from': '2027-03-09', 'to': '2027-07-16'}})[0], 200)
        self.assertEqual(self.counts(), {b: 1})
        self.assertTrue(self.covers()['term']['inside'])
        self.a.post('/api/hours/settings', {'settings': {'from': NEXT_MON, 'to': NEXT_MON}})
        self.assertEqual(self.counts(), {b: 1}, 'the first and the last day belong to the semester')
        self.assertFalse(self.covers()['term']['inside'], 'the screen says the date is outside the semester')

    def test_hours_check_shows_covers_without_counting_them_twice(self):
        b = self.free()[0]
        before = self.report()
        self.assertEqual(before['T004']['covers'], 0)
        self.publish(b, until=NEXT_MON)
        after = self.report()
        self.assertEqual(after[b]['covers'], 2)
        self.assertEqual(after[b]['total'], before.get(b, {'total': 0})['total'] + 2, 'the total holds each cover once')
        self.assertEqual(after['T004']['total'], before['T004']['total'] - 2)
        status, blob = self.a.get('/api/hours/export.xlsx')
        self.assertEqual(status, 200)
        rows = self.server_mod.timetable.read_workbook(blob)[2]['rows']
        self.assertEqual(rows[1], ['교사', '한 수업', '남은 수업', '합계', '그중 보강'])
        self.assertEqual([r[4] for r in rows[2:] if r[0] == after[b]['name'] and r[4] != '0'], ['2'])

    def test_a_cover_on_a_day_without_lessons_still_shows(self):
        # An outside teacher (not in the staff list, no lessons of their own) covers; the day later becomes a holiday.
        self.run_sql("INSERT INTO sw_bundles VALUES(900,'approved',1,'a','a','','[]','t','t','t','t','t','a','')")
        self.run_sql("INSERT INTO sw_changes VALUES(900,0,?,1,'1-1',1,'T004','최라온','영어','','새강사(가상)','영어','보강')", MON)
        self.a.post('/api/hours/settings', {'settings': {'overrides': [{'date': MON, 'kind': 'off'}]}})
        row = self.report()['새강사(가상)']
        self.assertEqual((row['total'], row['covers']), (0, 1))


class Order(CoverBase):
    def test_default_order_and_what_is_shown(self):
        out = self.covers()
        self.assertEqual(self.a.get('/api/swaps/manage')[1]['settings']['coverOrder'], DEFAULT)
        self.assertEqual(out['coverOrder'], ['같은 교과', '이번 학기 보강 적은 순', '그날 수업 적은 순', '주당 시수 적은 순', '같은 학년 수업', '이름순'])
        idle = lambda x: not x['subject'] and not x['weekly']      # office staff come after every teacher
        key = lambda x: (idle(x), bool(x['run']), not x['sameSubject'], x['covered'], x['lessons'], x['weekly'], not x['sameGrade'], x['name'], x['key'])
        self.assertEqual(out['covers'], sorted(out['covers'], key=key))
        self.assertTrue(any(x['sameGrade'] for x in out['covers']) and any(not x['sameGrade'] for x in out['covers']))
        self.assertTrue(out['covers'][0]['sameSubject'])
        # 주당 시수 is what the timetable says.
        db = sqlite3.connect(self.db_path)
        for x in out['covers']:
            n = db.execute("SELECT COUNT(*) FROM (SELECT DISTINCT s.day, s.period FROM tt_slots s JOIN tt_versions v ON v.id=s.version_id "
                           "WHERE v.status='current' AND s.teacher_id=? AND s.kind IN ('수업','블록'))", (x['key'],)).fetchone()[0]
            if x['key'].startswith('T'):
                self.assertEqual(x['weekly'], n, x)
        db.close()

    def test_each_rule_alone_and_none(self):
        self.publish(self.free()[0])
        key = {'subject': lambda x: not x['sameSubject'], 'count': lambda x: x['covered'], 'today': lambda x: x['lessons'],
               'week': lambda x: x['weekly'], 'grade': lambda x: not x['sameGrade']}
        for k, rule in key.items():
            with self.subTest(rule=k):
                self.assertEqual(self.order([k])[0], 200)
                found = self.covers()['covers']
                self.assertEqual(found, sorted(found, key=lambda x: (not x['subject'] and not x['weekly'], bool(x['run']), rule(x), x['name'], x['key'])))
        self.assertEqual(self.order([])[0], 200)
        out = self.covers()
        self.assertEqual(out['coverOrder'], ['이름순'])
        teaching = [x for x in out['covers'] if x['subject'] or x['weekly']]
        self.assertEqual(teaching, sorted(teaching, key=lambda x: (bool(x['run']), x['name'])), 'a third lesson in a row goes last')
        names = [x['name'] for x in teaching]
        self.assertEqual(names, [x['name'] for x in out['covers'][:len(names)]])
        self.assertLess(len(names), len(out['covers']))

    def test_whoever_covered_moves_back(self):
        self.a.post('/api/swaps/settings', {'settings': {'coverOrder': ['count'], 'maxRun': 0}})
        first = self.free()[0]
        self.publish(first)
        found = [x for x in self.covers()['covers'] if x['subject'] or x['weekly']]
        self.assertEqual(found[-1]['key'], first)

    def test_who_may_change_it_and_bad_orders(self):
        for bad in ('subject', ['subject', 'subject'], ['없는 기준'], [1], [['subject']], None, {'subject': 1}):
            with self.subTest(bad=bad):
                self.assertEqual(self.order(bad)[0], 400)
        t = self.teacher('T004')
        self.assertEqual(t.post('/api/swaps/settings', {'settings': {'coverOrder': []}})[0], 403)
        self.assertEqual(self.client().post('/api/swaps/settings', {'settings': {'coverOrder': []}})[0], 401)
        self.assertEqual(self.client().get(f'/api/swaps/candidates?date={MON}&period=1&cls=1-1&teacher=T004')[0], 401)
        self.assertEqual(self.order(['week'])[0], 200)
        self.a.post('/api/swaps/settings', {'settings': {'title': '수업 교체 신청서'}})
        self.assertEqual(self.a.get('/api/swaps/manage')[1]['settings']['coverOrder'], ['week'], 'saving another setting keeps the order')

    def test_settings_saved_by_an_older_or_newer_version(self):
        self.run_sql("INSERT OR REPLACE INTO settings VALUES('swaps',?)", json.dumps({'approval': 'manager'}))
        self.assertEqual(len(self.covers()['coverOrder']), 6)
        self.run_sql("INSERT OR REPLACE INTO settings VALUES('swaps',?)", json.dumps({'coverOrder': ['later', 'week']}))
        self.assertEqual(self.covers()['coverOrder'], ['주당 시수 적은 순', '이름순'])
        self.assertEqual(self.a.get('/api/swaps/manage')[1]['settings']['coverOrder'], ['week'], 'so the screen can save it again')

    def test_the_same_lesson_approved_twice_at_once_counts_once(self):
        people = self.free()[:2]
        bids = []
        for p in people:
            # Two officers' drafts for the same lesson: the second goes into its own bundle.
            out = self.a.post('/api/swaps/item/add', {'direct': True, 'item': {'type': 'cover', **self.lesson(), 'cover': p}})[1]
            bids.append(out['bundle']['id'])
            self.run_sql("UPDATE sw_bundles SET status='agreed' WHERE id=?", bids[-1])
        done = []
        def approve(bid):
            done.append(self.a.post('/api/swaps/approve', {'bundleIds': [bid]}))
        threads = [threading.Thread(target=approve, args=(b,)) for b in bids]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(sum(self.counts().values()), 1, done)


class EmptySchool(Base):
    def test_no_timetable(self):
        a = self.admin()
        self.assertEqual(a.get('/api/swaps/candidates?date=2027-03-08&period=1&cls=1-1&teacher=T004&direct=1')[0], 404)
        self.assertEqual(a.get('/api/hours/report')[1]['ready'], False)
        status, out = a.get('/api/swaps/manage')
        self.assertEqual((status, out['settings']['coverOrder']), (200, DEFAULT))
        self.assertEqual(a.post('/api/swaps/settings', {'settings': {'coverOrder': ['grade', 'subject']}})[0], 200)


if __name__ == '__main__':
    unittest.main()
