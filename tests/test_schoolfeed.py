"""What a connected 오르빗 receives from the school's server instead of NEIS (schoolfeed.py). Nothing here reaches the internet:
NEIS is a stand-in, the school is the fictional sample.
"""
import http.client
import json
import sqlite3
import unittest
from datetime import date
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit

from test_covers import CoverBase
from test_reminders import ReminderBase

SCHOOL = {'office': 'Z99', 'code': '9999999', 'name': '샘플고등학교', 'officeName': '가상교육청', 'address': '가상시 샘플로 1'}
KEY = 'abcdef1234567890'


class Neis:
    def __init__(self):
        self.asked, self.fail = [], False

    def __call__(self, url):
        q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        service = urlsplit(url).path.rsplit('/', 1)[1]
        self.asked.append((service, q))
        if self.fail:
            raise URLError('off')
        if service == 'schoolInfo':
            rows = [{'SCHUL_KND_SC_NM': '고등학교', 'ORG_TELNO': '000-0000-0000', 'HMPG_ADRES': 'http://sample.example', 'ORG_RDNMA': '가상시 샘플로 1', 'ORG_RDNDA': '(샘플동)'}]
        else:
            rows = [{'MLSV_YMD': d, 'MMEAL_SC_NM': k, 'DDISH_NM': f'{d} 밥 (1.5)<br/>국', 'CAL_INFO': '800 Kcal'}
                    for d in ('20270308', '20270309', '20270420') for k in ('중식', '석식')
                    if q.get('MLSV_YMD', d) == d and q.get('MLSV_FROM_YMD', d) <= d <= q.get('MLSV_TO_YMD', d)]
            if not rows:
                return {'RESULT': {'CODE': 'INFO-200'}}
        return {service: [{'head': []}, {'row': rows}]}


class Feed(CoverBase):
    agent, connect = ReminderBase.agent, ReminderBase.connect

    def setUp(self):
        super().setUp()
        m = self.server_mod
        self.feed_mod, self.neis, self.later = m.schoolfeed, Neis(), []
        for mod, name, value in ((m.alerts, 'TODAY', date(2027, 3, 8)), (m.alerts, 'FETCH', self.neis), (m.schoolfeed, 'RUN', self.later.append)):
            self.addCleanup(setattr, mod, name, getattr(mod, name))
            setattr(mod, name, value)
        for sql in ("DELETE FROM settings WHERE key IN ('neisFeed','neisSchool','neisKey')", "DELETE FROM staff_records WHERE kind='event'"):
            self.run_sql(sql)
        self.token = self.connect(self.teacher('T004'))

    def get(self, path='', token=None):
        status, out = self.agent('GET', '/api/agent/school' + path, token=token or self.token)
        self.assertEqual(status, 200, out)
        return out

    def link(self, key=KEY):
        status, out = self.a.post('/api/alerts/neis/connect', {'school': SCHOOL, **({'key': key} if key else {})})
        self.assertEqual(status, 200, out)

    def work(self):
        while self.later:
            self.later.pop(0)()

    def age(self, seconds):
        db = sqlite3.connect(self.db_path)
        kept = json.loads(db.execute("SELECT value FROM settings WHERE key='neisFeed'").fetchone()[0])
        db.execute("UPDATE settings SET value=? WHERE key='neisFeed'", (json.dumps({**kept, 'tried': kept['tried'] - seconds}),))
        db.commit()
        db.close()

    def test_only_a_connected_computer_may_ask(self):
        for path in ('', '/class?cls=1-1'):
            self.assertEqual(self.agent('GET', '/api/agent/school' + path)[0], 401)
        self.assertEqual(self.agent('GET', '/api/agent/school/other', token=self.token)[0], 404)

    def test_events_come_as_the_school_keeps_them_even_without_neis(self):
        for item in ({'title': '1차 지필평가(가상)', 'start': '2027-04-26', 'end': '2027-04-28', 'category': '시험', 'note': '대상: 1학년'},
                     {'title': '작년 행사(가상)', 'start': '2026-05-01', 'category': '행사'}):
            self.assertEqual(self.a.post('/api/staff/admin/save', {'kind': 'event', 'item': item})[0], 200)
        out = self.get()
        self.assertEqual(out['events'], [{'start': '2027-04-26', 'end': '2027-04-28', 'title': '1차 지필평가(가상)', 'category': '시험', 'note': '대상: 1학년'}])
        self.assertEqual((out['school'], out['meals'], out['from'], self.later), (None, None, '2027-03-01', []))

    def test_meals_are_fetched_once_for_everybody_and_the_key_stays_here(self):
        self.link()
        first = self.get()
        self.assertTrue(first['meals']['pending'])
        self.assertEqual(first['school']['name'], '샘플고등학교')
        self.get()                                        # a second teacher asks while the first fetch still runs
        self.assertEqual(len(self.later), 1)
        self.work()
        asked = len(self.neis.asked)
        out = self.get()
        self.assertEqual((len(self.neis.asked), self.later), (asked, []))
        self.assertEqual([d['date'] for d in out['meals']['days']], ['2027-03-08', '2027-03-09', '2027-04-20'])
        self.assertEqual(out['meals']['days'][0]['meals'][0], {'kind': '중식', 'dishes': '20270308 밥 (1.5)<br/>국', 'cal': '800 Kcal'})
        self.assertEqual((out['school']['kind'], out['school']['address']), ('고등학교', '가상시 샘플로 1 (샘플동)'))
        self.assertNotIn(KEY, json.dumps(out))
        self.assertTrue(self.a.get('/api/alerts/manage')[1]['neis']['feed']['at'])

    def test_a_failure_keeps_the_last_meals_and_waits_before_asking_again(self):
        self.link()
        self.get()
        self.work()
        self.age(7 * 3600)
        self.neis.fail = True
        self.get()
        self.work()
        out = self.get()
        self.assertEqual((len(out['meals']['days']), self.later), (3, []))
        self.assertIn('접속하지 못했습니다', out['meals']['error'])
        self.neis.fail = False
        self.age(3600)
        self.get()
        self.work()
        self.assertEqual(self.get()['meals']['error'], '')

    def test_a_broken_answer_is_a_failure_too(self):
        self.link()

        def broken(url):
            raise http.client.IncompleteRead(b'')
        self.server_mod.alerts.FETCH = broken
        self.get()
        self.work()
        out = self.get()
        self.assertEqual((out['meals']['pending'], bool(out['meals']['error']), self.later), (False, True, []))

    def test_without_a_key_it_asks_day_by_day_and_a_new_school_starts_over(self):
        self.link(key='')
        self.get()
        self.work()
        self.assertEqual([d['date'] for d in self.get()['meals']['days']], ['2027-03-08', '2027-03-09'])
        self.assertTrue(all('KEY' not in q for _, q in self.neis.asked))
        status, _ = self.a.post('/api/alerts/neis/connect', {'school': {**SCHOOL, 'code': '8888888', 'name': '다른학교(가상)'}})
        self.assertEqual(status, 200)
        out = self.get()
        self.assertEqual((out['school']['name'], out['school']['kind'], out['meals']['days'], out['meals']['pending']), ('다른학교(가상)', '', [], True))

    def test_a_class_week_follows_swaps_and_names_nobody(self):
        out = self.get('/class?cls=1-1')
        self.assertTrue(out['ready'])
        self.assertEqual((out['from'], out['to']), ('2027-03-08', '2027-03-21'))
        first = [r for r in out['rows'] if r['date'] == '2027-03-08' and r['period'] == 1]
        self.assertEqual(len(first), 1)
        self.assertEqual(set(first[0]), {'date', 'period', 'subject'})
        text = json.dumps(out, ensure_ascii=False)
        for p in self.a.get('/api/staff/data')[1]['staff']:
            self.assertNotIn(p['name'], text)
        self.assertFalse(self.get('/class?cls=9-99')['ready'])
        self.assertFalse(self.get('/class')['ready'])


if __name__ == '__main__':
    unittest.main()
