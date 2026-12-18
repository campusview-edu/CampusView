"""Automatic tests for 학사일정 알림 and the NEIS school-calendar import (1.2.5).

The fictional sample school is used with the clock pinned to Monday 12 April 2027. NEIS is never reached: the
answers below are made up in the shape the NEIS open API returns. Standard library only:
python -m unittest discover -s tests -v
"""
import json
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

from test_staff import INITIAL, REPO, Base, load, stage

alerts_mod = load('campus_alerts_for_tests', REPO / 'app/server/alerts.py')
TODAY = date(2027, 4, 12)


def neis_row(ymd, name, grades='YYY', closed='해당없음', content=''):
    row = {'ATPT_OFCDC_SC_CODE': 'Z99', 'SD_SCHUL_CODE': '9999999', 'SCHUL_NM': '샘플고등학교', 'AA_YMD': ymd,
           'EVENT_NM': name, 'EVENT_CNTNT': content, 'SBTR_DD_SC_NM': closed}
    for f, g in zip(('ONE_GRADE_EVENT_YN', 'TW_GRADE_EVENT_YN', 'THREE_GRADE_EVENT_YN'), grades):
        row[f] = g
    return row


SAMPLE_ROWS = [
    neis_row('20270427', '1학기 중간고사'), neis_row('20270428', '1학기 중간고사'), neis_row('20270429', '1학기 중간고사'),
    neis_row('20270430', '1학기 중간고사'), neis_row('20270503', '1학기 중간고사'),   # bridges the weekend
    neis_row('20270424', '토요휴업일', closed='휴업일'),
    neis_row('20270505', '어린이날', closed='공휴일'),
    neis_row('20270506', '재량휴업일', closed='휴업일'),
    neis_row('20270604', '전국연합학력평가', grades='NYY'),
    neis_row('20270721', '여름방학식'),
]


class FakeNeis:
    def __init__(self):
        self.rows, self.calls, self.fail = list(SAMPLE_ROWS), [], None

    def __call__(self, url):
        self.calls.append(url)
        if self.fail:
            raise self.fail
        u = urlsplit(url)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        service = u.path.rsplit('/', 1)[-1]
        if q.get('KEY') == 'badkey0000':
            return {'RESULT': {'CODE': 'ERROR-290', 'MESSAGE': '인증키가 유효하지 않습니다.'}}
        if service == 'schoolInfo':
            if '샘플' not in q.get('SCHUL_NM', ''):
                return {'RESULT': {'CODE': 'INFO-200', 'MESSAGE': '해당하는 데이터가 없습니다.'}}
            rows = [{'ATPT_OFCDC_SC_CODE': 'Z99', 'ATPT_OFCDC_SC_NM': '가상교육청', 'SD_SCHUL_CODE': '9999999',
                     'SCHUL_NM': '샘플고등학교', 'SCHUL_KND_SC_NM': '고등학교', 'ORG_RDNMA': '가상시 샘플로 1'}]
        else:
            lo, hi = q['AA_FROM_YMD'], q['AA_TO_YMD']
            rows = [r for r in self.rows if lo <= r['AA_YMD'] <= hi]
        return {service: [{'head': [{'list_total_count': len(rows)}, {'RESULT': {'CODE': 'INFO-000'}}]}, {'row': rows}]}


class AlertBase(Base):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='campusview-alert-test-'))
        stage(cls.tmp)
        cls.start()
        cls.server_mod.alerts.TODAY = TODAY
        cls.neis = FakeNeis()
        cls.server_mod.alerts.FETCH = cls.neis
        cls.signed_in = {}

    def setUp(self):
        super().setUp()
        self.server_mod.alerts.TODAY = TODAY
        self.neis.rows, self.neis.fail = list(SAMPLE_ROWS), None
        db = sqlite3.connect(self.db_path)
        db.executescript("DELETE FROM staff_records WHERE kind='event'; DELETE FROM cal_alert_acks; "
                         "DELETE FROM settings WHERE key IN ('calendarAlerts','neisSchool','neisKey','neisImported','neisPending');")
        db.commit()
        db.close()
        a = self.admin()
        self.assertEqual(a.post('/api/timetable/settings', {'settings': {'managers': ['T005']}})[0], 200)

    def teacher(self, sid):
        if sid in self.signed_in:
            return self.signed_in[sid]
        self.httpd.store.attempts = {}
        password = f'alert-password-{sid}'
        c, status, _ = self.staff_login(sid, password)
        if status != 200:
            self.set_initial()
            c, status, out = self.staff_login(sid, INITIAL, new=password)
            self.assertEqual(status, 200, out)
        self.signed_in[sid] = c
        return c

    def event(self, start, title, category='', end=''):
        status, out = self.admin().post('/api/staff/admin/save', {'kind': 'event', 'item': {
            'start': start, 'end': end, 'title': title, 'category': category}})
        self.assertEqual(status, 200, out)
        return out['id']

    def me(self, c):
        status, out = c.get('/api/alerts/me')
        self.assertEqual(status, 200, out)
        return out

    def events(self):
        db = sqlite3.connect(self.db_path)
        db.row_factory = sqlite3.Row
        rows = {r['id']: {**json.loads(r['payload']), 'by': r['updated_by']}
                for r in db.execute("SELECT id, payload, updated_by FROM staff_records WHERE kind='event'")}
        db.close()
        return rows


# ------------------------------------------------------------------ rules and stages (no server)
class Rules(unittest.TestCase):
    rule = {'id': 'exam', 'name': '지필평가', 'words': ['시험', '고사'], 'days': [14, 7, 1], 'managers': True, 'staff': [], 'note': '', 'on': True}

    def test_matching_ignores_spaces_and_looks_at_category_and_title(self):
        self.assertTrue(alerts_mod.matches(self.rule, {'title': '1학기 중간 고사', 'category': ''}))
        self.assertTrue(alerts_mod.matches(self.rule, {'title': '평가 주간', 'category': '시험'}))
        self.assertFalse(alerts_mod.matches(self.rule, {'title': '체육대회', 'category': '행사'}))

    def test_stage_is_the_nearest_lead_time_reached(self):
        start, end = date(2027, 4, 27), date(2027, 5, 3)
        st = lambda d: alerts_mod.stage_of(self.rule, start, end, d)
        self.assertIsNone(st(date(2027, 4, 12)))
        self.assertEqual(st(date(2027, 4, 13)), 14)
        self.assertEqual(st(date(2027, 4, 20)), 7)
        self.assertEqual(st(date(2027, 4, 26)), 1)
        self.assertEqual(st(date(2027, 5, 3)), 1)      # shown until the event ends
        self.assertIsNone(st(date(2027, 5, 4)))

    def test_neis_rows_are_merged_and_guessed(self):
        events = alerts_mod.neis_events(SAMPLE_ROWS)
        by_title = {e['title']: e for e in events}
        self.assertNotIn('토요휴업일', by_title)
        exam = by_title['1학기 중간고사']
        self.assertEqual((exam['start'], exam['end'], exam['category']), ('2027-04-27', '2027-05-03', '시험'))
        self.assertEqual(by_title['어린이날']['category'], '공휴일')
        self.assertEqual(by_title['재량휴업일']['category'], '휴업일')
        mock = by_title['전국연합학력평가']
        self.assertEqual(mock['category'], '모의고사')
        self.assertIn('2·3학년', mock['note'])
        self.assertEqual(by_title['여름방학식']['category'], '방학')
        self.assertTrue(all(len(e['id']) == 16 and e['id'].startswith('n') for e in events))

    def test_school_year_runs_march_to_february(self):
        self.assertEqual(alerts_mod.school_year(date(2027, 1, 10)), (date(2026, 3, 1), date(2027, 2, 28)))
        self.assertEqual(alerts_mod.school_year(date(2027, 4, 12)), (date(2027, 3, 1), date(2028, 2, 29)))


# ------------------------------------------------------------------ alerts on the server
class Alerts(AlertBase):
    def test_officer_and_admin_see_alerts_other_staff_and_public_do_not(self):
        self.event('2027-04-26', '1학기 중간고사', '시험', '2027-04-30')
        officer = self.me(self.teacher('T005'))
        self.assertEqual(officer['count'], 1)
        a = officer['alerts'][0]
        self.assertEqual((a['rule'], a['stage'], a['when']), ('지필평가', 14, 'D-14'))
        self.assertEqual(self.me(self.admin())['count'], 1)
        self.assertEqual(self.me(self.teacher('T004'))['alerts'], [])
        self.assertEqual(self.me(self.client())['alerts'], [])

    def test_ack_hides_until_the_next_lead_time_or_a_moved_date(self):
        eid = self.event('2027-04-26', '1학기 중간고사', '시험', '2027-04-30')
        c = self.teacher('T005')
        key = self.me(c)['alerts'][0]['key']
        status, out = c.post('/api/alerts/ack', {'keys': [key]})
        self.assertEqual(status, 200, out)
        self.assertEqual(out['count'], 0)
        self.server_mod.alerts.TODAY = date(2027, 4, 19)          # 7 days before: shown again
        self.assertEqual(self.me(c)['count'], 1)
        c.post('/api/alerts/ack', {'keys': [self.me(c)['alerts'][0]['key']]})
        self.assertEqual(self.me(c)['count'], 0)
        self.admin().post('/api/staff/admin/save', {'kind': 'event', 'item': {
            'id': eid, 'start': '2027-04-27', 'end': '2027-04-30', 'title': '1학기 중간고사', 'category': '시험'}})
        self.assertEqual(self.me(c)['count'], 1)                  # the date moved

    def test_ack_needs_csrf_and_sign_in(self):
        self.event('2027-04-26', '1학기 중간고사', '시험')
        c = self.teacher('T005')
        key = self.me(c)['alerts'][0]['key']
        self.assertEqual(c.post('/api/alerts/ack', {'keys': [key]}, csrf='wrong')[0], 403)
        self.assertEqual(self.client().post('/api/alerts/ack', {'keys': [key]})[0], 401)

    def test_school_rules_choose_words_days_and_people(self):
        self.event('2027-04-20', '체육대회', '행사')
        self.assertEqual(self.me(self.teacher('T004'))['alerts'], [])
        a = self.admin()
        status, out = a.get('/api/alerts/manage')
        self.assertEqual(status, 200, out)
        rules = out['settings']['rules'] + [{'name': '행사', 'words': ['체육', '축제'], 'days': [10], 'managers': False,
                                             'staff': ['T004'], 'note': '체육대회 날 시간표를 확인하세요.'}]
        status, out = a.post('/api/alerts/settings', {'settings': {'enabled': True, 'rules': rules}})
        self.assertEqual(status, 200, out)
        got = self.me(self.teacher('T004'))['alerts']
        self.assertEqual([(x['title'], x['rule'], x['stage']) for x in got], [('체육대회', '행사', 10)])
        self.assertEqual(self.me(self.teacher('T005'))['alerts'], [])  # the rule is not for officers
        bad = rules[:-1] + [{**rules[-1], 'days': [70]}]
        self.assertEqual(a.post('/api/alerts/settings', {'settings': {'enabled': True, 'rules': bad}})[0], 400)
        bad = rules[:-1] + [{**rules[-1], 'staff': ['NOPE']}]
        self.assertEqual(a.post('/api/alerts/settings', {'settings': {'enabled': True, 'rules': bad}})[0], 400)
        status, out = a.post('/api/alerts/settings', {'settings': {'enabled': False, 'rules': rules}})
        self.assertEqual(status, 200, out)
        self.assertEqual(self.me(self.teacher('T004'))['alerts'], [])

    def test_only_admin_and_officers_change_rules(self):
        body = {'settings': {'enabled': False, 'rules': []}}
        self.assertEqual(self.teacher('T004').post('/api/alerts/settings', body)[0], 403)
        self.assertEqual(self.teacher('T004').get('/api/alerts/manage')[0], 403)
        self.assertEqual(self.client().get('/api/alerts/manage')[0], 401)
        self.assertEqual(self.teacher('T005').post('/api/alerts/settings', body)[0], 200)
        self.assertEqual(self.admin().post('/api/alerts/settings', {'reset': True})[0], 200)

    def test_alert_counts_approved_swaps_in_the_event(self):
        self.event('2027-04-26', '1학기 중간고사', '시험', '2027-04-30')
        db = sqlite3.connect(self.db_path)
        db.execute("INSERT INTO sw_bundles(id,status,direct,owner,owner_name,reason,items,created_at,updated_at,note) "
                   "VALUES(900,'approved',0,'T004','최라온','','[]','x','x','')")
        db.execute("INSERT INTO sw_changes VALUES(900,1,'2027-04-27',2,'1-1',1,'T004','최라온','국어','T006','가상인','수학','swap')")
        db.commit()
        db.close()
        try:
            self.assertEqual(self.me(self.admin())['alerts'][0]['swaps'], 1)
        finally:
            db = sqlite3.connect(self.db_path)
            db.executescript('DELETE FROM sw_bundles; DELETE FROM sw_changes;')
            db.commit()
            db.close()

    def test_manage_preview_lists_upcoming_events_with_their_rule(self):
        self.event('2027-04-26', '1학기 중간고사', '시험')
        self.event('2027-05-20', '개교기념 행사', '행사')
        out = self.admin().get('/api/alerts/manage')[1]
        rows = {x['title']: x for x in out['upcoming']}
        self.assertEqual(rows['1학기 중간고사']['rule'], '지필평가')
        self.assertEqual(rows['1학기 중간고사']['firstAlert'], '2027-04-12')
        self.assertEqual(rows['개교기념 행사']['rule'], '')
        self.assertNotIn('neis', self.teacher('T005').get('/api/alerts/manage')[1])
        self.assertIn('neis', out)


    def test_page_loads_the_alerts_script(self):
        status, body = self.client().get('/alerts.js')
        self.assertEqual(status, 200)
        self.assertIn(b'CampusAlerts', body)
        c = self.client()
        c.cookies['campusview_guest'] = '1'      # past the first-screen login window (1.2.8)
        _, page = c.get('/')
        self.assertIn(b'alerts.js', page)


# ------------------------------------------------------------------ NEIS
class Neis(AlertBase):
    def connect(self, a, key=None):
        status, out = a.post('/api/alerts/neis/search', {'name': '샘플'})
        self.assertEqual(status, 200, out)
        body = {'school': out['schools'][0]}
        if key:
            body['key'] = key
        status, out = a.post('/api/alerts/neis/connect', body)
        self.assertEqual(status, 200, out)
        return out

    def run_import(self, a):
        status, out = a.post('/api/alerts/neis/preview', {})
        self.assertEqual(status, 200, out)
        status, done = a.post('/api/alerts/neis/apply', {'token': out['token']})
        self.assertEqual(status, 200, done)
        return out['summary'], done['result']

    def test_only_admin_uses_neis(self):
        self.assertEqual(self.teacher('T005').post('/api/alerts/neis/search', {'name': '샘플'})[0], 403)
        self.assertEqual(self.teacher('T004').post('/api/alerts/neis/search', {'name': '샘플'})[0], 403)

    def test_key_is_kept_encrypted_and_never_shown(self):
        a = self.admin()
        out = self.connect(a, key='SampleKey1234567890')
        self.assertTrue(out['neis']['hasKey'])
        self.assertNotIn('SampleKey', json.dumps(out))
        self.assertNotIn('SampleKey', json.dumps(a.get('/api/alerts/manage')[1]))
        db = sqlite3.connect(self.db_path)
        stored = db.execute("SELECT value FROM settings WHERE key='neisKey'").fetchone()[0]
        db.close()
        self.assertNotIn('SampleKey', stored)
        self.neis.calls.clear()
        self.run_import(a)
        self.assertIn('KEY=SampleKey1234567890', self.neis.calls[-1])
        self.assertEqual(a.post('/api/alerts/neis/connect', {'key': 'bad key!'})[0], 400)

    def test_import_preview_then_apply(self):
        a = self.admin()
        self.connect(a)
        summary, result = self.run_import(a)
        self.assertEqual(len(summary['add']), 5)
        self.assertEqual(result['added'], 5)
        ev = self.events()
        exam = next(e for e in ev.values() if e['title'] == '1학기 중간고사')
        self.assertEqual((exam['start'], exam['end'], exam['by']), ('2027-04-27', '2027-05-03', 'NEIS'))
        # The exam now raises the 지필평가 alert for the officer.
        self.server_mod.alerts.TODAY = date(2027, 4, 13)        # 14 days before 27 April
        self.assertEqual([x['title'] for x in self.me(self.teacher('T005'))['alerts']], ['1학기 중간고사'])
        status, out = a.post('/api/alerts/neis/apply', {'token': 'stale'})
        self.assertEqual(status, 400, out)

    def test_reimport_keeps_what_the_admin_edited_or_deleted(self):
        a = self.admin()
        self.connect(a)
        self.run_import(a)
        ev = self.events()
        exam_id = next(k for k, e in ev.items() if e['title'] == '1학기 중간고사')
        kids_id = next(k for k, e in ev.items() if e['title'] == '어린이날')
        mock_id = next(k for k, e in ev.items() if e['title'] == '전국연합학력평가')
        a.post('/api/staff/admin/save', {'kind': 'event', 'item': {**{k: ev[exam_id][k] for k in ('start', 'end', 'title')},
                                                                  'id': exam_id, 'category': '시험', 'note': '1교시 자습'}})
        a.post('/api/staff/admin/delete', {'kind': 'event', 'id': kids_id})
        self.neis.rows = [r for r in SAMPLE_ROWS if r['EVENT_NM'] != '전국연합학력평가'] + [neis_row('20270615', '수학여행')]
        summary, result = self.run_import(a)
        self.assertEqual([x['title'] for x in summary['kept']], ['1학기 중간고사'])
        self.assertEqual([x['title'] for x in summary['deletedByPerson']], ['어린이날'])
        self.assertEqual([x['title'] for x in summary['remove']], ['전국연합학력평가'])
        self.assertEqual(result['added'], 1)
        ev = self.events()
        self.assertEqual(ev[exam_id]['note'], '1교시 자습')
        self.assertNotIn(kids_id, ev)
        self.assertNotIn(mock_id, ev)
        self.assertIn('수학여행', [e['title'] for e in ev.values()])

    def test_neis_errors_are_explained(self):
        a = self.admin()
        status, out = a.post('/api/alerts/neis/search', {'name': '샘플', 'key': 'badkey0000'})
        self.assertEqual(status, 502)
        self.assertIn('인증키', out['error'] if isinstance(out, dict) and 'error' in out else json.dumps(out, ensure_ascii=False))
        self.neis.fail = OSError('offline')
        status, out = a.post('/api/alerts/neis/search', {'name': '샘플'})
        self.assertEqual(status, 502)
        self.assertIn('인터넷', json.dumps(out, ensure_ascii=False))
        self.neis.fail = None
        self.assertEqual(a.post('/api/alerts/neis/preview', {})[0], 400)    # no school yet
        self.assertEqual(a.post('/api/alerts/neis/search', {'name': '없는학교'})[1]['schools'], [])


if __name__ == '__main__':
    unittest.main()
