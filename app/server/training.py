"""연수 이수증 취합: a teacher collects training certificates (PDF) from colleagues.

A collection (취합) is pure configuration data: title, notice text, target, required hours, recognition period and
the list of accepted courses. Nothing about a particular training is written in code, and nothing is added up or
judged automatically.

Who may do what
  Personal identity only: a signed-in staff member (web cookie, /api/training/*) or that teacher's tray program
  (bearer token, /api/agent/training/*). The administrator account and the shared viewing password are not people.
  Every teacher adds courses, uploads, and sees and deletes their own files.
  A teacher becomes a collector (담당자) by creating a collection or by joining one; there is no approval step.
  Every appointment and every access to other people's files goes to tr_audit, and the administrator can block a
  teacher from collecting.

Files are kept outside the database as <folder>/<teacher>/<course>.pdf. The server makes every name; nothing the
client sends is ever used as a path.

Standard library only. Wired into server.py through bind(), initialize(), get(), mutate(), agent_get(), agent_post().
"""
import base64
import binascii
import hmac
import json
import os
import re
import secrets
import unicodedata
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

staff = reminders = None

MAX_PDF = 20 * 1024 * 1024
UPLOAD_BODY = MAX_PDF * 4 // 3 + 64 * 1024      # base64 inside JSON
UPLOAD_TIMEOUT = 60                             # seconds without any data, only while an upload is being read
UPLOAD_PATHS = frozenset(('/api/training/upload', '/api/agent/training/upload'))
UPLOAD_DEADLINE = 180                           # seconds for the whole body, however steadily it trickles in
UPLOAD_SLOTS = 4                                # uploads handled at once: each holds about 100MB while it lasts
UPLOAD_WAIT = 10                                # seconds to wait for a free one before answering "try again"
VIEW_LOG_EVERY = timedelta(hours=1)             # looking again within this is not written again
CLOSED = '마감된 취합입니다. 담당 선생님에게 문의하세요.'

MAX_COLLECTIONS = 200
MAX_COURSES = 200
TITLE_LIMIT = 80          # the reminder title and note limits, so the notice can be sent as it is
NOTE_LIMIT = 500
NOTICE_DAYS = 7           # default submission date of a notice
NOTICE_LEAD = 'd60'       # the longest reminder lead, so that a notice shows at once
NOTICE_MAX_DAYS = 59      # a later submission date would not show up at once
STEM_LIMIT = 60

ITEM_ID = re.compile(r'[0-9a-f]{16}')
_RESERVED = re.compile(r'(CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(COM|LPT)[0-9¹²³])', re.IGNORECASE)
XLSX_MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
NOT_FOUND = '요청한 기능이 없습니다.'


class Denied(Exception):
    """403: signed in, but not allowed."""


def bind(staff_module, reminders_module):
    global staff, reminders
    staff, reminders = staff_module, reminders_module
    staff.forget_person = retire


def initialize(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS tr_collections(id TEXT PRIMARY KEY, title TEXT NOT NULL, note TEXT NOT NULL,
            target TEXT NOT NULL, hours INTEGER NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL,
            created_by TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS tr_courses(id TEXT PRIMARY KEY, collection_id TEXT NOT NULL, key TEXT NOT NULL,
            name TEXT NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(collection_id, key));
        CREATE TABLE IF NOT EXISTS tr_organizers(collection_id TEXT NOT NULL, staff_id TEXT NOT NULL, joined_at TEXT NOT NULL,
            PRIMARY KEY(collection_id, staff_id));
        CREATE TABLE IF NOT EXISTS tr_files(id TEXT PRIMARY KEY, collection_id TEXT NOT NULL, staff_id TEXT NOT NULL,
            staff_name TEXT NOT NULL, root TEXT NOT NULL, folder TEXT NOT NULL, filename TEXT NOT NULL,
            size INTEGER NOT NULL, uploaded_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS tr_files_owner ON tr_files(collection_id, staff_id);
        CREATE TABLE IF NOT EXISTS tr_file_courses(file_id TEXT NOT NULL, course_id TEXT NOT NULL, position INTEGER NOT NULL,
            PRIMARY KEY(file_id, course_id));
        CREATE TABLE IF NOT EXISTS tr_blocked(staff_id TEXT PRIMARY KEY, reason TEXT NOT NULL, by TEXT NOT NULL, at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS tr_notices(collection_id TEXT NOT NULL, item_id TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS tr_closed(collection_id TEXT PRIMARY KEY, by TEXT NOT NULL, at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS tr_deleted(collection_id TEXT PRIMARY KEY, by TEXT NOT NULL, at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS tr_audit(seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, who TEXT NOT NULL,
            action TEXT NOT NULL, collection_id TEXT NOT NULL, target TEXT NOT NULL, detail TEXT NOT NULL, ip TEXT NOT NULL);
    ''')


def audit(db, handler, who, action, collection_id='', target='', detail=''):
    """Never trimmed: who became a collector, and who took whose file when."""
    db.execute('INSERT INTO tr_audit(at,who,action,collection_id,target,detail,ip) VALUES(?,?,?,?,?,?,?)',
               (staff.now(), who, action, collection_id, target, detail[:200], handler.client_address[0]))


def audit_view(db, handler, who, action, collection_id):
    """Looking at other people's submissions, at most once an hour per person, list and collection."""
    since = (datetime.now(timezone.utc) - VIEW_LOG_EVERY).isoformat(timespec='seconds')
    if not db.execute('SELECT 1 FROM tr_audit WHERE who=? AND action=? AND collection_id=? AND at>?',
                      (who, action, collection_id, since)).fetchone():
        audit(db, handler, who, action, collection_id)
        db.commit()


def retire(handler, db, by, uid):
    """교직원코드 uid is being deleted, or registered anew: nothing kept here passes to whoever holds it next.
    Uploaded files stay as proof of training, under a key that no 교직원코드 can have ('#')."""
    kept = f'{uid}#{secrets.token_hex(4)}'
    changed = sum(db.execute(sql, args).rowcount for sql, args in (
        ('DELETE FROM tr_organizers WHERE staff_id=?', (uid,)),
        ('DELETE FROM tr_blocked WHERE staff_id=?', (uid,)),
        ('UPDATE tr_files SET staff_id=? WHERE staff_id=?', (kept, uid)),
        ('UPDATE tr_collections SET created_by=? WHERE created_by=?', (kept, uid)),
        ('UPDATE tr_courses SET created_by=? WHERE created_by=?', (kept, uid))))
    if changed:
        name = next((p.get('name', '') for p in staff.staff_public(db) if p['id'] == uid), '')
        audit(db, handler, by, '교직원 삭제로 권한 해제', target=uid, detail=f'{name} 보존 키 {kept}'.strip())


# ------------------------------------------------------------------ names
def course_key(name):
    """Spacing, case and punctuation do not make a different course, except '+', '#' (C, C++, C#) and '.', '-',
    '~', '/' between two numbers (1.5시간 is not 15시간, 1-2차, 1~2차, 1/2차 are distinct from 12차 and each other)."""
    text = ''.join(unicodedata.normalize('NFKC', name).casefold().split())
    text = ''.join('~' if c in '\u301c\u223c' else '/' if c in '\u2044\u2215'
                   else '-' if c == '\u2212' or unicodedata.category(c) == 'Pd' else c for c in text)
    return ''.join(c for i, c in enumerate(text)
                   if c.isalnum() or c in '+#' or c in '.-~/' and text[i - 1:i].isdigit() and text[i + 1:i + 2].isdigit())


def safe_name(text, limit):
    """One Windows-safe path component, or '' when nothing usable is left."""
    text = unicodedata.normalize('NFC', text)
    text = ''.join('_' if c in '<>:"/\\|?*' else c for c in text if unicodedata.category(c)[0] != 'C')
    text = text.strip(' .')[:limit].rstrip(' .')
    if _RESERVED.fullmatch(text.split('.')[0].rstrip(' ')):
        text = '_' + text
    return text


def default_root(handler):
    return handler.store.path.parent / 'training'


def current_folder(db):
    """The administrator's folder, or '' for the default under runtime/."""
    row = db.execute("SELECT value FROM settings WHERE key='trainingFolder'").fetchone()
    return json.loads(row['value']) if row else ''


def file_path(handler, row):
    return (Path(row['root']) if row['root'] else default_root(handler)) / row['folder'] / row['filename']


def teacher_folder(db, uid, name):
    """<name>, or <name>(<staff id>) when somebody else has or had that name."""
    base = safe_name(name, 40) or uid
    taken = {r['folder'].casefold() for r in db.execute('SELECT folder FROM tr_files WHERE staff_id<>?', (uid,))}
    namesake = any((safe_name(p.get('name', ''), 40) or p['id']).casefold() == base.casefold()
                   for p in staff.staff_public(db) if p['id'] != uid)
    candidate, n = (f'{base}({uid})' if namesake else base), 1
    while candidate.casefold() in taken:
        n += 1
        candidate = f'{base}({uid})' + (f'({n - 1})' if n > 2 else '')
    return candidate


def free_name(handler, db, root, folder, names, ignore):
    """A file name nobody uses: '<course>.pdf' or '<first course> 외 N건.pdf', then ' (2)', ' (3)' ..."""
    extra = f' 외 {len(names) - 1}건' if len(names) > 1 else ''
    stem = (safe_name(names[0], STEM_LIMIT - len(extra)) or '연수') + extra
    used = {(r['folder'].casefold(), r['filename'].casefold())
            for r in db.execute('SELECT id, folder, filename FROM tr_files') if r['id'] not in ignore}
    ours = {str(file_path(handler, r)).casefold()
            for r in db.execute('SELECT * FROM tr_files') if r['id'] in ignore}
    base = (Path(root) if root else default_root(handler)) / folder
    n = 1
    while True:
        filename = f'{stem} ({n}).pdf' if n > 1 else f'{stem}.pdf'
        path = base / filename
        if (folder.casefold(), filename.casefold()) not in used and (str(path).casefold() in ours or not path.exists()):
            return filename
        n += 1


# ------------------------------------------------------------------ reads
def _collection(db, cid):
    row = db.execute('SELECT * FROM tr_collections WHERE id=?', (cid,)).fetchone() if isinstance(cid, str) and ITEM_ID.fullmatch(cid) else None
    if not row or _deleted(db, cid):
        raise LookupError('취합이 없습니다.')
    return row


def _deleted(db, cid):
    return db.execute('SELECT 1 FROM tr_deleted WHERE collection_id=?', (cid,)).fetchone() is not None


def _closed(db, cid):
    return db.execute('SELECT 1 FROM tr_closed WHERE collection_id=?', (cid,)).fetchone() is not None


def _not_closed(db, cid):
    if _closed(db, cid):
        raise Denied(CLOSED)


def _end_notices(db, cid):
    """Takes back every reminder this collection has sent: nobody is told to hand in what can no longer be handed in."""
    items = 'SELECT item_id FROM tr_notices WHERE collection_id=?'
    db.execute(f'DELETE FROM rm_people WHERE item_id IN ({items})', (cid,))
    db.execute(f'DELETE FROM rm_items WHERE id IN ({items})', (cid,))
    db.execute('DELETE FROM tr_notices WHERE collection_id=?', (cid,))


def _collections(db):
    """Those not deleted, newest first."""
    return db.execute('''SELECT * FROM tr_collections WHERE id NOT IN (SELECT collection_id FROM tr_deleted)
                         ORDER BY created_at DESC, rowid DESC''').fetchall()


def _blocked(db, uid):
    return db.execute('SELECT 1 FROM tr_blocked WHERE staff_id=?', (uid,)).fetchone() is not None


def _is_organizer(db, uid, cid):
    return not _blocked(db, uid) and db.execute('SELECT 1 FROM tr_organizers WHERE collection_id=? AND staff_id=?', (cid, uid)).fetchone() is not None


def _not_blocked(db, uid):
    if _blocked(db, uid):
        raise Denied('관리자가 이수증 취합 권한을 차단했습니다. 관리자에게 문의하세요.')


def _organizing(db, uid, cid):
    collection = _collection(db, cid)
    _not_blocked(db, uid)
    if not _is_organizer(db, uid, cid):
        raise Denied('이 취합의 담당자만 볼 수 있습니다. 「이수증 취합하기」를 누르면 담당자가 됩니다.')
    return collection


def _courses_of(db, file_id):
    return [{'id': r['id'], 'name': r['name']} for r in db.execute(
        'SELECT c.id, c.name FROM tr_file_courses f JOIN tr_courses c ON c.id=f.course_id WHERE f.file_id=? ORDER BY f.position', (file_id,))]


def _file_view(db, row):
    return {'fileId': row['id'], 'courses': _courses_of(db, row['id']), 'path': f'{row["folder"]}/{row["filename"]}',
            'size': row['size'], 'uploadedAt': row['uploaded_at']}


def _files(db, cid, uid=None):
    sql, args = 'SELECT * FROM tr_files WHERE collection_id=?', [cid]
    if uid is not None:
        sql, args = sql + ' AND staff_id=?', args + [uid]
    return db.execute(sql + ' ORDER BY folder, filename', args).fetchall()


def overview(db, uid):
    names = {p['id']: p['name'] for p in staff.staff_public(db)}
    out = []
    for c in _collections(db):
        out.append({'closed': _closed(db, c['id']), 'id': c['id'], 'title': c['title'], 'note': c['note'], 'target': c['target'], 'hours': c['hours'],
                    'start': c['start'], 'end': c['end'], 'createdBy': names.get(c['created_by'], '(명렬에 없음)'),
                    'courses': [{'id': r['id'], 'name': r['name']} for r in
                                db.execute('SELECT id, name FROM tr_courses WHERE collection_id=? ORDER BY name', (c['id'],))],
                    'organizer': _is_organizer(db, uid, c['id']),
                    'myFiles': [_file_view(db, f) for f in _files(db, c['id'], uid)]})
    return {'me': uid, 'name': names.get(uid, ''), 'blocked': _blocked(db, uid), 'maxBytes': MAX_PDF, 'collections': out}


def roster(db, cid):
    """Every active staff member with what they have handed in. Public fields only."""
    done = {}
    for f in _files(db, cid):
        entry = done.setdefault(f['staff_id'], {'files': 0, 'courses': [], 'at': ''})
        entry['files'] += 1
        entry['courses'] += [c['name'] for c in _courses_of(db, f['id'])]
        entry['at'] = max(entry['at'], f['uploaded_at'])
    out = []
    for p in reminders.directory(db):
        d = done.get(p['id'])
        out.append({'id': p['id'], 'name': p['name'], 'dept': p['dept'], 'position': p['position'], 'submitted': bool(d),
                    'files': d['files'] if d else 0, 'courses': d['courses'] if d else [], 'uploadedAt': d['at'] if d else ''})
    return out


def _sheet_name(title, used):
    base = re.sub(r"[\[\]:*?/\\']", ' ', title).strip() or '취합'
    name, n = base[:31], 1
    while name.casefold() in used:
        n += 1
        name = f'{base[:24]} ({n})'
    used.add(name.casefold())
    return name


def workbook(db, devices, collections):
    header = ['교직원코드', '이름', '부서', '직위', '제출', '제출한 연수', '최근 제출일']
    used, sheets = set(), []
    for c in collections:
        rows = [header] + [[p['id'], p['name'], p['dept'], p['position'], 'O' if p['submitted'] else '',
                            ', '.join(p['courses']), staff.local_day(p['uploadedAt'])] for p in roster(db, c['id'])]
        sheets.append({'name': _sheet_name(c['title'], used), 'rows': rows, 'widths': [12, 12, 14, 10, 6, 40, 12]})
    return devices.write_xlsx(sheets)


def _get(handler, db, uid, route):
    """Returns once the response is sent."""
    query = parse_qs(urlsplit(handler.path).query)
    cid = query.get('id', [''])[0]
    if route == 'me':
        return handler.reply(200, overview(db, uid))
    if route == 'status':
        _organizing(db, uid, cid)
        people = roster(db, cid)
        audit_view(db, handler, uid, '제출 현황 조회', cid)
        return handler.reply(200, {'people': people, 'total': len(people), 'submitted': sum(p['submitted'] for p in people)})
    if route == 'files':
        _organizing(db, uid, cid)
        audit_view(db, handler, uid, '파일 목록 조회', cid)
        return handler.reply(200, {'files': [{'staffId': f['staff_id'], 'name': f['staff_name'], **_file_view(db, f)} for f in _files(db, cid)]})
    if route == 'file':
        row = db.execute('SELECT * FROM tr_files WHERE id=?', (cid,)).fetchone()
        # One answer for "no such file" and "not yours", so ids cannot be probed.
        if not row or _deleted(db, row['collection_id']) or row['staff_id'] != uid and not _is_organizer(db, uid, row['collection_id']):
            raise LookupError('파일이 없거나 볼 수 없습니다.')
        try:
            body = file_path(handler, row).read_bytes()
        except OSError:
            raise LookupError('서버에 저장된 파일을 찾을 수 없습니다. 올린 선생님에게 다시 올려 달라고 하세요.') from None
        if row['staff_id'] != uid:
            audit(db, handler, uid, '파일 내려받기', row['collection_id'], row['staff_id'], f'{row["folder"]}/{row["filename"]}')
            db.commit()
        return handler.devices.send_file(handler, body, row['filename'], 'application/pdf')
    if route == 'export.xlsx':
        _not_blocked(db, uid)
        if cid:
            chosen = [_organizing(db, uid, cid)]
        else:
            chosen = db.execute('''SELECT c.* FROM tr_collections c JOIN tr_organizers o ON o.collection_id=c.id
                                   WHERE o.staff_id=? AND c.id NOT IN (SELECT collection_id FROM tr_deleted)
                                   ORDER BY c.created_at, c.rowid''', (uid,)).fetchall()
        if not chosen:
            raise LookupError('담당하는 취합이 없습니다.')
        body = workbook(db, handler.devices, chosen)
        for c in chosen:
            audit(db, handler, uid, '제출 현황 엑셀', c['id'])
        db.commit()
        return handler.devices.send_file(handler, body, '연수이수증현황.xlsx', XLSX_MIME)
    raise LookupError(NOT_FOUND)


# ------------------------------------------------------------------ writes
def _clean_name(value):
    name = reminders._text(value, TITLE_LIMIT, '연수 이름', True)
    name = ' '.join(''.join(c for c in name if unicodedata.category(c) not in ('Cf', 'Cs')).split())
    if not any(c.isalnum() for c in name):
        raise ValueError('연수 이름에 글자나 숫자를 넣어 주세요.')
    return name


def _add_course(db, uid, cid, value):
    """(course id, shown name, already there). The first spelling stays."""
    name = _clean_name(value)
    key = course_key(name)
    row = db.execute('SELECT id, name FROM tr_courses WHERE collection_id=? AND key=?', (cid, key)).fetchone()
    if row:
        return row['id'], row['name'], True
    _not_closed(db, cid)
    if db.execute('SELECT COUNT(*) FROM tr_courses WHERE collection_id=?', (cid,)).fetchone()[0] >= MAX_COURSES:
        raise ValueError(f'인정 연수는 {MAX_COURSES}개까지 둘 수 있습니다.')
    rid = secrets.token_hex(8)
    db.execute('INSERT INTO tr_courses VALUES(?,?,?,?,?,?)', (rid, cid, key, name, uid, staff.now()))
    return rid, name, False


def _day(value, what):
    try:
        if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
            raise ValueError
        date.fromisoformat(value)
    except ValueError:
        raise ValueError(f'{what}을 YYYY-MM-DD로 적어 주세요.') from None
    return value


def _save(handler, db, uid, data):
    _not_blocked(db, uid)
    cid = data.get('id')
    title = reminders._text(data.get('title'), TITLE_LIMIT, '제목', True)
    note = reminders._text(data.get('note'), NOTE_LIMIT, '안내 문구')
    target = reminders._text(data.get('target'), 200, '대상')
    hours = data.get('hours')
    if type(hours) is not int or not 0 <= hours <= 1000:
        raise ValueError('필수 시간은 0~1000 사이 숫자로 적어 주세요.')
    start, end = _day(data.get('start'), '인정 기간 시작일'), _day(data.get('end'), '인정 기간 종료일')
    if end < start:
        raise ValueError('종료일이 시작일보다 빠릅니다.')
    courses = data.get('courses', [])
    if not isinstance(courses, list) or len(courses) > MAX_COURSES:
        raise ValueError(f'인정 연수는 {MAX_COURSES}개까지 둘 수 있습니다.')
    at = staff.now()
    if cid:
        old = _organizing(db, uid, cid)
        if _closed(db, cid) and (title, start, end) != (old['title'], old['start'], old['end']):
            raise Denied('마감된 취합은 제목과 인정 기간을 고칠 수 없습니다. 마감을 해제한 뒤 고치세요.')
        db.execute('UPDATE tr_collections SET title=?, note=?, target=?, hours=?, start=?, end=?, updated_at=? WHERE id=?',
                   (title, note, target, hours, start, end, at, cid))
        for field, label, new in (('title', '제목', title), ('note', '안내', note), ('target', '대상', target),
                                  ('hours', '시간', hours), ('start', '기간 시작', start), ('end', '기간 끝', end)):
            if old[field] != new:
                audit(db, handler, uid, '취합 수정', cid, detail=f'{label}: {str(old[field])[:90]} → {str(new)[:90]}')
    else:
        if len(_collections(db)) >= MAX_COLLECTIONS:
            raise ValueError(f'취합은 {MAX_COLLECTIONS}개까지 만들 수 있습니다.')
        cid = secrets.token_hex(8)
        db.execute('INSERT INTO tr_collections VALUES(?,?,?,?,?,?,?,?,?,?)', (cid, title, note, target, hours, start, end, uid, at, at))
        db.execute('INSERT INTO tr_organizers VALUES(?,?,?)', (cid, uid, at))
        audit(db, handler, uid, '담당자 지정', cid, uid, '취합 만들기: ' + title)
    for name in courses:
        _, shown, existed = _add_course(db, uid, cid, name)
        if data.get('id') and not existed:
            audit(db, handler, uid, '인정 연수 추가', cid, detail=shown)
    return {'id': cid}


def _upload(handler, db, uid, data, undo, stale):
    """Store one PDF for one or more courses. What it covers is taken away from this teacher's earlier files;
    a file left with no course is removed. `undo` reverts file changes, `stale` is deleted after the commit."""
    collection = _collection(db, data.get('id'))
    cid = collection['id']
    _not_closed(db, cid)
    wanted = data.get('courses')
    if not isinstance(wanted, list) or not 1 <= len(wanted) <= MAX_COURSES or any(not isinstance(x, str) for x in wanted):
        raise ValueError('이수한 연수를 하나 이상 체크해 주세요.')
    wanted = list(dict.fromkeys(wanted))
    known = {r['id']: r['name'] for r in db.execute('SELECT id, name FROM tr_courses WHERE collection_id=?', (cid,))}
    if any(x not in known for x in wanted):
        raise ValueError('이 취합의 인정 연수 목록에 없는 항목이 있습니다. 화면을 새로 열어 주세요.')
    try:
        blob = base64.b64decode(data.get('file') or '', validate=True)
    except (TypeError, ValueError, binascii.Error):
        raise ValueError('파일을 읽을 수 없습니다.') from None
    if len(blob) > MAX_PDF:
        raise OverflowError
    if not blob.startswith(b'%PDF-'):
        raise ValueError('PDF 파일만 올릴 수 있습니다.')

    person = next(p for p in staff.staff_public(db) if p['id'] == uid)
    gone, kept = [], []
    for row in _files(db, cid, uid):
        have = [c['id'] for c in _courses_of(db, row['id'])]
        left = [x for x in have if x not in wanted]
        if not left:
            gone.append(row)
        elif len(left) < len(have):
            kept.append((row, left))
    gone_ids = {r['id'] for r in gone}
    root = current_folder(db)
    folder = teacher_folder(db, uid, person['name'])
    fid = secrets.token_hex(8)
    base = (Path(root) if root else default_root(handler)) / folder
    base.mkdir(parents=True, exist_ok=True)
    temp = base / f'.{fid}.tmp'
    undo.append(lambda: temp.unlink(missing_ok=True))
    temp.write_bytes(blob)

    for row, left in kept:          # a file that lost some courses is renamed to what it still covers
        db.executemany('DELETE FROM tr_file_courses WHERE file_id=? AND course_id=?', [(row['id'], x) for x in wanted])
        name = free_name(handler, db, row['root'], row['folder'], [known[x] for x in left], {row['id']})
        old = file_path(handler, row)
        new = old.with_name(name)
        if name != row['filename'] and old.exists():
            os.replace(old, new)
            undo.append(lambda old=old, new=new: os.replace(new, old))
            db.execute('UPDATE tr_files SET filename=? WHERE id=?', (name, row['id']))

    filename = free_name(handler, db, root, folder, [known[x] for x in wanted], gone_ids)
    final = base / filename
    for row in gone:
        db.execute('DELETE FROM tr_file_courses WHERE file_id=?', (row['id'],))
        db.execute('DELETE FROM tr_files WHERE id=?', (row['id'],))
        old = file_path(handler, row)
        if str(old).casefold() != str(final).casefold():
            stale.append(old)
    db.execute('INSERT INTO tr_files VALUES(?,?,?,?,?,?,?,?,?)',
               (fid, cid, uid, person['name'], root, folder, filename, len(blob), staff.now()))
    db.executemany('INSERT INTO tr_file_courses VALUES(?,?,?)', [(fid, x, n) for n, x in enumerate(wanted)])
    # Who has handed something in is no longer told to.
    db.execute('UPDATE rm_people SET done_at=? WHERE staff_id=? AND item_id IN (SELECT item_id FROM tr_notices WHERE collection_id=?)',
               (reminders.stamp(), uid, cid))
    os.replace(temp, final)         # last, so a failure above leaves the earlier file untouched
    return {'fileId': fid, 'path': f'{folder}/{filename}', 'replaced': len(gone) + len(kept)}


def _notify(handler, db, uid, data):
    """Tell those who have not handed anything in, through 기한 알림. Only when the collector asks."""
    collection = _organizing(db, uid, data.get('id'))
    cid = collection['id']
    _not_closed(db, cid)
    people = [p['id'] for p in roster(db, cid) if not p['submitted']]
    only = data.get('people')
    if only is not None:
        if not isinstance(only, list) or any(not isinstance(x, str) for x in only):
            raise ValueError('알릴 사람 목록이 올바르지 않습니다.')
        people = [x for x in people if x in set(only)]
    today = reminders.local_now().date()
    due = data.get('date') or (today + timedelta(days=NOTICE_DAYS)).isoformat()
    if date.fromisoformat(_day(due, '제출 기한')) > today + timedelta(days=NOTICE_MAX_DAYS):
        raise ValueError(f'제출 기한은 {NOTICE_MAX_DAYS}일 안의 날짜로 골라 주세요.')
    if not people:
        return {'sent': 0, 'people': []}
    # A new notice replaces the earlier one for the same people, so nobody is told twice.
    old = [r['item_id'] for r in db.execute('SELECT item_id FROM tr_notices WHERE collection_id=?', (cid,))]
    for item in old:
        db.executemany('DELETE FROM rm_people WHERE item_id=? AND staff_id=?', [(item, p) for p in people])
        if not db.execute('SELECT 1 FROM rm_people WHERE item_id=?', (item,)).fetchone():
            db.execute('DELETE FROM rm_items WHERE id=?', (item,))
            db.execute('DELETE FROM tr_notices WHERE item_id=?', (item,))
    for n in range(0, len(people), reminders.MAX_PEOPLE):
        item = reminders.write(db, uid, 'save', {'title': collection['title'], 'note': collection['note'], 'date': due,
                                                 'leads': [NOTICE_LEAD], 'people': people[n:n + reminders.MAX_PEOPLE]})
        db.execute('INSERT INTO tr_notices VALUES(?,?)', (cid, item))
    audit(db, handler, uid, '알림 보내기', cid, '', f'{len(people)}명, 기한 {due}')
    return {'sent': len(people), 'people': people}


def _write(handler, db, uid, route, data, undo, stale):
    if route == 'save':
        return _save(handler, db, uid, data)
    if route == 'organize':
        collection = _collection(db, data.get('id'))
        _not_blocked(db, uid)
        cur = db.execute('INSERT OR IGNORE INTO tr_organizers VALUES(?,?,?)', (collection['id'], uid, staff.now()))
        if cur.rowcount:
            audit(db, handler, uid, '담당자 지정', collection['id'], uid, '이수증 취합하기')
        return {'id': collection['id']}
    if route == 'course':
        collection = _collection(db, data.get('id'))
        _not_blocked(db, uid)
        _not_closed(db, collection['id'])
        course, name, existed = _add_course(db, uid, collection['id'], data.get('name'))
        if not existed:
            audit(db, handler, uid, '인정 연수 추가', collection['id'], detail=name)
        return {'courseId': course, 'name': name, 'existed': existed}
    if route == 'close':
        cid, closed = _organizing(db, uid, data.get('id'))['id'], data.get('closed')
        if not isinstance(closed, bool):
            raise ValueError('마감 여부를 골라 주세요.')
        if closed != _closed(db, cid):
            if closed:
                db.execute('INSERT INTO tr_closed VALUES(?,?,?)', (cid, uid, staff.now()))
                _end_notices(db, cid)       # reopening does not bring them back; a new notice can be sent
            else:
                db.execute('DELETE FROM tr_closed WHERE collection_id=?', (cid,))
            audit(db, handler, uid, '취합 마감' if closed else '취합 마감 해제', cid)
        return {'id': cid, 'closed': closed}
    if route == 'upload':
        return _upload(handler, db, uid, data, undo, stale)
    if route == 'delete':
        row = db.execute('SELECT * FROM tr_files WHERE id=? AND staff_id=?', (str(data.get('fileId', '')), uid)).fetchone()
        if not row or _deleted(db, row['collection_id']):
            raise LookupError('내 파일이 아니거나 이미 지운 파일입니다.')
        _not_closed(db, row['collection_id'])
        db.execute('DELETE FROM tr_file_courses WHERE file_id=?', (row['id'],))
        db.execute('DELETE FROM tr_files WHERE id=?', (row['id'],))
        file_path(handler, row).unlink(missing_ok=True)
        return {'ok': True}
    if route == 'notify':
        return _notify(handler, db, uid, data)
    raise LookupError(NOT_FOUND)


def _answer(handler, db, action):
    """Run one request and turn refusals into answers. The connection commits on exit, so every refusal rolls back first."""
    try:
        return action()
    except Denied as e:
        status, message = 403, str(e)
    except LookupError as e:
        status, message = 404, str(e)
    except ValueError as e:
        status, message = 400, str(e)
    except OverflowError:
        status, message = 413, f'파일은 {MAX_PDF // 1024 // 1024}MB까지 올릴 수 있습니다.'
    db.rollback()
    return handler.fail(status, message)


def _run(handler, db, uid, route, data):
    undo, stale = [], []

    def action():
        try:
            db.execute('BEGIN IMMEDIATE')
            out = _write(handler, db, uid, route, data, undo, stale)
            db.commit()
        except BaseException as e:
            for step in reversed(undo):
                try:
                    step()
                except OSError:
                    pass
            if isinstance(e, OSError):
                db.rollback()
                return handler.fail(503, '서버의 저장 폴더에서 파일을 처리하지 못했습니다. 파일이 열려 있는지, 폴더를 쓸 수 있는지 확인하세요.')
            raise
        for path in stale:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass        # left behind; its name is not handed out again while the file exists
        return handler.reply(200, out)
    return _answer(handler, db, action)


# ------------------------------------------------------------------ administrator (web only)
def _admin_settings(handler, db):
    names = {p['id']: p['name'] for p in staff.staff_public(db)}
    return {'folder': current_folder(db), 'defaultFolder': str(default_root(handler)),
            'blocked': [{'staffId': r['staff_id'], 'name': names.get(r['staff_id'], ''), 'reason': r['reason'], 'at': r['at']}
                        for r in db.execute('SELECT * FROM tr_blocked ORDER BY at')],
            'collections': [{'id': c['id'], 'title': c['title'], 'createdBy': names.get(c['created_by'], '(명렬에 없음)'),
                             'closed': _closed(db, c['id']), 'files': len(_files(db, c['id']))} for c in _collections(db)],
            'organizers': [{'staffId': r['staff_id'], 'name': names.get(r['staff_id'], ''), 'collectionId': r['collection_id'],
                            'title': r['title'], 'joinedAt': r['joined_at']}
                           for r in db.execute('''SELECT o.*, c.title FROM tr_organizers o JOIN tr_collections c ON c.id=o.collection_id
                                                  WHERE c.id NOT IN (SELECT collection_id FROM tr_deleted)
                                                  ORDER BY o.joined_at''')]}


def _admin_folder(handler, db, data):
    value = data.get('path')
    if not isinstance(value, str) or len(value) > 150:
        raise ValueError('폴더 경로를 150자 이내로 적어 주세요.')
    value = value.strip()
    if value:
        path = Path(value)
        if not path.is_absolute():
            raise ValueError('C:\\연수이수증처럼 전체 경로를 적어 주세요.')
        path = path.resolve()
        app, runtime = Path(__file__).resolve().parent.parent, handler.store.path.parent.resolve()
        if path.is_relative_to(app) and not path.is_relative_to(runtime):
            raise ValueError('프로그램 폴더 안에는 저장할 수 없습니다. runtime 폴더나 바깥 폴더를 고르세요.')
        try:
            path.mkdir(parents=True, exist_ok=True)
            probe = path / f'.{secrets.token_hex(8)}.tmp'
            probe.write_bytes(b'')
            probe.unlink()
        except OSError:
            raise ValueError('그 폴더를 만들거나 쓸 수 없습니다.') from None
        value = str(path)
    db.execute("INSERT OR REPLACE INTO settings VALUES('trainingFolder',?)", (json.dumps(value, ensure_ascii=False),))


def _admin_get(handler, db, route):
    if not handler.require_admin(db):
        return
    if route == 'settings':
        return handler.reply(200, _admin_settings(handler, db))
    if route == 'audit':
        rows = db.execute('SELECT at, who, action, collection_id, target, detail, ip FROM tr_audit ORDER BY seq DESC LIMIT 1000')
        return handler.reply(200, {'audit': [dict(r) for r in rows]})
    return handler.fail(404, NOT_FOUND)


def _admin_post(handler, db, route, data):
    session = handler.require_admin(db, mutation=True)
    if not session:
        return
    by = 'admin:' + session['username']

    def action():
        db.execute('BEGIN IMMEDIATE')
        if route == 'folder':
            _admin_folder(handler, db, data)
            audit(db, handler, by, '저장 폴더 변경', detail=current_folder(db) or '(기본)')
        elif route == 'block':
            sid, blocked = data.get('staffId'), data.get('blocked')
            if not isinstance(sid, str) or not isinstance(blocked, bool):
                raise ValueError('교직원과 차단 여부를 골라 주세요.')
            if not db.execute('SELECT 1 FROM staff WHERE id=?', (sid,)).fetchone():
                raise LookupError('교직원이 없습니다.')
            reason = reminders._text(data.get('reason'), 200, '사유')
            if blocked:
                db.execute('INSERT OR REPLACE INTO tr_blocked VALUES(?,?,?,?)', (sid, reason, by, staff.now()))
            else:
                db.execute('DELETE FROM tr_blocked WHERE staff_id=?', (sid,))
            audit(db, handler, by, '담당자 차단' if blocked else '담당자 차단 해제', target=sid, detail=reason)
        elif route == 'delete':
            collection = _collection(db, data.get('id'))
            cid = collection['id']
            # The rows and the PDFs stay (proof of training, and their names are not handed out again); nothing lists them.
            db.execute('INSERT INTO tr_deleted VALUES(?,?,?)', (cid, by, staff.now()))
            _end_notices(db, cid)
            audit(db, handler, by, '취합 삭제', cid, detail=f'{collection["title"]} (파일 {len(_files(db, cid))}개 보존)')
        else:
            raise LookupError(NOT_FOUND)
        db.commit()
        return handler.reply(200, _admin_settings(handler, db))
    return _answer(handler, db, action)


# ------------------------------------------------------------------ web (교직원 로그인) and tray (bearer token)
SIGN_IN = '교직원 개인 로그인이 필요합니다. 관리자 계정이나 조회 비밀번호로는 쓸 수 없습니다.'
BAD_CSRF = '요청 인증을 확인할 수 없습니다. 다시 로그인하세요.'


def upload_refusal(handler, db, path):
    """(status, message) when the headers alone show that the sender may not upload, else None."""
    if path.startswith('/api/agent/'):
        return None if reminders._agent(handler, db) else (401, reminders.AGENT_OUT)
    me = staff.current(handler, db)
    if not me:
        return 401, SIGN_IN
    if not hmac.compare_digest(handler.headers.get('X-CSRF-Token', ''), me['csrf']):
        return 403, BAD_CSRF
    return None


def get(handler, db, path):
    route = path.removeprefix('/api/training/')
    if route.startswith('admin/'):
        return _admin_get(handler, db, route.removeprefix('admin/'))
    me = staff.current(handler, db)
    if not me:
        return handler.fail(401, SIGN_IN)
    if route == 'me':
        return handler.reply(200, {**overview(db, me['id']), 'csrfToken': me['csrf']})
    return _answer(handler, db, lambda: _get(handler, db, me['id'], route))


def mutate(handler, db, path, data):
    route = path.removeprefix('/api/training/')
    if route.startswith('admin/'):
        return _admin_post(handler, db, route.removeprefix('admin/'), data)
    me = staff.current(handler, db)
    if not me:
        return handler.fail(401, SIGN_IN)
    if not hmac.compare_digest(handler.headers.get('X-CSRF-Token', ''), me['csrf']):
        return handler.fail(403, BAD_CSRF)
    return _run(handler, db, me['id'], route, data)


def agent_get(handler, db, path):
    device = reminders._agent(handler, db)
    if not device:
        return handler.fail(401, reminders.AGENT_OUT)
    return _answer(handler, db, lambda: _get(handler, db, device['staff_id'], path.removeprefix('/api/agent/training/')))


def agent_post(handler, db, path, data):
    device = reminders._agent(handler, db)
    if not device:
        return handler.fail(401, reminders.AGENT_OUT)
    return _run(handler, db, device['staff_id'], path.removeprefix('/api/agent/training/'), data)
