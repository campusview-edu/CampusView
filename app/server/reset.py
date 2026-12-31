"""학교 초기화: 「지도만 새로 만들기」와 「전체 처음부터」.

Every table, settings key and attachment folder is listed here as deleted, kept or partly cleared. A table or key that is
not listed stops the reset before anything is touched (tests/test_reset.py fails for it too), so new data is never
silently left behind or thrown away.

The order is: administrator's password and the typed phrase, then (writers held off) a backup, then one transaction.
Attached files leave the disk only after that transaction, and only those the backup holds a copy of. Standard library only.

Nothing from before a reset is written after it (Gate, below): every write of the web and the tray goes through it, and a
screen opened before the reset is told to reload (settings screenEpoch, server.py).
"""
import json
import os
import re
import secrets
import shutil
import sqlite3
import threading
import time
import hmac
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

PHRASES = {'map': '지도 새로 만들기', 'all': '전체 처음부터'}
MARK = 'mapResetRevision'          # setup.py: a map saved up to here was thrown away, it does not count as drawn

# ------------------------------------------------------------------ what happens to each table: (지도만, 전체)
# 'delete' every row, 'keep', or 'part' (handled by name below).
_GONE_ALL = ('keep', 'delete')
_GONE_BOTH = ('delete', 'delete')
TABLES = {
    'state': ('part', 'part'),            # an empty map with a newer revision
    'history': _GONE_BOTH, 'seats': _GONE_BOTH, 'furniture': _GONE_BOTH, 'plan_drafts': _GONE_BOTH,
    'assets': ('part', 'delete'), 'printers': ('part', 'delete'), 'pc_devices': ('part', 'delete'),
    'settings': ('part', 'part'),
    'sessions': ('part', 'part'),         # only the login doing this stays, under a new token
    'admins': ('keep', 'keep'), 'viewer_sessions': ('keep', 'keep'), 'ai_settings': ('keep', 'keep'),
    'reset_trash': ('keep', 'keep'), 'sqlite_sequence': ('keep', 'keep'),      # ids are never handed out twice
    **{t: _GONE_ALL for t in (
        'plans', 'school_brand', 'asset_history',
        'staff', 'staff_sessions', 'staff_records', 'staff_onboarding_done', 'staff_access_log', 'staff_change_log',
        'tt_versions', 'tt_slots', 'tt_change_log', 'mk_state',
        'sw_bundles', 'sw_answers', 'sw_changes', 'sw_lines', 'sw_template',
        'rm_items', 'rm_people', 'rm_codes', 'rm_devices', 'rm_news', 'rm_bell', 'cal_alert_acks', 'hm_prefs',
        'rb_bookings', 'fx_tickets', 'fx_notes', 'ln_loans',
        'px_exams', 'px_duties', 'px_before', 'du_tables', 'du_seats', 'du_asks', 'du_acks', 'ho_sheets',
        'tr_collections', 'tr_courses', 'tr_organizers', 'tr_files', 'tr_file_courses', 'tr_blocked', 'tr_notices', 'tr_closed',
        'tr_deleted', 'tr_audit',
        'cl_items', 'cl_forms', 'cl_answers', 'cl_files', 'cl_ballots', 'cl_trash')},
}

# settings keys. 「지도만」 keeps every one of them (setupSteps only forgets that the map was done).
# Kept by 「전체」: how this server runs, the key check, and the mark of the data's own format.
KEPT_SETTINGS = ('viewLock', 'loginScreen', 'updateCheck', 'serverNames', 'demoMode', 'trainingFolder', 'staffVaultCheck', 'floorModel',
                 'schoolBase',                      # rewritten to 'blank': the package's own school does not come back
                 'screenEpoch')                     # new at every reset: screens opened before it may not save
SCHOOL_SETTINGS = (
    'staffSeeded', 'staffSchool', 'staffInitial', 'staffLeaving', 'staffHandover', 'staffOnLeave', 'staffGuideSkip',
    'calendarAlerts', 'neisSchool', 'neisKey', 'neisImported', 'neisPending', 'neisFeed',
    'timetable', 'timetableSeeded', 'swaps', 'handover', 'dutyNext', 'features', 'grants', 'hoursCheck', 'loans',
    'minimum', 'minimumSent', 'presence', 'roomBooking', 'rosterSettings', 'setupSteps', 'branding', MARK,
    'faultLink', 'faultTechs', 'faultOptions', 'faultSync')

# ------------------------------------------------------------------ the folders beside the database
# 'files': the attached files named in the database go (전체). 'keep': never touched.
FOLDERS = {'training': 'files', 'collect': 'files', 'backups': 'keep', 'demo': 'keep', 'update': 'keep', 'before-restore-': 'keep'}
# What CampusView itself writes under runtime/training and runtime/collect, path by path. Only these go without a record.
MADE = {'training': (r'[^/]+/[^/]+\.pdf', r'\.[0-9a-f]{16}\.tmp'),
        'collect': (r'[0-9a-f]{16}/[0-9a-f]{16}\.(?:pdf|hwp|hwpx|docx|xlsx|pptx|jpg|jpeg|png)',)}
SCRUB = ':scrub'                    # in reset_trash: the database file still has to be rewritten without what was deleted
GATE_WAIT = 30                      # seconds a reset waits for saves already under way
# Not held at the gate: the reset itself, and signing in or out (they write nothing of the school's, and a reset that is
# waiting has to see that its administrator has signed out or changed the password).
UNGATED = ('/api/reset/run', '/api/login', '/api/setup', '/api/view-login', '/api/view-logout', '/api/logout', '/api/password')
# Pages without the screen's mark: the sign-in window (lock.html). A sign-in carries nothing of an old screen.
NO_EPOCH = ('/api/staff/login',)
STALE = '학교 자료를 새로 만들어 이 화면의 내용은 저장하지 않았습니다. 화면을 새로고침한 뒤 다시 해 주세요.'

ROOT = SCHEMA = EMPTY = now = password_hash = None
staff = newyear = handover = faults = maker = backups = devices = setup = update_install = plans = None


def bind(staff_module, handover_module, faults_module, maker_module, backups_module, devices_module, setup_module,
         update_module, plans_module):
    global staff, newyear, handover, faults, maker, backups, devices, setup, update_install, plans
    plans = plans_module
    staff, newyear, handover, faults = staff_module, staff_module.newyear, handover_module, faults_module
    maker, backups, devices, setup, update_install = maker_module, backups_module, devices_module, setup_module, update_module


def use(root, schema, empty_structure, now, password_hash):
    """What server.py itself provides."""
    globals().update(ROOT=root, SCHEMA=schema, EMPTY=empty_structure, now=now, password_hash=password_hash)


class Refused(Exception):
    """Nothing was changed; the message is for the screen."""


class Stale(Exception):
    """The request is older than the last reset."""


class Gate:
    """One per school database. Requests that write go through together; a reset goes through alone. A request that
    arrived before a reset and had to wait for it is turned away, whoever it had been signed in as."""

    def __init__(self):
        self.lock = threading.Condition()
        self.inside, self.closed, self.generation = 0, False, 0

    @contextmanager
    def request(self, arrived):
        """arrived: self.generation as it was when the request came in, before anyone was checked."""
        with self.lock:
            self.lock.wait_for(lambda: not self.closed)
            if arrived != self.generation:
                raise Stale
            self.inside += 1
        try:
            yield
        finally:
            with self.lock:
                self.inside -= 1
                self.lock.notify_all()

    @contextmanager
    def alone(self):
        with self.lock:
            if self.closed:
                raise Refused('다른 창에서 초기화를 하고 있습니다.')
            self.closed = True
            if not self.lock.wait_for(lambda: not self.inside, GATE_WAIT):
                self.closed = False
                self.lock.notify_all()
                raise Refused('다른 저장이 끝나지 않았습니다. 잠시 뒤 다시 해 주세요.')
        try:
            yield
        finally:
            with self.lock:
                self.closed = False
                self.lock.notify_all()

    def moved(self):
        with self.lock:
            self.generation += 1


def initialize(db):
    db.execute('CREATE TABLE IF NOT EXISTS reset_trash(path TEXT PRIMARY KEY, top TEXT NOT NULL)')


# ------------------------------------------------------------------ files
def _referred(db, db_path):
    default = Path(db_path).parent / 'training'
    out = set()
    for table in ('tr_files', 'cl_files'):
        for r in db.execute(f'SELECT * FROM {table}'):
            out.add(str(backups._live({'root': '', **dict(r), 'table': table}, default)))
    return out


def purge(db, db_path):
    """Delete what a reset has listed. One that is open right now stays listed and is tried again at the next start."""
    rows = db.execute('SELECT path, top FROM reset_trash WHERE path<>?', (SCRUB,)).fetchall()
    used, left = _referred(db, db_path) if rows else set(), 0
    if rows:
        db.execute('PRAGMA secure_delete=ON')       # the list holds teachers' names
    for r in rows:
        path, top = Path(r['path']), Path(r['top'])
        if r['path'] not in used:                   # a new file may have taken the old name
            try:
                path.unlink(missing_ok=True)
            except OSError:
                left += 1
                continue
            for place in path.parents:
                if place == top or not place.is_relative_to(top):
                    break
                try:
                    place.rmdir()                   # only when it is empty
                except OSError:
                    break
        db.execute('DELETE FROM reset_trash WHERE path=?', (r['path'],))
    db.commit()
    if db.execute('SELECT 1 FROM reset_trash WHERE path=?', (SCRUB,)).fetchone() and scrub(db):
        db.execute('DELETE FROM reset_trash WHERE path=?', (SCRUB,))
        db.commit()
    return left


def scrub(db):
    """Deleted rows stay readable in the free pages of the database file and in its -wal until both are rewritten.
    False when somebody is still reading or the disk is full; it is tried again at the next start."""
    try:
        db.commit()
        db.execute('PRAGMA secure_delete=ON')
        db.execute('VACUUM')
        for _ in range(20):
            if not db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0]:
                return True
            time.sleep(0.2)
    except sqlite3.Error as e:
        print(f'reset scrub: {type(e).__name__}: {e}', flush=True)
    return False


def _orphans(db, db_path, keep):
    """Files under runtime/training and runtime/collect that no record points to. Those of the shape CampusView writes are
    copied into `keep` and put on the list; anything else stays where it is. Returns (copied, left where they are)."""
    used = {os.path.normcase(os.path.realpath(p)) for p in _referred(db, db_path)}
    used |= {os.path.normcase(os.path.realpath(Path(db_path).parent / 'collect' / r['folder'] / r['filename']))
             for r in db.execute('SELECT folder, filename FROM cl_trash')}
    copied = left = 0
    for name, shapes in MADE.items():
        base = Path(db_path).parent / name
        real = os.path.realpath(base)
        for place, _, files in os.walk(base):
            for f in files:
                path = Path(place) / f
                whole = os.path.realpath(path)
                if os.path.normcase(whole) in used:
                    continue
                rel = path.relative_to(base).as_posix()
                inside = os.path.normcase(whole).startswith(os.path.normcase(real) + os.sep)     # not through a junction
                if not inside or not any(re.fullmatch(shape, rel, re.I) for shape in shapes):
                    left += 1
                    continue
                target = keep / name / rel
                try:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, target)
                    if target.stat().st_size != path.stat().st_size:
                        raise OSError('copy differs')
                except OSError:
                    left += 1
                    continue
                db.execute('INSERT OR REPLACE INTO reset_trash VALUES(?,?)', (str(path), str(base)))
                copied += 1
    return copied, left


def _own_folders(db):
    """The folders the school chose for certificates: nothing without a record is touched there."""
    out = {r['root'] for r in db.execute("SELECT DISTINCT root FROM tr_files WHERE root<>''")}
    chosen = db.execute("SELECT value FROM settings WHERE key='trainingFolder'").fetchone()
    if chosen and json.loads(chosen['value']):
        out.add(json.loads(chosen['value']))
    return sorted(out)


def _drop_empty(db_path):
    for name in MADE:
        base = Path(db_path).parent / name
        for sub in (base.iterdir() if base.is_dir() else []):
            try:
                sub.rmdir()             # only when it is empty: a teacher's name is not left behind as a folder
            except OSError:
                pass


def _list_files(db, db_path, folder):
    """Put on the list the attached files the backup has a copy of. Returns how many others are left where they are."""
    default, store, left = Path(db_path).parent / 'training', Path(folder) / 'certificates', 0
    collect = default.with_name('collect')
    for table in ('tr_files', 'cl_files'):
        for r in db.execute(f'SELECT * FROM {table}').fetchall():
            row = {'root': '', **dict(r), 'table': table}
            live, kept = backups._live(row, default), backups._kept(store, row)
            if not (backups.FILE_ID.fullmatch(row['id']) and kept.is_file() and live.is_file() and live.stat().st_size == kept.stat().st_size):
                left += 1
                continue
            top = Path(row['root']) if row['root'] else default if table == 'tr_files' else collect
            db.execute('INSERT OR REPLACE INTO reset_trash VALUES(?,?)', (str(live), str(top)))
    for r in db.execute('SELECT folder, filename FROM cl_trash').fetchall():          # already thrown away on the screens
        db.execute('INSERT OR REPLACE INTO reset_trash VALUES(?,?)', (str(collect / r['folder'] / r['filename']), str(collect)))
    return left


# ------------------------------------------------------------------ what the screen shows before
def _count(db, sql):
    return db.execute(sql).fetchone()[0]


def _items(db, table):
    total = 0
    for r in db.execute(f'SELECT payload FROM {table}'):
        value = json.loads(r['payload'])
        total += len(value) if isinstance(value, list) else 1
    return total


def _map_rows(db):
    state = json.loads(db.execute('SELECT payload FROM state WHERE id=1').fetchone()['payload'])
    structure = state['structure']
    rooms = [r for items in state['interiors'].values() for r in items]
    real = sum(1 for r in rooms if r['type'] not in ('stairs', 'corridor', 'door', 'restroom') and not setup.NOT_A_ROOM.search(str(r.get('name', ''))))
    live = lambda items: [x for x in items if not x.get('deleted')]
    return [('건물', len(live(structure['buildings'])), '동'), ('실', real, '개'), ('계단·복도·화장실·출입문', len(rooms) - real, '개'),
            ('연결통로', len({c['id'] for c in live(structure['connections'])}), '개'), ('외부 시설', len(structure.get('facilities', [])), '개'),
            ('CCTV', len(state['cameras']), '대'), ('선생님 자리', _items(db, 'seats'), '개'), ('실 안 가구', _items(db, 'furniture'), '개'),
            ('지도 저장 이력', _count(db, 'SELECT COUNT(*) FROM history'), '개')]


def _school_rows(db):
    n = lambda table, where='': _count(db, f'SELECT COUNT(*) FROM {table} {where}')
    brand = db.execute('SELECT name FROM school_brand WHERE id=1').fetchone()
    return [('교직원(개인 로그인 포함)', n('staff'), '명'), ('업무분장·안내·일정·교실 목록 등', n('staff_records'), '건'),
            ('시간표', n('tt_versions'), '개'), ('수업 교체 요청', n('sw_bundles'), '건'), ('기기 대장', n('assets'), '줄'),
            ('프린터', n('printers'), '대'), ('기기 고장 접수', n('fx_tickets'), '건'), ('기기 대여', n('ln_loans'), '건'),
            ('특별실 예약', n('rb_bookings'), '건'), ('시험 감독', n('px_exams'), '개'), ('당번표', n('du_tables'), '개'),
            ('기한 알림', n('rm_items'), '건'), ('연결한 알림 프로그램', n('rm_devices'), '대'),
            ('연수 이수증 파일', n('tr_files'), '개'), ('자료 취합', n('cl_items'), '건'), ('자료 취합 파일', n('cl_files'), '개'),
            ('올린 도면', n('plans'), '개'), ('학교 이름·교표', 1 if brand else 0, '건')]


def _rows(rows):
    return [{'label': label, 'count': count, 'unit': unit} for label, count, unit in rows]


def view(handler, db):
    placed = lambda t: sum(1 for d in devices.rows(db, t) if d.get('b') or d.get('f') is not None or d.get('x') is not None)
    n = lambda table: _count(db, f'SELECT COUNT(*) FROM {table}')
    map_rows = _rows(_map_rows(db))
    return handler.reply(200, {
        'phrases': PHRASES,
        'map': {'delete': map_rows,
                'clear': _rows([('기기 대장의 지도 위치', placed('assets'), '건'), ('프린터의 지도 위치', placed('printers'), '건')]),
                'keep': _rows([('교직원', n('staff'), '명'), ('시간표', n('tt_versions'), '개'), ('기기 대장', n('assets'), '줄'),
                               ('프린터', n('printers'), '대'), ('기기 고장 접수', n('fx_tickets'), '건'), ('기기 대여', n('ln_loans'), '건'),
                               ('특별실 예약', n('rb_bookings'), '건'), ('올린 도면', n('plans'), '개')])},
        'all': {'delete': map_rows + _rows(_school_rows(db)), 'clear': [], 'keep': []}})


# ------------------------------------------------------------------ doing it
def _unknown(db):
    tables = {r['name'] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")} - set(TABLES)
    keys = {r['key'] for r in db.execute('SELECT key FROM settings')} - set(KEPT_SETTINGS) - set(SCHOOL_SETTINGS)
    return sorted(tables) + sorted(keys)


def _empty_map(db, by):
    structure = {**json.loads(json.dumps(EMPTY)), 'facilities': []}
    payload = {'schema': SCHEMA, 'cameras': [], 'structure': structure, 'interiors': {}}
    revision = db.execute('SELECT revision FROM state WHERE id=1').fetchone()['revision'] + 1
    # Newer than anything a window still holds, so its save is refused (409) instead of bringing the old map back.
    db.execute('UPDATE state SET revision=?,updated_at=?,updated_by=?,payload=? WHERE id=1',
               (revision, now(), by, json.dumps(payload, ensure_ascii=False)))
    db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (MARK, json.dumps(revision)))


def _unplace(db, by):
    """The ledgers stay; only where each thing was on the old map goes. The room's name people wrote stays."""
    gone = {'b': '', 'f': None, 'x': None, 'y': None, 'roomId': ''}
    for table in ('assets', 'printers'):
        for row in db.execute(f'SELECT id, payload FROM {table}').fetchall():
            old = json.loads(row['payload'])
            new = {**old, **{k: v for k, v in gone.items() if k in old}}
            if new == old:
                continue
            db.execute(f'UPDATE {table} SET payload=?, updated_at=?, updated_by=? WHERE id=?',
                       (json.dumps(new, ensure_ascii=False), devices.now(), by, row['id']))
            if table == 'assets':
                devices.log_change(db, row['id'], by, '수정', old, new)         # the old place can still be read here
    for row in db.execute('SELECT device_id, place FROM pc_devices').fetchall():
        place = {**json.loads(row['place']), 'b': '', 'f': None}
        db.execute('UPDATE pc_devices SET place=? WHERE device_id=?', (json.dumps(place, ensure_ascii=False), row['device_id']))


def _forget_map_step(db):
    kept = setup.saved(db)
    for field in ('done', 'later'):
        (kept.get(field) or {}).pop('map', None)
    if kept:
        kept.pop('hidden', None)
        db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (setup.KEY, json.dumps(kept)))


def _fresh_school(handler, db):
    """What a new, empty school has from its first start (Store.__init__ does the same)."""
    db.execute("INSERT OR REPLACE INTO settings VALUES('schoolBase','blank')")
    db.execute("INSERT OR REPLACE INTO settings VALUES('timetableSeeded','1')")
    handover.start(db)
    if handler.store.staff_vault:
        seeds = handler.store.package or ROOT / 'server'
        staff.first_records(db, handler.store.staff_vault, seeds / 'staff-seed.json', True)


def _erase(handler, db, stage, username):
    column = 0 if stage == 'map' else 1
    if stage == 'map':
        _unplace(db, username)
        _forget_map_step(db)
    for table, actions in TABLES.items():
        if actions[column] == 'delete':
            db.execute(f'DELETE FROM {table}')
    if stage == 'all':
        db.executemany('DELETE FROM settings WHERE key=?', [(k,) for k in SCHOOL_SETTINGS])
        _fresh_school(handler, db)
    _empty_map(db, username)
    db.execute('DELETE FROM sessions')          # every other window and tab has to sign in again


def _how_to_restore(handler, name):
    data, folder = Path(handler.store.path).resolve(), Path(handler.backup_folder()).resolve()
    at = datetime.strptime(name.split('campus-')[1].replace('auto-', '')[:15], '%Y%m%d-%H%M%S')
    usual = data == (ROOT / 'runtime/campus.sqlite3').resolve() and folder == (ROOT / 'backups').resolve()
    first = '웹 화면에는 되돌리기 단추가 없습니다. 서버 컴퓨터에서 직접 해야 합니다.'
    if usual:
        steps = ['시계 옆 CampusView 서버 아이콘을 오른쪽 클릭해 [끄기]를 누릅니다(검은 창으로 켰다면 그 창을 닫습니다).', '설치 폴더의 05-Restore.cmd를 실행합니다.',
                 f'목록에서 「{at:%Y-%m-%d %H:%M:%S}  직접」 줄의 번호를 넣고, 「예」를 입력합니다.', '바탕화면의 「CampusView 현황판」으로 서버를 다시 켭니다.']
    else:
        steps = ['서버를 끕니다.', f'자료 파일 {data} 과 그 -wal, -shm 파일을 다른 곳에 옮깁니다.',
                 f'백업 파일 {folder / name} 을 {data.name} 이름으로 {data.parent} 에 복사합니다.',
                 f'올린 파일(이수증·취합)의 사본은 {folder / "certificates"} 에 있습니다. 자료 폴더 위치가 보통과 달라 05-Restore.cmd로는 되돌릴 수 없으니 담당자에게 도움을 받으세요.']
    return {'note': first, 'steps': steps, 'after': '되돌리면 초기화한 뒤에 새로 넣은 내용은 사라집니다. 그때의 자료 파일은 runtime 폴더 안 before-restore-… 에 옮겨 둡니다.'}


def _run(handler, db, stage, session, checked):
    """One reset, everyone else's writing held off from before the backup until the commit."""
    path, folder, username = Path(handler.store.path), handler.backup_folder(), session['username']
    try:
        db.execute('BEGIN IMMEDIATE')
        # Again, now that nobody else can write: signing out or a new password while this waited takes the permission back.
        user = db.execute('SELECT hash FROM admins WHERE username=?', (username,)).fetchone()
        if not user or user['hash'] != checked or not db.execute('SELECT 1 FROM sessions WHERE token_hash=? AND expires>?',
                                                                (session['token_hash'], time.time())).fetchone():
            raise Refused('그사이 로그아웃했거나 비밀번호가 바뀌어 아무것도 지우지 않았습니다. 다시 로그인해 주세요.')
        odd = _unknown(db)
        if odd:
            raise Refused('이 버전이 분류하지 않은 자료가 있어 아무것도 지우지 않았습니다: ' + ', '.join(odd[:5]))
        try:
            made = backups.make(path, folder)
        except backups.BackupError as e:
            raise Refused(f'백업하지 못해 아무것도 지우지 않았습니다. {e}') from None
        found = {'left': 0, 'copied': 0, 'other': 0, 'own': [], 'kept': Path(folder).resolve() / 'orphans' / Path(made['name']).stem}
        if stage == 'all':
            found['own'] = _own_folders(db)
            found['copied'], found['other'] = _orphans(db, path, found['kept'])
            found['left'] = _list_files(db, path, folder)
        db.execute('PRAGMA secure_delete=ON')
        _erase(handler, db, stage, username)
        db.execute("INSERT OR REPLACE INTO settings VALUES('screenEpoch',?)", (json.dumps(secrets.token_hex(8)),))
        db.execute('INSERT OR REPLACE INTO reset_trash VALUES(?,?)', (SCRUB, ''))
        token, csrf = handler.store.issue_session(db, username)
        db.commit()
        handler.store.gate.moved()
    except Refused:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        print(f'reset failed: {type(e).__name__}: {e}', flush=True)
        raise Refused('지우는 중에 문제가 생겨 아무것도 지우지 않았습니다. 잠시 뒤 다시 해 주세요.') from e
    return made, found, token, csrf


def _reset(handler, db, stage, session, checked):
    warnings = []
    box = handler.store.staff_vault
    # Read before it is deleted: the technicians' page at Google still holds the tickets and is emptied afterwards.
    link = faults.link(db, box) if stage == 'all' else {}
    made, found, token, csrf = _run(handler, db, stage, session, checked)
    if stage == 'all':
        handler.store.blank = True
    try:
        waiting = purge(db, handler.store.path)
    except Exception as e:                      # the reset itself is done; the list is tried again at the next start
        print(f'reset: {type(e).__name__}', flush=True)
        waiting = -1
    if waiting:
        warnings.append('지우지 못한 첨부 파일이 있습니다(열려 있는 파일 등). 서버를 다시 켜면 다시 시도합니다.')
    if db.execute('SELECT 1 FROM reset_trash WHERE path=?', (SCRUB,)).fetchone():
        warnings.append('지운 내용이 자료 파일에 아직 남아 있을 수 있습니다. 서버를 한 번 껐다가 다시 켜 주세요.')
    if stage == 'all':
        _drop_empty(handler.store.path)
        data = Path(handler.store.path).resolve().parent
        if found['left']:
            warnings.append(f'백업에 사본이 없거나 내용이 달라진 첨부 파일 {found["left"]}개는 지우지 않고 그대로 두었습니다. ({data} 안 training·collect 또는 지정한 저장 폴더)')
        if found['copied']:
            warnings.append(f'기록에 없던 첨부 파일 {found["copied"]}개는 {found["kept"]} 에 사본을 두고 지웠습니다.')
        if found['other']:
            warnings.append(f'CampusView가 만든 것이 아닌 것으로 보이는 파일 {found["other"]}개는 지우지 않았습니다. 확인할 곳: {data / "training"}, {data / "collect"}')
        for place in found['own']:
            try:
                there = any(f.is_file() for f in Path(place).rglob('*'))
            except OSError:                     # a network folder that is away: the reset is done all the same
                there = True
            if there:
                warnings.append(f'학교가 지정한 저장 폴더에 남은 파일은 지우지 않았습니다. 필요하면 직접 확인하세요: {place}')
    if made['missing']:
        warnings.append(f'저장 폴더에서 찾지 못한 첨부 파일 {len(made["missing"])}개는 백업에 없습니다: ' + ', '.join(made['missing'][:3]))
    if link.get('on'):
        try:
            faults.exchange(link['url'], link['key'], state={'hash': '', 'school': '', 'techs': [], 'tickets': []})
        except ValueError as e:
            warnings.append(f'기사님 페이지(구글)를 비우지 못해 옛 접수가 남아 있을 수 있습니다. 구글 Apps Script의 배포를 지워 주세요. ({e})')
    return handler.reply(200, {'stage': stage, 'csrfToken': csrf, 'warnings': warnings,
                               'backup': {'name': made['name'], 'path': str(Path(handler.backup_folder()).resolve() / made['name']), 'files': made['pdfs']},
                               'restore': _how_to_restore(handler, made['name'])}, handler.session_cookie(token))


def _guarded(handler, db, stage, session, checked):
    """Not while a timetable is being searched, a plan is being read by the AI or an update is on its way."""
    run = maker.run_for(handler.store)
    with maker.RUN_LOCK:
        if run['running']:
            raise Refused('시간표를 만들거나 선택과목을 편성하는 중입니다. 끝나거나 멈춘 뒤에 초기화해 주세요.')
        run['running'] = True                   # holds maker._start off until the reset is over
    try:
        with handler.server.updater.held():
            if not plans.LOCK.acquire(blocking=False):      # its draft would be written after the reset
                raise Refused('도면 AI 분석이 진행 중입니다. 끝난 뒤에 초기화해 주세요.')
            try:
                with handler.store.gate.alone():            # before faults._busy: a request may take that one inside the gate
                    if not faults._busy.acquire(timeout=30):    # a round with the technicians' page must not write halfway
                        raise Refused('기사님 연결과 주고받는 중입니다. 잠시 뒤 다시 해 주세요.')
                    try:
                        return _reset(handler, db, stage, session, checked)
                    finally:
                        faults._busy.release()
            finally:
                plans.LOCK.release()
    except update_install.Busy:
        raise Refused('업데이트가 진행 중입니다. 끝난 뒤에 초기화해 주세요.') from None
    finally:
        run.update(maker.IDLE_RUN)


def mutate(handler, db, path, data, session):
    if path == '/api/reset/backup':
        try:
            made = backups.make(Path(handler.store.path), handler.backup_folder(), auto=True)
        except backups.BackupError as e:
            return handler.fail(409, f'백업하지 못했습니다. {e}')
        return handler.reply(200, {'name': made['name'], 'folder': str(Path(handler.backup_folder()).resolve()),
                                   'files': made['pdfs'], 'missing': len(made['missing'])})
    if path != '/api/reset/run':
        return handler.fail(404, '요청한 기능이 없습니다.')
    stage, password, phrase = data.get('stage'), data.get('password'), data.get('phrase')
    if set(data) != {'stage', 'password', 'phrase'} or stage not in PHRASES or not isinstance(password, str) or len(password) > 128 \
            or not isinstance(phrase, str):
        return handler.fail(400, '요청 형식이 올바르지 않습니다.')
    if not handler.store.allowed_attempt(handler.client_address[0]):
        return handler.fail(429, '비밀번호 시도가 많습니다. 15분 뒤 다시 시도하세요.')
    user = db.execute('SELECT * FROM admins WHERE username=?', (session['username'],)).fetchone()
    if not user or not hmac.compare_digest(password_hash(password, user['salt']), user['hash']):
        return handler.fail(403, '비밀번호가 일치하지 않습니다.')
    handler.store.forgive(handler.client_address[0])
    if phrase.strip() != PHRASES[stage]:
        return handler.fail(400, f'확인 문구가 다릅니다. 「{PHRASES[stage]}」를 그대로 입력하세요.')
    try:
        return _guarded(handler, db, stage, session, user['hash'])
    except Refused as e:
        return handler.fail(409, str(e))
