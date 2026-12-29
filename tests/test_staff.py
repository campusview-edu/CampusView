"""Automatic tests for stage 1 (school administration / onboarding).

They run the real server on a temporary copy of the app with the fictional sample school only.
Standard library only:  python -m unittest discover -s tests -v
"""
import base64
import contextlib
import http.client
import importlib.util
import json
import shutil
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ADMIN = ('admin', 'sample-admin-password')
INITIAL = 'first-day-2026'


def stage(tmp):
    """Lay the app out the way build.ps1 packages it."""
    (tmp / 'server').mkdir()
    for f in (REPO / 'app/server').glob('*.py'):
        shutil.copy(f, tmp / 'server')
    shutil.copy(REPO / 'schools/sample/seed.json', tmp / 'server')
    shutil.copy(REPO / 'schools/sample/staff-seed.json', tmp / 'server')
    (tmp / 'server/seed-assets.json').write_text('{"files": [], "branding": null}', encoding='utf-8')
    shutil.copytree(REPO / 'app/web', tmp / 'dist')
    for f in ('school.js', 'data.js'):
        shutil.copy(REPO / 'schools/sample' / f, tmp / 'dist')


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Client:
    connection = http.client.HTTPConnection

    def __init__(self, port):
        self.port, self.cookies, self.csrf, self.extra = port, {}, '', {}

    def call(self, method, path, body=None, csrf=None):
        conn = self.connection('127.0.0.1', self.port, timeout=60)
        headers = {'Cookie': '; '.join(f'{k}={v}' for k, v in self.cookies.items())}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers.update({'Content-Type': 'application/json', 'Origin': f'http://127.0.0.1:{self.port}',
                            'X-CSRF-Token': self.csrf if csrf is None else csrf})
        headers.update(self.extra)
        conn.request(method, path, data, headers)
        res = conn.getresponse()
        raw = res.read()
        for c in res.headers.get_all('Set-Cookie') or []:
            k, _, v = c.split(';')[0].partition('=')
            if v:
                self.cookies[k] = v
            else:
                self.cookies.pop(k, None)
        conn.close()
        try:
            out = json.loads(raw)
        except ValueError:
            out = raw
        return res.status, out

    get = lambda self, path: self.call('GET', path)
    post = lambda self, path, body, csrf=None: self.call('POST', path, body, csrf)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='campusview-test-'))
        stage(cls.tmp)
        cls.start()

    @classmethod
    def start(cls):
        cls.server_mod = load('campus_server_' + cls.__name__, cls.tmp / 'server/server.py')
        cls.server_mod.HASH_ROUNDS = 1000
        cls.server_mod.staff.HASH_ROUNDS = 1000
        cls.db_path = cls.tmp / 'runtime/campus.sqlite3'
        cls.db_path.parent.mkdir(exist_ok=True)
        cls.httpd = cls.server_mod.make_server('127.0.0.1', 0, cls.db_path)
        cls.port = cls.httpd.server_port
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def stop(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    @classmethod
    def tearDownClass(cls):
        cls.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.httpd.store.attempts = {}

    def client(self):
        return Client(self.port)

    def admin(self):
        c = self.client()
        status, out = c.post('/api/setup', {'username': ADMIN[0], 'password': ADMIN[1]})
        if status == 409:
            status, out = c.post('/api/login', {'username': ADMIN[0], 'password': ADMIN[1]})
        self.assertEqual(status, 200, out)
        c.csrf = out['csrfToken']
        return c

    def set_initial(self):
        self.assertEqual(self.admin().post('/api/staff/admin/initial-password', {'password': INITIAL})[0], 200)

    def staff_login(self, sid, password, new=None):
        c = self.client()
        body = {'staffId': sid, 'password': password}
        if new:
            body['newPassword'] = new
        status, out = c.post('/api/staff/login', body, csrf='')
        if status == 200 and out.get('csrfToken'):
            c.csrf = out['csrfToken']
        return c, status, out

    def logs(self):
        return self.admin().get('/api/staff/admin/logs')[1]


class PublicTier(Base):
    def test_first_login_needs_initial_password_set(self):
        _, status, _ = self.staff_login('T009', 'whatever-123')
        self.assertEqual(status, 409)

    def test_public_sees_public_data_only(self):
        c = self.client()
        status, data = c.get('/api/staff/data')
        self.assertEqual(status, 200)
        self.assertTrue(data['staff'] and data['duties'] and data['guides'] and data['onboarding'])
        text = json.dumps(data, ensure_ascii=False)
        self.assertNotIn('010-0000', text)          # mobiles are staff-only
        self.assertNotIn('example-not-real', text)  # shared account password is staff-only
        self.assertNotIn('"birthDate"', text)
        self.assertNotIn('"training"', text)

    def test_public_cannot_read_contacts_or_accounts(self):
        c = self.client()
        for part in ('contacts', 'accounts'):
            status, _ = c.get('/api/staff/private?part=' + part)
            self.assertEqual(status, 401)
        actions = [(l['action'], l['detail']) for l in self.logs()['access']]
        self.assertIn(('거부', 'accounts'), actions)

    def test_public_cannot_use_admin_routes(self):
        c = self.client()
        self.assertEqual(c.get('/api/staff/admin/logs')[0], 401)
        self.assertEqual(c.post('/api/staff/admin/save', {'kind': 'guide', 'item': {'category': '기타', 'title': 'x'}})[0], 401)


class Registration(Base):
    def test_register_then_initial_password_is_refused(self):
        self.set_initial()
        _, status, out = self.staff_login('T002', 'wrong-password')
        self.assertEqual(status, 401)
        _, status, out = self.staff_login('T002', INITIAL)
        self.assertEqual((status, out), (200, {'needNewPassword': True}))
        _, status, _ = self.staff_login('T002', INITIAL, new='short')
        self.assertEqual(status, 400)
        _, status, _ = self.staff_login('T002', INITIAL, new=INITIAL)
        self.assertEqual(status, 400)
        c, status, out = self.staff_login('T002', INITIAL, new='my-own-password')
        self.assertEqual(status, 200, out)
        self.assertEqual(out['staff']['id'], 'T002')
        # the shared initial password no longer opens this account
        _, status, out = self.staff_login('T002', INITIAL)
        self.assertEqual(status, 401)
        self.assertIn('초기 비밀번호', out['error'])
        _, status, _ = self.staff_login('T002', INITIAL, new='take-over-attempt')
        self.assertEqual(status, 401)
        _, status, _ = self.staff_login('T002', 'my-own-password')
        self.assertEqual(status, 200)
        details = [l['detail'] for l in self.logs()['access']]
        self.assertIn('등록된 계정에 초기 비밀번호 사용(차단)', details)

    def test_admin_reset_allows_registering_again(self):
        self.set_initial()
        self.staff_login('T003', INITIAL, new='first-password')
        self.assertEqual(self.admin().post('/api/staff/admin/reset', {'staffId': 'T003'})[0], 200)
        _, status, _ = self.staff_login('T003', 'first-password')
        self.assertEqual(status, 401)
        _, status, out = self.staff_login('T003', INITIAL)
        self.assertEqual(out, {'needNewPassword': True})

    def test_successful_logins_do_not_lock_out_a_shared_pc(self):
        self.set_initial()
        self.httpd.store.attempts = {}
        for n, sid in enumerate(('T001', 'T004', 'T005', 'T006', 'T007', 'T008', 'T010', 'T011', 'T012')):
            _, status, out = self.staff_login(sid, INITIAL, new=f'password-{n:04d}')
            self.assertEqual(status, 200, out)
            _, status, _ = self.staff_login(sid, f'password-{n:04d}')
            self.assertEqual(status, 200)


class StaffTier(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()

    def signed_in(self, sid='T005', password='staff-password-5'):
        self.set_initial()
        c, status, _ = self.staff_login(sid, password)
        if status != 200:
            c, status, out = self.staff_login(sid, INITIAL, new=password)
            self.assertEqual(status, 200, out)
        return c

    def test_staff_reads_contacts_and_accounts_with_log(self):
        c = self.signed_in()
        status, out = c.get('/api/staff/private?part=contacts')
        self.assertEqual(status, 200)
        self.assertEqual(out['contacts']['T001']['mobile'], '010-0000-0001')
        status, out = c.get('/api/staff/private?part=accounts')
        self.assertEqual(status, 200)
        self.assertEqual(out['accounts'][0]['password'], 'example-not-real')
        access = self.logs()['access']
        self.assertTrue(any(l['who'] == 'T005' and l['action'] == '열람' and '공용 계정' in l['detail'] for l in access))

    def test_staff_session_is_not_admin(self):
        c = self.signed_in()
        self.assertEqual(c.get('/api/staff/admin/logs')[0], 401)
        status, _ = c.post('/api/staff/admin/save', {'kind': 'guide', 'item': {'category': '기타', 'title': '몰래'}})
        self.assertEqual(status, 401)
        status, _ = c.post('/api/staff/admin/initial-password', {'password': 'changed-by-staff'})
        self.assertEqual(status, 401)
        self.assertEqual(c.get('/api/session')[1].get('authenticated'), False)

    def test_staff_mutations_need_csrf(self):
        c = self.signed_in()
        item = c.get('/api/staff/data')[1]['onboarding'][0]['id']
        self.assertEqual(c.post('/api/staff/progress', {'itemId': item, 'done': True}, csrf='wrong')[0], 403)
        status, out = c.post('/api/staff/progress', {'itemId': item, 'done': True})
        self.assertEqual((status, out['done']), (200, [item]))

    def test_deactivated_staff_is_signed_out_and_blocked(self):
        c = self.signed_in('T011', 'staff-password-11')
        self.assertEqual(c.get('/api/staff/private?part=contacts')[0], 200)
        admin = self.admin()
        contacts = admin.get('/api/staff/private?part=contacts')[1]['contacts']
        person = next(s for s in admin.get('/api/staff/data')[1]['staff'] if s['id'] == 'T011')
        person = {k: v for k, v in person.items() if k != 'registered'}
        status, out = admin.post('/api/staff/admin/save', {'kind': 'staff', 'item': {**person, **contacts['T011'], 'active': False}})
        self.assertEqual(status, 200, out)
        self.assertEqual(c.get('/api/staff/private?part=contacts')[0], 401)
        _, status, _ = self.staff_login('T011', 'staff-password-11')
        self.assertEqual(status, 401)


class AdminEdits(Base):
    def test_save_logs_changes_and_hides_secret_values(self):
        admin = self.admin()
        status, out = admin.post('/api/staff/admin/save', {'kind': 'staff', 'item': {
            'id': 'T900', 'name': '테스트교사', 'dept': '시험부', 'mobile': '010-0000-9999', 'birthDate': '1990-01-01'}})
        self.assertEqual(status, 200, out)
        status, out = admin.post('/api/staff/admin/save', {'kind': 'staff', 'item': {
            'id': 'T900', 'name': '테스트교사', 'dept': '바뀐부', 'mobile': '010-0000-8888', 'birthDate': '1990-01-01'}})
        self.assertEqual(status, 200, out)
        change = next(l for l in admin.get('/api/staff/admin/logs')[1]['changes'] if l['item_id'] == 'T900' and l['action'] == '수정')
        self.assertEqual(change['changes']['dept'], ['시험부', '바뀐부'])
        self.assertEqual(change['changes']['mobile'], '(값 변경됨)')
        self.assertNotIn('8888', json.dumps(change, ensure_ascii=False))

    def test_account_edit_keeps_password_when_left_blank(self):
        admin = self.admin()
        acct = admin.get('/api/staff/private?part=accounts')[1]['accounts'][0]
        status, out = admin.post('/api/staff/admin/save', {'kind': 'account', 'item': {
            'id': acct['id'], 'site': acct['site'], 'note': '메모 수정', 'password': ''}})
        self.assertEqual(status, 200, out)
        acct2 = admin.get('/api/staff/private?part=accounts')[1]['accounts'][0]
        self.assertEqual((acct2['password'], acct2['note']), ('example-not-real', '메모 수정'))

    def test_validation_errors(self):
        admin = self.admin()
        cases = [
            {'kind': 'duty', 'item': {'title': '업무', 'staffId': 'NOPE'}},
            {'kind': 'event', 'item': {'title': '행사', 'start': '2026-05-02', 'end': '2026-05-01'}},
            {'kind': 'guide', 'item': {'category': '없는분류', 'title': '가이드'}},
            {'kind': 'onboarding', 'item': {'title': '항목', 'target': 'https://example.com'}},
            {'kind': 'staff', 'item': {'name': '', 'dept': '부'}},
            {'kind': 'staff', 'item': {'id': 'bad id!', 'name': '이름'}},
        ]
        for body in cases:
            self.assertEqual(admin.post('/api/staff/admin/save', body)[0], 400, body)

    def test_school_grades_and_classes(self):
        admin = self.admin()
        school = {'level': '중학교', 'grades': [{'grade': 1, 'classes': [{'no': 1, 'boys': 10, 'girls': 11}]}]}
        status, out = admin.post('/api/staff/admin/school', {'school': school})
        self.assertEqual(status, 200)
        self.assertEqual(out['school']['grades'][0]['classes'][0]['girls'], 11)
        bad = {'grades': [{'grade': g, 'classes': []} for g in range(1, 14)]}
        self.assertEqual(admin.post('/api/staff/admin/school', {'school': bad})[0], 400)

    def test_excel_round_trip(self):
        admin = self.admin()
        status, blob = admin.get('/api/staff/admin/export.xlsx')
        self.assertEqual(status, 200)
        self.assertTrue(blob.startswith(b'PK'))
        rows = self.server_mod.devices.read_xlsx(blob)
        self.assertEqual(rows[0][:2], ['교직원코드', '이름'])
        upload = self.server_mod.devices.write_xlsx([{'name': 'Sheet1', 'rows': [
            ['성명', '소속', '휴대폰'], ['새선생', '새부서', '010-0000-7777'], ['김가람', '교무기획부', '010-0000-1234']]}])
        status, out = admin.post('/api/staff/admin/import', {'file': base64.b64encode(upload).decode()})
        self.assertEqual(status, 200, out)
        self.assertEqual([(p['name'], p['update']) for p in out['preview']], [('새선생', False), ('김가람', True)])
        status, out = admin.post('/api/staff/admin/import', {'file': base64.b64encode(upload).decode(), 'apply': True})
        self.assertEqual((status, out['applied']), (200, 2))
        contacts = admin.get('/api/staff/private?part=contacts')[1]['contacts']
        self.assertEqual(contacts['T001']['mobile'], '010-0000-1234')
        self.assertEqual(contacts['T001']['birthDate'], '1975-03-14')   # untouched columns are kept

class LocalDays(Base):
    @unittest.skipUnless(hasattr(__import__('time'), 'tzset'), 'needs tzset')
    def test_a_morning_in_korea_is_that_day(self):
        import os, time
        before = os.environ.get('TZ')
        try:
            os.environ['TZ'] = 'Asia/Seoul'; time.tzset()
            day = self.server_mod.staff.local_day
            self.assertEqual((day('2026-12-24T23:30:00+00:00'), day('2026-12-25T14:59:59+00:00'), day(''), day(None)), ('2026-12-25', '2026-12-25', '', ''))
        finally:
            os.environ.pop('TZ') if before is None else os.environ.__setitem__('TZ', before)
            time.tzset()

    def test_no_screen_cuts_a_utc_stamp_by_hand(self):
        import re
        for f in (Path(__file__).parents[1] / 'app' / 'web').glob('*.js'):
            for n, line in enumerate(f.read_text(encoding='utf-8').splitlines(), 1):
                self.assertIsNone(re.search(r"toISOString\(\)\.slice\(0, ?10\)|[aA]t( \|\| '')?\)?\.slice\(0, ?(10|16|19)\)", line.replace('new Date(Date.UTC(1899, 11, 30) + Math.floor(+s) * 864e5).toISOString()', '')), f'{f.name}:{n}')


class RosterTemplate(Base):
    def upload(self, admin, blob, apply=False):
        return admin.post('/api/staff/admin/import', {'file': base64.b64encode(blob).decode(), 'apply': apply})

    def test_template_needs_admin(self):
        self.assertEqual(self.client().get('/api/staff/admin/template.xlsx')[0], 401)

    def test_empty_template_adds_nobody_and_filled_one_uploads(self):
        admin = self.admin()
        status, blob = admin.get('/api/staff/admin/template.xlsx')
        self.assertEqual(status, 200)
        read, write = self.server_mod.devices.read_xlsx, self.server_mod.devices.write_xlsx
        rows = read(blob)
        self.assertEqual(rows, [[label for _, label in self.server_mod.staff.COLUMNS]])
        before = len(admin.get('/api/staff/data')[1]['staff'])
        self.assertEqual(self.upload(admin, blob)[1]['preview'], [])
        status, out = self.upload(admin, blob, apply=True)
        self.assertEqual((status, out['applied'], len(out['staff'])), (200, 0, before))
        # fill the first sheet the way a person would, keeping the header the template gave
        person = {'이름': '홍가상', '부서': '가상연구부', '휴대전화': '010-0000-5555', '생년월일': '1990-03-02', '명렬순서': '3'}
        filled = write([{'name': '명렬', 'rows': [rows[0], [person.get(c, '') for c in rows[0]]]}])
        status, out = self.upload(admin, filled, apply=True)
        self.assertEqual((status, out['applied'], len(out['staff'])), (200, 1, before + 1), out)
        sid = next(p['id'] for p in out['staff'] if p['name'] == '홍가상')
        self.assertEqual(admin.get('/api/staff/private?part=contacts')[1]['contacts'][sid]['mobile'], '010-0000-5555')

    def test_a_new_years_list_moves_people_and_marks_who_left(self):
        admin, write = self.admin(), self.server_mod.devices.write_xlsx
        people = {p['id']: p for p in admin.get('/api/staff/data')[1]['staff']}
        home = next(p for p in people.values() if p.get('homeroom') and sum(q['name'] == p['name'] for q in people.values()) == 1)
        blob = write([{'name': '명렬', 'rows': [['이름', '부서', '담임'], [home['name'], '새해부', ''], ['새로온', '새해부', '']]}])
        out = self.upload(admin, blob)[1]
        first = out['preview'][0]
        self.assertEqual((first['id'], first['moved'], first['homeroom']), (home['id'], {'from': home['dept'], 'to': '새해부'}, home['homeroom']))
        self.assertNotIn(home['id'], [p['id'] for p in out['missing']])
        self.assertEqual(len(out['missing']), len(people) - 1)
        gone = out['missing'][0]['id']
        def send(**more):
            return admin.post('/api/staff/admin/import', {'file': base64.b64encode(blob).decode(), 'apply': True, **more})
        self.assertEqual(send(left=[home['id']])[0], 409)        # the file names them
        self.assertEqual(send(left='x')[0], 400)
        status, done = send(left=[gone], clearHomeroom=True)
        self.assertEqual((status, done['applied'], done['left']), (200, 2, 1), done)
        after = {p['id']: p for p in admin.get('/api/staff/data')[1]['staff']}
        self.assertEqual(len(after), len(people) + 1)            # nobody twice
        self.assertEqual((after[home['id']]['dept'], after[home['id']].get('homeroom', '')), ('새해부', ''))
        self.assertIs(after[gone]['active'], False)
        # the one who left is on a later list: working again
        again = write([{'name': '명렬', 'rows': [['이름', '부서'], [after[gone]['name'], after[gone]['dept']]]}])
        self.assertIs(self.upload(admin, again)[1]['preview'][0]['back'], True)
        back = {p['id']: p for p in self.upload(admin, again, apply=True)[1]['staff']}
        self.assertIsNot(back[gone].get('active'), False)
        self.assertEqual(sum(p.get('active') is False for p in after.values()), 1 + sum(p.get('active') is False for p in people.values()))

    def test_same_name_can_be_somebody_new_and_one_person_is_not_written_twice(self):
        admin, write = self.admin(), self.server_mod.devices.write_xlsx
        blob = write([{'name': '명렬', 'rows': [['이름', '부서'], ['김가람', '새해부']]}])
        body = {'file': base64.b64encode(blob).decode(), 'apply': True, 'separate': [2]}
        out = admin.post('/api/staff/admin/import', body)[1]
        self.assertEqual(sorted(p['dept'] for p in out['staff'] if p['name'] == '김가람'), sorted(['교무기획부', '새해부']))
        # two people with that name now: a third department cannot say which one it is
        third = write([{'name': '명렬', 'rows': [['이름', '부서'], ['김가람', '또다른부']]}])
        unsure = self.upload(admin, third)[1]
        self.assertIn('교직원코드', unsure['preview'][0]['error'])
        self.assertNotIn('김가람', [p['name'] for p in unsure['missing']])        # never offered as having left
        # one row names the first exactly, so the other can only be the second
        both = write([{'name': '명렬', 'rows': [['이름', '부서'], ['김가람', '교무기획부'], ['김가람', '또다른부']]}])
        self.assertEqual(self.upload(admin, both)[1]['preview'][1]['moved'], {'from': '새해부', 'to': '또다른부'})
        twice = write([{'name': '명렬', 'rows': [['이름', '부서'], ['김가람', '교무기획부'], ['김가람', '교무기획부']]}])
        self.assertIn('2행과 같은', self.upload(admin, twice)[1]['preview'][1]['error'])


class DeleteStaff(Base):
    def test_delete_removes_tray_connections_and_needs_csrf(self):
        self.set_initial()
        teacher, status, _ = self.staff_login('T001', INITIAL, 'my-own-password-1')
        self.assertEqual(status, 200)
        code = teacher.post('/api/reminders/code', {})[1]['code']
        status, out = self.client().post('/api/agent/connect', {'code': code, 'name': '교무실 PC'}, csrf='')
        self.assertEqual(status, 200, out)
        teacher.post('/api/reminders/code', {})            # one unused code stays behind
        admin = self.admin()
        body = {'kind': 'staff', 'id': 'T001'}
        self.assertEqual(admin.post('/api/staff/admin/delete', body, csrf='wrong')[0], 403)
        status, out = admin.post('/api/staff/admin/delete', body)
        self.assertEqual(status, 200, out)
        self.assertNotIn('T001', [p['id'] for p in out['staff']])
        with contextlib.closing(sqlite3.connect(self.db_path)) as db:
            for table in ('rm_devices', 'rm_codes', 'staff_sessions'):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {table} WHERE staff_id='T001'").fetchone()[0], 0, table)


class ClearSample(Base):
    def test_clear_sample_keeps_checklist(self):
        admin = self.admin()
        self.assertGreater(admin.get('/api/staff/session')[1]['sampleCount'], 0)
        status, out = admin.post('/api/staff/admin/clear-sample', {})
        self.assertEqual(status, 200)
        self.assertFalse(any(s['id'].startswith('T0') for s in out['staff']))
        self.assertFalse(out['duties'] or out['guides'] or out['events'])
        self.assertEqual(len(out['onboarding']), 6 + len(self.server_mod.staff.newyear.PRESETS))


class Encryption(Base):
    def test_no_plaintext_secrets_in_database_and_key_kept_outside(self):
        # The server closes its database connection after every request, and SQLite
        # may delete campus.sqlite3-wal when the last one closes. Fold the WAL into
        # the main file first, and skip a file that disappears while we read.
        db = sqlite3.connect(self.db_path, timeout=10)
        try:
            db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        finally:
            db.close()
        raw = b''
        for f in self.db_path.parent.glob('campus.sqlite3*'):
            try:
                raw += f.read_bytes()
            except FileNotFoundError:
                continue
        self.assertTrue(raw)
        for secret in ('010-0000-0001', 'example-not-real', 'sample-school', '1975-03-14', '학교폭력 예방 교육'):
            self.assertNotIn(secret.encode(), raw, secret)
        self.assertTrue((self.db_path.parent / 'campus.key').exists())
        with sqlite3.connect(self.db_path) as db:
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertNotIn('key', ' '.join(tables).lower().replace('staff_onboarding', ''))

    def test_missing_key_is_reported_and_never_replaced(self):
        key = self.db_path.parent / 'campus.key'
        saved = key.read_bytes()
        self.stop()
        key.unlink()
        self.start()
        try:
            self.assertFalse(key.exists(), 'a new key must not be generated over encrypted data')
            admin = self.admin()
            self.assertIn('암호화 키', admin.get('/api/staff/session')[1]['vaultProblem'])
            self.assertEqual(admin.get('/api/staff/private?part=contacts')[0], 503)
            self.assertEqual(admin.get('/api/staff/data')[0], 200)        # public parts keep working
            status, _ = admin.post('/api/staff/admin/save', {'kind': 'staff', 'item': {'id': 'T001', 'name': '김가람'}})
            self.assertEqual(status, 400)                                 # cannot overwrite unreadable data
        finally:
            self.stop()
            key.write_bytes(saved)
            self.start()
        self.assertIsNone(self.admin().get('/api/staff/session')[1]['vaultProblem'])

    def test_wrong_key_is_refused(self):
        vault = self.server_mod.staff.vault
        key = self.db_path.parent / 'campus.key'
        saved = key.read_bytes()
        self.stop()
        vault.write_key_file(key, b'\x01' * 32)
        self.start()
        try:
            self.assertIn('맞지 않습니다', self.admin().get('/api/staff/session')[1]['vaultProblem'])
        finally:
            self.stop()
            key.write_bytes(saved)
            self.start()


class Vault(unittest.TestCase):
    def setUp(self):
        self.vault = load('campus_vault_test', REPO / 'app/server/vault.py')

    def test_round_trip_and_random_nonce(self):
        box = self.vault.Vault(b'\x07' * 32)
        a, b = box.encrypt('비밀 값'), box.encrypt('비밀 값')
        self.assertNotEqual(a, b)
        self.assertEqual(box.decrypt(a), '비밀 값')
        self.assertEqual(box.decrypt(box.encrypt('')), '')
        self.assertEqual(box.decrypt(box.encrypt('x' * 5000)), 'x' * 5000)

    def test_tamper_and_wrong_key_are_detected(self):
        box = self.vault.Vault(b'\x07' * 32)
        token = box.encrypt('hello')
        raw = bytearray(base64.b64decode(token[4:]))
        raw[20] ^= 1
        with self.assertRaises(self.vault.VaultError):
            box.decrypt('cv1:' + base64.b64encode(bytes(raw)).decode())
        with self.assertRaises(self.vault.VaultError):
            self.vault.Vault(b'\x08' * 32).decrypt(token)
        with self.assertRaises(self.vault.VaultError):
            box.decrypt('not a token')

    def test_key_file_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'k'
            self.vault.write_key_file(path, b'\x09' * 32)
            self.assertEqual(self.vault.read_key_file(path), b'\x09' * 32)
            if sys.platform != 'win32':
                self.assertTrue(path.read_bytes().startswith(b'CVKEY1\n'))
            plain = Path(d) / 'p'
            self.vault.write_key_file(plain, b'\x09' * 32, sealed=False)
            self.assertTrue(plain.read_bytes().startswith(b'CVKEY1\n'))

    @unittest.skipUnless(sys.platform == 'win32', 'DPAPI exists only on Windows')
    def test_dpapi_sealed_on_windows(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'k'
            self.vault.write_key_file(path, b'\x0a' * 32)
            self.assertTrue(path.read_bytes().startswith(b'CVKEY1-DPAPI\n'))
            self.assertEqual(self.vault.read_key_file(path), b'\x0a' * 32)


class Seats(unittest.TestCase):
    def test_seat_staff_link_is_validated(self):
        devices = load('campus_devices_test', REPO / 'app/server/devices.py')
        base = {'id': 's1', 'name': '김가람', 'note': '', 'x': 10, 'y': 10, 'w': 5, 'd': 5}
        self.assertEqual(devices.clean_seats([{**base, 'staffId': 'T001'}])[0]['staffId'], 'T001')
        self.assertNotIn('staffId', devices.clean_seats([base])[0])
        for bad in ('../x', 'a b', 'x' * 21, 5):
            with self.assertRaises(ValueError):
                devices.clean_seats([{**base, 'staffId': bad}])


class SampleData(unittest.TestCase):
    def test_sample_is_obviously_fictional(self):
        seed = json.loads((REPO / 'schools/sample/staff-seed.json').read_text(encoding='utf-8'))
        for person in seed['staff']:
            self.assertTrue(person['mobile'].startswith('010-0000-'), person)
        for acct in seed['account']:
            self.assertIn('example', acct['password'])
        self.assertIn('가상', seed['school']['note'])


if __name__ == '__main__':
    unittest.main()
