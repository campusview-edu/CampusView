"""체험 학교(demo.py), the blank start of a real school, 학교 시작하기 (setup.py) and the example files."""
import base64
import http.client
import importlib.util
import io
import json
import shutil
import socket
import tempfile
import threading
import unittest
import zipfile
from http.cookies import SimpleCookie
from pathlib import Path

from test_staff import REPO, load, stage

ADMIN = {'username': 'admin', 'password': 'sample-admin-password'}


def package(tmp):
    """stage() plus what build.ps1 adds for the trial."""
    stage(tmp)
    shutil.copy(REPO / 'schools/sample/timetable-seed.json', tmp / 'server')
    for f in ('school-logo.png', 'school-plan.png'):
        shutil.copy(REPO / 'schools/sample' / f, tmp / 'dist')
    shutil.copytree(REPO / 'schools/sample', tmp / 'demo', ignore=shutil.ignore_patterns('presets'))


class Whole(http.client.HTTPConnection):
    """Headers and body leave in one piece. The server turns some requests away without reading their body, and a body that
    is still on its way then makes Windows reset the connection (WinError 10053) before the answer is read."""
    def _send_output(self, message_body=None, encode_chunked=False):
        head = b'\r\n'.join(self._buffer + [b'', b''])
        del self._buffer[:]
        self.send(head + (message_body or b''))


class Browser:
    """Keeps cookies like a browser does."""
    def __init__(self, port):
        self.port, self.cookies = port, {}

    def ask(self, method, path, data=None, csrf=''):
        conn = Whole('127.0.0.1', self.port, timeout=60)
        headers = {'Origin': f'http://127.0.0.1:{self.port}', 'Content-Type': 'application/json', 'X-CSRF-Token': csrf}
        if self.cookies:
            headers['Cookie'] = '; '.join(f'{k}={v}' for k, v in self.cookies.items())
        conn.request(method, path, None if data is None else json.dumps(data), headers)
        res = conn.getresponse()
        body = res.read()
        for line in res.headers.get_all('Set-Cookie') or []:
            for k, m in SimpleCookie(line).items():
                if m['max-age'] == '0':
                    self.cookies.pop(k, None)
                else:
                    self.cookies[k] = m.value
        conn.close()
        return res.status, json.loads(body) if (res.headers['Content-Type'] or '').startswith('application/json') and body else body

    def get(self, path):
        return self.ask('GET', path)

    def post(self, path, data, csrf=''):
        return self.ask('POST', path, data, csrf)

    def enter(self, role, fresh=False):
        status, out = self.post('/api/trial/enter', {'role': role, 'fresh': fresh})
        assert status == 200, out

    def admin_csrf(self):
        return self.get('/api/session')[1]['csrfToken']


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='campusview-trial-'))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        package(cls.tmp)
        cls.mod = load('campus_server_trial_' + cls.__name__.lower(), cls.tmp / 'server/server.py')
        cls.mod.HASH_ROUNDS = 1000
        cls.server = cls.mod.make_server('127.0.0.1', 0, cls.tmp / 'runtime/campus.sqlite3')
        cls.port = cls.server.server_port
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(cls.server.shutdown)

    def browser(self):
        return Browser(self.port)

    def real(self):
        with self.server.store.connect() as db:
            return [tuple(r) for r in db.execute('SELECT id, payload FROM staff')], db.execute('SELECT revision, payload FROM state').fetchone()[:]

    def setUp(self):
        self.server.trials.starts.clear()


class SharedLimits(Base):
    """What a trial does must not use up what the real school needs."""

    def test_stalled_trial_uploads_leave_the_real_upload_places_free(self):
        b = self.browser()
        b.enter('teacher')
        csrf = b.get('/api/staff/session')[1]['csrfToken']
        keep = self.mod.training.UPLOAD_WAIT
        self.addCleanup(setattr, self.mod.training, 'UPLOAD_WAIT', keep)
        self.mod.training.UPLOAD_WAIT = 0.3
        real, slots = self.mod.training.UPLOAD_SLOTS, self.server.upload_slots
        stalled = []

        def finish():                                 # send the rest, so that nobody is cut off in the middle
            for conn in stalled:
                try:
                    conn.settimeout(10)
                    conn.sendall(b' ' * 1998 + b'}')
                    conn.recv(4096)
                except OSError:
                    pass
                conn.close()
        self.addCleanup(finish)

        def send():                                   # the headers, one byte of the body, then nothing
            conn = socket.create_connection(('127.0.0.1', self.port), timeout=10)
            cookies = '; '.join(f'{k}={v}' for k, v in b.cookies.items())
            conn.sendall((f'POST /api/collect/upload HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nOrigin: http://127.0.0.1:{self.port}\r\n'
                          f'Cookie: {cookies}\r\nX-CSRF-Token: {csrf}\r\nContent-Type: application/json\r\nContent-Length: 2000\r\n\r\n{{').encode())
            stalled.append(conn)
            return conn

        answers = []
        for _ in range(real + 2):
            conn = send()
            conn.settimeout(1.5)
            try:
                answers.append(conn.recv(4096).split()[1])
            except socket.timeout:
                answers.append(b'reading')
        self.assertEqual(slots._value, real, 'the real school keeps every place')
        self.assertEqual(answers.count(b'reading'), self.mod.TRIAL_UPLOAD_SLOTS, answers)
        self.assertEqual(answers.count(b'503'), real + 2 - self.mod.TRIAL_UPLOAD_SLOTS, answers)

    def test_preparing_a_trial_school_does_not_wake_the_real_sender(self):
        b = self.browser()
        b.enter('admin')
        copy = self.server.trials.find(b.cookies['campusview_trial'])
        self.mod.faults.WAKE.clear()
        self.mod.ask_inside(copy['store'], 'admin', '/api/faults/tech',
                            {'do': 'save', 'name': '가상 기사', 'email': 'tech@example.com', 'kinds': [self.mod.faults.kinds()[0]]})
        self.assertFalse(self.mod.faults.WAKE.is_set())

    def test_a_trial_fault_report_does_not_wake_the_real_sender(self):
        wake = self.mod.faults.WAKE
        b = self.browser()
        b.enter('teacher')
        csrf = b.get('/api/staff/session')[1]['csrfToken']
        wake.clear()
        status, out = b.post('/api/faults/report', {'kind': self.mod.faults.kinds()[0], 'what': '켜지지 않습니다.', 'place': '가상 교실'}, csrf)
        self.assertEqual(status, 200, out)
        self.assertFalse(wake.is_set(), 'report')
        b.enter('admin')
        status, out = b.post('/api/faults/contact', {'contact': '가상 담당 100'}, b.admin_csrf())
        self.assertEqual(status, 200, out)
        self.assertFalse(wake.is_set(), 'settings')


class Trial(Base):
    def test_first_visit_shows_the_introduction(self):
        b = self.browser()
        self.assertIn('가상 학교에서 먼저 써 보기'.encode(), b.get('/')[1])
        self.assertTrue(b.get('/api/trial/state')[1]['available'])

    def test_real_school_starts_empty(self):
        b = self.browser()
        self.assertEqual(self.real()[0], [])
        state = b.get('/api/state')[1]
        self.assertEqual((state['cameras'], len(state['structure']['buildings'])), ([], 1))
        self.assertNotIn('샘플고'.encode(), b.get('/school.js')[1])
        self.assertIsNone(b.get('/api/plans/branding')[1]['logo'])
        self.assertEqual(b.get('/api/plans')[1], {'files': [], 'original': False})     # no plan is offered as if it were theirs
        with self.server.store.connect() as db:
            self.assertGreater(db.execute("SELECT COUNT(*) FROM staff_records WHERE kind='onboarding'").fetchone()[0], 3)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM staff_records WHERE kind<>'onboarding'").fetchone()[0], 0)

    def test_the_map_is_already_drawn(self):
        b = self.browser()
        b.enter('admin')
        state = b.get('/api/state')[1]
        self.assertTrue(self.mod.validate_state({k: state[k] for k in ('schema', 'cameras', 'structure', 'interiors')}))
        rooms = json.loads((REPO / 'schools/sample/school.js').read_text(encoding='utf-8').split('window.CAMPUS_SCHOOL=')[1].strip().rstrip(';'))['rooms']['main']
        for f, names in rooms.items():             # 실 이름과 번호가 기본 배치와 같아야 기기·자리가 제 실에 남는다
            drawn = state['interiors'][f'main:{f}']
            self.assertEqual([(r['id'], r['name']) for r in drawn if r['type'] not in ('corridor', 'stairs', 'door')], [(f'room-{i}', n) for i, n in enumerate(names)])
        self.assertTrue([r for r in state['interiors']['main:1'] if r['type'] == 'door'])
        self.assertLess({'field', 'gate'}, {f['type'] for f in state['structure']['facilities']})

    def test_every_role_sees_the_fictional_school(self):
        b = self.browser()
        b.enter('teacher')
        self.assertIn('샘플고등학교'.encode(), b.get('/school.js')[1])
        self.assertEqual(b.get('/api/staff/session')[1]['staff']['name'], '강바다')
        self.assertEqual(b.get('/api/swaps/me')[1]['waiting'], 1)          # a request to answer is waiting
        self.assertGreaterEqual(len(b.get('/api/reminders/me')[1]['items']), 3)
        b.enter('officer')
        me = b.get('/api/swaps/me')[1]
        self.assertTrue(me['canManage'])
        held = [x for x in b.get('/api/swaps/manage')[1]['bundles'] if x['status'] == 'approved' and x['items'][0]['type'] == 'cover']
        self.assertEqual(len(held), 3)                                     # covers already held, so there is something to count
        b.enter('admin')
        self.assertTrue(b.get('/api/session')[1]['authenticated'])
        self.assertIsNone(b.get('/api/staff/session')[1]['staff'])
        self.assertTrue(b.get('/api/plans')[1]['original'])
        self.assertEqual(len(b.get('/api/devices/assets')[1]['assets']), 12)
        b.enter('guest')
        self.assertFalse(b.get('/api/session')[1]['authenticated'])
        self.assertEqual(b.get('/api/state')[1]['cameras'], [])

    def test_a_trial_never_reaches_the_real_school_or_another_trial(self):
        before = self.real()
        a, c = self.browser(), self.browser()
        a.enter('admin')
        c.enter('admin')
        status, out = a.post('/api/staff/admin/save', {'kind': 'staff', 'item': {'name': '체험만', 'dept': '없음'}}, a.admin_csrf())
        self.assertEqual(status, 200, out)
        self.assertIn('체험만', json.dumps(a.get('/api/staff/data')[1], ensure_ascii=False))
        self.assertNotIn('체험만', json.dumps(c.get('/api/staff/data')[1], ensure_ascii=False))
        self.assertEqual(self.real(), before)
        a.enter('admin', fresh=True)
        self.assertNotIn('체험만', json.dumps(a.get('/api/staff/data')[1], ensure_ascii=False))

    def test_what_reaches_outside_is_refused(self):
        b = self.browser()
        b.enter('admin')
        csrf = b.admin_csrf()
        for path in ('/api/devices/scan', '/api/plans/settings', '/api/plans/generate', '/api/server-backup', '/api/server-names', '/api/password',
                     '/api/update-settings', '/api/alerts/neis/search', '/api/alerts/neis/connect', '/api/training/admin/folder', '/api/setup', '/api/login',
                     '/api/staff/login', '/api/reminders/code'):
            self.assertEqual(b.post(path, {'path': str(self.tmp / 'out')}, csrf)[0], 403, path)
        for path in ('/api/server-backup', '/api/update', '/api/devices/networks'):
            self.assertEqual(b.get(path)[0], 403, path)
        self.assertFalse((self.tmp / 'out').exists())

    def test_a_lost_trial_does_not_fall_back_to_the_real_school(self):
        b = self.browser()
        b.enter('teacher')
        self.server.trials.copies.clear()
        self.assertEqual(b.get('/api/state')[0], 410)
        self.assertIn('가상 학교에서 먼저 써 보기'.encode(), b.get('/')[1])
        self.assertNotIn('campusview_trial', b.cookies)
        self.assertEqual(b.get('/api/state')[0], 200)

    def test_leaving_removes_the_copy(self):
        b = self.browser()
        b.enter('teacher')
        homes = [c['home'] for c in self.server.trials.copies.values()]
        self.assertTrue(all(h.is_dir() for h in homes))
        b.post('/api/trial/leave', {})
        self.assertTrue(any(not h.exists() for h in homes))
        self.assertEqual([k for k in b.cookies if 'trial' in k or 'mode' in k], [])

    def test_starts_are_limited(self):
        b = self.browser()
        demo = self.server.trials.start.__globals__
        self.assertGreaterEqual(demo['STARTS'][0], 60, 'a whole staff room behind one router')
        self.assertGreaterEqual(demo['MAX_COPIES'], 100)
        self.addCleanup(demo.__setitem__, 'STARTS', demo['STARTS'])
        demo['STARTS'] = (12, 900)
        for _ in range(12):
            b.enter('guest', fresh=True)
        self.assertEqual(b.post('/api/trial/enter', {'role': 'guest', 'fresh': True})[0], 429)
        self.assertEqual(b.post('/api/trial/enter', {'role': 'guest'})[0], 200)       # the one that is open goes on

    def test_other_site_cannot_start_or_leave(self):
        conn = http.client.HTTPConnection('127.0.0.1', self.port)
        conn.request('POST', '/api/trial/enter', '{"role":"admin"}', {'Origin': 'http://evil.example', 'Content-Type': 'application/json'})
        self.assertEqual(conn.getresponse().status, 403)


class RealUse(Base):
    def test_1_setup_then_steps_fill_in(self):
        b = self.browser()
        b.enter('teacher')
        b.post('/api/trial/leave', {})
        self.assertEqual(b.post('/api/setup', ADMIN)[0], 200)
        csrf = b.admin_csrf()
        steps = b.get('/api/setup-steps')[1]
        self.assertEqual([k for k, v in steps['done'].items() if v], ['admin'])
        # the timetable before the roster: two people of one name look like one, and the message sends the admin to the roster
        lessons = base64.b64encode((REPO / 'schools/sample/files/timetable.xlsx').read_bytes()).decode()
        status, out = b.post('/api/timetable/import', {'fileName': 'timetable.xlsx', 'file': lessons, 'source': 'NEIS 내보내기'}, csrf)
        self.assertEqual((status, out['draft']['noStaff']), (200, True), out)
        self.assertEqual(out['draft']['version']['label'], 'timetable')
        self.assertIn('명렬을 먼저 올리고', out['draft']['blockers'][0])
        blob = base64.b64encode((REPO / 'schools/sample/files/staff.xlsx').read_bytes()).decode()
        status, out = b.post('/api/staff/admin/import', {'file': blob, 'apply': True}, csrf)
        self.assertEqual((status, out.get('applied')), (200, 22), out)
        draft = b.get('/api/timetable/manage')[1]['draft']                 # the same draft, checked again without a new upload
        self.assertEqual((draft['noStaff'], draft['clashCount']), (False, 0), draft['blockers'])
        steps = b.get('/api/setup-steps')[1]
        self.assertEqual((steps['done']['staff'], steps['facts']['staff']), (True, '교직원 22명'))
        steps = b.post('/api/setup-steps', {'step': 'map', 'later': True}, csrf)[1]
        self.assertTrue(steps['later']['map'])
        # a trial inside the same browser, then back: the real login is still there
        b.enter('teacher')
        self.assertFalse(b.get('/api/session')[1]['authenticated'])
        b.post('/api/trial/leave', {})
        self.assertTrue(b.get('/api/session')[1]['authenticated'])
        self.assertIn(b'lock.js', self.browser().get('/')[1])      # visitors now get the login window

    def test_2_trial_can_be_switched_off(self):
        b = self.browser()
        b.post('/api/login', ADMIN)
        self.assertEqual(self.browser().post('/api/trial/shown', {'shown': False})[0], 401)
        self.assertEqual(b.post('/api/trial/shown', {'shown': False}, b.admin_csrf())[0], 200)
        c = self.browser()
        self.assertFalse(c.get('/api/trial/state')[1]['available'])
        self.assertEqual(c.post('/api/trial/enter', {'role': 'guest'})[0], 403)

    def test_3_blank_is_remembered(self):
        again = self.mod.Store(self.tmp / 'runtime/campus.sqlite3')
        self.assertTrue(again.blank)


class ExistingServer(unittest.TestCase):
    def test_a_database_from_before_keeps_its_school(self):
        tmp = Path(tempfile.mkdtemp(prefix='campusview-trial-old-'))
        self.addCleanup(shutil.rmtree, tmp, True)
        package(tmp)
        (tmp / 'demo').rename(tmp / 'demo-later')
        mod = load('campus_server_trial_old', tmp / 'server/server.py')
        mod.Store(tmp / 'runtime/campus.sqlite3')
        (tmp / 'demo-later').rename(tmp / 'demo')
        store = mod.Store(tmp / 'runtime/campus.sqlite3')
        self.assertFalse(store.blank)
        with store.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM staff').fetchone()[0], 22)


class Speed(Base):
    def test_only_the_trial_skips_waiting_for_the_disk(self):
        """체험 학교를 처음 열 때 기록이 수백 번이라, 느린 디스크에서는 첫 화면이 10초 넘게 걸렸다."""
        def level(store):
            with store.connect() as db:
                return db.execute('PRAGMA synchronous').fetchone()[0]
        self.browser().enter('admin')
        self.assertEqual(level(self.server.store), 2)
        for copy in self.server.trials.copies.values():
            self.assertEqual(level(copy['store']), 0)

    def test_the_school_is_made_before_the_first_visitor(self):
        with tempfile.TemporaryDirectory() as folder:
            made = []
            trials = self.server.trials
            other = type(trials)(Path(folder) / 'demo', trials.package, trials.make_store, trials.ask)
            other.prepared = lambda: made.append(1)
            other.warm(self.server.store)
            self.assertEqual(made, [1])
            other.package = Path(folder)               # 체험 자료가 없는 설치본에서는 아무것도 하지 않는다
            other.warm(self.server.store)
            self.assertEqual(made, [1])


class ExampleFiles(Base):
    def test_files_match_the_seed(self):
        spec = importlib.util.spec_from_file_location('make_sample_files', REPO / 'tools/make_sample_files.py')
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        def inside(blob):                          # 압축한 바이트는 파이썬에 든 zlib마다 달라 내용으로 비교합니다
            with zipfile.ZipFile(io.BytesIO(blob)) as z:
                return {i.filename: z.read(i) for i in z.infolist()}
        for name, blob in tool.files().items():
            self.assertEqual(inside((REPO / 'schools/sample/files' / name).read_bytes()), inside(blob), f'{name}: python tools/make_sample_files.py')

    def test_the_trial_accepts_them(self):
        b = self.browser()
        b.enter('admin')
        csrf = b.admin_csrf()
        file = lambda name: base64.b64encode(b.get('/samples/' + name)[1]).decode()
        self.assertEqual(b.post('/api/staff/admin/import', {'file': file('staff.xlsx'), 'apply': True}, csrf)[0], 200)
        status, out = b.post('/api/timetable/import', {'file': file('timetable.xlsx'), 'fileName': 't.xlsx', 'source': 'NEIS 내보내기'}, csrf)
        self.assertEqual(status, 200, out)
        status, out = b.post('/api/maker/upload', {'file': file('hours.xlsx')}, csrf)
        self.assertEqual((status, out.get('errors')), (200, []), out)
        self.assertEqual(b.get('/samples/../server.py')[0], 404)


class Page(unittest.TestCase):
    def test_browser_history_is_not_app_js_history(self):
        # app.js keeps a variable named history; a bare history.replaceState would stop role changes and leaving
        for name in ('trial.js', 'setup.js', 'ui.js'):
            text = (REPO / 'app/web' / name).read_text(encoding='utf-8')
            self.assertNotRegex(text, r'(?<![.\w])history\.(replaceState|pushState|back)', name)


if __name__ == '__main__':
    unittest.main()
