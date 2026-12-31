"""Put a backup from backups/ back (05-Restore.cmd). The server must be closed. Nothing is deleted."""
import socket
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root / 'server'))
import backups  # noqa: E402

db_path = root / 'runtime/campus.sqlite3'
folder = backups.folder_for(db_path, root)
items = backups.listing(folder)[:20]
if not items:
    raise SystemExit(f'백업이 없습니다. 보관해 둔 backups 폴더를 {folder} 에 복사한 뒤 다시 실행하세요.')
try:
    socket.create_connection(('127.0.0.1', 8766), timeout=1).close()
    raise SystemExit('CampusView 서버가 켜져 있습니다. 시계 옆 CampusView 아이콘의 [끄기]를 누른 뒤(검은 창으로 켰다면 그 창을 닫은 뒤) 다시 실행하세요.')
except OSError:
    pass
for n, b in enumerate(items, 1):
    print(f'{n:2}. {b["at"].replace("T", " ")}  {"자동" if b["auto"] else "직접"}  {b["size"] / 1048576:.1f}MB')
picked = input('되돌릴 백업 번호 (그만두려면 Enter): ').strip()
if not picked.isdigit() or not 1 <= int(picked) <= len(items):
    raise SystemExit('아무것도 바꾸지 않았습니다.')
chosen = items[int(picked) - 1]
print('이 백업 뒤에 바꾼 내용은 화면에서 사라집니다. 지금 자료는 runtime 폴더 안에 따로 옮겨 둡니다.')
if input('되돌리려면 「예」를 입력하세요: ').strip() != '예':
    raise SystemExit('아무것도 바꾸지 않았습니다.')
try:
    done = backups.restore(chosen['name'], folder, db_path)
except backups.BackupError as e:
    raise SystemExit(str(e))
print('되돌렸습니다. 이수증 PDF', done['pdfs'], '개를 제자리에 놓았습니다.')
if done['aside']:
    print('이전 자료:', done['aside'])
for name in done['missing'][:20]:
    print('  백업에 없는 이수증:', name)
if not (root / 'runtime/campus.key').exists():
    print('암호화 키가 없습니다. 보관한 키를 먼저 복원하세요: python\\python.exe -X utf8 -B tools\\key-import.py 키파일경로')
print('서버를 다시 시작하세요.')
