"""학교 초기화: 「지도만 새로 만들기」와 「전체 처음부터」.

Every table, settings key and attachment folder is listed here as deleted, kept or partly cleared. A table or key that is
not listed stops the reset before anything is touched (tests/test_reset.py fails for it too), so new data is never
silently left behind or thrown away.

The order is: administrator's password and the typed phrase, then (writers held off) a backup, then one transaction.
Attached files leave the disk only after that transaction, and only those the backup holds a copy of. Standard library only.
"""
import json
import secrets
import time
import hmac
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
                 'schoolBase')                      # rewritten to 'blank': the package's own school does not come back
SCHOOL_SETTINGS = (
    'staffSeeded', 'staffSchool', 'staffInitial', 'staffLeaving', 'staffHandover', 'staffOnLeave', 'staffGuideSkip',
    'calendarAlerts', 'neisSchool', 'neisKey', 'neisImported', 'neisPending', 'neisFeed',
    'timetable', 'timetableSeeded', 'swaps', 'handover', 'dutyNext', 'features', 'grants', 'hoursCheck', 'loans',
    'minimum', 'minimumSent', 'presence', 'roomBooking', 'rosterSettings', 'setupSteps', 'branding', MARK,
    'faultLink', 'faultTechs', 'faultOptions', 'faultSync')

# ------------------------------------------------------------------ the folders beside the database
# 'files': the attached files named in the database go (전체). 'keep': never touched.
FOLDERS = {'training': 'files', 'collect': 'files', 'backups': 'keep', 'demo': 'keep', 'update': 'keep', 'before-restore-': 'keep'}

ROOT = SCHEMA = EMPTY = now = password_hash = None
staff = newyear = handover = faults = maker = backups = devices = setup = update_install = None


def bind(staff_module, handover_module, faults_module, maker_module, backups_module, devices_module, setup_module,
         update_module):
    global staff, newyear, handover, faults, maker, backups, devices, setup, update_install
    staff, newyear, handover, faults = staff_module, staff_module.newyear, handover_module, faults_module
    maker, backups, devices, setup, update_install = maker_module, backups_module, devices_module, setup_module, update_module


def use(root, schema, empty_structure, now, password_hash):
    """What server.py itself provides."""
    globals().update(ROOT=root, SCHEMA=schema, EMPTY=empty_structure, now=now, password_hash=password_hash)


class Refused(Exception):
    """Nothing was changed; the message is for the screen."""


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
    rows = db.execute('SELECT path, top FROM reset_trash').fetchall()
    if not rows:
        return 0
    used, left = _referred(db, db_path), 0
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
    return left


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
        steps = ['서버 창(검은 창)을 닫아 서버를 끕니다.', '설치 폴더의 05-Restore.cmd를 실행합니다.',
                 f'목록에서 「{at:%Y-%m-%d %H:%M:%S}  직접」 줄의 번호를 넣고, 「예」를 입력합니다.', '서버를 다시 켭니다.']
    else:
        steps = ['서버를 끕니다.', f'자료 파일 {data} 과 그 -wal, -shm 파일을 다른 곳에 옮깁니다.',
                 f'백업 파일 {folder / name} 을 {data.name} 이름으로 {data.parent} 에 복사합니다.',
                 f'올린 파일(이수증·취합)의 사본은 {folder / "certificates"} 에 있습니다. 자료 폴더 위치가 보통과 달라 05-Restore.cmd로는 되돌릴 수 없으니 담당자에게 도움을 받으세요.']
    return {'note': first, 'steps': steps, 'after': '되돌리면 초기화한 뒤에 새로 넣은 내용은 사라집니다. 그때의 자료 파일은 runtime 폴더 안 before-restore-… 에 옮겨 둡니다.'}


def _run(handler, db, stage, username):
    """One reset, everyone else's writing held off from before the backup until the commit."""
    path, folder = Path(handler.store.path), handler.backup_folder()
    try:
        db.execute('BEGIN IMMEDIATE')
        odd = _unknown(db)
        if odd:
            raise Refused('이 버전이 분류하지 않은 자료가 있어 아무것도 지우지 않았습니다: ' + ', '.join(odd[:5]))
        try:
            made = backups.make(path, folder)
        except backups.BackupError as e:
            raise Refused(f'백업하지 못해 아무것도 지우지 않았습니다. {e}') from None
        left = _list_files(db, path, folder) if stage == 'all' else 0
        db.execute('PRAGMA secure_delete=ON')
        _erase(handler, db, stage, username)
        token, csrf = handler.store.issue_session(db, username)
        db.commit()
    except Refused:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        print(f'reset failed: {type(e).__name__}: {e}', flush=True)
        raise Refused('지우는 중에 문제가 생겨 아무것도 지우지 않았습니다. 잠시 뒤 다시 해 주세요.') from e
    return made, left, token, csrf


def _reset(handler, db, stage, username):
    warnings = []
    box = handler.store.staff_vault
    # Read before it is deleted: the technicians' page at Google still holds the tickets and is emptied afterwards.
    link = faults.link(db, box) if stage == 'all' else {}
    made, left, token, csrf = _run(handler, db, stage, username)
    if stage == 'all':
        handler.store.blank = True
    try:
        waiting = purge(db, handler.store.path)
    except Exception as e:                      # the reset itself is done; the list is tried again at the next start
        print(f'reset: {type(e).__name__}', flush=True)
        waiting = -1
    if waiting:
        warnings.append('지우지 못한 첨부 파일이 있습니다(열려 있는 파일 등). 서버를 다시 켜면 다시 시도합니다.')
    if left:
        warnings.append(f'백업에 사본이 없거나 내용이 달라진 첨부 파일 {left}개는 지우지 않고 그대로 두었습니다.')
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


def _guarded(handler, db, stage, username):
    """Not while a timetable is being searched or an update is on its way."""
    run = maker.run_for(handler.store)
    with maker.RUN_LOCK:
        if run['running']:
            raise Refused('시간표를 자동으로 만드는 중입니다. 끝나거나 멈춘 뒤에 초기화해 주세요.')
        run['running'] = True                   # holds maker._start off until the reset is over
    try:
        with handler.server.updater.held():
            if not faults._busy.acquire(timeout=30):        # a round with the technicians' page must not write halfway
                raise Refused('기사님 연결과 주고받는 중입니다. 잠시 뒤 다시 해 주세요.')
            try:
                return _reset(handler, db, stage, username)
            finally:
                faults._busy.release()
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
        return _guarded(handler, db, stage, session['username'])
    except Refused as e:
        return handler.fail(409, str(e))
