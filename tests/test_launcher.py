"""CampusView.exe (app/launcher) run for real in a staged installation, on its own port, with a stand-in browser; the
handover of update_install.py that brings an updated server back under it; and the installer's way of closing it.

Listening on 0.0.0.0 from a python.exe in a new temporary folder makes Windows Firewall ask and keep a rule, so only the
CI (or CAMPUSVIEW_TEST_LAN=1) does that. Elsewhere a stand-in server notes the --host it was given.
"""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from test_staff import Client, load, stage
from test_update_install import pwsh7_modules

REPO = Path(__file__).resolve().parent.parent
CSC = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
POWERSHELL = str(Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe')
REAL_LAN = bool(os.environ.get('CI') or os.environ.get('CAMPUSVIEW_TEST_LAN'))
CLEAN = {k: v for k, v in os.environ.items() if k.upper() != 'PSMODULEPATH'}

BROWSER = r'''
using System; using System.IO;
class Browser {
  static void Main(string[] args) {
    File.AppendAllText(System.Reflection.Assembly.GetExecutingAssembly().Location + ".txt", string.Join(" ", args) + "\r\n");
  }
}
'''

# Presses the real items of the icon's menu when command.txt says so. CampusView.exe itself takes no such orders.
MENU = r'''
using System; using System.IO; using System.Reflection; using System.Threading; using System.Windows.Forms;
class Menu {
  [STAThread]
  static void Main(string[] a) {
    var app = Assembly.LoadFrom(a[0]);
    var program = app.GetType("CampusViewLauncher.Program");
    program.GetField("Port").SetValue(null, int.Parse(a[1]));
    program.GetField("Browser").SetValue(null, a[2]);
    program.GetField("Quiet").SetValue(null, true);
    var type = app.GetType("CampusViewLauncher.Host");
    var never = new EventWaitHandle(false, EventResetMode.AutoReset);
    var host = (ApplicationContext)Activator.CreateInstance(type, new object[] { never, never, null });
    var lan = (ToolStripMenuItem)type.GetField("lanItem", BindingFlags.NonPublic | BindingFlags.Instance).GetValue(host);
    var order = Path.Combine(Path.GetDirectoryName(a[0]), "command.txt");
    var timer = new System.Windows.Forms.Timer { Interval = 100 };
    timer.Tick += delegate {
      if (!File.Exists(order)) return;
      string what;
      try { what = File.ReadAllText(order); File.Delete(order); } catch (IOException) { return; }
      if (what == "lan") lan.PerformClick();
      if (what == "off") lan.Owner.Items[lan.Owner.Items.Count - 1].PerformClick();
    };
    timer.Start();
    Application.Run(host);
  }
}
'''

# Answers like CampusView and starts a process of its own, as the server starts the update helper.
FAKE_SERVER = r'''
import json, subprocess, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
Path('child.txt').write_text(str(child.pid))
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({'name': 'CampusView'}).encode()
        self.send_response(200); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass
print('x' * 100, flush=True)
HTTPServer(('127.0.0.1', int(sys.argv[sys.argv.index('--port') + 1])), H).serve_forever()
'''

NOTES_HOST = r'''
import json, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
Path('host.txt').write_text(sys.argv[sys.argv.index('--host') + 1])
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({'name': 'CampusView'}).encode()
        self.send_response(200); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass
HTTPServer(('127.0.0.1', int(sys.argv[sys.argv.index('--port') + 1])), H).serve_forever()
'''

# As test_update_install's RUN: the staged server, told that the test's port is the usual one.
RUN = r'''
import importlib.util, sys
from pathlib import Path
root = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('server', root / 'server/server.py')
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)
server.update_install.USUAL_PORT = int(sys.argv[sys.argv.index('--port') + 1])
server.main()
'''


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    assert port != 8766
    return port


def listeners(port):
    """{(address, process id)} listening on this port."""
    out = subprocess.run(['netstat', '-ano', '-p', 'TCP'], capture_output=True).stdout.decode('ascii', 'replace')
    return {(address, int(pid)) for address, pid in re.findall(rf'TCP\s+([\d.]+):{port}\s+0\.0\.0\.0:0\s+\S+\s+(\d+)', out)}


def alive(pid):
    return f'"{pid}"'.encode() in subprocess.run(['tasklist', '/FI', f'PID eq {pid}', '/NH', '/FO', 'CSV'], capture_output=True).stdout


def kill(pid):
    subprocess.run(['taskkill', '/F', '/PID', str(pid)], capture_output=True)


def until(what, seconds=60):
    end = time.monotonic() + seconds
    while not (got := what()):
        if time.monotonic() > end:
            raise AssertionError('timed out')
        time.sleep(.2)
    return got


def visible_windows(pids):
    import ctypes
    from ctypes import wintypes
    user32, found = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(window, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
        if pid.value in pids and user32.IsWindowVisible(window):
            found.append(pid.value)
        return True
    user32.EnumWindows(each, 0)
    return found


def compile_cs(code, out):
    source = out.with_suffix('.cs')
    source.write_text(code, encoding='utf-8')
    done = subprocess.run([str(CSC), '/nologo', '/target:winexe', f'/out:{out}', str(source)], capture_output=True)
    assert done.returncode == 0, done.stdout


@unittest.skipUnless(os.name == 'nt' and CSC.exists(), 'CampusView.exe is Windows and needs csc')
class Installed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        build = Path(cls.build.name)
        cls.exe, cls.browser = build / 'CampusView.exe', build / 'browser.exe'
        done = subprocess.run([POWERSHELL, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(REPO / 'build/build-launcher.ps1'),
                               '-Out', str(cls.exe), '-Version', '1.2.16'], capture_output=True, env=CLEAN)
        assert done.returncode == 0, (done.stdout, done.stderr)
        compile_cs(BROWSER, cls.browser)
        cls.menu = build / 'menu.exe'
        compile_cs(MENU, cls.menu)

    @classmethod
    def tearDownClass(cls):
        cls.build.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve() / '캠퍼스 뷰'
        self.root.mkdir()
        stage(self.root)
        # No PACKAGE-INFO.json: test_update_install, running beside this file, counts CampusView servers by it.
        shutil.copy(self.exe, self.root)
        shutil.copy(self.browser, self.root)
        # A real python.exe in python\, as in the package (a venv's python.exe only starts another one).
        (self.root / 'python').mkdir()
        base = Path(sys.base_prefix)
        for f in [base / 'python.exe', *base.glob('*.dll')]:
            shutil.copy(f, self.root / 'python')
        self.env = {**os.environ, 'PYTHONHOME': str(base)}
        self.port = free_port()
        self.log = self.root / 'runtime/logs/server.log'
        self.started = []
        self.addCleanup(self.cleanup)

    def cleanup(self):
        for process in self.started:
            if process.poll() is None:
                kill(process.pid)
        self.run_exe('--quit', wait=True)
        for _, pid in listeners(self.port):
            kill(pid)
        time.sleep(1)

    def run_exe(self, *args, wait=False):
        command = [str(self.root / 'CampusView.exe'), '--port', str(self.port), '--browser', str(self.root / 'browser.exe'), '--quiet', *args]
        process = subprocess.Popen(command, cwd=self.root, env=self.env)
        if wait:
            process.wait(60)
        else:
            self.started.append(process)
        return process

    def run_menu(self):
        process = subprocess.Popen([str(self.menu), str(self.root / 'CampusView.exe'), str(self.port), str(self.root / 'browser.exe')],
                                   cwd=self.root, env=self.env)
        self.started.append(process)
        return process

    def press(self, what):
        (self.root / 'command.txt').write_text(what)
        until(lambda: not (self.root / 'command.txt').exists())

    def remembered(self):
        try:
            return (self.root / 'runtime/launcher.ini').read_text().strip()
        except OSError:
            return None

    def opened(self):
        try:
            return (self.root / 'browser.exe.txt').read_text().splitlines()
        except OSError:
            return []

    def server(self):
        """(address, process id) once the server listens."""
        return next(iter(until(lambda: listeners(self.port))))

    def version(self):
        try:
            return Client(self.port).get('/api/version')[1]['name']
        except (OSError, ValueError):
            return None

    def host(self):
        """What the running server was told to listen on."""
        if REAL_LAN:
            return {x[0] for x in listeners(self.port)}
        try:
            return {(self.root / 'host.txt').read_text()} if listeners(self.port) else set()
        except OSError:
            return set()

    def said(self):
        return self.log.read_text(encoding='utf-8') if self.log.exists() else ''

    def test_start_open_again_and_quit(self):
        first = self.run_exe()
        until(self.opened)
        self.assertEqual(self.opened(), [f'--app=http://localhost:{self.port}/'])
        address, pid = self.server()
        self.assertEqual((address, self.version()), ('127.0.0.1', 'CampusView'), 'a new installation serves this PC only')
        self.assertEqual(visible_windows({pid, first.pid}), [], 'no black window')
        self.assertIn('bind=127.0.0.1', until(lambda: 'bind=' in self.said() and self.said()), 'what the window showed is in the log')

        self.run_exe(wait=True)                             # a second start only opens a window
        until(lambda: len(self.opened()) == 2)
        self.assertEqual(listeners(self.port), {(address, pid)})

        self.run_exe('--lan', 'on', wait=True)             # no outside order opens it to other PCs
        time.sleep(2)
        self.assertEqual((listeners(self.port), self.remembered()), ({(address, pid)}, 'lan=0'))

        self.run_exe('--quit', wait=True)                   # the installer and the uninstaller
        first.wait(30)
        until(lambda: not alive(pid))
        self.assertEqual(listeners(self.port), set())

    def test_the_menu_allows_other_pcs_and_turns_off(self):
        if not REAL_LAN:
            (self.root / 'server/server.py').write_text(NOTES_HOST, encoding='utf-8')
        menu = self.run_menu()
        until(lambda: self.host() == {'127.0.0.1'} and self.opened())
        pid = self.server()[1]

        folder = self.root / 'runtime/update'
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'state.json').write_text(json.dumps({'phase': 'download', 'at': int(time.time())}))
        self.press('lan')                                   # refused while an update runs
        until(lambda: '바꿀 수 없습니다' in self.said())
        self.assertEqual((self.server()[1], self.remembered()), (pid, 'lan=0'))
        self.press('off')                                   # asks first; --quiet answers no
        until(lambda: '그래도 끌까요' in self.said())
        self.assertIsNone(menu.poll())
        (folder / 'state.json').unlink()

        self.press('lan')
        until(lambda: self.host() == {'0.0.0.0'} and self.remembered() == 'lan=1')
        other = self.server()[1]
        self.assertNotEqual(other, pid)
        self.assertFalse(alive(pid))

        self.press('off')                                   # [끄기]
        menu.wait(30)
        until(lambda: not alive(other))
        self.assertEqual(listeners(self.port), set())

        menu = self.run_menu()                              # remembered
        until(lambda: self.host() == {'0.0.0.0'} and len(self.opened()) == 2)       # the window opens once it is ready
        self.press('lan')
        until(lambda: self.host() == {'127.0.0.1'} and self.remembered() == 'lan=0')
        until(self.version)

    def test_a_start_that_is_given_up_saves_nothing(self):
        with socket.socket() as other:
            other.bind(('127.0.0.1', self.port))
            other.listen()
            self.run_exe('--updated', '--lan', 'on', wait=True)
        self.assertIsNone(self.remembered())
        folder = self.root / 'runtime/update'
        folder.mkdir(parents=True)
        (folder / 'state.json').write_text(json.dumps({'phase': 'install', 'at': int(time.time())}))
        self.run_exe('--lan', 'on', wait=True)              # the person does not start it during an update
        self.assertIsNone(self.remembered())

    def test_ending_it_by_force_ends_the_server_but_not_what_the_server_started(self):
        (self.root / 'server/server.py').write_text(FAKE_SERVER, encoding='utf-8')
        first = self.run_exe()
        _, pid = self.server()
        child = int(until(lambda: (self.root / 'child.txt').exists() and (self.root / 'child.txt').read_text()))
        self.addCleanup(kill, child)
        kill(first.pid)
        until(lambda: not alive(pid), 15)
        self.assertTrue(alive(child), 'the update helper must outlive the server and this program')

    def test_a_server_that_dies_is_reported(self):
        first = self.run_exe()
        until(self.opened)
        kill(self.server()[1])
        first.wait(30)
        self.assertIn('서버가 꺼졌습니다', self.said())      # asked; --quiet answers no

    def test_the_port_in_use(self):
        with socket.socket() as other:
            other.bind(('127.0.0.1', self.port))
            other.listen()
            self.run_exe(wait=True)
        self.assertIn('다른 프로그램', self.said())
        self.assertEqual(self.opened(), [])

    def test_a_campusview_already_there_gets_only_a_window(self):
        (self.root / 'fake.py').write_text(FAKE_SERVER, encoding='utf-8')
        there = subprocess.Popen([sys.executable, 'fake.py', '--port', str(self.port)], cwd=self.root, stdout=subprocess.DEVNULL)
        self.addCleanup(kill, there.pid)
        until(self.version)
        self.addCleanup(lambda: kill(int((self.root / 'child.txt').read_text())))
        self.run_exe(wait=True)
        until(self.opened)
        self.assertIsNone(there.poll())
        self.assertEqual(len(listeners(self.port)), 1)

    def test_not_while_an_update_installs(self):
        folder = self.root / 'runtime/update'
        folder.mkdir(parents=True)
        (folder / 'state.json').write_text(json.dumps({'phase': 'install', 'at': int(time.time())}), encoding='utf-8-sig')
        self.run_exe(wait=True)
        self.assertEqual(listeners(self.port), set())
        self.assertIn('업데이트', self.said())

    def test_the_log_does_not_grow_without_end(self):
        self.log.parent.mkdir(parents=True)
        self.log.write_bytes(b'x' * (1024 * 1024 + 1))
        self.run_exe()
        self.server()
        until(lambda: self.log.with_name('server.log.1').exists() and self.log.stat().st_size < 100000)

    def test_a_server_the_update_helper_started_hands_over(self):
        """What happens after the helper of any version, 1.2.15 included, installed this one: it runs server.py itself
        and waits for started.json. Once it wrote its verdict, CampusView.exe serves, with the same access."""
        for host, lan in (('0.0.0.0', 'lan=1'), ('127.0.0.1', 'lan=0'))[0 if REAL_LAN else 1:]:
            with self.subTest(host=host):
                folder = self.root / 'runtime/update'
                folder.mkdir(parents=True, exist_ok=True)
                state = {'id': 'x', 'from': '1.0.0', 'to': '1.0.0', 'at': int(time.time()), 'phase': 'install'}
                (folder / 'state.json').write_text(json.dumps(state), encoding='utf-8-sig')
                (self.root / 'run.py').write_text(RUN, encoding='utf-8')
                old = subprocess.Popen([str(self.root / 'python/python.exe'), '-X', 'utf8', '-B', 'run.py', '--host', host, '--port', str(self.port),
                                        '--db', str(self.root / 'runtime/campus.sqlite3')], cwd=self.root, env=self.env,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self.started.append(old)
                until(lambda: (folder / 'started.json').exists() and self.version())
                time.sleep(3)
                self.assertIsNone(old.poll(), 'it stays until the helper has written its verdict')
                (folder / 'state.json').write_text(json.dumps({**state, 'phase': 'done'}), encoding='utf-8-sig')
                self.assertEqual(old.wait(30), 0)
                address, pid = until(lambda: {x for x in listeners(self.port) if x[1] != old.pid}).pop()
                until(self.version)
                self.assertEqual(address, host)
                until(lambda: self.remembered() == lan)          # saved once the launcher has seen it answer
                self.assertEqual(self.opened(), [], 'the screen that asked for the update is still open')
                self.run_exe('--quit', wait=True)
                until(lambda: not alive(pid))


class Handover(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.u = load('campus_update_install_handover', REPO / 'app/server/update_install.py')

    @unittest.skipUnless(os.name == 'nt', 'Windows only')
    def test_only_what_the_launcher_can_serve_the_same_way(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / 'runtime/campus.sqlite3'
            command = lambda **k: self.u.launcher_command(root, **{'db_path': db, 'host': '127.0.0.1', 'port': 8766, 'cert': None, **k})
            self.assertIsNone(command(), 'no CampusView.exe')
            (root / 'CampusView.exe').write_bytes(b'')
            self.assertEqual(command()[1:], ['--updated', '--after', str(os.getpid()), '--lan', 'off'])
            self.assertEqual(command(host='0.0.0.0')[-1], 'on')
            for other in (dict(port=9000), dict(host='192.0.2.1'), dict(cert=root / 'c.pem'), dict(db_path=root / 'other.sqlite3')):
                self.assertIsNone(command(**other), other)
            self.assertIsNone(self.u.hand_over_to_launcher(root, db, '127.0.0.1', 8766, None, mock.Mock()), 'no update under way')

    @unittest.skipUnless(os.name == 'nt', 'Windows only')
    def test_no_server_is_left_that_nobody_can_see(self):
        """CampusView.exe does not come up, or the helper writes no verdict: a server with a hidden window ends."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'CampusView.exe').write_bytes(b'')
            folder = root / 'runtime/update'
            folder.mkdir(parents=True)
            (folder / 'state.json').write_text(json.dumps({'phase': 'install', 'at': int(time.time())}))
            dead = mock.Mock(**{'poll.return_value': 1})
            alive_one = mock.Mock(**{'poll.return_value': None})
            for popen, hidden, stops in ((mock.Mock(side_effect=OSError('blocked')), True, True), (mock.Mock(return_value=dead), True, True),
                                         (mock.Mock(return_value=dead), False, False), (mock.Mock(return_value=alive_one), False, True)):
                stop = mock.Mock()
                env = {k: v for k, v in os.environ.items() if k != 'CAMPUSVIEW_LAUNCHER'}
                if hidden:
                    env['CAMPUSVIEW_LAUNCHER'] = '1'
                # START_WAIT: the verdict never comes
                with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(self.u.subprocess, 'Popen', popen), \
                        mock.patch.object(self.u, 'START_WAIT', -59):
                    self.u.hand_over_to_launcher(root, root / 'runtime/campus.sqlite3', '127.0.0.1', 8766, None, stop).join(30)
                self.assertEqual(stop.called, stops, (hidden, stops))


@unittest.skipUnless(os.name == 'nt', 'Windows only')
class Installer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.iss = (REPO / 'build/installer.iss').read_text(encoding='utf-8-sig')

    def test_the_icons_open_the_program_and_setup_can_close_it(self):
        for name in ('{autodesktop}\\CampusView 현황판', '{group}\\CampusView 현황판'):
            self.assertIn(f'Name: "{name}"; Filename: "{{app}}\\CampusView.exe"', self.iss)
        self.assertIn('Filename: "{app}\\CampusView.exe"; Description: "지금 현황판 시작하기"', self.iss)
        self.assertIn('Parameters: "--quit"', self.iss)
        self.assertIn('build-launcher.ps1', (REPO / 'build/build.ps1').read_text(encoding='ascii'))

    def test_the_closing_script(self):
        """PrepareToInstall's PowerShell, restricted to processes of this test so that nothing else is touched,
        run as from a PowerShell 7 parent (a PSModulePath Windows PowerShell 5.1 cannot use)."""
        body = re.search(r"Script := (.*?);\n  if Exec", self.iss, re.S).group(1)
        body = re.sub(r'^\s*//.*$', '', body, flags=re.M)
        body = body.replace("'" * 3 + ' + App + ' + "'" * 3, "''<APP>''")
        script = ''.join(part.replace("''", "'") for part in re.findall(r"'((?:[^']|'')*)'", body))
        everything = '@(Get-CimInstance Win32_Process)'
        self.assertEqual(script.count('Get-CimInstance'), 2)            # the list, and each one again before it is ended
        self.assertEqual(script.count("Get-CimInstance Win32_Process -Filter ('ProcessId=' + $_.ProcessId)"), 1)
        self.assertNotIn('Stop-Process', script)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            base, tmp_path = Path(sys.base_prefix), Path(tmp).resolve()
            roots = [tmp_path / "홍 길동's [1]", tmp_path / '다른 폴더']
            for root in roots:
                (root / 'server').mkdir(parents=True)
                (root / 'python').mkdir()
                for f in [base / 'python.exe', *base.glob('*.dll')]:
                    shutil.copy(f, root / 'python')
                (root / 'server/server.py').write_text('import time; time.sleep(60)')
                # another name for the mark, so that test_update_install, running beside this, does not count these servers
                (root / 'PACKAGE-INFO.test').write_text('{}')
            self.assertEqual(script.count('PACKAGE-INFO.json'), 2)
            script = script.replace('PACKAGE-INFO.json', 'PACKAGE-INFO.test')
            self.assertIn("$app = '<APP>'", script)
            script = script.replace('<APP>', str(roots[0]).replace("'", "''"))
            ours = f"Where-Object {{ $_.ExecutablePath -and $_.ExecutablePath.StartsWith('{tmp_path}') }}"
            only = f'@(Get-CimInstance Win32_Process | {ours})'
            # as if each number had passed to another process while --quit was waited for
            reused = (f'@(Get-CimInstance Win32_Process | {ours} | ForEach-Object {{ [pscustomobject]@{{ Name = $_.Name; ProcessId = $_.ProcessId; '
                      'CommandLine = $_.CommandLine; ExecutablePath = $_.ExecutablePath; CreationDate = $_.CreationDate.AddSeconds(-5) } })')
            # (which folder, how it was started, exit code, ended)
            for which, args, listed, code, ended in ((0, ['server\\server.py', '--host', '0.0.0.0'], only, 10, True),
                                                     (0, ['server/server.py', '--host=0.0.0.0'], only, 10, True),
                                                     (0, ['server\\server.py', '--host', '127.0.0.1'], only, 0, True),
                                                     (1, ['server\\server.py', '--host', '0.0.0.0'], only, 0, True),
                                                     (0, ['server\\server.py', '--host', '127.0.0.1'], reused, 0, False)):
                with self.subTest(which=which, args=args, ended=ended):
                    server = subprocess.Popen([str(roots[which] / 'python/python.exe'), *args], cwd=roots[which],
                                              env={**os.environ, 'PYTHONHOME': str(base)})
                    try:
                        time.sleep(2)
                        with pwsh7_modules(tmp_path / f'ps7-{time.monotonic_ns()}'):
                            done = subprocess.run([POWERSHELL, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command',
                                                   script.replace(everything, listed)], capture_output=True, timeout=120)
                        self.assertEqual(done.returncode, code, done.stderr)
                        if ended:
                            server.wait(15)
                        else:
                            self.assertIsNone(server.poll())
                    finally:
                        server.kill()
                        server.wait(30)


if __name__ == '__main__':
    unittest.main()
