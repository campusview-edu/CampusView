"""One-click update of an installed CampusView, asked for by an administrator.

backup -> download the installer of this project's latest GitHub release -> check its SHA-256 ->
hand over to update_helper.ps1, which waits for this server to end, installs silently, and starts
the server again with the same command line. That server then hands over to CampusView.exe
(hand_over_to_launcher), which also brings schools updating from before CampusView.exe to it.
If anything fails the old program keeps running, or is put back and started again.
Nothing here takes an address, a path or a command from a request.

The work folder is <data folder>/update: state.json (what the screen reads), the downloaded
installer, the copy of the old program, and the helper's log.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

REPO = 'campusview-edu/CampusView'
RELEASE_API = f'https://api.github.com/repos/{REPO}/releases/latest'
DOWNLOADS = f'https://github.com/{REPO}/releases/download/'
ASSET_HOSTS = ('objects.githubusercontent.com', 'release-assets.githubusercontent.com')   # where GitHub sends a download
APP_ID = '{6F1B6C1E-4C2A-4E43-9C55-2E1C7A0B8D41}_is1'      # AppId in build/installer.iss
TAG = re.compile(r'v\d{1,4}\.\d{1,4}\.\d{1,4}')
MAX_SETUP = 300 * 1024 * 1024
SPARE = 400 * 1024 * 1024       # the installer, a copy of the program and the new files
DOWNLOAD_DEADLINE = 30 * 60
TIMEOUT = 30
READY_WAIT = 30
RESTART_EXIT = 75               # the launchers close their window on this exit code instead of waiting for a key
SETUP_WAIT = 15 * 60            # the helper gives the installer this long
START_WAIT = 3 * 60             # and a started server this long to say it is ready
STALE = 30 * 60                 # an installation that reported nothing for this long is over, however it ended
PROGRAM_DIRS = ('server', 'dist', 'tools', 'python', 'demo')
WINDOW = 'Normal'               # the restarted server's console window
LAUNCHER = 'CampusView.exe'     # app/launcher: starts the server without a window
USUAL_PORT = 8766

RUNNING_PHASES = ('backup', 'download', 'verify', 'prepare', 'install')
MESSAGES = {
    'backup': '업데이트 전 백업을 만들지 못해 중단했습니다. 지금 버전이 그대로 돌아갑니다.',
    'release': 'GitHub에서 최신 설치 파일 정보를 받지 못했습니다. 인터넷 연결을 확인해 주세요.',
    'older': '내려받을 수 있는 버전이 지금 버전보다 새롭지 않습니다.',
    'nofile': '이 릴리스에는 설치 파일이나 검사값(SHA-256) 파일이 없어 설치하지 않았습니다.',
    'download': '설치 파일을 내려받지 못했습니다. 인터넷 연결을 확인해 주세요.',
    'checksum': '내려받은 설치 파일의 검사값(SHA-256)이 달라 설치하지 않았습니다.',
    'space': '디스크에 남은 공간이 모자라 업데이트하지 않았습니다(400MB 이상 필요).',
    'others': '서버 PC에 CampusView 서버가 하나 더 켜져 있어 업데이트하지 않았습니다. 설치하면서 그 서버가 닫히거나 설치가 걸릴 수 있습니다. 그 서버를 끄고(시계 옆 CampusView 아이콘의 [끄기], 검은 창으로 켰다면 그 창 닫기) 다시 해 주세요.',
    'others_unknown': '서버 PC에 다른 CampusView 서버가 켜져 있는지 확인하지 못해 업데이트하지 않았습니다.',
    'stuck': '예전 서버가 닫히지 않아 설치하지 않았습니다. 서버 PC에서 시계 옆 CampusView 아이콘의 [끄기]를 누르고(검은 창은 닫고) 바로가기로 다시 켜 주세요.',
    'helper': '업데이트 도우미(PowerShell)를 켜지 못했습니다. 보안 프로그램이나 정책이 막았을 수 있습니다. 설치 파일을 직접 내려받아 설치해 주세요.',
    'interrupted': '업데이트 중에 서버가 꺼져 중단되었습니다. 다시 해 주세요.',
    'copy': '지금 프로그램의 복사본을 만들지 못해 설치하지 않았습니다. 예전 버전을 다시 켰습니다.',
    'installer': '설치 프로그램이 실패했습니다. 예전 버전으로 되돌려 다시 켰습니다.',
    'version': '설치한 뒤에도 버전이 바뀌지 않아 예전 버전으로 되돌려 다시 켰습니다.',
    'start': '새 버전의 서버가 켜지지 않아 예전 버전으로 되돌려 다시 켰습니다.',
    'helper_error': '업데이트 도중 문제가 생겼습니다. 예전 버전을 다시 켰습니다.',
    'restore': '업데이트에 실패했고 예전 버전으로 되돌리거나 다시 켜지 못했을 수 있습니다. 서버 PC에서 설치 파일을 다시 실행해 주세요.',
    'unknown': '업데이트 결과를 확인하지 못했습니다. 지금 버전을 확인해 주세요.',
    'unexpected': '예상하지 못한 문제로 중단했습니다. 지금 버전이 그대로 돌아갑니다.',
}


MAY_HAVE_RUN = ('start', 'helper_error', 'restore')     # the new version may have started and changed the data


class Failed(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class Busy(Exception):
    pass


def version_tuple(text):
    m = re.match(r'v?(\d+)\.(\d+)\.(\d+)', text or '')
    return tuple(int(x) for x in m.groups()) if m else None


def package(root):
    try:
        info = json.loads((Path(root) / 'PACKAGE-INFO.json').read_text(encoding='utf-8-sig'))
        return info if isinstance(info, dict) else {}
    except (OSError, ValueError):
        return {}


# ------------------------------------------------------------ may this installation update itself

def installed_by_setup(root):
    """True only for the folder the installer of this user registered. A ZIP copy has no such entry."""
    if os.name != 'nt':
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf'Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_ID}') as key:
            where = winreg.QueryValueEx(key, 'InstallLocation')[0]
    except OSError:
        return False
    same = lambda p: os.path.normcase(os.path.realpath(p))
    return bool(where) and same(where) == same(root)


def why_not(root, db_path):
    """None when the button may be shown, otherwise the reason the screen shows instead."""
    info = package(root)
    version = str(info.get('version') or '')
    if not re.fullmatch(r'\d+\.\d+\.\d+', version) or version == '0.0.0':      # 0.0.0-abc1234 is a test build
        return '개발용 실행이라 여기서 업데이트할 수 없습니다.'
    if os.name != 'nt' or not installed_by_setup(root):
        return '설치 프로그램으로 설치한 곳이 아니어서(ZIP 설치 등) 여기서 업데이트할 수 없습니다. 새 버전을 내려받아 옮겨 주세요.'
    if info.get('school') != 'sample':
        # The public installer carries the sample school's school.js, data.js and seed files.
        return '이 학교 전용으로 만든 설치본이라, 공개 설치 파일을 덮으면 학교 설정 파일이 가상 학교 것으로 바뀝니다. 학교용 설치본을 만든 담당자에게 새 버전을 받으세요.'
    data = Path(db_path).resolve()
    if any(data.is_relative_to((Path(root) / d).resolve()) for d in PROGRAM_DIRS):
        return '자료 파일이 프로그램 폴더 안에 있어 여기서 업데이트할 수 없습니다.'
    return None


def other_servers():
    """CampusView servers on this PC other than this one: the installer's PrepareToInstall would end them too."""
    if os.name != 'nt':
        return 0
    script = ("$ErrorActionPreference = 'Stop'; $env:PSModulePath = \"$PSHOME\\Modules\"; "
              "@(Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'python.exe' -and $_.ProcessId -ne " + str(os.getpid()) +
              " -and $_.CommandLine -match 'server[\\\\/]+server\\.py' -and $_.ExecutablePath -and "
              "[IO.File]::Exists([IO.Path]::Combine([IO.Path]::GetDirectoryName([IO.Path]::GetDirectoryName($_.ExecutablePath)), 'PACKAGE-INFO.json')) }).Count")
    try:
        done = subprocess.run([powershell(), '-NoProfile', '-NonInteractive', '-Command', script], capture_output=True, timeout=60, stdin=subprocess.DEVNULL, env=powershell_env())
    except (OSError, subprocess.TimeoutExpired):
        raise Failed('others_unknown') from None
    # A question that could not be answered is not the answer "none".
    if done.returncode != 0 or not done.stdout.strip().isdigit():
        raise Failed('others_unknown')
    return int(done.stdout)


def named_files(argv, cwd):
    """The certificate, key and database this server was started with: the helper never copies or deletes them."""
    found = []
    for i, word in enumerate(argv):
        name, equals, value = word.partition('=')
        if len(name) > 2 and any(option.startswith(name) for option in ('--cert', '--key', '--db')):
            value = value if equals else argv[i + 1] if i + 1 < len(argv) else ''
            if value:
                found.append(str((Path(cwd) / value).resolve()))
    return found


def powershell_env():
    """Without PSModulePath, Windows PowerShell 5.1 builds its own. One inherited from a PowerShell 7 parent makes it
    pick 7's modules, which it cannot load (Get-FileHash, Get-CimInstance 'not recognized')."""
    return {k: v for k, v in os.environ.items() if k.upper() != 'PSMODULEPATH'}


def powershell():
    return str(Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe')


# ------------------------------------------------------------ GitHub only

def allowed_url(url):
    try:
        p = urlsplit(url)
        if p.scheme != 'https' or p.username or p.password or p.port not in (None, 443):
            return False
    except ValueError:
        return False
    if p.hostname == 'api.github.com':
        return p.path.startswith(f'/repos/{REPO}/releases')
    if p.hostname == 'github.com':
        return p.path.startswith(f'/{REPO}/releases/') and '..' not in p.path
    return p.hostname in ASSET_HOSTS


class _Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed_url(newurl):
            raise Failed('download')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_url(url, timeout=TIMEOUT):
    if not allowed_url(url):
        raise Failed('download')
    request = urllib.request.Request(url, headers={'User-Agent': 'CampusView-update', 'Accept': 'application/vnd.github+json' if 'api.github.com' in url else '*/*'})
    return urllib.request.build_opener(_Redirects).open(request, timeout=timeout)


def setup_name(version):
    return f'CampusView-Setup-{version}-sample.exe'


def find_release(current):
    """The latest release's version and the two addresses, built from the fixed repository, the tag and the file name."""
    try:
        with open_url(RELEASE_API) as res:
            body = json.loads(res.read(2 * 1024 * 1024))
        tag, names = body.get('tag_name'), {a.get('name') for a in body.get('assets') or []}
    except (OSError, ValueError, AttributeError, TypeError):
        raise Failed('release') from None
    if not isinstance(tag, str) or not TAG.fullmatch(tag):
        raise Failed('release')
    version = tag[1:]
    if not version_tuple(current) or version_tuple(version) <= version_tuple(current):
        raise Failed('older')
    name = setup_name(version)
    if not {name, name + '.sha256'} <= names:
        raise Failed('nofile')
    return {'version': version, 'name': name, 'setup': f'{DOWNLOADS}{tag}/{name}', 'sha': f'{DOWNLOADS}{tag}/{name}.sha256'}


def expected_hash(release):
    try:
        with open_url(release['sha']) as res:
            words = res.read(1024).decode('ascii').split()
    except (OSError, ValueError):
        raise Failed('download') from None
    if not words or not re.fullmatch(r'[0-9a-fA-F]{64}', words[0]) or len(words) > 1 and words[1].lstrip('*') != release['name']:
        raise Failed('checksum')
    return words[0].lower()


def download(url, target):
    """Returns the SHA-256 of what was written. A file that stops short simply fails the check."""
    digest, size, end = hashlib.sha256(), 0, time.monotonic() + DOWNLOAD_DEADLINE
    try:
        with open_url(url) as res, open(target, 'wb') as out:
            while chunk := res.read(256 * 1024):
                size += len(chunk)
                if size > MAX_SETUP or time.monotonic() > end:
                    raise Failed('download')
                digest.update(chunk)
                out.write(chunk)
    except Failed:
        raise
    except Exception:       # a broken connection raises several unrelated types
        raise Failed('download') from None
    return digest.hexdigest()


# ------------------------------------------------------------ the state the screen reads

def work_folder(db_path):
    return Path(db_path).resolve().parent / 'update'


def patiently(action):
    """On Windows a file that someone is reading (the screen's question, a virus scanner) cannot be replaced, and
    one being replaced cannot be read, for a moment."""
    for _ in range(50):
        try:
            return action()
        except PermissionError:
            time.sleep(.1)
    return action()


def read_state(folder):
    try:
        state = json.loads(patiently(lambda: (folder / 'state.json').read_text(encoding='utf-8-sig')))
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def write_json(path, data):
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps(data), encoding='ascii')
    patiently(lambda: os.replace(temp, path))


def started(db_path, version):
    """The server says it is ready to answer: the helper waits for this before it calls the update a success."""
    folder = work_folder(db_path)
    if folder.is_dir():
        try:
            write_json(folder / 'started.json', {'version': version, 'pid': os.getpid()})
        except OSError:
            pass


def launcher_command(root, db_path, host, port, cert):
    """How CampusView.exe would serve what this server serves, or None when it cannot (other data file, port, certificate)."""
    exe = Path(root) / LAUNCHER
    if os.name != 'nt' or not exe.is_file() or cert or host not in ('127.0.0.1', '0.0.0.0') or port != USUAL_PORT:
        return None
    if Path(db_path).resolve() != (Path(root) / 'runtime/campus.sqlite3').resolve():
        return None
    command = [str(exe), '--updated', '--after', str(os.getpid()), '--lan', 'on' if host == '0.0.0.0' else 'off']
    return command + (['--port', str(port)] if port != 8766 else [])


def hand_over_to_launcher(root, db_path, host, port, cert, stop):
    """A server the update helper started (from any earlier version, so also without CampusView.exe) ends once the
    helper has written its verdict, and CampusView.exe serves in its place. Call before started(): the helper waits for
    that. Returns the waiting thread, or None."""
    folder = work_folder(db_path)
    state = read_state(folder)
    command = launcher_command(root, db_path, host, port, cert)
    if not command or state.get('phase') != 'install' or time.time() - state.get('at', 0) > STALE:
        return None

    def wait():
        end = time.monotonic() + START_WAIT + 60
        # Without a verdict in time (the helper is gone) it hands over all the same: this server may have no window.
        while read_state(folder).get('phase') not in ('done', 'failed') and time.monotonic() < end:
            time.sleep(.5)
        time.sleep(2)       # the open screen reads the verdict
        try:
            launcher = subprocess.Popen(command, cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
            time.sleep(2)   # it waits for this process to end, unless a security program or a fault ends it first
            problem = None if launcher.poll() is None else f'it ended with {launcher.poll()}'
        except OSError as e:
            problem = e
        if problem is not None:
            print(f'Update: could not start {LAUNCHER}: {problem}', flush=True)
            # Started for CampusView.exe this server has a hidden window: nobody could see it or turn it off.
            if not os.environ.get('CAMPUSVIEW_LAUNCHER'):
                return
        stop()

    thread = threading.Thread(target=wait, daemon=True)
    thread.start()
    return thread


def launch_helper(folder, plan):
    """Start update_helper.ps1 outside the server's console, so it outlives the server and its window."""
    script = folder / 'update_helper.ps1'
    shutil.copyfile(Path(__file__).with_name('update_helper.ps1'), script)      # the installer replaces the original
    write_json(folder / 'plan.json', plan)
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
    command = [powershell(), '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', str(script), '-Plan', str(folder / 'plan.json')]
    return subprocess.Popen(command, cwd=folder, env=powershell_env(), creationflags=flags, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Updater:
    """One per server. `backup` makes a backup or raises; `stop` ends serve_forever."""

    def __init__(self, root, db_path, backup, stop):
        self.root, self.db_path, self.backup, self.stop = Path(root), Path(db_path), backup, stop
        self.folder = work_folder(db_path)
        self.restarting = False
        self.thread = None
        self._lock = threading.Lock()

    def why_not(self):
        return why_not(self.root, self.db_path)

    @contextmanager
    def held(self):
        """No update is running, and none starts while this is held (reset.py). Raises Busy."""
        with self._lock:
            now = self.progress()
            if self.thread is not None and self.thread.is_alive() or now and now['phase'] in RUNNING_PHASES:
                raise Busy
            yield

    def progress(self):
        """None when no update was ever started here; otherwise phase, versions and a message for people."""
        state = read_state(self.folder)
        phase = state.get('phase')
        if not phase:
            return None
        alive = self.thread is not None and self.thread.is_alive()
        if phase in RUNNING_PHASES and not alive:
            old = time.time() - state.get('at', 0) > STALE
            if phase != 'install':
                state = {**state, 'phase': 'failed', 'code': 'interrupted'}
            elif old:
                done = package(self.root).get('version') == state.get('to')
                state = {**state, 'phase': 'done' if done else 'failed', 'code': '' if done else 'unknown'}
        code, message = state.get('code') or '', ''
        if state['phase'] == 'failed':
            message = MESSAGES.get(code, MESSAGES['unexpected'])
            if code in MAY_HAVE_RUN and state.get('backup'):
                message += ' ' + self._way_back(state['backup'])
        return {'id': state.get('id'), 'phase': state['phase'], 'from': state.get('from'), 'to': state.get('to'), 'at': state.get('at'),
                'message': message, 'code': code}

    def _way_back(self, backup):
        """The data is never put back by itself: whoever reads this decides."""
        data = self.db_path.resolve()
        # 05-Restore.cmd knows only the usual data file and backups folder, and lists backups by their time
        usual = data == (self.root / 'runtime/campus.sqlite3').resolve() and Path(backup).resolve().parent == (self.root / 'backups').resolve()
        when = re.search(r'(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)(\d\d)', Path(backup).name)
        listed = '{}-{}-{} {}:{}:{}'.format(*when.groups()) if when else Path(backup).name
        how = (f'서버를 끄고(시계 옆 CampusView 아이콘의 [끄기]) 설치 폴더의 05-Restore.cmd를 실행해 {listed} 백업을 고르세요.' if usual
               else f'서버를 끄고 자료 파일 {data} 과 그 -wal, -shm 파일을 다른 곳에 옮긴 뒤, 백업 파일을 {data.name} 이름으로 복사하세요.')
        return ('새 버전이 자료 형식을 바꾼 뒤에 멈췄을 수 있습니다. 자료는 자동으로 되돌리지 않았습니다. 화면에 문제가 없으면 그대로 쓰고, '
                f'문제가 있으면 업데이트 전 백업으로 되돌릴 수 있습니다(그 뒤에 넣은 내용은 사라집니다). 백업 파일: {backup} / 방법: {how}')

    def start(self):
        with self._lock:
            now = self.progress()
            if self.thread is not None and self.thread.is_alive() or now and now['phase'] in RUNNING_PHASES:
                raise Busy
            self.folder.mkdir(parents=True, exist_ok=True)
            state = {'id': f'{int(time.time() * 1000):x}', 'from': package(self.root).get('version'), 'to': None}
            self._phase(state, 'backup')
            self.thread = threading.Thread(target=self._run, args=(state,), daemon=True)
            self.thread.start()
            return state['id']

    def _phase(self, state, phase, code=''):
        state.update(phase=phase, code=code, at=int(time.time()))
        write_json(self.folder / 'state.json', state)

    def _run(self, state):
        setup = None
        try:
            try:
                made = self.backup()
                if made:
                    state['backup'] = str(made)
            except Exception as e:
                print(f'Update: backup failed: {e}', flush=True)
                raise Failed('backup') from None
            self._phase(state, 'download')
            # the download may be on one drive and the program on another
            if min(shutil.disk_usage(where).free for where in (self.folder, self.root)) < SPARE:
                raise Failed('space')
            release = find_release(state['from'])
            state['to'] = release['version']
            self._phase(state, 'download')
            expected = expected_hash(release)
            for old in self.folder.glob('CampusView-Setup-*'):
                old.unlink(missing_ok=True)
            setup = self.folder / release['name']
            actual = download(release['setup'], setup)
            self._phase(state, 'verify')
            if actual != expected:
                raise Failed('checksum')
            self._phase(state, 'prepare')
            if other_servers():
                raise Failed('others')
            self._hand_over(state, setup, expected)
        except Failed as e:
            self._fail(state, e.code, setup)
        except Exception as e:      # whatever happens, this server keeps running and the screen is told
            print(f'Update failed: {type(e).__name__}: {e}', flush=True)
            self._fail(state, 'unexpected', setup)

    def _fail(self, state, code, setup):
        if setup:
            setup.unlink(missing_ok=True)
        self._phase(state, 'failed', code)

    def _hand_over(self, state, setup, expected):
        ready, go = self.folder / 'ready', self.folder / 'go'
        for f in (ready, go, self.folder / 'started.json'):
            f.unlink(missing_ok=True)
        plan = {'id': state['id'], 'from': state['from'], 'to': state['to'], 'root': str(self.root.resolve()), 'work': str(self.folder),
                'installer': str(setup), 'sha256': expected, 'pid': os.getpid(),
                # started by CampusView.exe: no window flashes up before that takes over again
                'window': 'Hidden' if os.environ.get('CAMPUSVIEW_LAUNCHER') and (self.root / LAUNCHER).is_file() else WINDOW,
                # exactly how this server was started: host, port, database, certificate
                'python': sys.executable, 'arguments': subprocess.list2cmdline(sys.orig_argv[1:]), 'cwd': os.getcwd(),
                'keep': named_files(sys.orig_argv[1:], os.getcwd()), 'backup': state.get('backup', ''),
                'setupSeconds': SETUP_WAIT, 'startSeconds': START_WAIT}
        try:
            helper = launch_helper(self.folder, plan)
        except OSError:
            raise Failed('helper') from None
        end = time.monotonic() + READY_WAIT
        while not ready.exists():
            if time.monotonic() > end or helper.poll() is not None:
                helper.kill()
                raise Failed('helper')
            time.sleep(.2)
        if helper.poll() is not None:
            raise Failed('helper')
        self._phase(state, 'install')
        go.write_text('go', encoding='ascii')
        print('Update: closing this server to install the new version. It will start again by itself.', flush=True)
        time.sleep(1.5)        # let an open screen read 'install'
        if helper.poll() is not None:       # without it nobody would start the server again
            raise Failed('helper')
        self.restarting = True
        self.stop()
