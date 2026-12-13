"""Restore the staff-data encryption key exported with key-export.py.

Use it after moving CampusView to a new PC or restoring a database backup. The key is checked against
the database before it is written, so a wrong key is refused instead of replacing a working one.

    python tools/key-import.py E:\\campusview-key.txt
"""
import importlib.util
import sqlite3
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('campus_vault', root / 'server/vault.py')
vault = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vault)

key_path = root / 'runtime/campus.key'
db_path = root / 'runtime/campus.sqlite3'
source = sys.argv[1] if len(sys.argv) > 1 else input('보관한 키 파일 위치: ').strip().strip('"')
if not source:
    raise SystemExit('키 파일 위치를 입력하지 않아 그만둡니다.')
try:
    key = vault.read_key_file(source)
except (vault.VaultError, OSError) as e:
    raise SystemExit(f'키 파일을 열 수 없습니다: {e}')
box = vault.Vault(key)
if db_path.exists():
    with sqlite3.connect(db_path.as_uri() + '?mode=ro', uri=True) as db:
        row = db.execute("SELECT value FROM settings WHERE key='staffVaultCheck'").fetchone() \
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='settings'").fetchone() else None
    if row:
        try:
            ok = box.decrypt(row[0]) == 'campusview'
        except vault.VaultError:
            ok = False
        if not ok:
            raise SystemExit('이 키는 현재 DB와 맞지 않습니다. 다른 키 파일인지 확인하세요.')
if key_path.exists():
    try:
        if vault.read_key_file(key_path) == key:
            raise SystemExit('이미 같은 키가 들어 있습니다.')
    except vault.VaultError:
        pass
    backup = key_path.with_name('campus.key.old')
    key_path.replace(backup)
    print('기존 키 파일은', backup.name, '으로 옮겼습니다.')
vault.write_key_file(key_path, key)
print('키를 복원했습니다. 지문:', box.fingerprint)
print('서버를 다시 시작하세요.')
