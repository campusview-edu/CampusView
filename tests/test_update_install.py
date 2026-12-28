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
CSC = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'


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
        # the product resolves its paths; a temporary folder may come as an 8.3 name (RUNNER~1 on the CI)
        self.root, self.db = self.tmp.resolve(), self.db_path.resolve()
        # where this server really backs up: backups.folder_for compares the --db path as given
        self.backups = self.server_mod.backups.folder_for(self.db_path, self.server_mod.ROOT)
        for left in (self.db.parent / 'update', self.backups):
            shutil.rmtree(left, ignore_errors=True)
        info(self.root)
        self.u = self.server_mod.update_install
        for name, value in (('installed_by_setup', lambda root: True), ('other_servers', lambda: 0), ('READY_WAIT', 3)):
            patch = mock.patch.object(self.u, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.updater = self.httpd.updater
        self.stopped = threading.Event()
        self.updater.stop = self.stopped.set
        self.updater.restarting = False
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
        self.assertEqual(len(list(self.backups.glob('campus-*.sqlite3'))), 1, 'backed up before anything else')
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

    def test_a_helper_that_died_after_saying_ready_does_not_get_the_server_closed(self):
        self.serve(GitHub(self.u))
        self.helper(dies=True)
        self.assert_failed('helper', self.run_update()[1])

    def test_the_drive_of_the_program_needs_room_too(self):
        self.serve(GitHub(self.u))
        self.helper()
        usage = lambda path: mock.Mock(free=1 if Path(path) == self.root else 1 << 62)
        with mock.patch.object(self.u.shutil, 'disk_usage', usage), mock.patch.object(self.updater, 'backup', lambda: None):
            self.assert_failed('space', self.run_update()[1])

    def test_after_going_back_the_screen_says_where_the_backup_is(self):
        self.folder.mkdir()
        a = self.admin()
        backup = str(self.root / 'backups' / 'campus-20260101-000000.sqlite3')
        state = {'id': 'x', 'from': '1.0.0', 'to': NEW, 'at': int(time.time()), 'phase': 'failed', 'backup': backup}
        for code in ('installer', 'download', 'helper_error', 'restore', 'start'):
            self.u.write_json(self.folder / 'state.json', {**state, 'code': code})
            message = a.get('/api/update-progress')[1]['progress']['message']
            if code in ('start', 'helper_error', 'restore'):
                self.assertIn(backup, message, code)
                self.assertIn('05-Restore.cmd' if self.db == self.root / 'runtime/campus.sqlite3' else str(self.db), message, code)
            else:
                self.assertNotIn(backup, message, code)
        self.assertIn('2026-01-01 00:00:00', message)        # as 05-Restore lists it
        elsewhere = str(self.root / 'runtime/backups/campus-20260101-000000.sqlite3')
        self.u.write_json(self.folder / 'state.json', {**state, 'code': 'start', 'backup': elsewhere})
        message = a.get('/api/update-progress')[1]['progress']['message']
        self.assertIn(elsewhere, message)
        self.assertNotIn('05-Restore', message, 'that only looks in the backups folder of the installation')
        self.serve(GitHub(self.u))
        plans, _ = self.helper()
        self.run_update()
        self.assertTrue(Path(plans[0]['backup']).is_file(), 'the helper is told which backup this update made')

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
        cases = [(dict(school='myschool'), '전용'), (dict(version='0.0.0-dev'), '개발'), (dict(version='0.0.0-13e29cc'), '개발'),
                 (dict(version='1.3.0-rc1'), '개발'), (dict(version=''), '개발')]
        for change, word in cases:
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

    def test_the_files_the_server_was_started_with(self):
        here = Path.cwd()
        found = self.u.named_files(['-X', 'utf8', 'server.py', '--host', '0.0.0.0', '--cert', 'a.txt', '--key=b.txt', '--d', 'c.txt', '--port', '1'], here)
        self.assertEqual(found, [str((here / n).resolve()) for n in ('a.txt', 'b.txt', 'c.txt')])

    def test_too_large_a_file_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(self.u, 'open_url', lambda url: io.BytesIO(b'x' * 100)), mock.patch.object(self.u, 'MAX_SETUP', 10):
            with self.assertRaises(self.u.Failed):
                self.u.download('https://github.com/x', Path(tmp) / 'f')


def pwsh7_modules(folder):
    """What Windows PowerShell 5.1 inherits from a PowerShell 7 parent (the CI): first on PSModulePath, newer modules
    of the same names that only PowerShell 7 can load."""
    utility = "'Get-FileHash','ConvertFrom-Json','ConvertTo-Json','Get-Date','Start-Sleep','New-Object'"     # as 7's manifest lists them
    for name, commands in (('Microsoft.PowerShell.Utility', utility), ('CimCmdlets', "'Get-CimInstance'")):
        (folder / name).mkdir(parents=True)
        (folder / name / f'{name}.psd1').write_text("@{ ModuleVersion = '7.0.0.0'; CompatiblePSEditions = @('Core'); PowerShellVersion = '7.0'; "
                                                    f"CmdletsToExport = @({commands}); RootModule = 'none.dll' }}")
    return mock.patch.dict(os.environ, {'PSModulePath': str(folder) + os.pathsep + os.environ.get('PSModulePath', '')})


class OtherServers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.u = load('campus_update_install_others', REPO / 'app/server/update_install.py')

    @unittest.skipUnless(os.name == 'nt', 'Windows only')
    def test_a_question_that_failed_is_not_answered_with_none(self):
        for done in (mock.Mock(returncode=1, stdout=b'0\r\n'), mock.Mock(returncode=0, stdout=b''), mock.Mock(returncode=0, stdout=b'?')):
            with mock.patch.object(self.u.subprocess, 'run', return_value=done), self.assertRaises(self.u.Failed):
                self.u.other_servers()
        with mock.patch.object(self.u.subprocess, 'run', return_value=mock.Mock(returncode=0, stdout=b'0\r\n')):
            self.assertEqual(self.u.other_servers(), 0)

    @unittest.skipUnless(os.name == 'nt', 'Windows only')
    def test_started_from_powershell_7(self):
        with tempfile.TemporaryDirectory() as tmp, pwsh7_modules(Path(tmp)):
            self.assertGreaterEqual(self.u.other_servers(), 0)

    @unittest.skipUnless(os.name == 'nt', 'Windows only')
    def test_both_slashes_and_brackets_in_the_folder(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp) / "홍 길동's [1] & 폴더"
            (root / 'server').mkdir(parents=True)
            subprocess.run([sys.executable, '-m', 'venv', '--without-pip', str(root)], check=True, capture_output=True)
            (root / 'PACKAGE-INFO.json').write_text('{}')
            (root / 'server/server.py').write_text('import time; time.sleep(120)')
            before = self.u.other_servers()           # a CampusView really in use on this PC is counted, not touched
            started = [subprocess.Popen([str(root / 'Scripts/python.exe'), script], cwd=root) for script in ('server\\server.py', 'server/server.py')]
            try:
                time.sleep(3)
                self.assertEqual(self.u.other_servers() - before, 2)
            finally:
                for process in started:
                    subprocess.run(['taskkill', '/T', '/F', '/PID', str(process.pid)], capture_output=True)
                    process.wait(30)


# A server that only says it has started, in the ways a real one can be caught saying it.
FAKE_SERVER = r'''
import ctypes, json, os, sys, time
from ctypes import wintypes
from pathlib import Path
root = Path.cwd()
version = json.loads((root / 'PACKAGE-INFO.json').read_text(encoding='utf-8-sig'))['version']
with open(root / 'pids.txt', 'a') as f:
    f.write(f'{version} {os.getpid()}\n')
how = json.loads((root / 'behaviour.json').read_text()).get(version, 'ok')
started = root / 'runtime/update/started.json'
said = json.dumps({'version': version, 'pid': os.getpid()})
if how == 'crash':
    sys.exit(3)
if how in ('half', 'never'):
    started.write_text(said[:7])
    time.sleep(2 if how == 'half' else 300)
if how == 'locked':             # as a virus scanner holds a new file: nobody else may open it
    k = ctypes.windll.kernel32
    k.CreateFileW.restype = wintypes.HANDLE
    handle = k.CreateFileW(str(started), 0x40000000, 0, None, 2, 0x80, None)
    data, n = said.encode(), wintypes.DWORD()
    k.WriteFile(wintypes.HANDLE(handle), data, len(data), ctypes.byref(n), None)
    time.sleep(2)
    k.CloseHandle(wintypes.HANDLE(handle))
else:
    started.write_text(said)
time.sleep(300)
'''

# Modes by the file next to it: ok, fail (leaves a link behind), hang (with a child and an orphan that go on writing).
FAKE_SETUP = r'''
using System; using System.Diagnostics; using System.IO; using System.Threading;
class Setup {
  static Process Start(string file, string args) { var i = new ProcessStartInfo(file, args); i.UseShellExecute = false; i.CreateNoWindow = true; return Process.Start(i); }
  static int Main(string[] args) {
    string self = System.Reflection.Assembly.GetExecutingAssembly().Location;
    if (args[0] == "writer") { Thread.Sleep(6000); File.WriteAllText(Path.Combine(args[1], "dist", args[2]), "late"); Thread.Sleep(60000); return 0; }
    if (args[0] == "middle") { Start(self, "writer \"" + args[1] + "\" orphan.txt \"" + args[2] + "\""); return 0; }
    string dir = null, log = null;
    foreach (var a in args) { if (a.StartsWith("/DIR=")) dir = a.Substring(5); if (a.StartsWith("/LOG=")) log = a; }
    string work = Path.GetDirectoryName(log.Substring(5));
    File.WriteAllLines(Path.Combine(dir, "seen.txt"), Directory.GetFiles(Path.Combine(work, "previous"), "*", SearchOption.AllDirectories));
    string mode = File.ReadAllText(Path.Combine(dir, "mode.txt"));
    File.WriteAllText(Path.Combine(dir, "dist", "new.txt"), "new");
    if (mode == "hang") {
      Start(self, "writer \"" + dir + "\" child.txt \"" + log + "\"");
      Start(self, "middle \"" + dir + "\" \"" + log + "\"").WaitForExit();
      Thread.Sleep(60000);
    }
    if (mode == "fail") {
      Start("cmd.exe", "/c mklink /J \"" + Path.Combine(dir, "dist", "made") + "\" \"" + Path.Combine(dir, "..", "outside-new") + "\"").WaitForExit();
      return 1;
    }
    File.WriteAllText(Path.Combine(dir, "PACKAGE-INFO.json"), "{\"version\": \"9.9.9\", \"school\": \"sample\"}");
    return 0;
  }
}
'''


@unittest.skipUnless(os.name == 'nt' and CSC.exists(), 'the helper is Windows PowerShell; the stand-in installer needs csc')
class HelperAlone(unittest.TestCase):
    """update_helper.ps1 by itself, in a folder with every character a Windows user folder can make trouble with."""
    @classmethod
    def setUpClass(cls):
        cls.u = load('campus_update_install_helper', REPO / 'app/server/update_install.py')
        cls.build = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.setup = Path(cls.build.name) / 'setup.exe'
        (Path(cls.build.name) / 'setup.cs').write_text(FAKE_SETUP, encoding='utf-8')
        done = subprocess.run([str(CSC), '/nologo', f'/out:{cls.setup}', str(Path(cls.build.name) / 'setup.cs')], capture_output=True)
        assert done.returncode == 0, done.stdout

    @classmethod
    def tearDownClass(cls):
        cls.build.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name).resolve() / "홍 길동's [1] & 폴더"
        self.root, self.work = base / '캠퍼스', base / '캠퍼스/runtime/update'
        for d in (self.work, self.root / 'server', self.root / 'dist', base / 'outside', base / 'outside-new'):
            d.mkdir(parents=True)
        self.base = base
        self.secrets = [self.root / 'cert.pem', self.root / 'private.key', self.root / 'server/tls.pem', self.root / 'named-by-option.txt']
        for f in (*self.secrets, self.root / 'dist/old.txt', self.root / 'top.txt', base / 'outside/keep.txt', base / 'outside-new/keep.txt'):
            f.write_text(f.name)
        info(self.root)
        (self.root / 'fake_server.py').write_text(FAKE_SERVER, encoding='utf-8')
        subprocess.run(['cmd', '/c', 'mklink', '/J', str(self.root / 'dist/link'), str(base / 'outside')], check=True, capture_output=True)
        self.addCleanup(self.kill)

    def pids(self):
        try:
            return [tuple(line.split()) for line in (self.root / 'pids.txt').read_text().splitlines()]
        except OSError:
            return []

    @staticmethod
    def alive(pid):
        out = subprocess.run(['tasklist', '/FI', f'PID eq {pid}', '/NH', '/FO', 'CSV'], capture_output=True).stdout
        return f'"{pid}"'.encode() in out

    def kill(self):
        for _, pid in self.pids():
            subprocess.run(['taskkill', '/T', '/F', '/PID', pid], capture_output=True)
        subprocess.run(['powershell', '-NoProfile', '-Command', "Get-CimInstance Win32_Process -Filter \"Name='setup.exe'\" | Where-Object { $_.CommandLine -and $_.CommandLine.Contains('" +
                        self.tmp.name.replace("'", "''") + "') } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"], capture_output=True,
                       env={k: v for k, v in os.environ.items() if k.upper() != 'PSMODULEPATH'})
        time.sleep(1)

    def run_helper(self, mode='ok', new='ok', direct=False, **more):
        (self.root / 'mode.txt').write_text(mode)
        (self.root / 'behaviour.json').write_text(json.dumps({NEW: new}))
        installer = self.work / NAME
        shutil.copy(self.setup, installer)
        done = subprocess.Popen([sys.executable, '-c', 'pass'])
        done.wait()
        plan = {'id': 'x', 'from': '1.0.0', 'to': NEW, 'root': str(self.root), 'work': str(self.work), 'installer': str(installer),
                'sha256': hashlib.sha256(installer.read_bytes()).hexdigest(), 'pid': done.pid, 'window': 'Hidden', 'python': sys.executable,
                'arguments': 'fake_server.py', 'cwd': str(self.root), 'backup': str(self.base / 'campus-1.sqlite3'),
                'keep': [str(self.root / 'named-by-option.txt')], 'setupSeconds': 900, 'startSeconds': 25, **more}
        (self.work / 'go').write_text('go')
        if direct:          # without what launch_helper does for it
            shutil.copy(REPO / 'app/server/update_helper.ps1', self.work)
            (self.work / 'plan.json').write_text(json.dumps(plan))
            helper = subprocess.Popen([self.u.powershell(), '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File',
                                       str(self.work / 'update_helper.ps1'), '-Plan', str(self.work / 'plan.json')],
                                      stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            helper = self.u.launch_helper(self.work, plan)
        try:
            helper.wait(150)
        finally:
            if helper.poll() is None:
                helper.kill()
        state = self.u.read_state(self.work)
        log = self.work / 'update.log'
        self.log = log.read_text(encoding='utf-8-sig') if log.exists() else '(no log)'
        return state.get('phase'), state.get('code'), state

    def assert_untouched(self):
        """What neither success nor failure may change, and what may not be left lying in the work folder."""
        self.assertEqual([f.read_text() for f in self.secrets], [f.name for f in self.secrets], self.log)
        self.assertEqual((self.base / 'outside/keep.txt').read_text(), 'keep.txt', self.log)
        self.assertEqual((self.base / 'outside-new/keep.txt').read_text(), 'keep.txt', self.log)
        self.assertTrue((self.root / 'dist/link/keep.txt').exists(), 'the link is still there')
        seen = (self.root / 'seen.txt').read_text(encoding='utf-8-sig')
        for name in ('cert.pem', 'private.key', 'tls.pem', 'named-by-option.txt', 'keep.txt'):
            self.assertNotIn(name, seen, 'not even for a while in the copy of the old program')
        self.assertIn('old.txt', seen)
        self.assertFalse((self.work / 'previous').exists(), self.log)

    def assert_back(self, result, code):
        self.assertEqual(result[:2], ('failed', code), self.log)
        self.assertFalse((self.root / 'dist/new.txt').exists(), self.log)
        self.assertEqual((self.root / 'dist/old.txt').read_text(), 'old.txt')
        running = [(v, pid) for v, pid in self.pids() if self.alive(pid)]
        self.assertEqual([v for v, _ in running], ['1.0.0'], f'only the old server is running\n{self.log}')
        self.assertEqual(result[2]['backup'], str(self.base / 'campus-1.sqlite3'))

    def test_success(self):
        result = self.run_helper()
        self.assertEqual(result[:2], ('done', ''), self.log)
        self.assertEqual([v for v, pid in self.pids() if self.alive(pid)], [NEW])
        for _ in range(100):
            if not (self.work / 'previous').exists():
                break
            time.sleep(.1)
        self.assert_untouched()

    def test_started_from_powershell_7(self):
        with pwsh7_modules(self.base / 'ps7'):
            self.assertEqual(self.run_helper()[:2], ('done', ''), self.log)

    def test_the_helper_alone_needs_no_module_from_the_parent(self):
        with pwsh7_modules(self.base / 'ps7'):
            self.assertEqual(self.run_helper(direct=True)[:2], ('done', ''), self.log)

    def test_started_file_half_written(self):
        self.assertEqual(self.run_helper(new='half')[:2], ('done', ''), self.log)

    def test_started_file_locked_for_a_moment(self):
        self.assertEqual(self.run_helper(new='locked')[:2], ('done', ''), self.log)

    def test_new_server_that_never_answers_is_ended_before_going_back(self):
        self.assert_back(self.run_helper(new='never', startSeconds=8), 'start')

    def test_new_server_crashes(self):
        self.assert_back(self.run_helper(new='crash'), 'start')
        self.assert_untouched()

    def test_installer_fails_and_leaves_a_link(self):
        self.assert_back(self.run_helper(mode='fail'), 'installer')
        self.assert_untouched()
        self.assertFalse((self.root / 'dist/made').exists(), self.log)

    def test_installer_that_hangs_is_gone_with_its_children_before_going_back(self):
        self.assert_back(self.run_helper(mode='hang', setupSeconds=3), 'installer')
        time.sleep(8)               # anything left alive would have written by now
        self.assertFalse((self.root / 'dist/child.txt').exists(), self.log)
        self.assertFalse((self.root / 'dist/orphan.txt').exists(), self.log)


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
        self.assertIn('python -X utf8 build/release_notes.py "$GITHUB_REF_NAME"', text)
        self.assertNotIn('|| true', text)         # a failed question to GitHub is not "no earlier release"
        u = load('campus_update_install_name', REPO / 'app/server/update_install.py')
        self.assertIn('OutputBaseFilename=CampusView-Setup-{#AppVersion}-{#School}', (REPO / 'build/installer.iss').read_text(encoding='utf-8-sig'))
        self.assertEqual(u.setup_name(NEW), NAME)
        self.assertIn(u.APP_ID[:-4].strip('{}'), (REPO / 'build/installer.iss').read_text(encoding='utf-8-sig'))

    def test_success_is_written_down_before_tidying_up(self):
        helper = (REPO / 'app/server/update_helper.ps1').read_text(encoding='utf-8')
        self.assertLess(helper.index("Save-State 'done'"), helper.index('# Tidy up'))

    def test_the_package_and_the_launchers(self):
        self.assertIn("app\\server\\*.ps1", (REPO / 'build/build.ps1').read_text(encoding='ascii'))
        self.assertTrue((REPO / 'app/server/update_helper.ps1').read_bytes().isascii())
        for name in ('01-Start-Local.cmd', '02-Start-LAN.cmd'):
            self.assertIn('if "%errorlevel%"=="75" exit /b', (REPO / 'app/launchers' / name).read_text(encoding='utf-8'))


# ---------------------------------------------------------------- the real helper, on Windows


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
        self.root = Path(self.tmp.name).resolve() / '캠퍼스 뷰'        # Korean and a space, as in a teacher's user folder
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
        for _ in range(300):            # success is written down first, then the helper tidies up
            if not (self.folder / 'previous').exists() and not list(self.folder.glob('*.exe')):
                break
            time.sleep(.1)
        self.assertEqual(list(self.folder.glob('*.exe')), [])
        self.assertFalse((self.folder / 'previous').exists())

    def assert_put_back(self, mode, code):
        client, progress, log = self.update(mode)
        self.assertEqual((progress['phase'], progress['code']), ('failed', code), log)
        self.assertEqual(self.version(client), '1.0.0', log)
        self.assertFalse((self.root / 'dist/added-by-update.txt').exists())
        self.assertEqual((self.root / 'server/server.py').read_bytes(), (REPO / 'app/server/server.py').read_bytes())
        self.assertEqual(client.get('/api/session')[1]['username'], ADMIN[0])
        backup = Path(json.loads((self.folder / 'state.json').read_text(encoding='utf-8-sig'))['backup'])
        self.assertTrue(backup.is_absolute() and backup.is_file(), f'the screen names it, so the whole path: {backup}')

    def test_installer_fails(self):
        self.assert_put_back('FAIL', 'installer')

    def test_new_version_does_not_start(self):
        self.assert_put_back('BROKEN', 'start')


if __name__ == '__main__':
    unittest.main()
