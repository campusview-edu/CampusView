"""Automatic test of 새 학년 준비 from end to end: a February with the new roster, rights and timetable, then the first day.

Only the fictional sample school is used. Standard library only:  python -m unittest discover -s tests -v
"""
import base64
import unittest
from datetime import date

from test_staff import INITIAL
from test_timetable import TimetableBase, workbook

FIRST = '2027-03-02'
LEFT, ARRIVED = {'T004': '최라온', 'T013': '한빛나'}, {'최라온': '가온새', '한빛나': '나린새'}


class NewYear(TimetableBase):
    def at(self, day):
        m = self.server_mod
        m.staff.TODAY = m.timetable.TODAY = m.swaps.TODAY = m.bookings.TODAY = m.hours.TODAY = day

    def ok(self, answer):
        self.assertEqual(answer[0], 200, answer[1])
        return answer[1]

    def roster(self, a, **more):
        """Two people are gone, two are new and one 부서 has another name."""
        rows = [['이름', '부서', '직위', '담당과목', '담임']]
        for p in self.people(a).values():
            if p['id'] not in LEFT:
                rows.append([p['name'], {'2학년부': '2학년교무부'}.get(p['dept'], p['dept']), p['position'], p['subject'], p['homeroom']])
        rows += [['가온새', '학생안전부', '교사', '영어', '2-1'], ['나린새', '2학년교무부', '교사', '영어', '2-3']]
        blob = base64.b64encode(self.server_mod.devices.write_xlsx([{'name': '명렬', 'rows': rows}])).decode()
        return a.post('/api/staff/admin/import', {'file': blob, **more})

    def people(self, c):
        return {p['id']: p for p in c.get('/api/staff/data')[1]['staff']}

    def test_from_february_to_the_first_day(self):
        self.at(date(2027, 2, 22))
        self.addCleanup(self.at, None)
        a = self.admin()
        self.set_initial()
        for cap, kind, who in (('maker', 'person', 'T004'), ('cctv', 'dept', '2학년부')):
            self.ok(a.post('/api/grants', {'cap': cap, 'rules': [{'type': kind, 'who': who}]}))
        leaver, status, out = self.staff_login('T004', INITIAL, new='new-year-pass-1')
        self.assertEqual(status, 200, out)

        # 명렬: who leaves is written down with a day and works until then
        seen = self.ok(self.roster(a))
        self.assertEqual({p['id'] for p in seen['missing']}, set(LEFT))
        self.assertEqual([p for p in seen['preview'] if p.get('error')], [])
        for bad in ('2027-02-31', '어제', '2029-01-01', 5):
            self.assertEqual(self.roster(a, apply=True, left=['T004'], leftOn=bad)[0], 400, bad)
        done = self.ok(self.roster(a, apply=True, left=sorted(LEFT), leftOn='2027-03-01'))
        self.assertEqual(done['leaving'], dict.fromkeys(LEFT, '2027-03-01'))
        self.assertEqual(done['emptyGrants'], ['시간표 만들기 (개인: 최라온)', 'CCTV 위치 보기 (부서: 2학년부)'])
        self.assertIsNot(self.people(a)['T004'].get('active'), False)
        self.assertEqual(leaver.get('/api/staff/session')[1]['tier'], 'staff')
        # nobody but the administrator can see it
        for c in (leaver, self.client()):
            for path in ('/api/staff/session', '/api/staff/data', '/api/timetable/data'):
                self.assertNotIn('leaving', str(c.get(path)[1]), path)
            self.assertEqual(c.post('/api/staff/admin/stay', {'staffId': 'T004'})[0], 401)
        self.assertEqual(self.ok(self.roster(a))['missing'][0]['leaving'], '2027-03-01')
        year = self.ok(a.get('/api/setup-steps'))['year']
        self.assertEqual(set(year), {'staff', 'grants'})

        # 시간표: the new people take over the lessons, and it waits for the first day
        now = a.get('/api/timetable/data')[1]['slots']
        lesson = lambda x, who: [who, '월화수목금'[x['d']], str(x['p']), x['c'], (x['b'] + '_' if x['b'] else '') + x['s']]
        head = ['교사', '요일', '교시', '반', '과목']
        draft = lambda names: self.ok(self.upload(a, workbook(('목록', [head] + [lesson(x, names.get(x['t'], x['t'])) for x in now if x['t']], []))))['draft']
        draft({})
        self.assertEqual({p['name'] for p in self.ok(a.get('/api/timetable/manage'))['draft']['leaving']}, set(LEFT.values()))
        d = draft(ARRIVED)
        self.assertEqual((d['blockers'], d['unknownTeachers'], d['missingClasses']), ([], [], []))
        self.assertEqual(self.ok(a.get('/api/timetable/manage'))['draft']['leaving'], [])
        self.ok(a.post('/api/timetable/confirm', {'versionId': d['version']['id'], 'baseDate': FIRST, 'label': '새 학년'}))
        with self.httpd.store.connect() as db:
            told = {r[0] for r in db.execute("SELECT staff_id FROM rm_news WHERE tag='timetable'")}
        self.assertEqual(told & set(LEFT), set())
        self.assertEqual(len(told), 2)

        # 3월 1일: both are gone, also from a browser that was signed in; the old timetable still shows
        self.at(date(2027, 3, 1))
        self.assertEqual(leaver.get('/api/staff/session')[1]['tier'], 'public')
        after = self.people(a)
        self.assertEqual({i for i in LEFT if after[i]['active'] is False}, set(LEFT))
        self.assertEqual(self.ok(a.get('/api/staff/session'))['leaving'], {})
        caps = {c['id']: c['rules'] for c in self.ok(a.get('/api/grants'))['caps']}
        self.assertEqual((caps['maker'][0]['label'], caps['maker'][0]['count']), ('개인: 최라온', 0))
        self.assertIn('최라온', {t['name'] for t in a.get('/api/timetable/data')[1]['teachers']})
        # 3월 2일: the new timetable, with the new people linked
        self.at(date(2027, 3, 2))
        teachers = {t['name']: t for t in a.get('/api/timetable/data')[1]['teachers']}
        self.assertEqual(set(teachers) & set(LEFT.values()), set())
        self.assertEqual([after[teachers[n]['id']]['name'] for n in ARRIVED.values()], list(ARRIVED.values()))
        self.assertEqual(self.staff_login(teachers['가온새']['id'], INITIAL, new='new-year-pass-2')[1], 200)

    def test_a_plan_can_be_taken_back(self):
        self.at(date(2027, 2, 22))
        self.addCleanup(self.at, None)
        a, blob = self.admin(), base64.b64encode(self.server_mod.devices.write_xlsx([{'name': '명렬', 'rows': [['이름'], ['다솜새']]}])).decode()
        leave = lambda sid: self.ok(a.post('/api/staff/admin/import', {'file': blob, 'apply': True, 'left': [sid], 'leftOn': '2027-03-01'}))['leaving']
        self.assertIn('T010', leave('T010'))
        self.assertNotIn('T010', self.ok(a.post('/api/staff/admin/stay', {'staffId': 'T010'}))['leaving'])
        self.assertEqual(a.post('/api/staff/admin/stay', {'staffId': 'T010'})[0], 404)
        # deleted before the day: the next holder of the code is not sent away
        leave('T011')
        self.ok(a.post('/api/staff/admin/delete', {'kind': 'staff', 'id': 'T011'}))
        self.ok(a.post('/api/staff/admin/save', {'kind': 'staff', 'item': {'id': 'T011', 'name': '라온새'}}))
        self.at(date(2027, 3, 1))
        now = self.people(a)
        self.assertEqual([now[i].get('active') is False for i in ('T010', 'T011')], [False, False])


class MidTerm(NewYear):
    """휴직 with a substitute, and back again."""
    test_from_february_to_the_first_day = test_a_plan_can_be_taken_back = None

    def lessons(self, c, sid):
        return sorted((x['d'], x['p'], x['c'], x['s']) for x in c.get('/api/timetable/data')[1]['slots'] if x['tid'] == sid)

    def hand(self, a, who, to, **more):
        d = a.get('/api/timetable/data')[1]
        parts = [{'cls': c, 'subject': s, 'block': b, 'to': to} for c, s, b in sorted({(x['c'], x['s'], x['b']) for x in d['slots'] if x['tid'] == who})]
        return a.post('/api/timetable/handover', {'versionId': d['version']['id'], 'from': who, 'parts': parts, **more})

    def confirm(self, a, day):
        d = self.ok(a.get('/api/timetable/manage'))['draft']
        self.assertEqual(d['blockers'], [])
        self.ok(a.post('/api/timetable/confirm', {'versionId': d['version']['id'], 'baseDate': day, 'label': d['version']['label']}))
        return d

    def test_leave_substitute_and_return(self):
        self.at(date(2027, 4, 5))
        self.addCleanup(self.at, None)
        a = self.admin()
        self.set_initial()
        t, status, _ = self.staff_login('T004', INITIAL, new='mid-term-pass-1')
        self.assertEqual(status, 200)
        # the substitute has the name of two others on the list
        sub = self.ok(a.post('/api/staff/admin/save', {'kind': 'staff', 'item': {'name': '이나래', 'dept': '학생안전부', 'subject': '영어'}}))['id']
        had, others = self.lessons(a, 'T004'), {x: self.lessons(a, x) for x in ('T002', 'T012')}
        for bad, code in (({'staffId': 'NOPE'}, 404), ({'staffId': 'T004', 'from': '2027-13-01'}, 400), ({'staffId': 'T004', 'back': True}, 409), ({'staffId': 'T004', 'returns': 'x'}, 404)):
            self.assertEqual(a.post('/api/staff/admin/leave', bad)[0], code, bad)
        self.assertEqual(t.post('/api/staff/admin/leave', {'staffId': 'T004'})[0], 401)
        out = self.ok(a.post('/api/staff/admin/leave', {'staffId': 'T004', 'returns': True, 'from': '2027-04-12'}))
        self.assertEqual((out['leaving'], out['onLeave'], out['lessons']), ({'T004': '2027-04-12'}, ['T004'], len(had)))
        self.assertNotIn('onLeave', str(t.get('/api/staff/session')[1]))

        self.assertEqual(self.hand(a, 'T004', 'T004')[0], 400)
        self.assertEqual(self.hand(a, 'T004', 'NOPE')[0], 400)
        self.assertIn(self.hand(t, 'T004', sub)[0], (401, 403))
        self.assertEqual(self.ok(self.hand(a, 'T004', sub))['moved'], len(had))
        self.assertEqual(self.hand(a, 'T004', sub)[0], 409)                   # would throw the draft away
        self.ok(self.hand(a, 'T004', sub, replace=True))
        self.confirm(a, '2027-04-12')
        self.assertEqual(self.lessons(a, 'T004'), had)

        self.at(date(2027, 4, 12))
        self.assertEqual((self.lessons(a, 'T004'), self.lessons(a, sub)), ([], had))
        self.assertEqual({x: self.lessons(a, x) for x in others}, others)      # the namesakes keep theirs
        self.assertEqual(t.get('/api/staff/session')[1]['tier'], 'public')
        self.assertEqual(self.ok(a.get('/api/staff/session'))['onLeave'], ['T004'])
        blob = base64.b64encode(self.server_mod.devices.write_xlsx([{'name': '명렬', 'rows': [['이름', '부서'], ['최라온', '학생안전부']]}])).decode()
        self.assertIs(self.ok(a.post('/api/staff/admin/import', {'file': blob}))['preview'][0]['away'], True)
        self.ok(a.post('/api/staff/admin/import', {'file': blob, 'apply': True}))
        self.assertIs(self.people(a)['T004']['active'], False)

        self.ok(a.post('/api/staff/admin/leave', {'staffId': 'T004', 'back': True}))
        self.assertEqual(self.ok(a.get('/api/staff/session'))['onLeave'], [])
        self.assertEqual(self.staff_login('T004', 'mid-term-pass-1')[1], 200)
        self.ok(self.hand(a, sub, 'T004'))
        self.confirm(a, '2027-04-12')
        self.assertEqual((self.lessons(a, 'T004'), self.lessons(a, sub)), (had, []))

    def test_lessons_can_be_split_and_a_clash_is_refused(self):
        self.at(date(2027, 4, 5))
        self.addCleanup(self.at, None)
        a = self.admin()
        d = a.get('/api/timetable/data')[1]
        mine = [x for x in d['slots'] if x['tid'] == 'T004' and x['k'] == '수업']
        busy = {(x['d'], x['p']): x['tid'] for x in d['slots'] if x['tid'] not in ('', 'T004') and x['k'] == '수업'}
        x = next(x for x in mine if (x['d'], x['p']) in busy)
        part = {'cls': x['c'], 'subject': x['s'], 'block': x['b'], 'to': busy[x['d'], x['p']]}
        body = {'versionId': d['version']['id'], 'from': 'T004', 'parts': [part]}
        self.ok(a.post('/api/timetable/handover', body))
        draft = self.ok(a.get('/api/timetable/manage'))['draft']
        self.assertFalse(draft['canConfirm'])
        self.assertEqual(draft['slotCount'], len(d['slots']))                 # the rest stays
        self.assertEqual({t['name'] for t in draft['diff']['teachers']}, {'최라온', next(t['name'] for t in d['teachers'] if t['key'] == part['to'])})
        self.ok(a.post('/api/timetable/discard', {'versionId': draft['version']['id']}))
        for bad in ({**body, 'parts': []}, {**body, 'parts': 'x'}, {**body, 'from': 'T010'}, {**body, 'parts': [{**part, 'to': ''}]}):
            self.assertEqual(a.post('/api/timetable/handover', bad)[0], 400)
        self.assertEqual(a.post('/api/timetable/handover', {**body, 'versionId': 999999})[0], 404)


if __name__ == '__main__':
    unittest.main()
