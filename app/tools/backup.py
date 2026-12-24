"""Back up the database and the training certificates into backups/ (03-Backup.cmd). The server may be running."""
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root / 'server'))
import backups  # noqa: E402

db_path = root / 'runtime/campus.sqlite3'
try:
    done = backups.make(db_path, backups.folder_for(db_path, root))
except backups.BackupError as e:
    raise SystemExit(str(e))
print('백업했습니다:', root / 'backups' / done['name'])
print(f'연수 이수증 PDF {done["pdfs"]}개도 backups\\certificates 폴더에 함께 있습니다.')
if done['missing']:
    print(f'저장 폴더에서 찾지 못한 이수증 {len(done["missing"])}개는 백업에 없습니다:')
    for name in done['missing'][:20]:
        print('  -', name)
print('이 컴퓨터가 고장 나도 쓸 수 있도록 backups 폴더 전체를 USB나 다른 PC에도 복사해 두세요.')
if (root / 'runtime/campus.key').exists():
    print('교직원 자료 암호화 키(runtime\\campus.key)는 일부러 넣지 않았습니다. 04-Key-Backup.cmd로 다른 곳에 따로 보관하세요.')
