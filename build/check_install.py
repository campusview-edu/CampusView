"""설치 확인: 예전 버전 위에 새 버전을 덮어 설치해도 학교 자료가 남는지 실제 설치 파일로 확인합니다.

    python -X utf8 build/check_install.py --old CampusView-Setup-1.2.10-sample.exe --new out/CampusView-Setup-...exe

순서: 예전 버전 설치 → 관리자 계정과 가상 자료 넣기 → 서버를 켠 채 새 버전 설치 → 자료 확인 →
알림 프로그램 실행 → 백업·되돌리기 → 학교망 주소로 접속 → 예전 버전으로 돌아가기 → 제거한 뒤에도 자료가 남는지 확인.
설치 폴더는 임시 폴더이고 이름에 한글과 빈칸을 넣습니다(선생님 PC의 사용자 이름이 한글인 경우가 많습니다).
--old/--new에 설치 파일 대신 압축을 푼 폴더를 주면 윈도우가 아니어도 자료 부분을 미리 볼 수 있습니다.
CampusView가 쓰는 8766 포트가 비어 있어야 합니다. 이미 CampusView를 쓰는 PC에서는 돌리지 마세요(설치 파일이 켜진 서버를 닫습니다).
"""
import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

WINDOWS = os.name == 'nt'
RUNNING = []             # 켜 둔 서버. 중간에 실패해도 남기지 않고 닫습니다
PORT = 8766
ADMIN = {'username': 'install-check', 'password': 'virtual-pass-1234'}
SCHOOL = '설치확인 가상학교'
PERSON = {'name': '홍가상', 'dept': '가상연구부', 'position': '교사', 'mobile': '010-0000-0000', 'active': True}
PRINTER = {'name': '확인용 프린터', 'model': '가상 LP-1', 'ip': '192.0.2.77', 'status': '사용'}


class Client:
    def __init__(self, host='localhost'):
        self.base, self.cookie, self.csrf = f'http://{host}:{PORT}', '', ''

    def raw(self, path, data=None):
        headers = {'Cookie': self.cookie, 'Origin': self.base, 'X-CSRF-Token': self.csrf}
        if data is not None:
            headers['Content-Type'] = 'application/json'
        request = urllib.request.Request(self.base + path, None if data is None else json.dumps(data).encode(), headers)
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=60) as r:
            if r.headers.get('Set-Cookie'):
                self.cookie = r.headers['Set-Cookie'].split(';')[0]
            return r.read()

    def call(self, path, data=None):
        try:
            return json.loads(self.raw(path, data))
        except urllib.error.HTTPError as e:
            raise SystemExit(f'실패: {path} {e.code} {e.read().decode("utf-8", "replace")[:300]}')

    def sign(self, path):
        self.csrf = self.call(path, ADMIN)['csrfToken']
        return self


def step(text):
    print(f'[{time.strftime("%H:%M:%S")}] {text}', flush=True)


def check(ok, text):
    if not ok:
        raise SystemExit(f'실패: {text}')
    print(f'    확인: {text}', flush=True)


def listening(host='127.0.0.1'):
    try:
        socket.create_connection((host, PORT), timeout=1).close()
        return True
    except OSError:
        return False


def until(test, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if test():
            return True
        time.sleep(.5)
    return False


def install(source, app):
    if source.is_dir():                                   # 미리 보기: 설치 파일처럼 runtime·backups는 두고 덮어씁니다
        shutil.copytree(source, app, dirs_exist_ok=True, ignore=shutil.ignore_patterns('runtime', 'backups'))
        return
    log = app.parent / f'{source.stem}.log'
    done = subprocess.run([str(source), '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/CURRENTUSER', f'/DIR={app}', f'/LOG={log}'], timeout=300)
    if done.returncode:
        print(log.read_text(encoding='utf-8', errors='replace')[-3000:])
        raise SystemExit(f'실패: 설치 프로그램이 {done.returncode}로 끝났습니다.')


def launch(app, name, answers=None):
    """00~05 실행 파일을 더블클릭한 것처럼 돌립니다. 윈도우가 아니면 같은 일을 하는 파이썬 파일을 바로 부릅니다."""
    if WINDOWS:
        command = ['cmd', '/c', str(app / f'{name}.cmd')]
    else:
        script = {'01-Start-Local': ['server/server.py', '--host', '127.0.0.1'], '02-Start-LAN': ['server/server.py', '--host', '0.0.0.0'],
                  '03-Backup': ['tools/backup.py'], '05-Restore': ['tools/restore.py']}[name]
        command = [sys.executable, '-X', 'utf8', '-B', *script]
    if answers is None:
        return subprocess.Popen(command, cwd=app, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    done = subprocess.run(command, cwd=app, input=answers.encode('utf-8'), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
    return done.stdout.decode('utf-8', 'replace')


def start(app, name='01-Start-Local'):
    process = launch(app, name)
    RUNNING.append(process)
    if not until(listening, 60):
        raise SystemExit(f'실패: {name}으로 서버가 켜지지 않았습니다.')
    return process


def close(process):
    if WINDOWS:
        subprocess.run(['taskkill', '/T', '/F', '/PID', str(process.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        process.kill()
    process.wait(30)


def stop(process):
    close(process)
    RUNNING.remove(process)
    check(until(lambda: not listening(), 30), '서버가 꺼짐')


def same_data(admin):
    check(admin.call('/api/plans/branding')['name'] == SCHOOL, '학교 이름이 그대로')
    people = [p for p in admin.call('/api/staff/data')['staff'] if p['name'] == PERSON['name']]
    check(len(people) == 1, '교직원이 그대로')
    check(PERSON['mobile'] in json.dumps(admin.call('/api/staff/private?part=contacts')), '암호화한 휴대전화가 풀림')
    check(any(p['name'] == PRINTER['name'] and p.get('ip') == PRINTER['ip'] for p in admin.call('/api/devices/printers')['printers']), '프린터가 그대로')


def tray(app, admin, folder):
    exe = folder / 'CampusTray.exe'
    exe.write_bytes(admin.raw('/CampusTray.exe'))
    check(exe.read_bytes()[:2] == b'MZ' and exe.stat().st_size == (app / 'dist/CampusTray.exe').stat().st_size, '알림 프로그램을 서버에서 내려받음')
    process = subprocess.Popen([str(exe), '--data', str(folder / 'tray')])
    time.sleep(8)
    alive = process.poll() is None
    subprocess.run(['taskkill', '/F', '/PID', str(process.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    check(alive, '알림 프로그램이 켜진 채로 있음(8초)')


def trial(app):
    """처음 설치한 학교가 가장 먼저 누르는 체험 학교가 느리지 않은지."""
    begun = time.time()
    server = start(app)
    print(f'    서버가 켜지는 데 {time.time() - begun:.1f}초', flush=True)
    for name in ('켜자마자 누른 체험', '두 번째 체험'):
        begun = time.time()
        Client().call('/api/trial/enter', {'role': 'teacher', 'fresh': True})
        took = time.time() - begun
        check(took < 15, f'{name} {took:.1f}초')
    stop(server)


def run(old, new, folder, version):
    step('새 버전을 처음 설치한 학교')
    fresh = folder / '처음 설치'
    install(new, fresh)
    trial(fresh)

    app = folder / '캠퍼스 뷰'
    step('예전 버전 설치')
    install(old, app)
    server = start(app)
    admin = Client().sign('/api/setup')
    before = admin.call('/api/version')['version']
    admin.call('/api/plans/branding', {'name': SCHOOL})
    admin.call('/api/staff/admin/save', {'kind': 'staff', 'item': PERSON})
    admin.call('/api/devices/printers', PRINTER)
    structure = admin.call('/api/state')
    same_data(admin)
    launch(app, '03-Backup', '\n')                        # 예전 버전은 문구가 달라 파일이 생겼는지로 봅니다
    check(len(list((app / 'backups').glob('campus-*.sqlite3'))) == 1, f'{before}에서 백업')

    step(f'{before} 서버를 켠 채 새 버전 설치')
    if new.is_dir():
        stop(server)                                      # 켜진 서버를 닫는 일은 설치 파일이 합니다
    install(new, app)
    check(until(lambda: not listening(), 10), '설치 프로그램이 켜져 있던 서버를 닫음')
    server = start(app)
    admin = Client().sign('/api/login')
    after = admin.call('/api/version')['version']
    check(after == version if version else after != before, f'버전이 바뀜({before} → {after})')
    same_data(admin)
    now = admin.call('/api/state')
    check((len(now['cameras']), len(now['structure']['buildings'])) == (len(structure['cameras']), len(structure['structure']['buildings'])), 'CCTV와 건물 수가 그대로')
    if WINDOWS and not new.is_dir():
        step('알림 프로그램')
        tray(app, admin, folder)

    step('백업하고 되돌리기')
    out = launch(app, '03-Backup', '\n')
    check('백업했습니다' in out, '03-Backup.cmd')
    admin.call('/api/plans/branding', {'name': '잘못 바꾼 이름'})
    check('서버가 켜져 있습니다' in launch(app, '05-Restore', '\n'), '서버가 켜져 있으면 되돌리지 않음')
    stop(server)
    out = launch(app, '05-Restore', '1\n예\n\n')
    if '되돌렸습니다' not in out:
        print(out)
    check('되돌렸습니다' in out, '05-Restore.cmd')

    step('학교망 공유로 켜기')
    server = start(app, '02-Start-LAN')
    same_data(Client().sign('/api/login'))
    address = next((a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET) if not a[4][0].startswith('127.')), None)
    if address:
        check(b'<html' in Client(address).raw('/').lower(), '서버 PC의 학교망 주소로 접속')
    else:
        print('    건너뜀: 이 컴퓨터에 네트워크 주소가 없습니다.')
    stop(server)

    step(f'{before}로 돌아가기')
    install(old, app)
    listed = sorted(p.name for p in (app / 'backups').glob('*.sqlite3'))
    out = launch(app, '05-Restore', f'{len(listed)}\n예\n\n')      # 목록은 새것부터라 맨 끝이 업그레이드 전 백업입니다
    if '되돌렸습니다' not in out:
        print(out)
    check('되돌렸습니다' in out, '업그레이드 전 백업을 되돌림')
    server = start(app)
    admin = Client().sign('/api/login')
    check(admin.call('/api/version')['version'] == before, f'{before}로 켜짐')
    same_data(admin)
    stop(server)

    if WINDOWS and not new.is_dir():
        step('제거')
        subprocess.run([str(app / 'unins000.exe'), '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART'], timeout=300)
        check(until(lambda: not (app / 'server/server.py').exists(), 60), '프로그램 파일이 지워짐')
        check((app / 'runtime/campus.sqlite3').exists() and any((app / 'backups').glob('*.sqlite3')), '자료와 백업은 남음')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--old', required=True, type=Path)
    parser.add_argument('--new', required=True, type=Path)
    parser.add_argument('--version', default='', help='설치 뒤 나와야 하는 버전')
    args = parser.parse_args()
    if listening():
        raise SystemExit(f'{PORT} 포트를 쓰는 프로그램이 있습니다. 끄고 다시 하세요.')
    with tempfile.TemporaryDirectory(prefix='campusview-', ignore_cleanup_errors=True) as temporary:
        try:
            run(args.old.resolve(), args.new.resolve(), Path(temporary).resolve(), args.version)
        finally:
            for process in RUNNING:
                if process.poll() is None:
                    close(process)
    print('설치 확인을 마쳤습니다.')
