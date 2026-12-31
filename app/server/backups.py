"""서버 자료 백업: a copy of the database and of every 연수 이수증 PDF and 자료 취합 file, made by hand (03-Backup.cmd) or once a day by the server.

backups/
  campus-<stamp>.sqlite3        made by hand; never deleted by this program
  campus-auto-<stamp>.sqlite3   made by the server; the newest KEEP_AUTO are kept
  certificates/<file id>.pdf    each PDF once, however many databases refer to it (an id never gets other contents)
  certificates/<file id>.file   the same for 자료 취합; gone from here with the last backup that refers to it
  status.json                   what the last run did, for the screens

A restore puts one database back together with the PDFs it refers to; the current data is moved aside, never deleted.
The staff-data key (runtime/campus.key) is deliberately left out: a stolen backup alone must not open staff secrets.

Standard library only. Used by server.py and by tools/backup.py, tools/restore.py.
"""
import json
import os
import re
import shutil
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

KEEP_AUTO = 14
EVERY_HOURS = 24
SPARE = 200 * 1024 * 1024       # never fill the disk the live database is on
NAME = re.compile(r'campus-(auto-)?\d{8}-\d{6}(-\d{1,6})?\.sqlite3')
FILE_ID = re.compile(r'[0-9a-f]{16}')
_running = threading.Lock()


class BackupError(Exception):
    pass


def folder_for(db_path, root):
    # Both sides resolved: the same file can be written two ways (a short 8.3 name such as RUNNER~1, a junction), and the
    # server and 05-Restore.cmd must arrive at the same folder or the tool does not find what the server saved.
    db_path, root = Path(db_path), Path(root)
    usual = db_path.resolve() == (root / 'runtime/campus.sqlite3').resolve()
    return root / 'backups' if usual else db_path.resolve().parent / 'backups'


def _read(path):
    db = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    return db


def _pdf_rows(path):
    db = _read(path)
    try:
        return [{'root': '', **dict(r), 'table': table} for table in ('tr_files', 'cl_files')
                if db.execute('SELECT 1 FROM sqlite_master WHERE name=?', (table,)).fetchone() for r in db.execute(f'SELECT * FROM {table}')]
    finally:
        db.close()


def _live(row, default_root):
    base = default_root if row['table'] == 'tr_files' else default_root.with_name('collect')
    return (Path(row['root']) if row['root'] else base) / row['folder'] / row['filename']


def _kept(store, row):
    return store / (row['id'] + ('.pdf' if row['table'] == 'tr_files' else '.file'))


def _copy(src, dst):
    temp = dst.with_name(dst.name + '.tmp')
    try:
        shutil.copyfile(src, temp)
        os.replace(temp, dst)
    finally:
        temp.unlink(missing_ok=True)


def listing(folder):
    """Newest first."""
    out = []
    for f in Path(folder).glob('campus-*.sqlite3') if Path(folder).is_dir() else []:
        if NAME.fullmatch(f.name):
            at = re.search(r'\d{8}-\d{6}', f.name)[0]
            out.append({'name': f.name, 'at': datetime.strptime(at, '%Y%m%d-%H%M%S').isoformat(), 'size': f.stat().st_size, 'auto': 'auto-' in f.name})
    return sorted(out, key=lambda b: (b['at'], b['name']), reverse=True)


def status(folder):
    try:
        last = json.loads((Path(folder) / 'status.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        last = {}
    items = listing(folder)
    return {'folder': str(folder), 'backups': items[:30], 'count': len(items), 'last': last, 'keepAuto': KEEP_AUTO, 'running': _running.locked(), 'due': due(folder)}


def _note(folder, **values):
    temp = Path(folder) / 'status.json.tmp'
    temp.write_text(json.dumps(values, ensure_ascii=False), encoding='utf-8')
    os.replace(temp, Path(folder) / 'status.json')


def make(db_path, folder, auto=False):
    """One backup. Returns {'name', 'pdfs', 'missing', ...} or raises BackupError with a message for people."""
    db_path, folder = Path(db_path), Path(folder)
    if not _running.acquire(blocking=False):
        raise BackupError('다른 백업이 진행 중입니다. 잠시 뒤 다시 해 주세요.')
    previous = {}
    try:
        folder.mkdir(parents=True, exist_ok=True)
        previous = status(folder)['last']
        result = _make(db_path, folder, auto)
        _note(folder, ok=True, at=result['at'], okAt=result['at'], name=result['name'], pdfs=result['pdfs'], missing=result['missing'][:50],
              missingCount=len(result['missing']), error='')
        return result
    except (OSError, sqlite3.Error, BackupError) as e:
        text = str(e) if isinstance(e, BackupError) else f'백업 폴더에 쓰지 못했습니다. ({e})'
        try:
            _note(folder, **{**previous, 'ok': False, 'at': datetime.now().isoformat(timespec='seconds'), 'error': text})
        except OSError:
            pass
        raise BackupError(text) from e
    finally:
        _running.release()


def _make(db_path, folder, auto):
    if not db_path.exists():
        raise BackupError('아직 자료가 없습니다. 서버를 한 번 켠 뒤 백업해 주세요.')
    default_root, store = db_path.parent / 'training', folder / 'certificates'
    waiting = [(r, _live(r, default_root)) for r in _pdf_rows(db_path) if FILE_ID.fullmatch(r['id']) and not _kept(store, r).exists()]
    need = db_path.stat().st_size + sum(p.stat().st_size for _, p in waiting if p.is_file())
    if shutil.disk_usage(folder).free < need + SPARE:
        raise BackupError(f'디스크에 남은 공간이 모자라 백업하지 못했습니다. 이번 백업에 약 {need // 1048576 + 1}MB가 필요합니다.')
    moment = datetime.now()
    target = folder / f'campus-{"auto-" if auto else ""}{moment.strftime("%Y%m%d-%H%M%S-%f")}.sqlite3'
    temp = target.with_suffix('.tmp')
    try:
        src, dst = _read(db_path), sqlite3.connect(temp)
        try:
            src.backup(dst)
            dst.execute('PRAGMA journal_mode=DELETE')
            if dst.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise BackupError('백업한 자료가 온전하지 않아 버렸습니다. 다시 해 주세요.')
        finally:
            dst.close()
            src.close()
        # The PDFs of exactly this copy, before it gets its name: a named backup is a finished one.
        store.mkdir(exist_ok=True)
        rows, missing = _pdf_rows(temp), []
        for r in rows:
            kept = _kept(store, r)
            if FILE_ID.fullmatch(r['id']) and not kept.exists():
                try:
                    _copy(_live(r, default_root), kept)
                except FileNotFoundError:
                    missing.append(f'{r["folder"]}/{r["filename"]}')
        try:
            temp.chmod(0o600)
        except OSError:
            pass
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)
    _prune(folder)
    return {'name': target.name, 'at': moment.isoformat(timespec='seconds'), 'pdfs': len(rows) - len(missing), 'missing': missing}


def _prune(folder):
    for old in [b for b in listing(folder) if b['auto']][KEEP_AUTO:]:
        (folder / old['name']).unlink(missing_ok=True)
    try:
        wanted = {r['id'] for b in listing(folder) for r in _pdf_rows(folder / b['name'])}
    except sqlite3.Error:
        return                      # a backup that cannot be read: keep every PDF
    for f in (folder / 'certificates').iterdir():
        if f.suffix in ('.pdf', '.file') and FILE_ID.fullmatch(f.stem) and f.stem not in wanted:
            f.unlink(missing_ok=True)


def run_daily(db_path, folder, stop=None):
    """The server's own thread: looks every ten minutes whether a day has passed since the last good backup."""
    stop, wait = stop or threading.Event(), 60
    while not stop.wait(wait):
        wait = 600
        if due(folder):
            try:
                make(db_path, folder, auto=True)
            except BackupError as e:
                wait = 3600
                print(f'Automatic backup failed: {e}', flush=True)


def due(folder):
    ages = [(datetime.now() - datetime.fromisoformat(b['at'])).total_seconds() for b in listing(folder)]
    return not any(0 <= a < EVERY_HOURS * 3600 for a in ages)      # a backup dated in the future does not count


def restore(name, folder, db_path):
    """Put one backup back. The server must be stopped. The current data folder contents are moved aside first."""
    folder, db_path = Path(folder), Path(db_path)
    source = folder / name
    if not NAME.fullmatch(name) or not source.is_file():
        raise BackupError('고른 백업 파일이 없습니다.')
    check = _read(source)
    try:
        if check.execute('PRAGMA integrity_check').fetchone()[0] != 'ok' or not check.execute("SELECT 1 FROM sqlite_master WHERE name='state'").fetchone():
            raise BackupError('CampusView 백업이 아니거나 손상된 파일입니다.')
    except sqlite3.DatabaseError as e:
        raise BackupError('CampusView 백업이 아니거나 손상된 파일입니다.') from e
    finally:
        check.close()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    fresh = db_path.with_name('restoring.tmp')
    _copy(source, fresh)
    aside = db_path.parent / ('before-restore-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    moved = []
    try:
        for f in (db_path, Path(str(db_path) + '-wal'), Path(str(db_path) + '-shm')):
            if f.exists():
                aside.mkdir(exist_ok=True)
                os.replace(f, aside / f.name)
                moved.append(f)
        os.replace(fresh, db_path)
    except OSError as e:
        for f in moved:
            os.replace(aside / f.name, f)
        fresh.unlink(missing_ok=True)
        raise BackupError('지금 자료 파일을 옮기지 못했습니다. 서버가 꺼져 있는지 확인해 주세요(시계 옆 CampusView 아이콘의 [끄기], 검은 창은 닫기).') from e
    back, missing = _restore_pdfs(db_path, folder / 'certificates')
    _restore_loose(db_path, folder / 'orphans' / source.stem)
    return {'aside': str(aside) if moved else '', 'pdfs': back, 'missing': missing}


def _restore_loose(db_path, kept):
    """Attached files no record pointed to, which a reset took away with this backup (reset.py). Nothing is overwritten."""
    for f in (kept.rglob('*') if kept.is_dir() else []):
        target = db_path.parent / f.relative_to(kept)
        if f.is_file() and not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            _copy(f, target)


def _restore_pdfs(db_path, store):
    default_root, back, missing = db_path.parent / 'training', 0, []
    db = sqlite3.connect(db_path)
    try:
        for r in _pdf_rows(db_path):
            live, kept = _live(r, default_root), _kept(store, r)
            if live.is_file() and live.stat().st_size == r['size']:
                continue
            if not kept.is_file():
                missing.append(f'{r["folder"]}/{r["filename"]}')
                continue
            place, filename = live.parent, r['filename']
            try:
                place.mkdir(parents=True, exist_ok=True)
                target = _unused(place, filename)
                _copy(kept, target)
                root = r['root']
            except OSError:         # the school's own folder is not on this PC: use the usual one
                if r['table'] != 'tr_files':
                    raise
                place = default_root / r['folder']
                place.mkdir(parents=True, exist_ok=True)
                target, root = _unused(place, filename), ''
                _copy(kept, target)
            if r['table'] == 'cl_files':
                db.execute('UPDATE cl_files SET filename=? WHERE id=?', (target.name, r['id']))
            elif (root, target.name) != (r['root'], filename):
                db.execute('UPDATE tr_files SET root=?, filename=? WHERE id=?', (root, target.name, r['id']))
            back += 1
        db.commit()
    finally:
        db.close()
    return back, missing


def _unused(place, filename):
    path, n = place / filename, 1
    while path.exists():
        n += 1
        path = place / f'{Path(filename).stem} (복구 {n}){Path(filename).suffix}'
    return path
