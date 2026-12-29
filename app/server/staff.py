"""School administration and onboarding (stage 1 of the timetable/admin extension).

One staff master table feeds every staff list (alphabetical, by age, training register,
extension numbers, emergency contacts, shoe lockers, duty table, seat cards). Other
administration documents are kept as small records (duties, guides, shared accounts,
school calendar, rooms, onboarding checklist) instead of uploaded files.

Sensitivity tiers
  public : anyone who may view the board
  staff  : a signed-in staff member or an administrator
           -> mobile phone, birth date, training records, emergency notes, shared accounts
  admin  : the existing CampusView administrator, the only one who edits

Sensitive values are encrypted with vault.py before they reach SQLite, every look at them is
written to staff_access_log, and every edit to staff_change_log.

Standard library only. Wired into server.py through initialize(), current(), get(), mutate().
"""
import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

import importlib.util
_here = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('campus_vault', _here / 'vault.py')
vault = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vault)

COOKIE = 'campus_staff'
SESSION_SECONDS = 8 * 3600
HASH_ROUNDS = 600_000          # same strength as the administrator password
PASSWORD_MIN = 8
LOG_KEEP = 5000

STAFF_ID = re.compile(r'[A-Za-z0-9_-]{1,20}')
RECORD_ID = re.compile(r'[0-9a-z]{1,24}')
DATE = re.compile(r'\d{4}-\d{2}-\d{2}')
_CTRL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')

GUIDE_CATEGORIES = ('사용법', '결재라인', '공문 양식', '학교 규정', '기타')
ROOM_KINDS = ('일반교실', '특별실', '교무·행정', '지원시설', '체육·강당', '기타')
WHO = ('new', 'homeroom', 'head')        # 새로 온 분, 담임, 부장교사; '' is everyone (newyear.py)
TARGETS = ('staff', 'staff:extension', 'staff:shoe', 'staff:contacts', 'staff:training', 'duties',
           'guides', 'guides:사용법', 'guides:결재라인', 'guides:공문 양식', 'guides:학교 규정', 'courses', 'accounts', 'school',
           'rooms', 'calendar', 'seat', 'printer')

# kind: (public fields, secret fields). A field is (name, type, limit, required).
STAFF_PUBLIC = [('name', 'str', 40, True), ('dept', 'str', 40, False), ('position', 'str', 40, False),
                ('subject', 'str', 40, False), ('homeroom', 'str', 20, False), ('extension', 'str', 20, False),
                ('shoe', 'str', 20, False), ('workplace', 'str', 60, False), ('active', 'bool', 0, False),
                ('rosterOrder', 'int', 9999, False)]
STAFF_SECRET = [('mobile', 'str', 20, False), ('birthDate', 'date', 0, False), ('emergency', 'str', 120, False),
                ('training', 'training', 50, False)]
KINDS = {
    'duty': ([('title', 'str', 80, True), ('team', 'str', 40, False), ('staffId', 'staff', 0, False),
              ('year', 'year', 0, False), ('note', 'str', 200, False), ('order', 'int', 9999, False)], []),
    'guide': ([('category', GUIDE_CATEGORIES, 0, True), ('title', 'str', 100, True), ('body', 'text', 8000, False),
               ('tags', 'str', 120, False), ('order', 'int', 9999, False)], []),
    'account': ([('site', 'str', 80, True), ('url', 'str', 200, False), ('note', 'str', 300, False),
                 ('order', 'int', 9999, False)], [('username', 'str', 120, False), ('password', 'str', 200, False)]),
    'event': ([('start', 'date', 0, True), ('end', 'date', 0, False), ('title', 'str', 100, True),
               ('category', 'str', 20, False), ('note', 'str', 200, False)], []),
    'room': ([('name', 'str', 60, True), ('kind', ROOM_KINDS, 0, False), ('building', 'str', 40, False),
              ('floor', 'str', 10, False), ('use', 'str', 80, False), ('capacity', 'int', 999, False),
              ('managerId', 'staff', 0, False), ('note', 'str', 200, False)], []),
    'onboarding': ([('title', 'str', 80, True), ('detail', 'str', 300, False), ('target', TARGETS, 0, False),
                    ('who', WHO, 0, False), ('date', 'date', 0, False), ('order', 'int', 9999, False)], []),
    'course': ([('title', 'str', 100, True), ('due', 'date', 0, True), ('hours', 'str', 20, False), ('place', 'str', 200, False),
                ('who', WHO, 0, False), ('collection', 'collection', 0, False), ('order', 'int', 9999, False)], []),
}
KIND_LABEL = {'staff': '교직원', 'duty': '업무분장', 'guide': '업무 가이드', 'account': '공용 계정',
              'event': '학사일정', 'room': '교실', 'onboarding': '체크리스트', 'course': '올해 연수'}
LIMITS = {'staff': 600, 'duty': 1500, 'guide': 500, 'account': 200, 'event': 1000, 'room': 500, 'onboarding': 60, 'course': 60}


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def local_day(at):
    """now() is UTC: cutting its first ten letters gives yesterday until nine in the morning in Korea."""
    return datetime.fromisoformat(at).astimezone().date().isoformat() if at else ''


def _hash(password, salt):
    return hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), HASH_ROUNDS).hex()


def _token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


# ------------------------------------------------------------------ storage
def initialize(db, key_path, seed_path=None, blank=False):
    """Create tables, open the encryption key and load the sample seed once. Returns (vault, problem)."""
    db.executescript('''
        CREATE TABLE IF NOT EXISTS staff(id TEXT PRIMARY KEY, payload TEXT NOT NULL, secret TEXT,
            pw_salt TEXT, pw_hash TEXT, registered_at TEXT, updated_at TEXT NOT NULL, updated_by TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS staff_sessions(token_hash TEXT PRIMARY KEY, staff_id TEXT NOT NULL,
            csrf TEXT NOT NULL, expires REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS staff_records(kind TEXT NOT NULL, id TEXT NOT NULL, payload TEXT NOT NULL,
            secret TEXT, updated_at TEXT NOT NULL, updated_by TEXT NOT NULL, PRIMARY KEY(kind, id));
        CREATE TABLE IF NOT EXISTS staff_onboarding_done(staff_id TEXT NOT NULL, item_id TEXT NOT NULL,
            done_at TEXT NOT NULL, PRIMARY KEY(staff_id, item_id));
        CREATE TABLE IF NOT EXISTS staff_access_log(seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL,
            who TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL, ip TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS staff_change_log(seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL,
            by TEXT NOT NULL, kind TEXT NOT NULL, item_id TEXT NOT NULL, action TEXT NOT NULL, changes TEXT NOT NULL);
    ''')
    encrypted = (db.execute("SELECT 1 FROM settings WHERE key='staffVaultCheck'").fetchone()
                 or db.execute('SELECT 1 FROM staff WHERE secret IS NOT NULL').fetchone()
                 or db.execute('SELECT 1 FROM staff_records WHERE secret IS NOT NULL').fetchone())
    box, problem = vault.open_vault(key_path, bool(encrypted))
    if box:
        row = db.execute("SELECT value FROM settings WHERE key='staffVaultCheck'").fetchone()
        if row:
            try:
                if box.decrypt(row['value']) != 'campusview':
                    raise vault.VaultError('')
            except vault.VaultError:
                box, problem = None, '암호화 키가 이 자료와 맞지 않습니다. 따로 보관한 원래 키를 복원하세요.'
        else:
            db.execute("INSERT INTO settings VALUES('staffVaultCheck',?)", (box.encrypt('campusview'),))
    if box and seed_path and Path(seed_path).exists() and not db.execute("SELECT 1 FROM settings WHERE key='staffSeeded'").fetchone():
        first_records(db, box, seed_path, blank)
    return box, problem


def first_records(db, box, seed_path, blank):
    """What a school starts with. Also used after 「전체 처음부터」 (reset.py)."""
    seed = json.loads(Path(seed_path).read_text(encoding='utf-8')) if Path(seed_path).exists() else {}
    if blank:                  # a real school that starts empty keeps only the general 온보딩 list
        seed = {'onboarding': [x for x in seed.get('onboarding', []) if x.get('sample', True) is False]}
    load_seed(db, box, seed)
    newyear.add_presets(db, '기본 항목')


def load_seed(db, box, seed):
    sample = {'staff': [], 'records': []}
    for item in seed.get('staff', []):
        sid = item['id']
        pub, sec = clean_staff(item)
        db.execute('INSERT OR IGNORE INTO staff VALUES(?,?,?,?,?,?,?,?)',
                   (sid, _dump(pub), box.encrypt(_dump(sec)) if sec else None, None, None, None, now(), '샘플 자료'))
        if item.get('sample', True):
            sample['staff'].append(sid)
    for kind in KINDS:
        for n, item in enumerate(seed.get(kind, [])):
            rid = item.get('id') or f'{kind[:3]}{n:03d}'
            pub, sec = clean_record(kind, item, db)
            db.execute('INSERT OR IGNORE INTO staff_records VALUES(?,?,?,?,?,?)',
                       (kind, rid, _dump(pub), box.encrypt(_dump(sec)) if sec else None, now(), '샘플 자료'))
            if item.get('sample', True):
                sample['records'].append([kind, rid])
    if seed.get('school'):
        db.execute("INSERT OR REPLACE INTO settings VALUES('staffSchool',?)", (_dump(clean_school(seed['school'])),))
    db.execute("INSERT OR REPLACE INTO settings VALUES('staffSeeded',?)", (_dump(sample),))


def _dump(v):
    return json.dumps(v, ensure_ascii=False, separators=(',', ':'))


def _text(v, limit, multiline=False):
    if v is None:
        return ''
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        v = str(v)
    if not isinstance(v, str) or len(v) > limit:
        raise ValueError(f'{limit}자 이하로 입력하세요.')
    v = _CTRL.sub(' ', v)
    if not multiline:
        v = re.sub(r'[\r\n\t]+', ' ', v)
    return v.strip()


def _field(name, kind, limit, required, value, db):
    label = FIELD_LABELS.get(name, name)
    try:
        if isinstance(kind, tuple):
            v = _text(value, 40)
            if v and v not in kind:
                raise ValueError('목록에 있는 값을 고르세요: ' + ', '.join(kind))
        elif kind == 'str':
            v = _text(value, limit)
        elif kind == 'text':
            v = _text(value, limit, multiline=True)
        elif kind == 'bool':
            v = True if value is None else value
            if not isinstance(v, bool):
                raise ValueError('예/아니오 값이 필요합니다.')
            return v
        elif kind == 'int':
            if value in (None, ''):
                return None
            if isinstance(value, str) and re.fullmatch(r'-?\d+', value.strip()):
                value = int(value)
            if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= limit:
                raise ValueError(f'0~{limit} 사이 숫자를 입력하세요.')
            return value
        elif kind == 'date':
            v = _text(value, 10)
            if v:
                if not DATE.fullmatch(v):
                    raise ValueError('YYYY-MM-DD 형식으로 입력하세요.')
                date.fromisoformat(v)
        elif kind == 'year':
            v = _text(value, 4)
            if v and not re.fullmatch(r'20\d\d', v):
                raise ValueError('2026처럼 네 자리 연도를 입력하세요.')
        elif kind == 'staff':
            v = _text(value, 20)
            if v and (not STAFF_ID.fullmatch(v) or not db.execute('SELECT 1 FROM staff WHERE id=?', (v,)).fetchone()):
                raise ValueError('등록된 교직원을 고르세요.')
        elif kind == 'collection':
            v = _text(value, 16)
            if v and v not in [c['id'] for c in newyear.collections(db)]:
                raise ValueError('이수증 취합을 다시 고르세요.')
        elif kind == 'training':
            items = value or []
            if not isinstance(items, list) or len(items) > limit:
                raise ValueError(f'연수 기록은 {limit}건까지 입력할 수 있습니다.')
            v = []
            for t in items:
                if not isinstance(t, dict):
                    raise ValueError('연수 기록 형식이 올바르지 않습니다.')
                row = {'year': _text(t.get('year'), 4), 'title': _text(t.get('title'), 100),
                       'hours': _text(t.get('hours'), 10), 'note': _text(t.get('note'), 100)}
                if row['title']:
                    v.append(row)
            return v
        else:
            raise ValueError('알 수 없는 항목입니다.')
    except ValueError as e:
        raise ValueError(f'{label}: {e}') from None
    if required and not v:
        raise ValueError(f'{label}을(를) 입력하세요.')
    return v


FIELD_LABELS = {'name': '이름', 'dept': '부서', 'position': '직위', 'subject': '담당 과목', 'homeroom': '담임 학급',
                'extension': '내선번호', 'shoe': '신발장 번호', 'workplace': '근무 장소', 'mobile': '휴대전화',
                'birthDate': '생년월일', 'emergency': '비상 연락 메모', 'training': '연수 기록', 'title': '제목',
                'team': '부서·팀', 'staffId': '담당자', 'year': '학년도', 'note': '메모', 'order': '순서',
                'category': '분류', 'body': '내용', 'tags': '검색어', 'site': '사이트', 'url': '주소',
                'username': '아이디', 'password': '비밀번호', 'start': '시작일', 'end': '종료일', 'kind': '종류',
                'building': '건물', 'floor': '층', 'use': '용도', 'capacity': '정원', 'managerId': '관리 교사',
                'detail': '설명', 'target': '바로 가기', 'who': '받는 사람', 'date': '날짜', 'due': '기한', 'hours': '시간',
                'place': '듣는 곳', 'collection': '이수증 취합', 'active': '재직', 'rosterOrder': '명렬순서'}


def clean_staff(data, db=None):
    if not isinstance(data, dict):
        raise ValueError('교직원 정보 형식이 올바르지 않습니다.')
    pub = {f: _field(f, k, n, r, data.get(f), db) for f, k, n, r in STAFF_PUBLIC}
    sec = {f: _field(f, k, n, r, data.get(f), db) for f, k, n, r in STAFF_SECRET}
    return pub, ({k: v for k, v in sec.items() if v} or None)


def clean_record(kind, data, db):
    if not isinstance(data, dict):
        raise ValueError('입력 형식이 올바르지 않습니다.')
    pub_spec, sec_spec = KINDS[kind]
    pub = {f: _field(f, k, n, r, data.get(f), db) for f, k, n, r in pub_spec}
    if kind == 'event' and pub['end'] and pub['end'] < pub['start']:
        raise ValueError('종료일이 시작일보다 빠릅니다.')
    sec = {f: _field(f, k, n, r, data.get(f), db) for f, k, n, r in sec_spec}
    return pub, ({k: v for k, v in sec.items() if v} or None)


def clean_school(data):
    if not isinstance(data, dict):
        raise ValueError('학교 정보 형식이 올바르지 않습니다.')
    out = {'address': _text(data.get('address'), 120), 'phone': _text(data.get('phone'), 30),
           'fax': _text(data.get('fax'), 30), 'level': _text(data.get('level'), 20),
           'note': _text(data.get('note'), 1000, True), 'grades': []}
    grades = data.get('grades') or []
    if not isinstance(grades, list) or len(grades) > 12:
        raise ValueError('학년은 12개까지 둘 수 있습니다.')
    seen = set()
    for g in grades:
        if not isinstance(g, dict):
            raise ValueError('학년 정보 형식이 올바르지 않습니다.')
        grade = _field('grade', 'int', 12, True, g.get('grade'), None)
        if not grade or grade in seen:
            raise ValueError('학년 번호가 비었거나 겹칩니다.')
        seen.add(grade)
        classes = g.get('classes') or []
        if not isinstance(classes, list) or len(classes) > 40:
            raise ValueError('한 학년에 학급은 40개까지 둘 수 있습니다.')
        rows = []
        for c in classes:
            if not isinstance(c, dict):
                raise ValueError('학급 정보 형식이 올바르지 않습니다.')
            rows.append({'no': _field('no', 'int', 99, True, c.get('no'), None) or 0,
                         'boys': _field('boys', 'int', 99, False, c.get('boys'), None) or 0,
                         'girls': _field('girls', 'int', 99, False, c.get('girls'), None) or 0})
        out['grades'].append({'grade': grade, 'classes': rows})
    out['grades'].sort(key=lambda g: g['grade'])
    return out


# ------------------------------------------------------------------ sessions and logs
def current(handler, db):
    """The signed-in staff member's row, or None."""
    try:
        cookie = SimpleCookie(handler.headers.get('Cookie', ''))
        name = handler.cookie_name(COOKIE)
        token = cookie[name].value if name in cookie else ''
    except Exception:
        token = ''
    if not token:
        return None
    row = db.execute('''SELECT s.id, s.payload, ss.csrf, ss.token_hash FROM staff_sessions ss JOIN staff s ON s.id=ss.staff_id
                        WHERE ss.token_hash=? AND ss.expires>? AND s.pw_hash IS NOT NULL''',
                     (_token_hash(token), time.time())).fetchone()
    if not row or json.loads(row['payload']).get('active') is False:
        return None
    return row


def issue_session(db, sid):
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    db.execute('DELETE FROM staff_sessions WHERE expires <= ?', (time.time(),))
    db.execute('INSERT INTO staff_sessions VALUES(?,?,?,?)', (_token_hash(token), sid, csrf, time.time() + SESSION_SECONDS))
    return token, csrf


def viewer_tier(handler, db):
    """('admin'|'staff'|'public', who-label, staff row)."""
    admin = handler.session(db)
    if admin:
        return 'admin', 'admin:' + admin['username'], None
    me = current(handler, db)
    if me:
        return 'staff', me['id'], me
    return 'public', '', None


def cookie(handler, token, age=SESSION_SECONDS):
    return f'{handler.cookie_name(COOKIE)}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}' + ('; Secure' if handler.server.tls else '')


def log_access(db, handler, who, action, detail=''):
    db.execute('INSERT INTO staff_access_log(at,who,action,detail,ip) VALUES(?,?,?,?,?)',
               (now(), who or '(비로그인)', action, detail[:200], handler.client_address[0]))
    db.execute('DELETE FROM staff_access_log WHERE seq <= (SELECT MAX(seq) FROM staff_access_log) - ?', (LOG_KEEP,))


def log_change(db, by, kind, item_id, action, old, new, secret_fields=()):
    changes = {}
    for key in sorted(set(old or {}) | set(new or {})):
        a, b = (old or {}).get(key), (new or {}).get(key)
        if a != b:
            changes[key] = '(값 변경됨)' if key in secret_fields else [a, b]
    db.execute('INSERT INTO staff_change_log(at,by,kind,item_id,action,changes) VALUES(?,?,?,?,?,?)',
               (now(), by, kind, item_id, action, _dump(changes)))
    db.execute('DELETE FROM staff_change_log WHERE seq <= (SELECT MAX(seq) FROM staff_change_log) - ?', (LOG_KEEP,))


def _secret(box, value):
    if value is None:
        return None
    if not box:
        return {'unavailable': True}
    try:
        return json.loads(box.decrypt(value))
    except (vault.VaultError, ValueError):
        return {'unavailable': True}


# ------------------------------------------------------------------ reads
def staff_public(db):
    out = []
    for r in db.execute('SELECT id, payload, pw_hash IS NOT NULL AS registered FROM staff'):
        p = json.loads(r['payload'])
        out.append({'id': r['id'], **p, 'registered': bool(r['registered'])})
    return out


def records(db, kind):
    rows = [{'id': r['id'], **json.loads(r['payload'])} for r in db.execute('SELECT id, payload FROM staff_records WHERE kind=?', (kind,))]
    return sorted(rows, key=lambda x: (x.get('order') if x.get('order') is not None else 9999, x.get('start', ''), x.get('title', x.get('name', x.get('site', '')))))


def school(db):
    row = db.execute("SELECT value FROM settings WHERE key='staffSchool'").fetchone()
    return json.loads(row['value']) if row else {'address': '', 'phone': '', 'fax': '', 'level': '', 'note': '', 'grades': []}


def _unmarked(people, admin):
    """Who has not registered yet is for the administrator only: whoever knows the common first password could take such an account."""
    return people if admin else [{k: v for k, v in p.items() if k != 'registered'} for p in people]


def public_data(db, admin=True):
    return {'staff': _unmarked(staff_public(db), admin), 'duties': records(db, 'duty'), 'guides': records(db, 'guide'),
            'events': records(db, 'event'), 'rooms': records(db, 'room'), 'onboarding': records(db, 'onboarding'),
            'courses': records(db, 'course'), 'guideGaps': newyear.gaps(db),
            'school': school(db), 'guideCategories': GUIDE_CATEGORIES, 'roomKinds': ROOM_KINDS, 'targets': TARGETS}


def private_part(db, box, part):
    if part == 'contacts':
        return {r['id']: _secret(box, r['secret']) or {} for r in db.execute('SELECT id, secret FROM staff')}
    if part == 'accounts':
        out = []
        secrets_by_id = {r['id']: r['secret'] for r in db.execute("SELECT id, secret FROM staff_records WHERE kind='account'")}
        for item in records(db, 'account'):
            out.append({**item, **(_secret(box, secrets_by_id.get(item['id'])) or {})})
        return out
    raise KeyError(part)


def get(handler, db, path):
    box = handler.store.staff_vault
    tier, who, me = viewer_tier(handler, db)
    if path == '/api/staff/session':
        # 관리자이면서 교직원으로도 로그인한 브라우저는 본인 로그인 정보도 받아야 「내 계정」·로그아웃을 할 수 있습니다.
        me = me or current(handler, db)
        initial = db.execute("SELECT 1 FROM settings WHERE key='staffInitial'").fetchone()
        info = {'tier': tier, 'staff': None, 'csrfToken': None, 'initialPasswordSet': bool(initial)}
        if me:
            p = json.loads(me['payload'])
            info.update(staff={'id': me['id'], 'name': p['name'], 'dept': p.get('dept', '')}, csrfToken=me['csrf'], **newyear.state(db, me['id'], p))
        if tier == 'admin':
            info['vaultProblem'] = handler.store.staff_vault_problem
            seeded = db.execute("SELECT value FROM settings WHERE key='staffSeeded'").fetchone()
            sample = json.loads(seeded['value']) if seeded else {}
            info['collections'] = newyear.collections(db)
            info['leaving'], info['onLeave'] = leaving(db), on_leave(db)
            info['sampleCount'] = len(sample.get('staff', [])) + len(sample.get('records', []))
        return handler.reply(200, info)
    if path == '/api/staff/names':
        keys = ('id', 'name', 'dept', 'subject') + (('registered',) if tier == 'admin' else ())
        return handler.reply(200, {'staff': [{k: s.get(k, '') for k in keys} for s in staff_public(db) if s.get('active') is not False]})
    if path == '/api/staff/data':
        return handler.reply(200, public_data(db, tier == 'admin'))
    if path == '/api/staff/private':
        part = parse_qs(urlsplit(handler.path).query).get('part', [''])[0]
        if part not in ('contacts', 'accounts'):
            return handler.fail(400, '요청한 자료가 없습니다.')
        if tier == 'public':
            log_access(db, handler, '', '거부', part)
            db.commit()
            return handler.fail(401, '교직원 로그인 후 볼 수 있습니다.')
        if not box:
            return handler.fail(503, '암호화 키를 열 수 없어 보호된 자료를 보여 줄 수 없습니다. 관리자에게 알려 주세요.')
        log_access(db, handler, who, '열람', {'contacts': '교직원 개인정보(연락처·생년월일·연수)', 'accounts': '공용 계정'}[part])
        db.commit()
        return handler.reply(200, {part: private_part(db, box, part)})
    if path.startswith('/api/staff/admin/'):
        if not handler.require_admin(db):
            return
        if path == '/api/staff/admin/registrations':
            rows = []
            for r in db.execute('SELECT id, payload, registered_at FROM staff'):
                p = json.loads(r['payload'])
                last = db.execute('SELECT MAX(expires) FROM staff_sessions WHERE staff_id=?', (r['id'],)).fetchone()[0]
                rows.append({'id': r['id'], 'name': p['name'], 'dept': p.get('dept', ''), 'active': p.get('active') is not False,
                             'registeredAt': r['registered_at'], 'signedIn': bool(last and last > time.time())})
            return handler.reply(200, {'registrations': rows})
        if path == '/api/staff/admin/courses':
            return handler.reply(200, {'courses': newyear.board(db)})
        if path == '/api/staff/admin/logs':
            return handler.reply(200, {
                'access': [dict(r) for r in db.execute('SELECT at, who, action, detail, ip FROM staff_access_log ORDER BY seq DESC LIMIT 300')],
                'changes': [{**dict(r), 'changes': json.loads(r['changes'])} for r in db.execute('SELECT at, by, kind, item_id, action, changes FROM staff_change_log ORDER BY seq DESC LIMIT 300')]})
        if path == '/api/staff/admin/handover':
            sid = parse_qs(urlsplit(handler.path).query).get('staffId', [''])[0]
            if not db.execute('SELECT 1 FROM staff WHERE id=?', (sid,)).fetchone():
                return handler.fail(404, '교직원이 없습니다.')
            return handler.reply(200, {'staffId': sid, 'day': leaving(db).get(sid), 'parts': held(db, sid), 'plan': hand_plans(db).get(sid, []),
                                       'lessons': timetable.lessons_of(db, sid) if timetable else 0})
        if path == '/api/staff/admin/template.xlsx':
            return handler.devices.send_file(handler, template_xlsx(handler.devices), '교직원명렬_양식.xlsx',
                                             'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        if path == '/api/staff/admin/export.xlsx':
            if not box:
                return handler.fail(503, '암호화 키를 열 수 없어 개인정보를 포함한 명렬을 만들 수 없습니다.')
            log_access(db, handler, who, '내려받기', '교직원 명렬 엑셀')
            db.commit()
            return handler.devices.send_file(handler, export_xlsx(db, box, handler.devices), '교직원명렬.xlsx',
                                             'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    return handler.fail(404, '요청한 기능이 없습니다.')


# ------------------------------------------------------------------ excel
COLUMNS = [('id', '교직원코드'), ('name', '이름'), ('dept', '부서'), ('position', '직위'), ('subject', '담당과목'),
           ('homeroom', '담임'), ('extension', '내선'), ('shoe', '신발장'), ('workplace', '근무장소'),
           ('mobile', '휴대전화'), ('birthDate', '생년월일'), ('emergency', '비상연락메모'),
           ('rosterOrder', '명렬순서')]
ALIASES = {'코드': 'id', '교직원 코드': 'id', '성명': 'name', '소속': 'dept', '부서명': 'dept', '직급': 'position',
           '과목': 'subject', '담임학급': 'homeroom', '내선번호': 'extension', '신발장번호': 'shoe',
           '근무 장소': 'workplace', '휴대폰': 'mobile', '연락처': 'mobile', '생일': 'birthDate', '비상연락': 'emergency',
           '명렬 순서': 'rosterOrder'}


def _ko(s):
    return s.get('name', '')


def export_xlsx(db, box, devices):
    people = []
    for r in db.execute('SELECT id, payload, secret FROM staff'):
        p = {'id': r['id'], **json.loads(r['payload'])}
        if p.get('active') is False:
            continue
        p.update(_secret(box, r['secret']) or {})
        people.append(p)
    header = [label for _, label in COLUMNS]
    row = lambda p: ['' if p.get(k) is None else p[k] for k, _ in COLUMNS]
    by_name = sorted(people, key=_ko)
    by_age = sorted(people, key=lambda p: (p.get('birthDate') or '9999', _ko(p)))
    training = [['이름', '부서', '연도', '연수명', '시간', '비고']] + [
        [p['name'], p.get('dept', ''), t.get('year', ''), t.get('title', ''), t.get('hours', ''), t.get('note', '')]
        for p in by_name for t in (p.get('training') or [])]
    widths = [12, 10, 14, 10, 12, 8, 8, 8, 14, 15, 12, 24, 10]
    return devices.write_xlsx([
        {'name': '가나다순', 'rows': [header] + [row(p) for p in by_name], 'widths': widths},
        {'name': '연령순', 'rows': [header] + [row(p) for p in by_age], 'widths': widths},
        {'name': '연수등록부', 'rows': training, 'widths': [12, 14, 8, 40, 8, 20]},
    ])


# 빈 올리기 양식. 첫 시트는 올릴 때 읽으므로 열 이름 줄만 두고, 안내와 가상 예시는 둘째 시트에 둡니다(올릴 때는 첫 시트만 읽음).
TEMPLATE_GUIDE = {
    '교직원코드': ('비워 두면 자동. 고칠 사람은 [명렬 내려받기]에 나온 코드를 그대로', ''),
    '이름': ('필수. 이름이 빈 줄은 읽지 않습니다', '홍가상'),
    '부서': ('', '가상연구부'), '직위': ('', '교사'), '담당과목': ('', '국어'), '담임': ('학급', '1-1'),
    '내선': ('', '000'), '신발장': ('', '12'), '근무장소': ('', '2층 교무실'),
    '휴대전화': ('암호화해 저장', '010-0000-0000'), '생년월일': ('1990-03-02처럼 적기. 암호화해 저장', '1990-03-02'),
    '비상연락메모': ('암호화해 저장', '가족 010-0000-0001'), '명렬순서': ('0~9999. 작은 번호가 위', '10'),
}


def template_xlsx(devices):
    header = [label for _, label in COLUMNS]
    guide = [['작성 방법'],
             ['첫 번째 「명렬」 시트의 둘째 줄부터 한 사람에 한 줄씩 적어 저장한 뒤 그대로 올립니다. 첫 줄(열 이름)은 바꾸지 마세요.'],
             ['필요 없는 칸은 비워 둡니다. 이미 있는 사람은 빈칸인 항목이 지워지지 않고 그대로 남습니다.'],
             ['이 시트는 올릴 때 읽지 않습니다. 아래 예시는 실제 사람이 아닙니다.'],
             [],
             ['열 이름', '작성 방법', '가상 예시']] + [[c, *TEMPLATE_GUIDE[c]] for c in header]
    return devices.write_xlsx([
        {'name': '명렬', 'rows': [header], 'widths': [14, 12, 16, 10, 12, 8, 8, 8, 16, 16, 14, 24, 10]},
        {'name': '작성 방법', 'rows': guide, 'widths': [16, 66, 22], 'header': False},
    ])


WHICH = '같은 이름이 있어 누구인지 정할 수 없습니다. [명렬 내려받기]에 있는 교직원코드를 적어 주세요. 새로 온 분이면 새 코드를 적으면 됩니다.'


def parse_import(db, rows, separate=()):
    """One entry per named row. Without a code a row is the person with the same name and department; failing that, the only
    working person with that name (departments change every March), marked `moved` so the screen can ask. `separate` lists the
    rows the administrator said are somebody new."""
    if not rows:
        raise ValueError('엑셀에 내용이 없습니다.')
    head = [ALIASES.get(c.strip(), c.strip()) for c in rows[0]]
    labels = {label: key for key, label in COLUMNS}
    keys = [labels.get(c, c if c in dict(COLUMNS) else None) for c in head]
    if 'name' not in keys:
        raise ValueError('첫 줄에 「이름」 열이 있어야 합니다.')
    existing = {r['id']: json.loads(r['payload']) for r in db.execute('SELECT id, payload FROM staff')}
    out, used, going, away = [], {}, leaving(db), on_leave(db)
    named = [(n, {k: cells[i].strip() for i, k in enumerate(keys) if k and i < len(cells) and cells[i].strip()})
             for n, cells in enumerate(rows[1:], start=2)]
    named = [(n, item) for n, item in named if item.get('name')]
    spot = lambda name, dept: [i for i, p in existing.items() if p['name'] == name and p.get('dept', '') == dept]
    codes = {item['id'] for _, item in named if item.get('id')} | {i for _, item in named if not item.get('id') for i in spot(item['name'], item.get('dept', ''))}
    times = Counter(item['name'] for _, item in named if not item.get('id') and not spot(item['name'], item.get('dept', '')))
    for n, item in named:
        sid, moved = item.get('id'), None
        if not sid:
            same = spot(item['name'], item.get('dept', ''))
            sid = same[0] if len(same) == 1 else None
            if len(same) > 1:
                out.append({'row': n, 'error': WHICH, 'name': item['name']})
                continue
            if not same and n not in separate:
                same = [i for i, p in existing.items() if p['name'] == item['name'] and p.get('active') is not False and i not in codes]
                if len(same) > 1 or same and times[item['name']] > 1:
                    out.append({'row': n, 'error': WHICH, 'name': item['name']})
                    continue
                if same:
                    sid, moved = same[0], existing[same[0]].get('dept', '')
        if sid and not STAFF_ID.fullmatch(sid):
            out.append({'row': n, 'error': '교직원코드는 영문·숫자·-·_ 20자 이내입니다.', 'name': item['name']})
            continue
        if sid and sid in used:
            out.append({'row': n, 'error': f'{used[sid]}행과 같은 사람입니다. 다른 분이면 교직원코드를 서로 다르게 적으세요.', 'name': item['name']})
            continue
        if sid:
            used[sid] = n
        entry = {'row': n, 'id': sid, 'update': bool(sid and sid in existing), 'item': item, 'name': item['name']}
        if moved is not None:
            entry['moved'] = {'from': moved, 'to': item.get('dept', '')}
        if entry['update'] and existing[sid].get('active') is False:
            entry['away' if sid in away else 'back'] = True        # on the list again, so working again; 휴직 stays until 복직
        if entry['update'] and sid in going:
            entry['leaving'] = going[sid]
        if entry['update'] and 'homeroom' in keys and not item.get('homeroom') and existing[sid].get('homeroom'):
            entry['homeroom'] = existing[sid]['homeroom']
        out.append(entry)
    return out


def absent(db, plan):
    """Working people the file does not name: after a new year's list these are the ones who left.
    A row that could not be read still names somebody, so nobody with that name is offered."""
    seen, unsure = {e['id'] for e in plan if e.get('id')}, {e['name'] for e in plan if e.get('error')}
    owes, plan = loans.outstanding(db) if loans else {}, leaving(db)
    return [{'id': p['id'], 'name': p['name'], 'dept': p.get('dept', ''), 'leaving': plan.get(p['id'], ''), 'borrowed': owes.get(p['id'], [])}
            for p in sorted(staff_public(db), key=lambda p: (p['name'], p.get('dept', ''))) if p.get('active') is not False and p['id'] not in seen and p['name'] not in unsure]


# ------------------------------------------------------------------ people who leave on a later day
# A new year's list goes up in February, but whoever leaves works until the last day: {교직원코드: first day without them}.
LEAVING = 'staffLeaving'
HAND = 'staffHandover'            # {code: [{'what', 'id', 'to'}]}: 담임·업무·교실 that change hands on the day the person leaves
ON_LEAVE = 'staffOnLeave'       # codes of those who come back (휴직); the others who are not working have left
TODAY = None                    # tests set a date


def today():
    return TODAY or date.today()


def leaving(db):
    """Administrators only: nobody else learns from the program who is about to leave."""
    row = db.execute('SELECT value FROM settings WHERE key=?', (LEAVING,)).fetchone()
    return json.loads(row['value']) if row else {}


def _keep_leaving(db, plan):
    db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (LEAVING, _dump(plan)))


def on_leave(db):
    """Administrators only, like leaving()."""
    row = db.execute('SELECT value FROM settings WHERE key=?', (ON_LEAVE,)).fetchone()
    return json.loads(row['value']) if row else []


def _mark_leave(db, sid, yes):
    now_on = on_leave(db)
    if (sid in now_on) != yes:
        db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (ON_LEAVE, _dump(sorted(set(now_on) ^ {sid}))))


def _drop_day(db, sid):
    plan = leaving(db)
    if plan.pop(sid, None):
        _keep_leaving(db, plan)


def stay(db, sid):
    _drop_day(db, sid)
    _keep_hand(db, {k: v for k, v in hand_plans(db).items() if k != sid})
    _mark_leave(db, sid, False)


def hand_plans(db):
    """Administrators only, like leaving()."""
    row = db.execute('SELECT value FROM settings WHERE key=?', (HAND,)).fetchone()
    return json.loads(row['value']) if row else {}


def _keep_hand(db, plans):
    if plans != hand_plans(db):
        db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (HAND, _dump(plans)))


def held(db, sid):
    """What somebody looks after besides lessons: [{'what', 'id', 'title'}]."""
    room = json.loads(db.execute('SELECT payload FROM staff WHERE id=?', (sid,)).fetchone()['payload']).get('homeroom')
    out = [{'what': 'homeroom', 'id': '', 'title': f'{room} 담임'}] if room else []
    out += [{'what': 'duty', 'id': d['id'], 'title': d['title']} for d in records(db, 'duty') if d.get('staffId') == sid]
    return out + [{'what': 'room', 'id': r['id'], 'title': f'{r["name"]} 관리'} for r in records(db, 'room') if r.get('managerId') == sid]


def clean_hand(db, sid, given):
    has = {(x['what'], x['id']): x['title'] for x in held(db, sid)}
    if not isinstance(given, list) or len(given) > len(has):
        raise ValueError('넘길 일이 올바르지 않습니다. 화면을 다시 열어 주세요.')
    people, going, day = {p['id']: p for p in staff_public(db)}, leaving(db), leaving(db).get(sid) or today().isoformat()
    out = []
    for x in given:
        if not isinstance(x, dict) or not all(isinstance(x.get(k), str) for k in ('what', 'id', 'to')) or (x['what'], x['id']) not in has:
            raise ValueError('그사이 담당이 바뀐 일이 있습니다. 화면을 다시 열어 주세요.')
        to = people.get(x['to'])
        if not to or to['id'] == sid or to.get('active') is False or going.get(to['id'], '9999') <= day:
            raise ValueError(f'「{has.pop((x["what"], x["id"]))}」을(를) 이어받을 분은 그날 재직 중인 다른 선생님으로 고르세요.')
        if x['what'] == 'homeroom' and to.get('homeroom'):
            raise ValueError(f'{to["name"]} 선생님은 이미 {to["homeroom"]} 담임입니다.')
        out.append({k: x[k] for k in ('what', 'id', 'to')})
        del has[(x['what'], x['id'])]
    return out


def _hand_now(db, by, sid, parts):
    """Carry it out. A part that has changed hands since, or whose receiver is gone, stays as it is."""
    def person(code):
        row = db.execute('SELECT payload FROM staff WHERE id=?', (code,)).fetchone()
        return json.loads(row['payload']) if row else None

    def write(code, old, **change):
        new = {**old, **change}
        db.execute('UPDATE staff SET payload=?, updated_at=?, updated_by=? WHERE id=?', (_dump(new), now(), by, code))
        log_change(db, by, 'staff', code, '담당 넘기기', old, new)
    has, got = {(x['what'], x['id']): x['title'] for x in held(db, sid)}, {}
    for x in parts:
        to, title = person(x['to']), has.get((x['what'], x['id']))
        if not title or not to or to.get('active') is False or (x['what'] == 'homeroom' and to.get('homeroom')):
            log_change(db, by, 'staff', sid, '넘기지 못함', {'담당': title or x['what']}, {'담당': title or x['what'], '이어받을 분': x['to']})
            continue
        if x['what'] == 'homeroom':
            old = person(sid)
            write(sid, old, homeroom='')
            write(x['to'], to, homeroom=old['homeroom'])
        else:
            row, field = db.execute('SELECT payload FROM staff_records WHERE kind=? AND id=?', (x['what'], x['id'])).fetchone(), {'duty': 'staffId', 'room': 'managerId'}[x['what']]
            old = json.loads(row['payload'])
            new = {**old, field: x['to']}
            db.execute('UPDATE staff_records SET payload=?, updated_at=?, updated_by=? WHERE kind=? AND id=?', (_dump(new), now(), by, x['what'], x['id']))
            log_change(db, by, x['what'], x['id'], '담당 넘기기', old, new)
        got.setdefault(x['to'], []).append((title, x['id'] if x['what'] == 'duty' else ''))
    for code, items in got.items() if reminders else ():
        reminders.notify(db, code, f'hand:{sid}', '새로 맡은 일이 있습니다', f'{person(sid)["name"]} 선생님이 맡던 일입니다: {", ".join(t for t, _ in items)}' + handover.passed(db, [i for _, i in items if i]))
    return sum(map(len, got.values()))


def _settle(db, by):
    """Plans of those who are not working any more, whichever way they left."""
    plans = hand_plans(db)
    for sid in list(plans):
        row = db.execute('SELECT payload FROM staff WHERE id=?', (sid,)).fetchone()
        if not row or json.loads(row['payload']).get('active') is False:
            parts = plans.pop(sid)
            if row:
                _hand_now(db, by, sid, parts)
    _keep_hand(db, plans)


def first_day(value):
    """The first day somebody is away, as the administrator typed it (nothing: today)."""
    day = value or today().isoformat()
    if not isinstance(day, str) or not DATE.fullmatch(day) or day > (today() + timedelta(days=366)).isoformat():
        raise ValueError('쉬거나 떠나는 날은 1년 안의 날짜로 적으세요.')
    try:
        date.fromisoformat(day)
    except ValueError:
        raise ValueError('쉬거나 떠나는 날의 날짜가 올바르지 않습니다.') from None
    return day


def _set_active(db, by, sid, active):
    old = json.loads(db.execute('SELECT payload FROM staff WHERE id=?', (sid,)).fetchone()['payload'])
    new = {**old, 'active': active}
    db.execute('UPDATE staff SET payload=?, updated_at=?, updated_by=? WHERE id=?', (_dump(new), now(), by, sid))
    if not active:
        db.execute('DELETE FROM staff_sessions WHERE staff_id=?', (sid,))
    log_change(db, by, 'staff', sid, '수정', old, new)


def turn(db):
    """Asked before every answer, like timetable.turn: a server that was off that day catches up."""
    day = today().isoformat()
    if not any(d <= day for d in leaving(db).values()):
        return
    db.execute('BEGIN IMMEDIATE')
    plan = leaving(db)                                    # another request may have been faster
    for sid in [s for s, d in plan.items() if d <= day]:
        del plan[sid]
        row = db.execute('SELECT payload FROM staff WHERE id=?', (sid,)).fetchone()
        if row and json.loads(row['payload']).get('active') is not False:
            _set_active(db, '(자동)', sid, False)
    _keep_leaving(db, plan)
    _settle(db, '(자동)')                                  # after everybody has left: a receiver may leave the same day
    db.commit()


# ------------------------------------------------------------------ writes
def _by_name(db, name, password):
    """이름 → 교직원 코드. 고를 목록(list), 실패(status, message), 또는 코드(str)."""
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 40 or not isinstance(password, str) or len(password) > 128:
        return 400, '이름과 비밀번호를 확인하세요.'
    name = ' '.join(name.split())
    rows = [r for r in db.execute('SELECT id, payload, pw_salt, pw_hash FROM staff')
            if ' '.join(str(json.loads(r['payload']).get('name', '')).split()) == name and json.loads(r['payload']).get('active') is not False]
    for r in rows:
        if r['pw_hash'] and hmac.compare_digest(_hash(password, r['pw_salt']), r['pw_hash']):
            return r['id']
    fresh = [r for r in rows if not r['pw_hash']]
    if len(fresh) > 1:
        initial = db.execute("SELECT value FROM settings WHERE key='staffInitial'").fetchone()
        initial = json.loads(initial['value']) if initial else None
        if initial and hmac.compare_digest(_hash(password, initial['salt']), initial['hash']):
            return [{'id': r['id'], 'dept': json.loads(r['payload']).get('dept', ''), 'subject': json.loads(r['payload']).get('subject', '')} for r in fresh]
        return 401, '이름 또는 비밀번호가 일치하지 않습니다.'
    if fresh:
        return fresh[0]['id']
    if rows:
        return rows[0]['id']        # 등록을 마친 계정: 아래에서 비밀번호 불일치로 처리하고 기록을 남깁니다
    return 401, '이름 또는 비밀번호가 일치하지 않습니다.'


def _login(handler, db, data):
    if not handler.store.allowed_attempt(handler.client_address[0]):
        return handler.fail(429, '로그인 시도가 많습니다. 15분 뒤 다시 시도하세요.')
    sid, password, new = data.get('staffId'), data.get('password'), data.get('newPassword')
    if sid is None and 'name' in data:
        # 첫 화면 로그인 창: 명렬을 보여 주지 않고 이름을 직접 적습니다. 동명이인은 비밀번호로 가려내고,
        # 처음 등록하는 동명이인이 여럿이면 초기 비밀번호가 맞은 뒤에만 부서·과목으로 고르게 합니다.
        found = _by_name(db, data.get('name'), password)
        if isinstance(found, tuple):
            return handler.fail(*found)
        if isinstance(found, list):
            _forgive(handler)       # 초기 비밀번호가 맞았음
            return handler.reply(200, {'choose': found})
        sid = found
    if not isinstance(sid, str) or not STAFF_ID.fullmatch(sid) or not isinstance(password, str) or len(password) > 128 \
            or new is not None and (not isinstance(new, str) or len(new) > 128):
        return handler.fail(400, '이름과 비밀번호를 확인하세요.')
    # 비밀번호 계산은 일부러 느립니다. 저장 잠금을 쥔 채 하면 아침에 몰릴 때 뒷사람이 「저장 파일이 잠김」으로 끊기므로 먼저 끝냅니다.
    row = db.execute('SELECT * FROM staff WHERE id=?', (sid,)).fetchone()
    if not row or json.loads(row['payload']).get('active') is False:
        log_access(db, handler, sid, '로그인 실패', '없는 계정'); db.commit()
        return handler.fail(401, '이름 또는 비밀번호가 일치하지 않습니다.')
    own_ok = bool(row['pw_hash']) and hmac.compare_digest(_hash(password, row['pw_salt']), row['pw_hash'])
    initial = initial_ok = None
    if not own_ok:
        initial = db.execute("SELECT value FROM settings WHERE key='staffInitial'").fetchone()
        initial = json.loads(initial['value']) if initial else None
        initial_ok = bool(initial) and hmac.compare_digest(_hash(password, initial['salt']), initial['hash'])
    if row['pw_hash']:
        if not own_ok:
            log_access(db, handler, sid, '로그인 실패', '등록된 계정에 초기 비밀번호 사용(차단)' if initial_ok else '비밀번호 불일치')
            db.commit()
            if initial_ok:
                return handler.fail(401, '이미 등록을 마친 계정이라 초기 비밀번호를 쓸 수 없습니다. 본인 비밀번호를 잊었으면 관리자에게 초기화를 요청하세요.')
            return handler.fail(401, '이름 또는 비밀번호가 일치하지 않습니다.')
        _forgive(handler)
        salt = fresh = None
    else:
        if not initial:
            return handler.fail(409, '관리자가 아직 초기 비밀번호를 정하지 않았습니다.')
        if not initial_ok:
            log_access(db, handler, sid, '로그인 실패', '초기 비밀번호 불일치'); db.commit()
            return handler.fail(401, '이름 또는 비밀번호가 일치하지 않습니다.')
        _forgive(handler)
        if new is None:
            return handler.reply(200, {'needNewPassword': True})
        if not PASSWORD_MIN <= len(new) <= 128:
            return handler.fail(400, f'새 비밀번호는 {PASSWORD_MIN}자 이상으로 정하세요.')
        if new == password:
            return handler.fail(400, '새 비밀번호는 초기 비밀번호와 달라야 합니다.')
        salt = secrets.token_hex(16)
        fresh = _hash(new, salt)
    db.execute('BEGIN IMMEDIATE')
    still = db.execute('SELECT payload, pw_salt, pw_hash FROM staff WHERE id=?', (sid,)).fetchone()
    if not still or (still['payload'], still['pw_salt'], still['pw_hash']) != (row['payload'], row['pw_salt'], row['pw_hash']):
        db.rollback()       # 계산하는 사이에 등록·초기화·삭제됨
        return handler.fail(409, '그사이 이 계정이 바뀌었습니다. 다시 로그인해 주세요.')
    if fresh:
        db.execute('UPDATE staff SET pw_salt=?, pw_hash=?, registered_at=? WHERE id=?', (salt, fresh, now(), sid))
        log_access(db, handler, sid, '등록', '초기 비밀번호를 본인 비밀번호로 변경(초기 비밀번호 폐기)')
    token, csrf = issue_session(db, sid)
    log_access(db, handler, sid, '로그인', '')
    db.commit()
    p = json.loads(row['payload'])
    return handler.reply(200, {'tier': 'staff', 'staff': {'id': sid, 'name': p['name'], 'dept': p.get('dept', '')}, 'csrfToken': csrf},
                         cookie(handler, token))


def _forgive(handler):
    """A right password (the first step of registering included) does not count toward the failed-attempt limit."""
    handler.store.forgive(handler.client_address[0])


def _staff_csrf(handler, me):
    return me and hmac.compare_digest(handler.headers.get('X-CSRF-Token', ''), me['csrf'])


def mutate(handler, db, path, data):
    box = handler.store.staff_vault
    if path == '/api/staff/login':
        return _login(handler, db, data)
    if path in ('/api/staff/logout', '/api/staff/password', '/api/staff/progress'):
        me = current(handler, db)
        if not me:
            return handler.fail(401, '교직원 로그인이 필요합니다.')
        if not _staff_csrf(handler, me):
            return handler.fail(403, '요청 인증을 확인할 수 없습니다. 다시 로그인하세요.')
        if path == '/api/staff/logout':
            db.execute('DELETE FROM staff_sessions WHERE token_hash=?', (me['token_hash'],)); db.commit()
            return handler.reply(200, {'ok': True}, cookie(handler, '', 0))
        if path == '/api/staff/progress':
            item, done = data.get('itemId'), data.get('done')
            if not isinstance(item, str) or not isinstance(done, bool) or not newyear.mark(db, me['id'], item, done):
                return handler.fail(400, '체크리스트 항목이 없습니다.')
            db.commit()
            return handler.reply(200, newyear.state(db, me['id'], json.loads(me['payload'])))
        old, new = data.get('currentPassword'), data.get('newPassword')
        if not isinstance(old, str) or not isinstance(new, str) or not PASSWORD_MIN <= len(new) <= 128:
            return handler.fail(400, f'새 비밀번호는 {PASSWORD_MIN}자 이상으로 정하세요.')
        if not handler.store.allowed_attempt(handler.client_address[0]):
            return handler.fail(429, '시도가 많습니다. 15분 뒤 다시 시도하세요.')
        row = db.execute('SELECT pw_salt, pw_hash FROM staff WHERE id=?', (me['id'],)).fetchone()
        if not hmac.compare_digest(_hash(old, row['pw_salt']), row['pw_hash']):
            return handler.fail(401, '현재 비밀번호가 일치하지 않습니다.')
        salt = secrets.token_hex(16)
        db.execute('UPDATE staff SET pw_salt=?, pw_hash=? WHERE id=?', (salt, _hash(new, salt), me['id']))
        db.execute('DELETE FROM staff_sessions WHERE staff_id=? AND token_hash<>?', (me['id'], me['token_hash']))
        log_access(db, handler, me['id'], '비밀번호 변경', '')
        db.commit()
        return handler.reply(200, {'ok': True})
    if not path.startswith('/api/staff/admin/'):
        return handler.fail(404, '요청한 기능이 없습니다.')
    session = handler.require_admin(db, mutation=True)
    if not session:
        return
    by = 'admin:' + session['username']
    try:
        if path == '/api/staff/admin/save':
            return _save(handler, db, box, by, data)
        if path == '/api/staff/admin/delete':
            return _delete(handler, db, by, data)
        if path == '/api/staff/admin/presets':
            added = newyear.add_presets(db, by)
            log_change(db, by, 'onboarding', '-', f'흔한 항목 {added}개 넣기', {}, {})
            db.commit()
            return handler.reply(200, {'added': added, **public_data(db)})
        if path == '/api/staff/admin/guide-skip':
            newyear.set_skip(db, data.get('ids'))
            db.commit()
            return handler.reply(200, public_data(db))
        if path == '/api/staff/admin/school':
            new = clean_school(data.get('school'))
            log_change(db, by, 'school', '-', '수정', school(db), new)
            db.execute("INSERT OR REPLACE INTO settings VALUES('staffSchool',?)", (_dump(new),)); db.commit()
            return handler.reply(200, public_data(db))
        if path == '/api/staff/admin/initial-password':
            password = data.get('password')
            if not isinstance(password, str) or not PASSWORD_MIN <= len(password) <= 128:
                return handler.fail(400, f'초기 비밀번호는 {PASSWORD_MIN}자 이상으로 정하세요.')
            salt = secrets.token_hex(16)
            db.execute("INSERT OR REPLACE INTO settings VALUES('staffInitial',?)",
                       (_dump({'salt': salt, 'hash': _hash(password, salt), 'setAt': now()}),))
            log_change(db, by, 'setting', 'initialPassword', '초기 비밀번호 설정', {}, {'initialPassword': 1}, ('initialPassword',))
            db.commit()
            return handler.reply(200, {'initialPasswordSet': True})
        if path == '/api/staff/admin/reset':
            sid = data.get('staffId')
            if not isinstance(sid, str) or not db.execute('SELECT 1 FROM staff WHERE id=?', (sid,)).fetchone():
                return handler.fail(404, '교직원이 없습니다.')
            db.execute('UPDATE staff SET pw_salt=NULL, pw_hash=NULL, registered_at=NULL WHERE id=?', (sid,))
            db.execute('DELETE FROM staff_sessions WHERE staff_id=?', (sid,))
            log_change(db, by, 'staff', sid, '등록 초기화', {}, {})
            db.commit()
            return handler.reply(200, {'ok': True})
        if path == '/api/staff/admin/stay':
            sid = data.get('staffId')
            if not isinstance(sid, str) or sid not in leaving(db):
                return handler.fail(404, '떠날 예정으로 적힌 분이 아닙니다. 화면을 다시 열어 주세요.')
            log_change(db, by, 'staff', sid, '휴직·퇴직·전출 예정 취소', {}, {})
            stay(db, sid)
            db.commit()
            return handler.reply(200, {'leaving': leaving(db), 'onLeave': on_leave(db)})
        if path == '/api/staff/admin/handover':
            sid = data.get('staffId')
            if not isinstance(sid, str) or not db.execute('SELECT 1 FROM staff WHERE id=?', (sid,)).fetchone():
                return handler.fail(404, '교직원이 없습니다.')
            parts, day, moved = clean_hand(db, sid, data.get('parts')), leaving(db).get(sid), 0
            if day:
                _keep_hand(db, {**{k: v for k, v in hand_plans(db).items() if k != sid}, **({sid: parts} if parts else {})})
                log_change(db, by, 'staff', sid, f'{day}부터 담당 {len(parts)}개 넘기기 예약' if parts else '담당 넘기기 예약 취소', {}, {})
            else:
                moved = _hand_now(db, by, sid, parts)
            db.commit()
            return handler.reply(200, {'moved': moved, 'day': day, 'planned': len(parts) if day else 0, **public_data(db)})
        if path == '/api/staff/admin/leave':
            sid, back = data.get('staffId'), data.get('back') is True
            row = db.execute('SELECT payload FROM staff WHERE id=?', (sid,)).fetchone() if isinstance(sid, str) else None
            if not row or not isinstance(data.get('returns', False), bool):
                return handler.fail(404, '교직원이 없습니다.')
            if (json.loads(row['payload']).get('active') is False) != back:
                return handler.fail(409, '이미 재직 중입니다.' if back else '이미 재직 중이 아닙니다. 화면을 다시 열어 주세요.')
            if back:
                _set_active(db, by, sid, True)
                stay(db, sid)
            else:
                day, what = first_day(data.get('from')), '휴직' if data.get('returns') else '퇴직·전출'
                _drop_day(db, sid)
                _mark_leave(db, sid, bool(data.get('returns')))
                if day > today().isoformat():
                    _keep_leaving(db, {**leaving(db), sid: day})
                    log_change(db, by, 'staff', sid, f'{day}부터 {what} 예정', {}, {})
                else:
                    _set_active(db, by, sid, False)
                    _settle(db, by)
            if timetable:
                timetable.relink(db)
            db.commit()
            return handler.reply(200, {'leaving': leaving(db), 'onLeave': on_leave(db), 'lessons': timetable.lessons_of(db, sid) if timetable and not back else 0,
                                       'emptyGrants': grants.empty(db) if grants else [], **public_data(db)})
        if path == '/api/staff/admin/clear-sample':
            row = db.execute("SELECT value FROM settings WHERE key='staffSeeded'").fetchone()
            sample = json.loads(row['value']) if row else {}
            for sid in sample.get('staff', []):
                _remove_staff(handler, db, by, sid)
            for kind, rid in sample.get('records', []):
                if kind != 'onboarding':      # the default checklist is useful for every school
                    db.execute('DELETE FROM staff_records WHERE kind=? AND id=?', (kind, rid))
            db.execute("UPDATE settings SET value=? WHERE key='staffSeeded'", (_dump({'staff': [], 'records': []}),))
            log_change(db, by, 'sample', '-', '샘플 자료 삭제', {}, {})
            db.commit()
            return handler.reply(200, public_data(db))
        if path == '/api/staff/admin/import':
            try:
                blob = base64.b64decode(data.get('file') or '', validate=True)
            except ValueError:
                return handler.fail(400, '파일을 읽을 수 없습니다.')
            separate, left = data.get('separate') or [], data.get('left') or []
            if not isinstance(separate, list) or not all(type(n) is int for n in separate) or not isinstance(left, list) or not all(isinstance(i, str) for i in left):
                return handler.fail(400, '입력 형식이 올바르지 않습니다.')
            day = first_day(data.get('leftOn'))
            later = day > today().isoformat()
            plan = parse_import(db, handler.devices.read_xlsx(blob), set(separate))
            missing = absent(db, plan)
            if not data.get('apply'):
                return handler.reply(200, {'preview': plan, 'missing': missing})
            if set(left) - {p['id'] for p in missing}:
                return handler.fail(409, '그사이 명렬이 바뀌었습니다. 파일을 다시 올려 주세요.')
            if not box:
                return handler.fail(503, '암호화 키를 열 수 없어 개인정보를 저장할 수 없습니다.')
            applied = 0
            for entry in plan:
                if entry.get('error'):
                    continue
                current_item = {}
                if entry['update']:
                    r = db.execute('SELECT payload, secret FROM staff WHERE id=?', (entry['id'],)).fetchone()
                    current_item = {**json.loads(r['payload']), **(_secret(box, r['secret']) or {})}
                    current_item.pop('unavailable', None)
                merged = {**current_item, **entry['item'], 'id': entry['id']}
                if entry.get('back'):
                    merged['active'] = True
                if data.get('clearHomeroom') is True and entry.get('homeroom'):
                    merged['homeroom'] = ''
                _store_staff(handler, db, box, by, merged, entry['id'])
                applied += 1
            if later and left:
                _keep_leaving(db, {**leaving(db), **{sid: day for sid in left}})
                for sid in dict.fromkeys(left):
                    _mark_leave(db, sid, False)
                    log_change(db, by, 'staff', sid, f'{day}부터 퇴직·전출 예정', {}, {})
            for sid in [] if later else dict.fromkeys(left):
                _mark_leave(db, sid, False)
                r = db.execute('SELECT payload, secret FROM staff WHERE id=?', (sid,)).fetchone()
                gone = {**json.loads(r['payload']), **(_secret(box, r['secret']) or {}), 'id': sid, 'active': False}
                _store_staff(handler, db, box, by, gone, sid)
            _settle(db, by)
            if timetable:
                timetable.relink(db)
            db.commit()
            return handler.reply(200, {'applied': applied, 'left': len(set(left)), 'leaving': leaving(db), 'onLeave': on_leave(db), 'emptyGrants': grants.empty(db) if grants else [], **public_data(db)})
    except ValueError as e:
        db.rollback()
        return handler.fail(400, str(e))
    return handler.fail(404, '요청한 기능이 없습니다.')


grants = bookings = loans = proctor = duties = timetable = reminders = handover = newyear = training = None        # set by server.py


def forget_person(handler, db, by, sid):
    """Replaced by training.bind(): what another module keeps for a 교직원코드 must not pass to its next holder."""


def _rewrite(db, table, key, column, fix):
    """Apply fix(value) to each row's JSON column and save the rows it changed."""
    for r in db.execute(f'SELECT {key} AS k, {column} AS v FROM {table}').fetchall():
        value = json.loads(r['v'])
        before = _dump(value)
        value = fix(value)
        if _dump(value) != before:
            db.execute(f'UPDATE {table} SET {column}=? WHERE {key}=?', (_dump(value), r['k']))


def release(db, sid, name=None):
    """교직원코드 sid가 지워지거나(name = 지우는 사람 이름) 새로 등록될 때(name 없음), 그 코드에 붙은 권한과 개인 자료가
    다음 사람에게 넘어가지 않게 합니다. 기록(교체 요청, 남이 받은 기한)은 지우지 않고 교직원코드가 될 수 없는 보존 키('#')로
    옮깁니다. 실 배치도의 자리 연결은 등록 전에 미리 해 둘 수 있어서 지울 때만 풉니다. 이수증은 training.retire가 맡습니다."""
    kept = f'{sid}#{secrets.token_hex(4)}'
    stay(db, sid)
    _keep_hand(db, {k: [x for x in v if x['to'] != sid] for k, v in hand_plans(db).items()})
    # 로그인·알림 프로그램·연결 번호·확인 표시
    for table, column in (('staff_sessions', 'staff_id'), ('staff_onboarding_done', 'staff_id'), ('rm_devices', 'staff_id'),
                          ('rm_codes', 'staff_id'), ('cal_alert_acks', 'who'), ('rm_people', 'staff_id'),
                          ('rm_news', 'staff_id'), ('rm_bell', 'staff_id'), ('hm_prefs', 'who')):
        db.execute(f'DELETE FROM {table} WHERE {column}=?', (sid,))
    # 내가 만든 기한: 받는 사람이 없으면 지우고, 다른 선생님이 받은 것은 그분들에게 남깁니다.
    db.execute('DELETE FROM rm_items WHERE owner=? AND id NOT IN (SELECT item_id FROM rm_people)', (sid,))
    db.execute('UPDATE rm_items SET owner=? WHERE owner=?', (kept, sid))

    # 교실 예약: 앞으로 쓸 것은 비우고, 지난 것은 이름만 남깁니다.
    db.execute('DELETE FROM rb_bookings WHERE staff_id=? AND date>=?', (sid, date.today().isoformat()))
    db.execute('UPDATE rb_bookings SET staff_id=? WHERE staff_id=?', (kept, sid))
    # 기기 대여: 아직 가져가지 않은 것은 취소하고, 나가 있는 것은 담당자가 돌려받을 수 있게 이름만 남깁니다.
    loans.release(db, sid, kept)
    # 시험 감독: 지난 감독은 이름만 남기고, 앞으로의 감독은 빈자리가 됩니다.
    proctor.release(db, sid, kept)
    # 당번표: 지난 당번은 이름만 남기고, 앞으로의 당번은 빈자리가 됩니다.
    duties.release(db, sid, kept)
    # 인수인계 장: 학교의 업무 자료라 적은 분 이름과 함께 남깁니다.
    handover.release(db, sid, kept)
    # 고장 신고는 학교 기록이라 이름만 남깁니다.
    db.execute('UPDATE fx_tickets SET by_id=? WHERE by_id=?', (kept, sid))
    # 자료 취합: 이수증처럼 낸 답과 파일은 이름과 함께 남고(정한 날에 지워짐), 만든 취합은 관리자만 봅니다. 「개인」으로 고른 것은 풉니다.
    for table, column in (('cl_items', 'owner'), ('cl_answers', 'staff_id'), ('cl_files', 'staff_id')):
        db.execute(f'UPDATE {table} SET {column}=? WHERE {column}=?', (kept, sid))
    _rewrite(db, 'cl_items', 'id', 'rules', lambda rules: [r for r in rules if (r['type'], r['who']) != ('person', sid)])
    db.execute("UPDATE pc_devices SET staff_id='' WHERE staff_id=?", (sid,))      # PC는 학교 것이라 기록은 남고 이름만 떨어집니다

    # 시간표 담당, 학사일정 알림 수신자
    def managers(s):
        if sid in s.get('managers', []):
            s['managers'] = [x for x in s['managers'] if x != sid]
        return s

    def receivers(s):
        for rule in s.get('rules', []):
            if sid in rule.get('staff', []):
                rule['staff'] = [x for x in rule['staff'] if x != sid]
                if not rule['staff']:
                    rule['managers'] = True      # 받는 사람이 없는 규칙이 되지 않게 담당 선생님·관리자에게
        return s
    for key, fix in (('timetable', managers), ('calendarAlerts', receivers), ('grants', lambda s: grants.forget(s, sid)),
                     ('presence', lambda s: {who: days for who, days in s.items() if who != sid})):
        row = db.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
        if row:
            db.execute('UPDATE settings SET value=? WHERE key=?', (_dump(fix(json.loads(row['value']))), key))

    # 시간표 칸은 이름으로만 남깁니다. 승인된 교체도 같이 바꿔야 계속 맞습니다.
    # 이름을 「비워 둠」으로 적어 두어, 이름이 같은 다른 선생님이 그 수업을 물려받지 않게 합니다(timetable.relink).
    for v in db.execute("SELECT id, names FROM tt_versions WHERE status<>'draft'").fetchall():
        left = {r['teacher']: '' for r in db.execute('SELECT DISTINCT teacher FROM tt_slots WHERE version_id=? AND teacher_id=?', (v['id'], sid))}
        if left:
            db.execute('UPDATE tt_versions SET names=? WHERE id=?', (_dump({**json.loads(v['names']), **left}), v['id']))
    for table, column in (('tt_slots', 'teacher_id'), ('sw_changes', 'before_id'), ('sw_changes', 'after_id')):
        db.execute(f"UPDATE {table} SET {column}='' WHERE {column}=?", (sid,))
    for r in db.execute('SELECT rowid AS n, lines FROM sw_lines').fetchall():
        lines = json.loads(r['lines'])
        for line in lines['before'] + lines['after']:
            line['id'] = '' if line['id'] == sid else line['id']
        db.execute('UPDATE sw_lines SET lines=? WHERE rowid=?', (_dump(lines), r['n']))
    _rewrite(db, 'tt_versions', 'id', 'names', lambda names: {n: v for n, v in names.items() if v != sid})

    # 교체 요청은 기록으로 남깁니다. 진행 중이던 것은 취소합니다.
    for b in db.execute('SELECT id, owner, status, items FROM sw_bundles').fetchall():
        items, involved = json.loads(b['items']), b['owner'] == sid
        stack = [items]
        while stack:                             # 사람은 교체 한 건의 여러 곳(선택군은 칸마다)에 적혀 있습니다
            x = stack.pop()
            stack += [v for v in (x.values() if isinstance(x, dict) else x) if isinstance(v, (dict, list))]
            if isinstance(x, dict) and x.get('id') == sid:
                x.update({k: kept for k in ('id', 'key') if k in x})
                involved = True
        if not involved:
            continue
        db.execute('UPDATE sw_bundles SET owner=?, items=? WHERE id=?',
                   (kept if b['owner'] == sid else b['owner'], _dump(items), b['id']))
        if b['status'] in ('asked', 'fix', 'agreed'):
            db.execute("UPDATE sw_bundles SET status='cancelled', note=? WHERE id=?", ('교직원 명렬이 바뀌어 취소됨', b['id']))
    db.execute('UPDATE sw_answers SET staff_id=? WHERE staff_id=?', (kept, sid))

    # 시간표 만들기: 저장한 결과와 「비우는 시간」
    def made(value):
        if isinstance(value, list):
            return [x for x in (made(v) for v in value) if x is not None]
        if not isinstance(value, dict):
            return value
        if value.get('type') == 'teacher' and value.get('who') == sid:
            return {**value, 'who': name} if name else None
        out = {k: made(v) for k, v in value.items()}
        if out.get('teacherId') == sid:
            out['teacherId'] = ''
            if out.get('key') == sid:
                out['key'] = out.get('teacher', '')
        return out
    _rewrite(db, 'mk_state', 'key', 'value', made)

    # 업무분장 담당자, 교실 관리 교사
    def unassign(item):
        return {k: '' if k in ('staffId', 'managerId') and v == sid else v for k, v in item.items()}
    for r in db.execute("SELECT kind, id, payload FROM staff_records WHERE kind IN ('duty','room')").fetchall():
        item = json.loads(r['payload'])
        if unassign(item) != item:
            db.execute('UPDATE staff_records SET payload=? WHERE kind=? AND id=?', (_dump(unassign(item)), r['kind'], r['id']))

    if name is not None:
        _rewrite(db, 'seats', 'room', 'payload',
                 lambda seats: [{k: v for k, v in s.items() if k != 'staffId' or v != sid} for s in seats])


def _remove_staff(handler, db, by, sid):
    row = db.execute('SELECT payload FROM staff WHERE id=?', (sid,)).fetchone()
    forget_person(handler, db, by, sid)          # 이름을 읽으므로 지우기 전에
    release(db, sid, json.loads(row['payload']).get('name', '') if row else '')
    db.execute('DELETE FROM staff WHERE id=?', (sid,))


def _store_staff(handler, db, box, by, item, sid=None):
    pub, sec = clean_staff(item, db)
    sid = sid or item.get('id') or ('S' + secrets.token_hex(4))
    if not STAFF_ID.fullmatch(sid):
        raise ValueError('교직원코드는 영문·숫자·-·_ 20자 이내입니다.')
    old = db.execute('SELECT payload, secret FROM staff WHERE id=?', (sid,)).fetchone()
    old_pub = json.loads(old['payload']) if old else None
    old_sec = (_secret(box, old['secret']) or {}) if old else {}
    if old and old_sec.get('unavailable'):
        raise ValueError('기존 개인정보를 열 수 없어 수정할 수 없습니다. 암호화 키를 확인하세요.')
    if sec and not box:
        raise ValueError('암호화 키를 열 수 없어 개인정보를 저장할 수 없습니다.')
    if not old and db.execute('SELECT COUNT(*) FROM staff').fetchone()[0] >= LIMITS['staff']:
        raise ValueError(f'교직원은 {LIMITS["staff"]}명까지 등록할 수 있습니다.')
    enc = box.encrypt(_dump(sec)) if sec else None
    if old:
        db.execute('UPDATE staff SET payload=?, secret=?, updated_at=?, updated_by=? WHERE id=?', (_dump(pub), enc, now(), by, sid))
    else:
        forget_person(handler, db, by, sid)       # a reused code starts with nothing
        release(db, sid)
        db.execute('INSERT INTO staff VALUES(?,?,?,?,?,?,?,?)', (sid, _dump(pub), enc, None, None, None, now(), by))
    if pub.get('active') is False:
        _drop_day(db, sid)                        # gone already
        db.execute('DELETE FROM staff_sessions WHERE staff_id=?', (sid,))
    elif old_pub and old_pub.get('active') is False:
        _mark_leave(db, sid, False)               # working again
    log_change(db, by, 'staff', sid, '수정' if old else '등록', {**(old_pub or {}), **old_sec}, {**pub, **(sec or {})},
               [f for f, *_ in STAFF_SECRET])
    return sid


def _save(handler, db, box, by, data):
    kind, item = data.get('kind'), data.get('item')
    if not isinstance(item, dict):
        return handler.fail(400, '입력 형식이 올바르지 않습니다.')
    if kind == 'staff':
        sid = item.get('id')
        if sid is not None and (not isinstance(sid, str) or not STAFF_ID.fullmatch(sid)):
            return handler.fail(400, '교직원코드는 영문·숫자·-·_ 20자 이내입니다.')
        sid = _store_staff(handler, db, box, by, item, sid)
        if timetable:
            timetable.relink(db)
        db.commit()
        return handler.reply(200, {'id': sid, **public_data(db)})
    if kind not in KINDS:
        return handler.fail(400, '알 수 없는 종류입니다.')
    rid = item.get('id')
    if rid is not None and (not isinstance(rid, str) or not RECORD_ID.fullmatch(rid)):
        return handler.fail(400, '항목 번호가 올바르지 않습니다.')
    pub, sec = clean_record(kind, item, db)
    old = db.execute('SELECT payload, secret FROM staff_records WHERE kind=? AND id=?', (kind, rid)).fetchone() if rid else None
    if rid and not old:
        return handler.fail(404, '수정할 항목이 없습니다.')
    secret_fields = [f for f, *_ in KINDS[kind][1]]
    old_sec = (_secret(box, old['secret']) or {}) if old else {}
    if secret_fields:
        if old_sec.get('unavailable') or not box:
            return handler.fail(503, '암호화 키를 열 수 없어 저장할 수 없습니다.')
        # An empty secret field on edit keeps the stored value, so the form never has to show it.
        sec = {**old_sec, **(sec or {})} or None
    if not old and db.execute('SELECT COUNT(*) FROM staff_records WHERE kind=?', (kind,)).fetchone()[0] >= LIMITS[kind]:
        return handler.fail(400, f'{KIND_LABEL[kind]}은(는) {LIMITS[kind]}개까지 저장할 수 있습니다.')
    rid = rid or secrets.token_hex(6)
    db.execute('INSERT OR REPLACE INTO staff_records VALUES(?,?,?,?,?,?)',
               (kind, rid, _dump(pub), box.encrypt(_dump(sec)) if sec else None, now(), by))
    log_change(db, by, kind, rid, '수정' if old else '등록', {**(json.loads(old['payload']) if old else {}), **old_sec},
               {**pub, **(sec or {})}, secret_fields)
    if kind == 'event' and bookings:
        bookings.refresh(db)        # a moved vacation may put lessons back under a booking
    db.commit()
    return handler.reply(200, {'id': rid, **public_data(db)})


def _delete(handler, db, by, data):
    kind, rid = data.get('kind'), data.get('id')
    if not isinstance(rid, str):
        return handler.fail(400, '항목 번호가 올바르지 않습니다.')
    if kind == 'staff':
        old = db.execute('SELECT payload FROM staff WHERE id=?', (rid,)).fetchone()
        if not old:
            return handler.fail(404, '교직원이 없습니다.')
        _remove_staff(handler, db, by, rid)
    elif kind in KINDS:
        old = db.execute('SELECT payload FROM staff_records WHERE kind=? AND id=?', (kind, rid)).fetchone()
        if not old:
            return handler.fail(404, '항목이 없습니다.')
        db.execute('DELETE FROM staff_records WHERE kind=? AND id=?', (kind, rid))
        if kind in ('onboarding', 'course'):
            db.execute('DELETE FROM staff_onboarding_done WHERE item_id=?', (rid,))
    else:
        return handler.fail(400, '알 수 없는 종류입니다.')
    log_change(db, by, kind, rid, '삭제', json.loads(old['payload']), None)
    if kind == 'event' and bookings:
        bookings.refresh(db)
    db.commit()
    return handler.reply(200, public_data(db))
