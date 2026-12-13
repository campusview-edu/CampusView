"""Copy the staff-data encryption key to separate storage (for example a USB drive kept by the administrator).

The database backup (03-Backup.cmd) deliberately does NOT contain this key, so a copied database alone
cannot be read. Keep the exported key somewhere else, and keep it safe: whoever holds both the key and
a database backup can read the protected staff information.

    python tools/key-export.py E:\\campusview-key.txt
"""
import importlib.util
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('campus_vault', root / 'server/vault.py')
vault = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vault)

key_path = root / 'runtime/campus.key'
if not key_path.exists():
    raise SystemExit('암호화 키가 아직 없습니다. 서버를 한 번 실행한 뒤 다시 하세요.')
target = sys.argv[1] if len(sys.argv) > 1 else input('키를 저장할 위치(예: E:\\campusview-key.txt): ').strip().strip('"')
if not target:
    raise SystemExit('저장할 위치를 입력하지 않아 그만둡니다.')
target = Path(target).resolve()
if target.parent == key_path.parent.resolve() or root.resolve() in target.parents:
    raise SystemExit('설치 폴더 밖(예: USB)에 저장하세요. 같은 곳에 두면 따로 보관하는 의미가 없습니다.')
if target.exists():
    raise SystemExit(f'{target} 파일이 이미 있습니다. 다른 이름을 쓰세요.')
try:
    key = vault.read_key_file(key_path)
except vault.VaultError as e:
    raise SystemExit(f'키를 열 수 없습니다: {e}')
vault.write_key_file(target, key, sealed=False)
print('키를 저장했습니다:', target)
print('지문:', vault.Vault(key).fingerprint, '(복원할 때 같은 지문인지 확인하세요)')
print('이 파일과 DB 백업을 같은 곳에 두지 마세요.')
