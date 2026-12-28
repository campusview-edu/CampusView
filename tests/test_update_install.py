"""One-click update (update_install.py, update_helper.ps1). No network and no real installer: GitHub's answers are
made up here, and on Windows the helper is run for real against a staged copy with a small stand-in installer.
"""
import hashlib
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

from test_staff import ADMIN, Base, Client, INITIAL, load, stage

REPO = Path(__file__).resolve().parent.parent
TAG, NEW = 'v9.9.9', '9.9.9'
NAME = f'CampusView-Setup-{NEW}-sample.exe'


def info(root, version='1.0.0', school='sample'):
    (root / 'PACKAGE-INFO.json').write_text(json.dumps({'version': version, 'school': school}), encoding='utf-8')


class GitHub:
    """What open_url would get back."""
    def __init__(self, u, setup=b'MZ made-up installer', sha=None, tag=TAG, assets=(NAME, NAME + '.sha256'), fail=()):
        self.u, self.asked = u, []
        base = f'{u.DOWNLOADS}{tag}/'
        self.answers = {u.RELEASE_API: json.dumps({'tag_name': tag, 'assets': [{'name': n, 'browser_download_url': 'https://evil.example/x'} for n in assets]}).encode(),
                        base + NAME + '.sha256': sha if sha is not None else f'{hashlib.sha256(setup).hexdigest()}  {NAME}\n'.encode(),
                        base + NAME: setup}
        for key in fail:
            self.answers.pop({'release': u.RELEASE_API, 'sha': base + NAME + '.sha256', 'setup': base + NAME}[key])

    def __call__(self, url, timeout=None):
        self.asked.append(url)
        if url not in self.answers:
            raise OSError('offline')
        return io.BytesIO(self.answers[url])


class Staged(Base):
    """The server of test_staff, laid out as an installed sample package."""
    def setUp(self):
        super().setUp()
        self.root, self.db = self.tmp, self.db_path
        for left in ('update', 'backups'):
            shutil.rmtree(self.tmp / left if left == 'backups' else self.db.parent / left, ignore_errors=True)
        info(self.root)
        self.u = self.server_mod.update_install
        for name, value in (('installed_by_setup', lambda root: True), ('other_servers', lambda: 0), ('READY_WAIT', 3)):
            patch = mock.patch.object(self.u, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.updater = self.httpd.updater
        self.stopped = threading.Event()
        self.updater.stop = self.stopped.set
        self.folder = self.db.parent / 'update'

    def serve(self, hub):
        patch = mock.patch.object(self.u, 'open_url', hub)
        patch.start()
        self.addCleanup(patch.stop)

    def helper(self, ready=True, dies=False):
        plans = []

        class Process:
            killed = False

            def poll(self):
                return 1 if dies else None

            def kill(self):
                Process.killed = True

        def launch(folder, plan):
            plans.append(plan)
            if ready:
                (folder / 'ready').write_text('ready')
            return Process()
        patch = mock.patch.object(self.u, 'launch_helper', launch)
        patch.start()
        self.addCleanup(patch.stop)
        return plans, Process

    def run_update(self):
        self.httpd.store.attempts = {}      # admin() tries /api/setup first, which counts
        a = self.admin()
        status, out = a.post('/api/update-install', {'password': ADMIN[1]})
        self.assertEqual(status, 202, out)
        self.updater.thread.join(30)
        return a, a.get('/api/update-progress')[1]['progress']


class Pipeline(Staged):
    def assert_failed(self, code, progress):
        self.assertEqual((progress['phase'], progress['code']), ('failed', code))
        self.assertTrue(progress['message'])
        self.assertFalse(self.stopped.is_set(), 'the running server must not be closed')
        self.assertFalse(self.updater.restarting)
        self.assertEqual(list(self.folder.glob('*.exe')), [])

    def test_success_hands_over_with_the_way_the_server_was_started(self):
        hub = GitHub(self.u)
        self.serve(hub)
        plans, _ = self.helper()
        _, progress = self.run_update()
        self.assertEqual(progress['phase'], 'install', progress)
        self.assertTrue(self.stopped.is_set())
        self.assertTrue(self.updater.restarting)
        plan = plans[0]
        self.assertEqual((plan['from'], plan['to'], plan['pid']), ('1.0.0', NEW, os.getpid()))
        self.assertEqual((plan['python'], plan['arguments'], plan['cwd']), (sys.executable, subprocess.list2cmdline(sys.orig_argv[1:]), os.getcwd()))
        self.assertEqual(plan['sha256'], hashlib.sha256(b'MZ made-up installer').hexdigest())
        self.assertEqual(Path(plan['installer']).parent, self.folder)
        self.assertTrue((self.folder / 'go').exists())
        self.assertEqual(len(list((self.root / 'backups').glob('campus-*.sqlite3'))), 1, 'backed up before anything else')
        self.assertTrue(all(u.startswith(('https://api.github.com/repos/campusview-edu/', 'https://github.com/campusview-edu/CampusView/releases/download/v9.9.9/')) for u in hub.asked), hub.asked)

    def test_each_step_that_fails_leaves_this_server_running(self):
        for code, hub in (('release', dict(fail=('release',))), ('release', dict(tag='latest')), ('older', dict(tag='v1.0.0')), ('older', dict(tag='v0.9.0')),
                          ('nofile', dict(assets=(NAME,))), ('nofile', dict(assets=())), ('download', dict(fail=('sha',))), ('download', dict(fail=('setup',))),
                          ('checksum', dict(sha=b'0' * 64)), ('checksum', dict(sha=b'not a hash')), ('checksum', dict(sha=b'a' * 64 + b'  other.exe'))):
            with self.subTest(code=code, **hub), mock.patch.object(self.u, 'open_url', GitHub(self.u, **hub)):
                self.assert_failed(code, self.run_update()[1])

    def test_backup_space_other_servers_and_helper(self):
        self.serve(GitHub(self.u))
        with mock.patch.object(self.updater, 'backup', side_effect=OSError('disk')):
            self.assert_failed('backup', self.run_update()[1])
        with mock.patch.object(self.u, 'SPARE', 1 << 60):
            self.assert_failed('space', self.run_update()[1])
        with mock.patch.object(self.u, 'other_servers', lambda: 1):
            self.assert_failed('others', self.run_update()[1])
        with mock.patch.object(self.u, 'launch_helper', side_effect=OSError('blocked')):
            self.assert_failed('helper', self.run_update()[1])
        _, process = self.helper(ready=False)       # a policy that lets PowerShell start but not run the script
        with mock.patch.object(self.u, 'READY_WAIT', .5):
            self.assert_failed('helper', self.run_update()[1])
        self.assertTrue(process.killed)
        self.assertFalse((self.folder / 'go').exists())
        self.helper(ready=False, dies=True)
        self.assert_failed('helper', self.run_update()[1])

    def test_one_at_a_time(self):
        self.serve(GitHub(self.u))
        gate = threading.Event()
        with mock.patch.object(self.updater, 'backup', gate.wait):
            a = self.admin()
            self.assertEqual(a.post('/api/update-install', {'password': ADMIN[1]})[0], 202)
            status, out = a.post('/api/update-install', {'password': ADMIN[1]})
            self.assertEqual(status, 409, out)
            self.assertEqual(a.get('/api/update-progress')[1]['progress']['phase'], 'backup')
            self.helper()
            gate.set()
            self.updater.thread.join(30)

    def test_the_screen_reading_does_not_break_the_writing(self):
        self.folder.mkdir()
        state = self.folder / 'state.json'
        self.u.write_json(state, {'phase': 'backup'})
        held = open(state, 'rb')                 # on Windows this blocks os.replace for as long as it is open
        threading.Timer(.4, held.close).start()
        self.u.write_json(state, {'phase': 'download'})
        self.assertEqual(self.u.read_state(self.folder), {'phase': 'download'})
        real, tries = Path.read_text, []

        def busy(path, *args, **kwargs):
            if path.name == 'state.json' and len(tries) < 3:
                tries.append(1)
                raise PermissionError
            return real(path, *args, **kwargs)
        with mock.patch.object(Path, 'read_text', busy):
            self.assertEqual(self.u.read_state(self.folder), {'phase': 'download'})

    def test_what_an_earlier_server_left_behind(self):
        self.folder.mkdir()
        a = self.admin()
        state = {'id': 'x', 'from': '0.9.0', 'to': '1.0.0', 'code': ''}

        def seen(**more):
            self.u.write_json(self.folder / 'state.json', {**state, **more})
            p = a.get('/api/update-progress')[1]['progress']
            return p['phase'], p['code']
        now = int(time.time())
        self.assertEqual(seen(phase='download', at=now), ('failed', 'interrupted'))
        self.assertEqual(seen(phase='install', at=now), ('install', ''))         # the helper is still at it
        self.assertEqual(a.post('/api/update-install', {'password': ADMIN[1]})[0], 409)
        self.assertEqual(seen(phase='install', at=now - 3600), ('done', ''))     # this version is the one it was installing
        self.assertEqual(seen(phase='install', at=now - 3600, to=NEW), ('failed', 'unknown'))
        self.assertEqual(seen(phase='failed', at=now, code='installer'), ('failed', 'installer'))
        (self.folder / 'state.json').write_text('\ufeff{"id":"y","phase":"done","from":"1.0.0","to":"9.9.9","code":"","at":1}', encoding='utf-8')
        self.assertEqual(a.get('/api/update-progress')[1]['progress']['phase'], 'done')   # as PowerShell writes it


class Who(Staged):
    def test_only_the_administrator_with_the_password_again(self):
        self.helper()
        body = {'password': ADMIN[1]}
        guest = self.client()
        self.assertEqual(guest.post('/api/update-install', body)[0], 401)
        self.assertEqual(guest.get('/api/update-progress')[0], 401)
        self.set_initial()
        teacher, status, _ = self.staff_login('T009', INITIAL, new='own-password-1')
        self.assertEqual((status, teacher.post('/api/update-install', body)[0]), (200, 401))
        a = self.admin()
        self.assertEqual(a.post('/api/update-install', body, csrf='wrong')[0], 403)
        self.assertEqual(a.post('/api/update-install', {'password': 'not-the-password'})[0], 403)
        self.assertEqual(a.post('/api/update-install', {})[0], 400)
        self.assertEqual(a.post('/api/update-install', {**body, 'url': 'https://evil.example/setup.exe'})[0], 400)
        self.assertEqual(a.post('/api/update-install', {'password': 'x' * 200})[0], 400)
        self.assertIsNone(self.updater.thread)
        for _ in range(12):
            status, _out = a.post('/api/update-install', {'password': 'guess-guess-guess'})
        self.assertEqual(status, 429)
        self.assertEqual(a.post('/api/update-install', body)[0], 429)

    def test_not_in_the_trial_school(self):
        demo = self.server_mod.demo
        for path in ('/api/update-install', '/api/update-progress'):
            self.assertTrue(demo.BLOCKED.fullmatch(path), path)

    def test_where_there_is_no_button_the_reason_is_given(self):
        a = self.admin()
        self.assertEqual(a.get('/api/update')[1]['install'], {'possible': True, 'reason': None})
        cases = [(dict(school='myschool'), '전용'), (dict(version='0.0.0-dev'), None), (dict(version=''), '개발')]
        for change, word in cases[::2]:
            info(self.root, **change)
            install = a.get('/api/update')[1]['install']
            self.assertFalse(install['possible'])
            self.assertIn(word, install['reason'])
            self.assertEqual(a.post('/api/update-install', {'password': ADMIN[1]}), (409, {'error': install['reason']}))
        info(self.root)
        with mock.patch.object(self.u, 'installed_by_setup', lambda root: False):
            self.assertIn('ZIP', a.get('/api/update')[1]['install']['reason'])
        self.assertIn('프로그램 폴더', self.u.why_not(self.root, self.root / 'server/campus.sqlite3'))
        self.assertIsNone(self.updater.thread)


class Addresses(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.u = load('campus_update_install_alone', REPO / 'app/server/update_install.py')

    def test_only_this_project_over_https(self):
        good = ['https://api.github.com/repos/campusview-edu/CampusView/releases/latest',
                f'https://github.com/campusview-edu/CampusView/releases/download/v9.9.9/{NAME}',
                'https://release-assets.githubusercontent.com/github-production-release-asset/1?sig=x', 'https://objects.githubusercontent.com/a']
        bad = ['http://github.com/campusview-edu/CampusView/releases/download/v9.9.9/x', 'https://github.com/other/CampusView/releases/download/v9.9.9/x',
               'https://github.com/campusview-edu/CampusView/releases/../../../other', 'https://github.com.evil.example/campusview-edu/CampusView/releases/x',
               'https://user@github.com/campusview-edu/CampusView/releases/x', 'https://github.com:8443/campusview-edu/CampusView/releases/x',
               'https://api.github.com/repos/other/thing/releases/latest', 'https://raw.githubusercontent.com/a', 'file:///c:/x.exe']
        for url in good:
            self.assertTrue(self.u.allowed_url(url), url)
        for url in bad:
            self.assertFalse(self.u.allowed_url(url), url)
            with self.assertRaises(self.u.Failed):
                self.u.open_url(url)

    def test_a_redirect_elsewhere_is_refused(self):
        handler, request = self.u._Redirects(), urllib.request.Request('https://github.com/campusview-edu/CampusView/releases/download/v9.9.9/x')
        for url in ('https://evil.example/setup.exe', 'http://objects.githubusercontent.com/a'):
            with self.assertRaises(self.u.Failed):
                handler.redirect_request(request, None, 302, 'Found', {}, url)
        self.assertIsNotNone(handler.redirect_request(request, None, 302, 'Found', {}, 'https://release-assets.githubusercontent.com/a'))

    @unittest.skipUnless(os.name == 'nt', 'the registry is Windows')
    def test_only_the_folder_the_installer_registered(self):
        import winreg
        with tempfile.TemporaryDirectory() as tmp:
            for where, expected in ((tmp + '\\', True), (tmp.upper(), True), (str(Path(tmp).parent), False), ('', False)):
                with mock.patch.object(winreg, 'OpenKey') as opened, mock.patch.object(winreg, 'QueryValueEx', lambda key, name, w=where: (w, 1)):
                    self.assertEqual(self.u.installed_by_setup(tmp), expected, where)
                    self.assertEqual(opened.call_args[0][0], winreg.HKEY_CURRENT_USER)
                    self.assertTrue(opened.call_args[0][1].endswith(self.u.APP_ID))
            with mock.patch.object(winreg, 'OpenKey', side_effect=OSError):
                self.assertFalse(self.u.installed_by_setup(tmp))

    def test_too_large_a_file_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(self.u, 'open_url', lambda url: io.BytesIO(b'x' * 100)), mock.patch.object(self.u, 'MAX_SETUP', 10):
            with self.assertRaises(self.u.Failed):
                self.u.download('https://github.com/x', Path(tmp) / 'f')


class Release(unittest.TestCase):
    def test_notes_come_from_the_changelog_with_the_versions_never_published(self):
        notes = load('campus_release_notes', REPO / 'build/release_notes.py').notes
        log = '# 변경\n\n## 다음 버전\n\n- 아직\n\n## [1.2.3] — d\n\n- 셋\n\n## [1.2.2] — d\n\n- 둘\n\n## [1.2.1] — d\n\n- 하나\n'
        self.assertEqual(notes(log, '1.2.3'), '## [1.2.3] — d\n\n- 셋\n')
        self.assertEqual(notes(log, '1.2.3', 'v1.2.1'), '## [1.2.3] — d\n\n- 셋\n\n## [1.2.2] — d\n\n- 둘\n')
        with self.assertRaises(SystemExit):
            notes(log, '1.2.4')

    def test_the_release_carries_the_checksum(self):
        text = (REPO / '.github/workflows/release.yml').read_text(encoding='utf-8')
        self.assertIn('sha256sum "$f" > "$f.sha256"', text)
        self.assertIn('out/*.sha256', text)
        self.assertIn('--notes-file notes.md', text)
        u = load('campus_update_install_name', REPO / 'app/server/update_install.py')
        self.assertIn('OutputBaseFilename=CampusView-Setup-{#AppVersion}-{#School}', (REPO / 'build/installer.iss').read_text(encoding='utf-8-sig'))
        self.assertEqual(u.setup_name(NEW), NAME)
        self.assertIn(u.APP_ID[:-4].strip('{}'), (REPO / 'build/installer.iss').read_text(encoding='utf-8-sig'))

    def test_the_package_and_the_launchers(self):
        self.assertIn("app\\server\\*.ps1", (REPO / 'build/build.ps1').read_text(encoding='ascii'))
        self.assertTrue((REPO / 'app/server/update_helper.ps1').read_bytes().isascii())
        for name in ('01-Start-Local.cmd', '02-Start-LAN.cmd'):
            self.assertIn('if "%errorlevel%"=="75" exit /b', (REPO / 'app/launchers' / name).read_text(encoding='utf-8'))


# ---------------------------------------------------------------- the real helper, on Windows

CSC = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'

# A stand-in for setup.exe: takes /DIR= like Inno Setup and changes the staged program.
INSTALLER = r'''
using System; using System.IO;
class Setup {
  static int Main(string[] args) {
    string dir = null;
    foreach (var a in args) if (a.StartsWith("/DIR=")) dir = a.Substring(5);
    File.WriteAllText(Path.Combine(dir, "installer-args.txt"), string.Join("\n", args));
    File.WriteAllText(Path.Combine(dir, "dist", "added-by-update.txt"), "new");
#if FAIL
    File.WriteAllText(Path.Combine(dir, "server", "server.py"), "half written");
    return 1;
#else
    File.WriteAllText(Path.Combine(dir, "PACKAGE-INFO.json"), "{\"version\": \"9.9.9\", \"school\": \"sample\"}");
#if BROKEN
    File.WriteAllText(Path.Combine(dir, "server", "server.py"), "raise SystemExit(3)");
#endif
    return 0;
#endif
  }
}
'''

# Starts the staged server.py with GitHub and the registry made up. The restart runs this same command again.
RUN = r'''
import importlib.util, io, json, sys, time
from pathlib import Path
root = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('server', root / 'server/server.py')
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)
u = server.update_install
u.installed_by_setup = lambda r: True
u.other_servers = lambda: 0
u.WINDOW = 'Hidden'
u.open_url = lambda url, timeout=None: io.BytesIO((root / 'fake' / url.rsplit('/', 1)[1]).read_bytes())
server.main()
'''


@unittest.skipUnless(os.name == 'nt' and CSC.exists(), 'the helper is Windows PowerShell; the stand-in installer needs csc')
class RealHelper(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / '캠퍼스 뷰'        # Korean and a space, as in a teacher's user folder
        self.root.mkdir()
        stage(self.root)
        shutil.copy(REPO / 'app/server/update_helper.ps1', self.root / 'server')
        info(self.root)
        (self.root / 'run.py').write_text(RUN, encoding='utf-8')
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0))
            self.port = s.getsockname()[1]
        self.assertNotEqual(self.port, 8766)
        self.folder = self.root / 'runtime/update'
        self.addCleanup(self.kill)

    def build(self, mode):
        fake = self.root / 'fake'
        fake.mkdir()
        (fake / 'setup.cs').write_text(INSTALLER, encoding='utf-8')
        done = subprocess.run([str(CSC), '/nologo', f'/define:{mode}', f'/out:{fake / NAME}', str(fake / 'setup.cs')], capture_output=True)
        self.assertEqual(done.returncode, 0, done.stdout)
        (fake / 'latest').write_text(json.dumps({'tag_name': TAG, 'assets': [{'name': NAME}, {'name': NAME + '.sha256'}]}))
        (fake / (NAME + '.sha256')).write_text(f'{hashlib.sha256((fake / NAME).read_bytes()).hexdigest()}  {NAME}\n')

    def kill(self):
        pids = []
        try:
            pids.append(json.loads((self.folder / 'started.json').read_text())['pid'])
        except (OSError, ValueError):
            pass
        if getattr(self, 'first', None) and self.first.poll() is None:
            pids.append(self.first.pid)
        for pid in pids:
            subprocess.run(['taskkill', '/T', '/F', '/PID', str(pid)], capture_output=True)
        time.sleep(1)

    def version(self, client):
        try:
            return client.get('/api/version')[1]['version']
        except (OSError, ValueError):
            return None

    def update(self, mode):
        self.build(mode)
        self.first = subprocess.Popen([sys.executable, '-X', 'utf8', '-B', 'run.py', '--port', str(self.port), '--db', 'runtime/campus.sqlite3'],
                                      cwd=self.root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        client = Client(self.port)
        end = time.time() + 60
        while self.version(client) != '1.0.0':
            self.assertLess(time.time(), end)
            time.sleep(.3)
        status, out = client.post('/api/setup', {'username': ADMIN[0], 'password': ADMIN[1]})
        self.assertEqual(status, 200, out)
        client.csrf = out['csrfToken']
        status, out = client.post('/api/update-install', {'password': ADMIN[1]})
        self.assertEqual(status, 202, out)
        self.assertEqual(self.first.wait(90), 75, 'the server closes itself with the code the launchers know')
        end = time.time() + 150
        while time.time() < end:
            state = self.folder / 'state.json'
            try:
                if json.loads(state.read_text(encoding='utf-8-sig'))['phase'] in ('done', 'failed'):
                    break
            except (OSError, ValueError, KeyError):
                pass
            time.sleep(.5)
        progress = client.get('/api/update-progress')[1]['progress']      # same port, same login, same data
        log = (self.folder / 'update.log').read_text(encoding='utf-8-sig')
        return client, progress, log

    def test_success(self):
        client, progress, log = self.update('OK')
        self.assertEqual((progress['phase'], progress['to']), ('done', NEW), log)
        self.assertEqual(self.version(client), NEW)
        args = (self.root / 'installer-args.txt').read_text(encoding='utf-8').split('\n')
        self.assertIn('/VERYSILENT', args)
        self.assertIn(f'/DIR={self.root.resolve()}', args)
        self.assertEqual(list(self.folder.glob('*.exe')), [])
        self.assertFalse((self.folder / 'previous').exists())

    def assert_put_back(self, mode, code):
        client, progress, log = self.update(mode)
        self.assertEqual((progress['phase'], progress['code']), ('failed', code), log)
        self.assertEqual(self.version(client), '1.0.0', log)
        self.assertFalse((self.root / 'dist/added-by-update.txt').exists())
        self.assertEqual((self.root / 'server/server.py').read_bytes(), (REPO / 'app/server/server.py').read_bytes())
        self.assertEqual(client.get('/api/session')[1]['username'], ADMIN[0])

    def test_installer_fails(self):
        self.assert_put_back('FAIL', 'installer')

    def test_new_version_does_not_start(self):
        self.assert_put_back('BROKEN', 'start')


if __name__ == '__main__':
    unittest.main()
