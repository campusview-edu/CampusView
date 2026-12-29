"""학교 초기화(reset.py): 「지도만 새로 만들기」와 「전체 처음부터」.

The school is the filled trial school (fictional sample only) copied into a temporary real server, with a row in every
table and two attached files, so that each table's fate is checked."""
import http.client
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from test_staff import REPO, Client, load
from test_trial import Whole, package

ADMIN = {'username': 'demo-admin', 'password': 'sample-admin-password'}
JSON_COLUMNS = {'payload': '{}', 'answer': '{}', 'spec': '{}', 'rules': '{}', 'names': '{}', 'layouts': '[]', 'notes': '[]', 'hours': None,
                'changes': '[]', 'lines': '{"before": [], "after": []}', 'info': '{}', 'place': '{}', 'body': '{}'}
MAP_GONE = ('history', 'seats', 'furniture', 'plan_drafts')
FILE = b'%PDF-1.4 fictional certificate'
_SHARED = {}


def shared():
    """One filled school for every test; each test starts its own server on a copy of it."""
    if not _SHARED:
        tmp = Path(tempfile.mkdtemp(prefix='campusview-reset-seed-'))
        package(tmp)
        mod = load('campus_server_reset_seed', tmp / 'server/server.py')
        mod.HASH_ROUNDS = mod.staff.HASH_ROUNDS = 1000
        server = mod.make_server('127.0.0.1', 0, tmp / 'runtime/campus.sqlite3')
        _, folder, _ = server.trials.prepared()
        shutil.copytree(folder, tmp / 'filled')
        server.server_close()
        _SHARED['tmp'] = tmp
    return _SHARED['tmp']


def tearDownModule():
    if _SHARED:
        shutil.rmtree(_SHARED['tmp'], ignore_errors=True)


class Base(unittest.TestCase):
    def setUp(self):
        seed = shared()
        self.tmp = Path(tempfile.mkdtemp(prefix='campusview-reset-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        package(self.tmp)
        (self.tmp / 'runtime').mkdir()
        self.db_path = self.tmp / 'runtime/campus.sqlite3'
        for name in ('campus.sqlite3', 'campus.key'):
            shutil.copy(seed / 'filled' / name, self.tmp / 'runtime' / name)
        self.start()
        self.addCleanup(self.stop)
        salt = '11' * 16
        self.sql('UPDATE admins SET salt=?, hash=?', salt, self.mod.password_hash(ADMIN['password'], salt))

    def start(self):
        self.mod = load(f'campus_server_reset_{id(self)}', self.tmp / 'server/server.py')
        self.mod.HASH_ROUNDS = self.mod.staff.HASH_ROUNDS = 1000
        self.server = self.mod.make_server('127.0.0.1', 0, self.db_path)
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.running = True

    def stop(self):
        if self.running:
            self.server.shutdown()
            self.server.server_close()
            self.running = False

    # ---------------------------------------------------------- helpers
    def db(self):
        db = sqlite3.connect(self.db_path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def sql(self, text, *args):
        db = self.db()
        try:
            with db:
                return [dict(r) for r in db.execute(text, args)]
        finally:
            db.close()

    def tables(self):
        return [r['name'] for r in self.sql("SELECT name FROM sqlite_master WHERE type='table'")]

    def dump(self, *skip):
        return {t: sorted(repr(tuple(r.values())) for r in self.sql(f'SELECT * FROM {t}')) for t in self.tables() if t not in skip}

    def state(self):
        row = self.sql('SELECT revision, payload FROM state WHERE id=1')[0]
        return row['revision'], json.loads(row['payload'])

    def settings(self):
        return {r['key']: r['value'] for r in self.sql('SELECT * FROM settings')}

    def admin(self):
        c = Client(self.port)
        status, out = c.post('/api/login', ADMIN)
        self.assertEqual(status, 200, out)
        c.csrf = out['csrfToken']
        return c

    def run_reset(self, c, stage, password=ADMIN['password'], phrase=None, **more):
        phrase = self.mod.reset.PHRASES[stage] if phrase is None else phrase
        status, out = c.post('/api/reset/run', {'stage': stage, 'password': password, 'phrase': phrase}, **more)
        if status == 200:
            c.csrf = out['csrfToken']
            self.reload(c)
        return status, out

    def screen(self):
        """What a page loaded now sends with everything it saves (the meta of index.html, sync.js)."""
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=60)
        conn.request('GET', '/', headers={'Cookie': 'campusview_guest=1'})
        html = conn.getresponse().read().decode()
        conn.close()
        found = re.search(r'<meta name="campus-epoch" content="([0-9a-f]*)">', html)
        return found[1] if found else ''

    def reload(self, c):
        c.extra = {'X-Campus-Epoch': self.screen()}

    def teacher(self, nth=0):
        c = Client(self.port)
        db = self.db()
        with db:
            sid = db.execute('SELECT id FROM staff ORDER BY id').fetchall()[nth]['id']
            token, csrf = self.mod.staff.issue_session(db, sid)
        db.close()
        c.cookies[self.mod.staff.COOKIE], c.csrf = token, csrf
        return c

    def fill_every_table(self):
        """A row in each table that the filled school leaves empty, and two real attached files."""
        db = self.db()
        with db:
            for table in self.tables():
                if table in ('state', 'settings', 'sqlite_sequence', 'reset_trash', 'sessions', 'admins') or db.execute(f'SELECT 1 FROM {table}').fetchone():
                    continue
                columns = db.execute(f'PRAGMA table_info({table})').fetchall()
                values = [1 if 'INT' in c['type'] or c['type'] == 'REAL' else b'x' if c['type'] == 'BLOB' else
                          JSON_COLUMNS.get(c['name'], '2999-01-01') for c in columns]
                db.execute(f'INSERT INTO {table} VALUES({",".join("?" * len(values))})', values)
            for table in ('assets', 'printers'):
                row = db.execute(f'SELECT id, payload FROM {table}').fetchone()
                item = {**json.loads(row['payload']), 'b': 'main', 'f': 2, 'room': '과학실', 'roomId': 'r1', 'x': 10, 'y': 10}
                db.execute(f'UPDATE {table} SET payload=? WHERE id=?', (json.dumps(item), row['id']))
            db.execute('DELETE FROM tr_files')
            db.execute('DELETE FROM cl_files')
            db.execute('DELETE FROM cl_trash')
            self.add_file(db, 'tr_files', 'a' * 16, '연수/가상교사', 'cert.pdf')
            self.add_file(db, 'cl_files', 'b' * 16, 'item1', 'answer.pdf')
        db.close()
        self.files = [self.tmp / 'runtime/training/연수/가상교사/cert.pdf', self.tmp / 'runtime/collect/item1/answer.pdf']
        for f in self.files:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(FILE)

    @staticmethod
    def add_file(db, table, fid, folder, filename):
        columns = db.execute(f'PRAGMA table_info({table})').fetchall()
        given = {'id': fid, 'folder': folder, 'filename': filename, 'size': len(FILE), 'root': ''}
        values = [given[c['name']] if c['name'] in given else 1 if 'INT' in c['type'] else '2999-01-01' for c in columns]
        db.execute(f'INSERT INTO {table} VALUES({",".join("?" * len(values))})', values)

    def assert_nothing_deleted(self, before):
        after = self.dump('sessions')
        self.assertEqual({t: v for t, v in after.items() if t != 'staff_access_log'}, {t: v for t, v in before.items() if t != 'staff_access_log'})
        for f in self.files:
            self.assertEqual(f.read_bytes(), FILE)

    def manual_backups(self):
        return [b for b in self.mod.backups.listing(self.tmp / 'backups') if not b['auto']]

    def restore_with_the_tool(self):
        """What the result screen tells the administrator to do: stop the server, run 05-Restore.cmd (tools/restore.py)."""
        self.stop()
        shutil.copytree(REPO / 'app/tools', self.tmp / 'tools')
        done = subprocess.run([sys.executable, '-X', 'utf8', '-B', str(self.tmp / 'tools/restore.py')], input='1\n예\n',
                              capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


class Classification(Base):
    def test_every_table_is_classified(self):
        reset = self.mod.reset
        have = set(self.tables())
        self.assertEqual(have - set(reset.TABLES), set(), 'a new table: decide in reset.TABLES what a reset does with it')
        self.assertEqual(set(reset.TABLES) - have - {'sqlite_sequence'}, set(), 'reset.TABLES names a table that is gone')
        source = ''.join(f.read_text(encoding='utf-8') for f in (REPO / 'app/server').glob('*.py'))
        made = set(re.findall(r'CREATE TABLE IF NOT EXISTS (\w+)\(', source))
        self.assertEqual(made - set(reset.TABLES), set())

    def test_every_settings_key_is_classified(self):
        """Read from the source: literal keys, and the constants handed to the helpers that read and write settings."""
        keys, files = set(), list((REPO / 'app/server').glob('*.py'))
        for f in files:
            if f.name == 'reset.py':
                continue
            text = f.read_text(encoding='utf-8')
            keys |= set(re.findall(r"settings (?:VALUES\(|WHERE key=)'(\w+)'", text))
            names = set(re.findall(r"settings (?:VALUES\(\?,\?\)|WHERE key=\?)'\s*,\s*\((\w+),", text))
            names |= set(re.findall(r"settings VALUES\(\?,\?\)\",\s*\((\w+),", text))
            names |= set(re.findall(r"\b(?:_get|_put|_load|_save|_seal|_sealed|_setting|alerts\._setting|alerts\._put)\((?:db, )(?:box, )?([A-Z][A-Z0-9_]+)\b", text))
            names |= set(re.findall(r"WHERE key IN \(\?,\?\)', \((\w+), (\w+)\)", text) and [n for p in re.findall(r"WHERE key IN \(\?,\?\)', \((\w+), (\w+)\)", text) for n in p])
            for name in names:
                if name.isupper() or '_' in name and name.upper() == name:
                    m = re.search(rf"^(?:\w+, )*{name}(?:, \w+)* *=", text, re.M)
                    if not m:
                        continue
                    line = text[m.start():text.index('\n', m.start())].split('#')[0]
                    left, right = line.split('=', 1)
                    values = re.findall(r"'(\w+)'", right)
                    position = [x.strip() for x in left.split(',')].index(name)
                    keys.add(values[position])
        reset = self.mod.reset
        for known in ('faultSync', 'faultTechs', 'faultOptions'):
            self.assertIn(known, keys)
        self.assertIn('neisKey', keys)
        self.assertGreater(len(keys), 35, sorted(keys))
        self.assertEqual(keys - set(reset.KEPT_SETTINGS) - set(reset.SCHOOL_SETTINGS), set(),
                         'a new settings key: put it in reset.KEPT_SETTINGS or reset.SCHOOL_SETTINGS')
        self.assertEqual(set(reset.KEPT_SETTINGS) & set(reset.SCHOOL_SETTINGS), set())

    def test_every_folder_beside_the_database_is_classified(self):
        found = set()
        for f in (REPO / 'app/server').glob('*.py'):
            text = f.read_text(encoding='utf-8')
            found |= set(re.findall(r"(?:path|db_path)\)?\.parent(?:\.resolve\(\))? / '([\w-]+)'", text))
            found |= set(re.findall(r"default_root\.with_name\('(\w+)'\)", text))
        self.assertIn('training', found)
        self.assertIn('collect', found)
        self.assertEqual(found - set(self.mod.reset.FOLDERS), set(), 'a new folder under runtime/: add it to reset.FOLDERS')

    def test_an_unclassified_table_or_key_stops_the_reset(self):
        self.fill_every_table()
        c = self.admin()
        for make, undo, name in (('CREATE TABLE brand_new(x)', 'DROP TABLE brand_new', 'brand_new'),
                                 ("INSERT INTO settings VALUES('brandNewKey','1')", "DELETE FROM settings WHERE key='brandNewKey'", 'brandNewKey')):
            self.sql(make)
            before = self.dump('sessions')
            for stage in ('map', 'all'):
                status, out = self.run_reset(c, stage)
                self.assertEqual(status, 409, out)
                self.assertIn(name, out['error'])
            self.assert_nothing_deleted(before)
            self.sql(undo)


class MapOnly(Base):
    def setUp(self):
        super().setUp()
        self.fill_every_table()

    def test_map_goes_and_the_rest_stays(self):
        c = self.admin()
        status, view = c.get('/api/reset')
        self.assertEqual(status, 200, view)
        counts = {r['label']: r['count'] for r in view['map']['delete']}
        self.assertGreater(counts['실'], 0)
        self.assertGreater(counts['CCTV'], 0)
        revision, _ = self.state()
        before = self.dump('sessions')
        status, out = self.run_reset(c, 'map')
        self.assertEqual(status, 200, out)
        self.assertEqual(out['warnings'], [])

        new_revision, payload = self.state()
        self.assertEqual(new_revision, revision + 1)
        self.assertTrue(c.get('/api/state')[1]['emptied'], 'the screen must not draw school.js rooms on the new map')
        self.assertEqual((payload['cameras'], payload['interiors'], payload['structure']['connections'], payload['structure']['facilities']), ([], {}, [], []))
        self.assertEqual([b['id'] for b in payload['structure']['buildings']], ['main'])
        after = self.dump('sessions')
        for table in MAP_GONE:
            self.assertEqual(after[table], [], table)
        for table in set(before) - set(MAP_GONE) - {'state', 'settings', 'assets', 'printers', 'pc_devices', 'asset_history', 'sqlite_sequence'}:
            self.assertEqual(after[table], before[table], table)
        for table in ('assets', 'printers'):
            items = [json.loads(r['payload']) for r in self.sql(f'SELECT payload FROM {table}')]
            self.assertEqual(len(items), len(before[table]))
            for item in items:
                self.assertEqual((item.get('b', ''), item.get('f'), item.get('x'), item.get('y'), item.get('roomId', '')), ('', None, None, None, ''))
            self.assertIn('과학실', [i.get('room') for i in items], 'what people wrote stays')
        self.assertIn('main', ''.join(r['changes'] for r in self.sql('SELECT changes FROM asset_history')), 'the old place is in the history')
        for f in self.files:
            self.assertEqual(f.read_bytes(), FILE)
        old, new = before['settings'], after['settings']
        added = ("'mapResetRevision'", "'screenEpoch'")
        self.assertEqual({r for r in old if "'setupSteps'" not in r}, {r for r in new if "'setupSteps'" not in r and not any(k in r for k in added)})

        # What still refers to the old map opens without errors.
        for path in ('/api/state', '/api/faults/data', '/api/loans/data', '/api/bookings/data', '/api/devices/assets', '/api/devices/printers',
                     '/api/devices/seats', '/api/devices/pcs', '/api/staff/data', '/api/timetable/current', '/api/setup-steps', '/api/home', '/api/reset'):
            status, data = c.get(path)
            self.assertLess(status, 500, (path, data))
            self.assertNotEqual(status, 401, path)
        steps = c.get('/api/setup-steps')[1]
        self.assertFalse(steps['done']['map'], 'an emptied map is not a drawn one')
        self.assertTrue(steps['done']['staff'])

    def test_the_shipped_map_is_not_the_one_to_go_back_to(self):
        """「최초 구조로 복원」 takes what /api/state calls defaultStructure."""
        c = self.admin()
        self.sql("INSERT OR REPLACE INTO settings VALUES('schoolBase','package')")
        self.stop()
        self.start()
        c = self.admin()
        self.assertNotEqual(c.get('/api/state')[1]['defaultStructure'], self.mod.MINIMAL_STRUCTURE, 'the shipped map, before')
        self.assertEqual(self.run_reset(c, 'map')[0], 200)
        self.assertEqual(c.get('/api/state')[1]['defaultStructure'], self.mod.MINIMAL_STRUCTURE)

    def test_the_screen_stops_drawing_the_packages_rooms(self):
        self.assertFalse(self.admin().get('/api/state')[1]['emptied'])
        source = (REPO / 'app/web/app.js').read_text(encoding='utf-8')
        self.assertIn('const ROOMS={...SCHOOL.rooms};', source)
        self.assertIn('if(!s.emptied)Object.assign(ROOMS,SCHOOL.rooms)', source)

    def test_old_windows_cannot_bring_the_map_back_and_a_building_can_be_added(self):
        c, other = self.admin(), self.admin()
        status, held = c.get('/api/state')
        old = {k: held[k] for k in ('schema', 'cameras', 'structure', 'interiors')}
        old_csrf = c.csrf
        self.assertEqual(self.run_reset(c, 'map')[0], 200)
        # Another window of another login, and another tab of this browser holding the old token.
        status, out = other.call('PUT', '/api/state', old)
        self.assertEqual((status, out['reload']), (409, True))
        self.reload(other)
        status, _ = other.call('PUT', '/api/state', old)
        self.assertEqual(status, 401)
        status, _ = c.call('PUT', '/api/state', old, csrf=old_csrf)
        self.assertEqual(status, 403)
        # The same revision number it held, even with a fresh token: a newer map is there.
        self.assertEqual(self.put_state(c, old, held['revision']), 409)
        status, now = c.get('/api/state')
        structure = now['structure']
        structure['buildings'].append({'id': 'annex', 'name': '별관', 'x': 5, 'y': 5, 'w': 20, 'd': 10, 'fs': [1, 2]})
        self.assertEqual(self.put_state(c, {'schema': now['schema'], 'cameras': [], 'structure': structure, 'interiors': {}}, now['revision']), 200)
        self.assertEqual(len(self.state()[1]['structure']['buildings']), 2)
        self.assertTrue(c.get('/api/setup-steps')[1]['done']['map'])

    def put_state(self, c, state, revision):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=60)
        conn.request('PUT', '/api/state', json.dumps(state), {
            'Cookie': '; '.join(f'{k}={v}' for k, v in c.cookies.items()), 'Content-Type': 'application/json',
            'Origin': f'http://127.0.0.1:{self.port}', 'X-CSRF-Token': c.csrf, 'If-Match': str(revision), **c.extra})
        status = conn.getresponse().status
        conn.close()
        return status

    def test_the_backup_brings_the_map_back(self):
        c = self.admin()
        before = self.dump('sessions', 'staff_access_log')
        self.assertEqual(self.run_reset(c, 'map')[0], 200)
        self.restore_with_the_tool()
        self.assertEqual(self.dump('sessions', 'staff_access_log'), before)


class BackupFolder(unittest.TestCase):
    @unittest.skipUnless(sys.platform == 'win32', '8.3 names are a Windows thing')
    def test_a_short_path_leads_to_the_same_folder(self):
        """The server, started with --db written short (RUNNER~1), and 05-Restore.cmd must look in one place."""
        import ctypes
        root = Path(tempfile.mkdtemp(prefix='campusview a long folder name ')).resolve()
        self.addCleanup(shutil.rmtree, root, True)
        (root / 'runtime').mkdir()
        (root / 'runtime/campus.sqlite3').write_bytes(b'x')
        short = ctypes.create_unicode_buffer(600)
        ctypes.windll.kernel32.GetShortPathNameW(str(root), short, 600)
        if short.value == str(root):
            self.skipTest('this disk makes no 8.3 names')
        backups = load('campus_backups_short', REPO / 'app/server/backups.py')
        db = Path(short.value) / 'runtime/campus.sqlite3'
        self.assertEqual(backups.folder_for(db, root), root / 'backups')
        self.assertEqual(backups.folder_for(root / 'runtime/campus.sqlite3', Path(short.value)).resolve(), root / 'backups')


class NothingComesBack(Base):
    def setUp(self):
        super().setUp()
        self.fill_every_table()

    def pause_inside_the_reset(self):
        """The reset stops just before its commit until the returned event is set."""
        inside, go, real = threading.Event(), threading.Event(), self.mod.reset._empty_map
        def waiting(db, by):
            real(db, by)
            inside.set()
            go.wait(8)
        self.mod.reset._empty_map = waiting
        self.addCleanup(setattr, self.mod.reset, '_empty_map', real)
        return inside, go

    def in_thread(self, call, *args, **kwargs):
        out = []
        t = threading.Thread(target=lambda: out.append(call(*args, **kwargs)), daemon=True)
        t.start()
        return t, out

    def test_a_screen_opened_before_cannot_save(self):
        """Another tab of the same browser gets the new cookie and, from /api/session, the new token."""
        tab = self.admin()
        self.reload(tab)                                        # the page was opened now
        other = Client(self.port)
        other.cookies, other.csrf, other.extra = tab.cookies, tab.csrf, dict(tab.extra)     # one cookie jar, two tabs
        self.assertEqual(self.run_reset(other, 'map')[0], 200)
        tab.csrf = tab.get('/api/session')[1]['csrfToken']
        room = 'main|2|r1'
        writes = (('/api/devices/seats', {'room': room, 'seats': [{'id': 'a1', 'name': '옛 자리', 'x': 1, 'y': 1, 'w': 5, 'd': 5}]}),
                  ('/api/devices/furniture', {'room': room, 'items': []}),
                  ('/api/devices/assets', {'kind': '데스크톱', 'name': '옛 화면의 기기', 'qty': 1, 'status': '사용'}),
                  ('/api/staff/admin/save', {'kind': 'staff', 'item': {'id': 'OLD1', 'name': '옛 교직원', 'dept': '교무부'}}),
                  ('/api/login-screen', {'show': False}))
        before = self.dump('sessions', 'staff_access_log')
        for path, body in writes:
            status, out = tab.post(path, body)
            self.assertEqual((status, out.get('reload')), (409, True), (path, out))
        self.assertEqual(self.dump('sessions', 'staff_access_log'), before)
        self.reload(tab)
        self.assertEqual(tab.post(*writes[0])[0], 200, 'after reloading')
        self.assertIn("'X-Campus-Epoch':epoch", (REPO / 'app/web/sync.js').read_text(encoding='utf-8'))

    def test_the_sign_in_window_still_works_afterwards(self):
        """lock.html carries no mark of a screen; neither does a sign-in from it."""
        self.assertEqual(self.run_reset(self.admin(), 'map')[0], 200)
        for path, body in (('/api/staff/login', {'id': 'nobody', 'password': 'wrong-password-123'}), ('/api/login', ADMIN),
                           ('/api/view-login', {'password': 'x'})):
            status, out = Client(self.port).post(path, body)
            self.assertNotEqual(status, 409, (path, out))
        called = re.findall(r"post\('(/api/[a-z/-]+)'", (REPO / 'app/web/lock.js').read_text(encoding='utf-8'))
        self.assertEqual(set(called) - set(self.mod.reset.UNGATED) - set(self.mod.reset.NO_EPOCH), set())

    def test_saves_waiting_behind_a_reset_are_not_written(self):
        """They were let in before the commit; the web and the tray alike."""
        admin, other, teacher = self.admin(), self.admin(), self.teacher()
        for c in (admin, other, teacher):
            self.reload(c)
        status, code = teacher.post('/api/reminders/code', {})
        self.assertEqual(status, 200, code)

        def agent(path, body, token=None):
            c = Client(self.port)
            c.extra = {'Authorization': 'Bearer ' + token} if token else {}
            return c.post(path, body)
        token = agent('/api/agent/connect', {'code': code['code'], 'name': '교무실 PC'})[1]['token']
        inside, go = self.pause_inside_the_reset()
        resetting, done = self.in_thread(self.run_reset, admin, 'map')
        self.assertTrue(inside.wait(20))
        info = {'name': 'T-ROOM-01', 'maker': 'SampleCo', 'model': 'Desk', 'serial': 'SN-WAIT', 'os': 'Windows 11'}
        waiting = [self.in_thread(other.post, '/api/devices/seats',
                                  {'room': 'main|2|r1', 'seats': [{'id': 'a1', 'name': '기다린 자리', 'x': 1, 'y': 1, 'w': 5, 'd': 5}]}),
                   self.in_thread(teacher.post, '/api/home', {'home': {'order': [], 'hidden': [], 'links': []}}),
                   self.in_thread(agent, '/api/agent/pc', {'info': info, 'mgmtNo': '기다림-1', 'place': {'b': 'main', 'f': 2, 'room': '2층'}}, token)]
        time.sleep(1.5)
        before_release = self.sql("SELECT * FROM pc_devices WHERE mgmt_no='기다림-1'")
        go.set()
        resetting.join(30)
        self.assertEqual(done[0][0], 200, done)
        for t, out in waiting:
            t.join(30)
            self.assertEqual(out[0][0], 409, out)
        self.assertEqual(before_release, [])
        self.assertEqual(self.sql('SELECT * FROM seats'), [])
        self.assertNotIn('"order": []', ''.join(str(r) for r in self.sql('SELECT * FROM hm_prefs')))
        self.assertEqual(self.sql("SELECT * FROM pc_devices WHERE mgmt_no='기다림-1'"), [])
        self.assertEqual(agent('/api/agent/pc', {'info': info}, token)[0], 200, 'the tray itself goes on')

    def test_not_while_a_plan_is_read(self):
        c = self.admin()
        before = self.dump('sessions')
        self.mod.plans.LOCK.acquire()
        try:
            status, out = self.run_reset(c, 'map')
        finally:
            self.mod.plans.LOCK.release()
        self.assertEqual(status, 409, out)
        self.assertIn('도면', out['error'])
        self.assert_nothing_deleted(before)
        self.assertEqual(self.run_reset(c, 'map')[0], 200)

    def signed_away_while_waiting(self, act):
        c = self.admin()
        second = Client(self.port)
        second.cookies, second.csrf = dict(c.cookies), c.csrf
        before = self.dump('sessions', 'admins')
        self.mod.faults._busy.acquire()
        try:
            resetting, done = self.in_thread(self.run_reset, c, 'all')
            time.sleep(1.5)                                     # past the password, waiting
            self.assertEqual(done, [])
            act(second)
        finally:
            self.mod.faults._busy.release()
        resetting.join(30)
        self.assertEqual(done[0][0], 409, done)
        after = self.dump('sessions', 'admins')
        self.assertEqual({t: v for t, v in after.items() if t != 'staff_access_log'}, {t: v for t, v in before.items() if t != 'staff_access_log'})

    def test_signing_out_while_it_waits_stops_it(self):
        self.signed_away_while_waiting(lambda c: self.assertEqual(c.post('/api/logout', {})[0], 200))

    def test_a_new_password_while_it_waits_stops_it(self):
        self.signed_away_while_waiting(lambda c: self.assertEqual(
            c.post('/api/password', {'currentPassword': ADMIN['password'], 'newPassword': 'another-password-123'})[0], 200))

    def test_what_was_deleted_cannot_be_read_from_the_files(self):
        mark, older = 'ZZ-PERSON-7f3a', 'ZZ-EARLIER-91bc'
        db = self.db()
        with db:
            db.execute("UPDATE assets SET payload=json_set(payload, '$.owner', ?)", (mark,))
            db.execute("INSERT OR REPLACE INTO history VALUES(9999,'x','x',?)", (older * 500,))
        db.execute('PRAGMA secure_delete=OFF')
        with db:
            db.execute('DELETE FROM history WHERE revision=9999')        # left in a free page by an ordinary delete
        db.execute('SELECT COUNT(*) FROM state').fetchall()              # stays open: the -wal stays too
        self.addCleanup(db.close)

        def on_disk(text):
            return [p.name for p in (self.db_path, Path(str(self.db_path) + '-wal')) if p.exists() and text.encode() in p.read_bytes()]
        self.assertTrue(on_disk(mark) and on_disk(older))
        status, out = self.run_reset(self.admin(), 'all')
        self.assertEqual((status, out['warnings']), (200, []), out)
        self.assertEqual((on_disk(mark), on_disk(older)), ([], []))

    def test_files_without_a_record(self):
        runtime, own = self.tmp / 'runtime', self.tmp / 'school-share'
        stray = {runtime / 'training/가상교사2/옛.pdf': b'%PDF- orphan one', runtime / f'collect/{"c" * 16}/{"d" * 16}.hwp': b'orphan two',
                 runtime / f'training/.{"e" * 16}.tmp': b'half'}
        kept = {runtime / 'training/메모.txt': b'not ours', runtime / 'training/가/나/깊은.pdf': b'not ours either',
                own / '학교문서.pdf': b'the school share', own / '가상교사/다른.pdf': b'the school share'}
        for path, body in {**stray, **kept}.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
        (runtime / 'training/빈교사').mkdir()
        self.sql("INSERT OR REPLACE INTO settings VALUES('trainingFolder', ?)", json.dumps(str(own)))
        status, out = self.run_reset(self.admin(), 'all')
        self.assertEqual(status, 200, out)
        warnings = ' '.join(out['warnings'])
        for path in stray:
            self.assertFalse(path.exists(), path)
        for path, body in kept.items():
            self.assertEqual(path.read_bytes(), body, path)
        for name in ('training/가상교사2', 'training/빈교사', f'collect/{"c" * 16}', 'training/연수'):
            self.assertFalse((runtime / name).is_dir() and not any((runtime / name).iterdir()), name)
        self.assertFalse((runtime / 'training/빈교사').exists())
        copies = self.tmp / 'backups/orphans' / Path(out['backup']['name']).stem
        self.assertIn(str(copies.resolve()), warnings)
        self.assertIn(str(own), warnings)
        self.assertIn(str((runtime / 'training').resolve()), warnings)
        self.restore_with_the_tool()
        for path, body in stray.items():
            self.assertEqual(path.read_bytes(), body, path)


class Everything(Base):
    def setUp(self):
        super().setUp()
        self.fill_every_table()

    def test_school_data_goes_and_the_server_stays(self):
        self.sql("INSERT OR REPLACE INTO settings VALUES('serverNames', ?)", '["campus.home.arpa"]')
        c = self.admin()
        teacher = Client(self.port)
        db = self.db()
        with db:
            sid = db.execute('SELECT id FROM staff').fetchone()['id']
            token, _ = self.mod.staff.issue_session(db, sid)
        db.close()
        teacher.cookies[self.mod.staff.COOKIE] = token
        kept_settings = {k: v for k, v in self.settings().items() if k in self.mod.reset.KEPT_SETTINGS and k != 'schoolBase'}
        key = (self.tmp / 'runtime/campus.key').read_bytes()
        admins = self.sql('SELECT * FROM admins')
        revision, _ = self.state()
        status, view = c.get('/api/reset')
        self.assertGreater({r['label']: r['count'] for r in view['all']['delete']}['교직원(개인 로그인 포함)'], 0)

        status, out = self.run_reset(c, 'all')
        self.assertEqual(status, 200, out)
        self.assertEqual(out['warnings'], [])
        self.assertEqual(out['backup']['files'], 2)
        self.assertIn('05-Restore.cmd', ' '.join(out['restore']['steps']))
        self.check_fresh(revision)
        self.assertEqual({k: v for k, v in self.settings().items() if k in kept_settings}, kept_settings)
        self.assertEqual(self.sql('SELECT * FROM admins'), admins)
        self.assertEqual((self.tmp / 'runtime/campus.key').read_bytes(), key)
        for f in self.files:
            self.assertFalse(f.exists(), f)
        self.assertTrue((self.tmp / 'runtime/training').is_dir())
        self.assertEqual(self.sql('SELECT * FROM reset_trash'), [])

        # This login goes on; the teacher's does not; the school's own files are no longer served.
        self.assertEqual(c.get('/api/session')[1]['authenticated'], True)
        self.assertIsNone(teacher.get('/api/staff/data')[1].get('me'))
        self.assertIn(b'"blank":true', c.get('/school.js')[1])
        self.assertIn(b'CAMPUS_SEED = []', c.get('/data.js')[1])
        steps = c.get('/api/setup-steps')[1]
        self.assertEqual([k for k in ('brand', 'map', 'staff', 'password', 'classes', 'timetable', 'devices', 'grants') if steps['done'][k]], [])
        for path in ('/api/state', '/api/staff/data', '/api/faults/data', '/api/loans/data', '/api/bookings/data', '/api/timetable/current', '/api/home',
                     '/api/devices/assets', '/api/reset'):
            self.assertLess(c.get(path)[0], 500, path)
        # A new school can be entered at once, and a restart does not bring the sample school back.
        self.assertEqual(c.post('/api/staff/admin/save', {'kind': 'staff', 'item': {'id': 'N001', 'name': '새 선생님', 'dept': '교무부'}})[0], 200)
        self.sql("DELETE FROM staff WHERE id='N001'")
        self.stop()
        self.start()
        self.check_fresh(revision)
        self.assertTrue(self.server.store.blank)

    def check_fresh(self, revision):
        new_revision, payload = self.state()
        self.assertEqual(new_revision, revision + 1)
        self.assertEqual((payload['cameras'], payload['interiors'], len(payload['structure']['buildings'])), ([], {}, 1))
        for table, (_, action) in self.mod.reset.TABLES.items():
            if action == 'delete' and table not in ('staff_records', 'staff_change_log', 'staff_access_log'):
                self.assertEqual(self.sql(f'SELECT * FROM {table}'), [], table)
        self.assertEqual({r['kind'] for r in self.sql('SELECT kind FROM staff_records')}, {'onboarding'}, 'the usual first-week list only')
        keys = self.settings()
        self.assertEqual(set(keys) & set(self.mod.reset.SCHOOL_SETTINGS) - {'staffSeeded', 'timetableSeeded', 'handover', 'mapResetRevision'}, set())
        self.assertEqual(keys['schoolBase'], 'blank')

    def test_the_backup_brings_the_school_and_its_files_back(self):
        c = self.admin()
        before = self.dump('sessions', 'staff_access_log')
        self.assertEqual(self.run_reset(c, 'all')[0], 200)
        self.restore_with_the_tool()
        self.assertEqual(self.dump('sessions', 'staff_access_log'), before)
        for f in self.files:
            self.assertEqual(f.read_bytes(), FILE, f)
        self.start()
        self.assertGreater(len(self.admin().get('/api/staff/data')[1]['staff']), 1)

    def test_a_file_the_backup_does_not_hold_is_left(self):
        # A file that changed on disk after its first backup copy is somebody's: not deleted.
        self.mod.backups.make(self.db_path, self.tmp / 'backups')
        self.files[0].write_bytes(FILE + b' edited by hand')
        status, out = self.run_reset(self.admin(), 'all')
        self.assertEqual(status, 200, out)
        self.assertTrue(self.files[0].exists())
        self.assertFalse(self.files[1].exists())
        self.assertIn('1개', ' '.join(out['warnings']))

    def test_a_file_that_is_open_is_deleted_at_the_next_start(self):
        unlink = Path.unlink
        def locked(path, *a, **k):
            if path.name == 'cert.pdf':
                raise PermissionError('open')
            return unlink(path, *a, **k)
        Path.unlink = locked
        try:
            status, out = self.run_reset(self.admin(), 'all')
        finally:
            Path.unlink = unlink
        self.assertEqual(status, 200, out)
        self.assertTrue(out['warnings'] and self.files[0].exists())
        self.stop()
        self.start()
        self.assertFalse(self.files[0].exists())


class Refusals(Base):
    def setUp(self):
        super().setUp()
        self.fill_every_table()

    def test_backup_failure_deletes_nothing(self):
        c = self.admin()
        before = self.dump('sessions')
        spare, self.mod.backups.SPARE = self.mod.backups.SPARE, 1 << 62
        try:
            status, out = c.post('/api/reset/backup', {})
            self.assertEqual(status, 409, out)
            for stage in ('map', 'all'):
                status, out = self.run_reset(c, stage)
                self.assertEqual(status, 409, out)
                self.assertIn('백업', out['error'])
        finally:
            self.mod.backups.SPARE = spare
        self.assert_nothing_deleted(before)
        self.assertEqual(self.manual_backups(), [])
        status, out = c.post('/api/reset/backup', {})
        self.assertEqual((status, out['files']), (200, 2), out)

    def test_wrong_password_or_phrase_deletes_nothing(self):
        c = self.admin()
        before = self.dump('sessions')
        for stage in ('map', 'all'):
            self.assertEqual(self.run_reset(c, stage, password='wrong-password-123')[0], 403)
            for phrase in ('', '초기화', self.mod.reset.PHRASES['all' if stage == 'map' else 'map']):
                self.assertEqual(self.run_reset(c, stage, phrase=phrase)[0], 400, phrase)
        self.assertEqual(c.post('/api/reset/run', {'stage': 'all'})[0], 400)
        self.assertEqual(c.post('/api/reset/run', {'stage': 'half', 'password': 'x', 'phrase': 'x'})[0], 400)
        for _ in range(12):
            status, _out = self.run_reset(c, 'all', password='wrong-password-123')
        self.assertEqual(status, 429)
        self.assertEqual(self.run_reset(c, 'all')[0], 429, 'even the right one has to wait')
        self.assert_nothing_deleted(before)
        self.assertEqual(self.manual_backups(), [])

    def test_only_the_administrator_with_the_token(self):
        before = self.dump('sessions')
        anyone = Client(self.port)
        self.assertEqual(anyone.get('/api/reset')[0], 401)
        for path in ('/api/reset/run', '/api/reset/backup'):
            self.assertEqual(anyone.post(path, {'stage': 'all', 'password': ADMIN['password'], 'phrase': '전체 처음부터'})[0], 401)
        # A teacher holding every delegated permission is still not the administrator.
        teacher = Client(self.port)
        db = self.db()
        with db:
            sid = db.execute('SELECT id FROM staff').fetchone()['id']
            db.execute("INSERT OR REPLACE INTO settings VALUES('grants', ?)",
                       (json.dumps({cap: [{'type': 'person', 'who': sid}] for cap in self.mod.grants.CAPS}),))
            token, csrf = self.mod.staff.issue_session(db, sid)
        db.close()
        teacher.cookies[self.mod.staff.COOKIE], teacher.csrf = token, csrf
        before = self.dump('sessions')
        self.assertEqual(teacher.get('/api/reset')[0], 401)
        self.assertEqual(self.run_reset(teacher, 'all')[0], 401)
        c = self.admin()
        self.assertEqual(self.run_reset(c, 'all', csrf='wrong')[0], 403)
        self.assertEqual(c.post('/api/reset/backup', {}, csrf='')[0], 403)
        self.assert_nothing_deleted(before)

    def test_the_trial_school_refuses(self):
        before = self.dump('sessions')
        c = Client(self.port)
        c.connection = Whole                                  # refused without the body being read
        status, out = c.post('/api/trial/enter', {'role': 'admin'})
        self.assertEqual(status, 200, out)
        for status, out in (c.get('/api/reset'), c.post('/api/reset/backup', {}), self.run_reset(c, 'all')):
            self.assertEqual(status, 403, out)
        self.assert_nothing_deleted(before)

    def test_not_during_a_timetable_search_or_an_update(self):
        c = self.admin()
        before = self.dump('sessions')
        run = self.mod.maker.run_for(self.server.store)
        run['running'] = True
        status, out = self.run_reset(c, 'all')
        self.assertEqual(status, 409, out)
        self.assertIn('시간표', out['error'])
        self.assertTrue(run['running'], 'the search goes on')
        run.update(self.mod.maker.IDLE_RUN)
        folder = self.server.updater.folder
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'state.json').write_text(json.dumps({'id': '1', 'phase': 'install', 'at': int(time.time())}), encoding='utf-8')
        status, out = self.run_reset(c, 'map')
        self.assertEqual(status, 409, out)
        self.assertIn('업데이트', out['error'])
        self.assert_nothing_deleted(before)
        self.assertFalse(self.mod.maker.run_for(self.server.store)['running'])
        (folder / 'state.json').unlink()
        self.assertEqual(self.run_reset(c, 'map')[0], 200)

    def test_a_failure_in_the_middle_leaves_everything(self):
        c = self.admin()
        before = self.dump('sessions')
        real = self.mod.reset._empty_map
        def broken(db, by):
            raise sqlite3.OperationalError('disk I/O error')
        self.mod.reset._empty_map = broken          # after every delete, before the commit
        try:
            for stage in ('map', 'all'):
                status, out = self.run_reset(c, stage)
                self.assertEqual(status, 409, out)
                self.assertIn('아무것도 지우지 않았습니다', out['error'])
        finally:
            self.mod.reset._empty_map = real
        self.assert_nothing_deleted(before)
        self.assertFalse(self.server.store.blank)
        self.assertEqual(self.sql('SELECT * FROM reset_trash'), [])
        self.assertEqual(c.get('/api/session')[1]['authenticated'], True)

    def test_the_screen_part(self):
        c = Client(self.port)
        status, _ = c.get('/setup.js')
        self.assertEqual(status, 200)
        screen = (REPO / 'app/web/setup.js').read_text(encoding='utf-8')
        for needle in ('/api/reset/backup', '/api/reset/run', 'data-sec="reset"',
                       'if (!dialog.open) dialog.showModal();'):          # closed while deleting: the way back still shows
            self.assertIn(needle, screen)
        html = (REPO / 'app/web/index.html').read_text(encoding='utf-8')
        self.assertLess(html.index('home.js?v='), html.index('setup.js?v='))      # the settings menu has to be there first


if __name__ == '__main__':
    unittest.main()
