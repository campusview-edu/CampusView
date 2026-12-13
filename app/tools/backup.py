from pathlib import Path
import sqlite3
from datetime import datetime
root = Path(__file__).resolve().parent.parent
source = root / 'runtime/campus.sqlite3'
if not source.exists():
    raise SystemExit('No database yet. Run the server first.')
folder = root / 'backups'
folder.mkdir(exist_ok=True)
target = folder / ('campus-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.sqlite3')
with sqlite3.connect(source.as_uri() + '?mode=ro', uri=True) as src:
    with sqlite3.connect(target) as dst:
        src.backup(dst)
        if dst.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise RuntimeError('Backup integrity check failed')
print('Backup saved:', target)
if (root / 'runtime/campus.key').exists():
    print('Note: the staff-data encryption key (runtime/campus.key) is NOT in this backup. Keep a copy made with 04-Key-Backup.cmd somewhere else.')
