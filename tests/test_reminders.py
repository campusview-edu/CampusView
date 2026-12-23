"""Automatic tests for 기한 알림 (teachers' own deadlines) and the tray connection. Fictional sample school only."""
import http.client
import json
import shutil
import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from test_staff import INITIAL, Base, stage

MONDAY = datetime(2027, 4, 12, 9, 0)


class ReminderBase(Base):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='campusview-remind-test-'))
        stage(cls.tmp)
        cls.start()
        cls.signed_in = {}

    def setUp(self):
        super().setUp()
        self.at(MONDAY)
        db = sqlite3.connect(self.db_path)
        db.executescript('DELETE FROM rm_items; DELETE FROM rm_people; DELETE FROM rm_devices; DELETE FROM rm_codes;')
        db.commit()
        db.close()

    def at(self, moment):
        self.server_mod.reminders.NOW = moment

    def teacher(self, sid):
        if sid not in self.signed_in:
            self.set_initial()
            c, status, out = self.staff_login(sid, INITIAL, new=f'remind-pass-{sid}')
            self.assertEqual(status, 200, out)
            self.signed_in[sid] = c
            self.httpd.store.attempts = {}
        return self.signed_in[sid]

    def make(self, c, **over):
        body = {'title': '수행평가 점수 제출', 'note': '', 'date': '2027-04-16', 'time': '', 'leads': ['d3', 'd1', 'd0'], 'people': ['T002', 'T003'], **over}
        return c.post('/api/reminders/save', body)

    def me(self, c):
        status, out = c.get('/api/reminders/me')
        self.assertEqual(status, 200, out)
        return out

    def agent(self, method, path, body=None, token=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
        headers = {'Content-Type': 'application/json', 'Origin': f'http://127.0.0.1:{self.port}'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, headers)
        res = conn.getresponse()
        out = json.loads(res.read())
        conn.close()
        return res.status, out

    def connect(self, c, name='교무실 PC'):
        status, out = c.post('/api/reminders/code', {})
        self.assertEqual(status, 200, out)
        status, out = self.agent('POST', '/api/agent/connect', {'code': out['code'], 'name': name})
        self.assertEqual(status, 200, out)
        return out['token']


class Deadlines(ReminderBase):
    def test_recipients_are_told_as_it_comes_near(self):
        owner, b = self.teacher('T001'), self.teacher('T002')
        self.assertEqual(self.make(owner)[0], 200)
        self.assertEqual(self.me(b)['count'], 0)                        # D-4: too early
        self.at(datetime(2027, 4, 13, 7, 59))
        self.assertEqual(self.me(b)['count'], 0)
        self.at(datetime(2027, 4, 13, 8, 0))                            # D-3, 08:00
        alert = self.me(b)['alerts'][0]
        self.assertEqual((alert['when'], alert['title'], alert['owner']), ('D-3', '수행평가 점수 제출', '김가람'))
        self.assertEqual(b.post('/api/reminders/ack', {'keys': [alert['key']]})[1]['count'], 0)
        self.at(datetime(2027, 4, 15, 8, 0))                            # D-1 asks again
        self.assertEqual(self.me(b)['count'], 1)
        rid = self.me(b)['items'][0]['id']
        self.assertEqual(b.post('/api/reminders/done', {'id': rid})[1]['alerts'], [])
        self.assertEqual(self.me(self.teacher('T003'))['count'], 1)     # the other teacher is still told
        item = self.me(owner)['items'][0]
        self.assertEqual((item['doneCount'], item['total']), (1, 2))
        self.assertEqual({p['name']: p['done'] for p in item['people']}, {'이나래': True, '박다온': False})

    def test_minutes_before_a_set_time_and_after_it_passed(self):
        owner, b = self.teacher('T001'), self.teacher('T002')
        self.assertEqual(self.make(owner, time='16:30', leads=['m60'])[0], 200)
        self.at(datetime(2027, 4, 16, 15, 29))
        self.assertEqual(self.me(b)['alerts'], [])
        self.at(datetime(2027, 4, 16, 15, 40))
        self.assertEqual(self.me(b)['alerts'][0]['when'], '50분 남음')
        self.at(datetime(2027, 4, 17, 9, 0))
        self.assertEqual(self.me(b)['alerts'][0]['when'], '지남')
        self.at(datetime(2027, 4, 24, 9, 0))
        self.assertEqual(self.me(b)['alerts'], [])

    def test_only_owner_and_recipients_see_it(self):
        self.make(self.teacher('T001'))
        self.assertEqual(self.me(self.teacher('T004'))['items'], [])
        self.assertEqual(self.client().get('/api/reminders/me')[1]['signedIn'], False)
        self.assertEqual(self.admin().get('/api/reminders/me')[1]['items'], [])
        self.assertNotIn('people', self.me(self.teacher('T002'))['items'][0])

    def test_recipient_cannot_change_or_delete(self):
        rid = self.make(self.teacher('T001'))[1]['id']
        b = self.teacher('T002')
        self.assertEqual(self.make(b, id=rid)[0], 404)
        self.assertEqual(b.post('/api/reminders/delete', {'id': rid})[0], 404)
        self.assertEqual(self.teacher('T001').post('/api/reminders/delete', {'id': rid})[0], 200)
        self.assertEqual(self.me(b)['items'], [])

    def test_moved_deadline_asks_again_but_a_new_title_does_not(self):
        owner, b = self.teacher('T001'), self.teacher('T002')
        rid = self.make(owner)[1]['id']
        b.post('/api/reminders/done', {'id': rid})
        self.make(owner, id=rid, title='점수 제출(고침)')
        self.assertTrue(self.me(b)['items'][0]['done'])
        self.make(owner, id=rid, date='2027-04-20')
        self.assertFalse(self.me(b)['items'][0]['done'])

    def test_can_be_edited_after_a_recipient_left(self):
        owner = self.teacher('T001')
        rid = self.make(owner)[1]['id']

        def active(value):
            db = sqlite3.connect(self.db_path)
            body = json.loads(db.execute("SELECT payload FROM staff WHERE id='T003'").fetchone()[0])
            db.execute("UPDATE staff SET payload=? WHERE id='T003'", (json.dumps({**body, 'active': value}, ensure_ascii=False),))
            db.commit()
            db.close()
        active(False)
        self.addCleanup(active, True)
        self.assertEqual(self.make(owner)[0], 400)                      # a new one still cannot name someone who left
        self.assertEqual(self.make(owner, id=rid, people=['T003'])[0], 400)
        status, out = self.make(owner, id=rid, title='점수 제출(고침)')
        self.assertEqual(status, 200, out)
        item = self.me(owner)['items'][0]
        self.assertEqual((item['title'], [p['id'] for p in item['people']]), ('점수 제출(고침)', ['T002']))

    def test_bad_input_is_refused(self):
        c = self.teacher('T001')
        for bad in ({'title': ' '}, {'date': '2027-04-31'}, {'date': '2027-04-01'}, {'people': []}, {'people': ['T999']}, {'leads': []},
                    {'leads': ['m60']}, {'leads': ['d1', 'd1']}, {'leads': ['x']}, {'leads': [3]}, {'time': '25:00'}, {'people': 'T002'}):
            with self.subTest(bad=bad):
                self.assertEqual(self.make(c, **bad)[0], 400)
        self.assertEqual(c.post('/api/reminders/save', {}, csrf='wrong')[0], 403)
        self.assertEqual(self.client().post('/api/reminders/save', {}, csrf='')[0], 401)


class Tray(ReminderBase):
    def test_connect_once_then_make_and_finish_from_the_tray(self):
        token = self.connect(self.teacher('T001'))
        status, out = self.agent('GET', '/api/agent/me', token=token)
        self.assertEqual((status, out['name']), (200, '김가람'))
        self.assertTrue(any(p['id'] == 'T002' for p in out['people']))
        status, out = self.agent('POST', '/api/agent/save', {'title': '회의 자료', 'date': '2027-04-12', 'time': '10:00', 'leads': ['m60'],
                                                             'people': ['T001', 'T002']}, token)
        self.assertEqual((status, out['count']), (200, 1), out)
        self.assertEqual(self.me(self.teacher('T002'))['count'], 1)
        status, out = self.agent('POST', '/api/agent/done', {'id': out['id']}, token)
        self.assertEqual((status, out['count']), (200, 0))

    def test_code_works_once_and_not_after_ten_minutes(self):
        c = self.teacher('T001')
        code = c.post('/api/reminders/code', {})[1]['code']
        self.assertEqual(self.agent('POST', '/api/agent/connect', {'code': code[:4] + '-' + code[4:].lower()})[0], 200)
        self.assertEqual(self.agent('POST', '/api/agent/connect', {'code': code})[0], 401)
        code = c.post('/api/reminders/code', {})[1]['code']
        db = sqlite3.connect(self.db_path)
        db.execute('UPDATE rm_codes SET expires=1')
        db.commit()
        db.close()
        self.assertEqual(self.agent('POST', '/api/agent/connect', {'code': code})[0], 401)

    def test_guessing_codes_is_limited(self):
        statuses = [self.agent('POST', '/api/agent/connect', {'code': 'AAAAAAAA'})[0] for _ in range(12)]
        self.assertEqual(statuses[-1], 429)

    def test_token_reaches_reminders_only_and_is_not_stored(self):
        token = self.connect(self.teacher('T001'))
        self.assertEqual(self.agent('GET', '/api/agent/me')[0], 401)
        self.assertEqual(self.agent('GET', '/api/staff/private?part=contacts', token=token)[0], 401)
        self.assertEqual(self.agent('POST', '/api/agent/code', {}, token)[0], 404)
        db = sqlite3.connect(self.db_path)
        stored = ' '.join(str(v) for row in db.execute('SELECT * FROM rm_devices') for v in row)
        db.close()
        self.assertNotIn(token, stored)

    def test_setup_window_sees_the_new_pc_while_an_admin_is_signed_in(self):
        """What the setup window (app/web/tray.js) does in a browser that holds both sign-ins."""
        both = self.client()
        both.cookies = {**self.teacher('T001').cookies, **self.admin().cookies}
        before = self.me(both)
        self.assertEqual((before['signedIn'], before['devices']), (True, []))
        status, out = both.post('/api/reminders/code', {}, csrf=before['csrfToken'])      # the teacher's token, not the admin's
        self.assertEqual((status, out['minutes']), (200, 10), out)
        self.assertEqual(self.agent('POST', '/api/agent/connect', {'code': out['code'], 'name': '교무실 PC'})[0], 200)
        self.assertEqual([d['name'] for d in self.me(both)['devices']], ['교무실 PC'])

    def test_disconnect_and_password_change_stop_the_tray(self):
        c = self.teacher('T005')
        first, second = self.connect(c, 'A'), self.connect(c, 'B')
        device = next(d for d in self.me(c)['devices'] if d['name'] == 'A')
        self.assertEqual(c.post('/api/reminders/device-remove', {'id': device['id']})[0], 200)
        self.assertEqual(self.agent('GET', '/api/agent/me', token=first)[0], 401)
        self.assertEqual(self.agent('GET', '/api/agent/me', token=second)[0], 200)
        self.assertEqual(c.post('/api/staff/password', {'currentPassword': 'remind-pass-T005', 'newPassword': 'another-pass-1'})[0], 200)
        self.assertEqual(self.agent('GET', '/api/agent/me', token=second)[0], 401)

    def test_tray_works_behind_the_viewing_password(self):
        token = self.connect(self.teacher('T001'))
        a = self.admin()
        a.post('/api/view-lock', {'enabled': True, 'password': 'view-password'})
        try:
            self.assertEqual(self.agent('GET', '/api/agent/me', token=token)[0], 200)
            self.assertEqual(self.client().get('/api/reminders/me')[0], 401)
        finally:
            a.post('/api/view-lock', {'enabled': False})


if __name__ == '__main__':
    unittest.main()
