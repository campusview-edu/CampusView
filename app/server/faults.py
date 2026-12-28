"""기기 고장 접수: a teacher reports a broken device, the person in charge or an outside technician settles it.

A ticket is a snapshot of the device (kind, name, model, 관리번호, place) and a thread of short notes. Reporting puts a single
device to 「점검 필요」 and finishing puts it back; both go into the device's own history.

기사님 연결 (off until the administrator sets it up): the server calls out over HTTPS to a script in the school's own Google
account (relay.py) and never listens for anything from outside. It sends the tickets given to a technician and fetches what
the technician wrote. outgoing() is the whole of what leaves the school: the reporter's name is in it, but no other staff names,
no network addresses, no serial numbers. How the technician gets past the PC's password is a choice (ACCESS); the password
itself is never asked for. The link key and the technicians (names, mail addresses, link tokens) are encrypted with vault.py.
Trial schools never send anything. Standard library only.
"""
import hashlib
import json
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta

LINK, TECHS, OPTIONS, SYNC = 'faultLink', 'faultTechs', 'faultOptions', 'faultSync'
OPEN = ('접수', '방문 예정', '수리 중', '부품 대기')
ENDED = ('완료', '수리 불가', '취소')
TECH_STATUSES = ('방문 예정', '수리 중', '부품 대기', '완료', '수리 불가')
PRINTER = '프린터'
LOCKED_KINDS = ('데스크톱', '노트북', '태블릿·단말기')      # devices that may ask for a password
ACCESS = {'none': '비밀번호 없음', 'self': '방문 때 신청자가 직접 입력', 'keeper': '학교 담당 선생님이 입력', 'call': '방문 전에 학교로 연락'}
MAX_TEXT = 500
MAX_TECHS = 20
MAX_OUT = 350_000            # bytes of tickets the relay holds at most (Google allows 500 KB in all)
MAX_BYTES = 8000             # one ticket in the relay's storage (Google allows 9 KB a value)
SHOW_ENDED_DAYS = 14
EVERY, AFTER_ERROR, TIMEOUT = 60, 300, 20
MAX_ANSWER = 2 * 1024 * 1024
URL = re.compile(r'https://script\.google\.com/(?:a/macros/[A-Za-z0-9.\-]+|macros)/s/[A-Za-z0-9_\-]{20,200}/exec')
HOSTS = re.compile(r'https://script\.google(?:usercontent)?\.com/')      # where the script's answer may come from
MAIL = re.compile(r'[^@\s,;<>"]{1,64}@[A-Za-z0-9.\-]{1,180}\.[A-Za-z]{2,24}')
_CTRL = re.compile(r'[\x00-\x09\x0b-\x1f\x7f]')
_busy = threading.Lock()
WAKE = threading.Event()

staff = devices = reminders = features = grants = relay = pcs = tt = None


def bind(staff_module, devices_module, reminders_module, features_module, grants_module, relay_module, pcs_module, timetable_module):
    global staff, devices, reminders, features, grants, relay, pcs, tt
    staff, devices, reminders, features = staff_module, devices_module, reminders_module, features_module
    grants, relay, pcs, tt = grants_module, relay_module, pcs_module, timetable_module


def initialize(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS fx_tickets(id TEXT PRIMARY KEY, no INTEGER NOT NULL, target TEXT NOT NULL, kind TEXT NOT NULL, name TEXT NOT NULL,
            model TEXT NOT NULL, mgmt TEXT NOT NULL, place TEXT NOT NULL, what TEXT NOT NULL, by_id TEXT NOT NULL, by_name TEXT NOT NULL, at TEXT NOT NULL,
            status TEXT NOT NULL, visit TEXT NOT NULL DEFAULT '', tech TEXT NOT NULL DEFAULT '', mailed INTEGER NOT NULL DEFAULT 0, was TEXT NOT NULL DEFAULT '', ended TEXT NOT NULL DEFAULT '');
        CREATE INDEX IF NOT EXISTS fx_tickets_target ON fx_tickets(target);
        CREATE TABLE IF NOT EXISTS fx_notes(id TEXT PRIMARY KEY, ticket TEXT NOT NULL, at TEXT NOT NULL, side TEXT NOT NULL, name TEXT NOT NULL,
            text TEXT NOT NULL, status TEXT NOT NULL, visit TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS fx_notes_ticket ON fx_notes(ticket, at);''')
    if 'access' not in [c['name'] for c in db.execute('PRAGMA table_info(fx_tickets)')]:
        db.execute("ALTER TABLE fx_tickets ADD COLUMN access TEXT NOT NULL DEFAULT ''")


def stamp():
    return datetime.now().isoformat(timespec='seconds')


def _ms(iso):
    return int(datetime.fromisoformat(iso).timestamp() * 1000)


# ------------------------------------------------------------------ settings
def _get(db, key, default=None):
    row = db.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
    return json.loads(row['value']) if row else default


def _put(db, key, value):
    db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (key, json.dumps(value, ensure_ascii=False)))


def _sealed(db, box, key, default):
    token = _get(db, key)
    if not token or not box:
        return default
    try:
        return json.loads(box.decrypt(token))
    except Exception:                      # another school's backup, or a lost key: set the link up again
        return default


def link(db, box):
    return _sealed(db, box, LINK, {})


def techs(db, box):
    return _sealed(db, box, TECHS, [])


def _seal(db, box, key, value):
    if not box:
        raise ValueError('암호화 키를 읽지 못해 저장할 수 없습니다. 서버 프로그램 창의 안내를 확인하세요.')
    _put(db, key, box.encrypt(json.dumps(value, ensure_ascii=False)))


def options(db):
    return {'contact': '', **(_get(db, OPTIONS) or {})}


def kinds():
    return (*devices.ASSET_KINDS, PRINTER)


# ------------------------------------------------------------------ who
def context(handler, db):
    tier, _, me = staff.viewer_tier(handler, db)
    me = me or staff.current(handler, db)
    out = {'tier': tier, 'admin': tier == 'admin', 'uid': '', 'name': '관리자' if tier == 'admin' else '', 'me': me}
    if me:
        out.update(uid=me['id'], name=json.loads(me['payload'])['name'])
    out['runs'] = out['admin'] or grants.allowed(db, 'faults', me)
    return out


def _csrf(handler, db, ctx):
    return secrets.compare_digest(handler.headers.get('X-CSRF-Token', ''), handler.session(db)['csrf'] if ctx['admin'] else ctx['me']['csrf'])


def _text(v, what, need=True, limit=MAX_TEXT):
    v = _CTRL.sub(' ', v.replace('\r\n', '\n')).strip() if isinstance(v, str) else ''
    if need and not v:
        raise ValueError(f'{what}을(를) 적어 주세요.')
    if len(v) > limit:
        raise ValueError(f'{what}은(는) {limit}자 안으로 적어 주세요.')
    return v


def _date(v):
    if not v:
        return ''
    try:
        return date.fromisoformat(v).isoformat() if isinstance(v, str) and len(v) == 10 else (_ for _ in ()).throw(ValueError)
    except ValueError:
        raise ValueError('방문할 날짜를 다시 고르세요.') from None


# ------------------------------------------------------------------ devices
def _place(db, d):
    names = {b['id']: b['name'] for b in pcs.buildings(db)}
    f = d.get('f')
    floor = '' if f is None else '실외' if f == 0 else '옥상' if f == 99 else f'지하 {-f}층' if f < 0 else f'{f}층'
    return ' '.join(x for x in (names.get(d.get('b'), ''), floor, d.get('room', '')) if x)


def _device(db, target):
    """('assets' | 'printers', row) of a device id."""
    for table in ('assets', 'printers'):
        for d in devices.rows(db, table):
            if d['id'] == target:
                return table, d
    return None, None


def _set_status(db, by, target, status, only):
    """Change a single device's status, if it is one of only, and write it into its history. A group (수량 2대 이상) keeps its status."""
    table, d = _device(db, target)
    if not d or d.get('qty', 1) != 1 or d.get('status') == status or (d.get('status') or '사용') not in only:
        return
    new = {k: v for k, v in d.items() if k not in ('id', 'updatedAt', 'updatedBy')}
    new['status'] = status
    devices.save(db, by, new, d['id'], table)
    if table == 'assets':
        devices.log_change(db, d['id'], by, '수정', d, new)


# ------------------------------------------------------------------ tickets
def ticket(db, tid):
    return db.execute('SELECT * FROM fx_tickets WHERE id=?', (tid if isinstance(tid, str) else '',)).fetchone()


def notes(db, tid):
    return db.execute('SELECT * FROM fx_notes WHERE ticket=? ORDER BY at, rowid', (tid,)).fetchall()


def add_note(db, t, side, name, text='', status='', visit='', nid=None, at=None):
    """Write one note and let it change the ticket. False when this note was written before."""
    if not db.execute('INSERT OR IGNORE INTO fx_notes VALUES(?,?,?,?,?,?,?,?)', (nid or secrets.token_hex(12), t['id'], at or stamp(), side, name, text, status, visit)).rowcount:
        return False
    if visit:
        db.execute('UPDATE fx_tickets SET visit=? WHERE id=?', (visit, t['id']))
    if status and status != t['status']:
        db.execute('UPDATE fx_tickets SET status=?, ended=? WHERE id=?', (status, stamp() if status in ENDED else '', t['id']))
        again = status in OPEN and t['status'] in ENDED
        if again:                  # reported once more: the technician is told again, and the old visit is over
            db.execute('UPDATE fx_tickets SET mailed=0, visit=? WHERE id=?', (visit, t['id']))
        by = f'고장 접수 {t["no"]}번'
        others = db.execute(f"SELECT 1 FROM fx_tickets WHERE target=? AND id<>? AND status IN ({','.join('?' * len(OPEN))})", (t['target'], t['id'], *OPEN)).fetchone()
        if t['target'] and not others:
            if status in ('완료', '취소') and t['was']:       # a device that was already broken works once it is repaired
                back = '사용' if status == '완료' and t['was'] in ('점검 필요', '고장') else t['was']
                _set_status(db, by, t['target'], back, only=('점검 필요', '고장'))
            elif status == '수리 불가':
                _set_status(db, by, t['target'], '고장', only=('점검 필요', '사용'))
            elif again:
                _set_status(db, by, t['target'], '점검 필요', only=('사용', '보관', '고장'))
    return True


def tell_reporter(db, t, name, text, status, visit):
    if t['by_id']:
        lines = [f'{t["place"]} {t["name"]}'.strip()]
        if status or visit:
            lines.append(' · '.join(x for x in (status, visit and f'{int(visit[5:7])}월 {int(visit[8:])}일 방문') if x))
        reminders.notify(db, t['by_id'], f'fault:{t["id"]}', '고장 신고한 기기가 처리되었습니다' if status == '완료' else '고장 신고한 기기에 새 소식이 있습니다', '\n'.join(lines + [f'{name}: {text}'] * bool(text)))


def describe(db, t, ctx, names):
    mine = bool(ctx['uid']) and t['by_id'] == ctx['uid']
    return {k: t[k] for k in ('id', 'no', 'target', 'kind', 'name', 'model', 'mgmt', 'place', 'what', 'at', 'status', 'visit')} | {
        'by': t['by_name'], 'access': ACCESS.get(t['access'], ''), 'open': t['status'] in OPEN, 'mine': mine, 'tech': t['tech'] if ctx['runs'] else '', 'techName': names.get(t['tech'], ''),
        'notes': [{k: n[k] for k in ('at', 'side', 'name', 'text', 'status', 'visit')} for n in notes(db, t['id'])]}


def listing(db, ctx, box):
    who = techs(db, box)
    names = {x['id']: x['name'] for x in who}
    where, args = ('1=1', ()) if ctx['runs'] else ('by_id=?', (ctx['uid'],))
    rows = db.execute(f"SELECT * FROM fx_tickets WHERE {where} ORDER BY status IN ('완료','수리 불가','취소'), no DESC LIMIT 200", args).fetchall()
    # Everyone signed in sees that a device is already reported, so that it is not reported twice.
    marks = ','.join('?' * len(OPEN))
    known = {r['target']: r['status'] for r in db.execute(f"SELECT target, status FROM fx_tickets WHERE target<>'' AND status IN ({marks})", OPEN)}
    out = {'tickets': [describe(db, t, ctx, names) for t in rows], 'reported': known, 'runs': ctx['runs'], 'kinds': kinds(), 'locked': LOCKED_KINDS, 'access': ACCESS, 'statuses': (*OPEN, *ENDED), 'linked': bool(link(db, box))}
    if ctx['runs']:
        out.update(techs=[{'id': x['id'], 'name': x['name'], 'kinds': x['kinds']} for x in who], sync=_get(db, SYNC), contact=options(db)['contact'])
    return out


def settings_view(db, box, trial):
    l = link(db, box)
    return {'url': l.get('url', '') if l.get('on') else '', 'sync': _get(db, SYNC), 'contact': options(db)['contact'], 'kinds': kinds(), 'trial': trial,
            'techs': [{**{k: x[k] for k in ('id', 'name', 'email', 'kinds')}, 'link': f'{l["url"]}?k={x["token"]}' if l.get('on') else ''} for x in techs(db, box)]}


def get(handler, db, path):
    ctx = context(handler, db)
    if ctx['tier'] == 'public':
        return handler.fail(401, '교직원 로그인을 하면 고장을 신고할 수 있습니다.')
    if features.load(db)['faults'] == 'off':
        return handler.fail(404, '우리 학교는 고장 접수를 쓰지 않습니다.')
    box = handler.store.staff_vault
    if path == '/api/faults/list':
        return handler.reply(200, listing(db, ctx, box))
    if path == '/api/faults/settings':
        if not ctx['admin']:
            return handler.fail(403, '기사님 연결은 관리자만 볼 수 있습니다.')
        return handler.reply(200, settings_view(db, box, bool(handler.trial)))
    return handler.fail(404, '페이지를 찾을 수 없습니다.')


# ------------------------------------------------------------------ writes
def mutate(handler, db, path, data):
    ctx = context(handler, db)
    if ctx['tier'] == 'public':
        return handler.fail(401, '교직원 로그인이 필요합니다.')
    if not _csrf(handler, db, ctx):
        return handler.fail(403, '요청 인증을 확인할 수 없습니다. 다시 로그인하세요.')
    if features.load(db)['faults'] == 'off':
        return handler.fail(404, '우리 학교는 고장 접수를 쓰지 않습니다.')
    box, action = handler.store.staff_vault, path[len('/api/faults/'):]
    try:
        if action == 'report':
            db.execute('BEGIN IMMEDIATE')
            return report(handler, db, ctx, box, data)
        if action == 'note':
            return write(handler, db, ctx, box, data)
        if action == 'assign':
            if not ctx['runs']:
                return handler.fail(403, '기기 고장 담당 선생님과 관리자만 할 수 있습니다.')
            t = ticket(db, data.get('id'))
            if not t or data.get('tech') not in ('', *(x['id'] for x in techs(db, box))):
                raise ValueError('접수나 기사님을 다시 고르세요.')
            db.execute('UPDATE fx_tickets SET tech=?, mailed=0 WHERE id=?', (data['tech'], t['id']))
            return done(handler, db, ctx, box)
        if action == 'sync':
            if not ctx['runs']:
                return handler.fail(403, '기기 고장 담당 선생님과 관리자만 할 수 있습니다.')
            if not handler.trial:
                sync(handler.store)
            return handler.reply(200, listing(db, ctx, box))
        if action in ('link', 'code', 'unlink', 'tech', 'contact'):
            if not ctx['admin']:
                return handler.fail(403, '기사님 연결은 관리자만 바꿀 수 있습니다.')
            return configure(handler, db, box, action, data)
    except ValueError as e:
        db.rollback()
        return handler.fail(400, str(e))
    return handler.fail(404, '페이지를 찾을 수 없습니다.')


def done(handler, db, ctx, box):
    db.commit()
    if handler.wakes_sender():      # a trial sends nothing outside, so it must not start the real school's round
        WAKE.set()
    return handler.reply(200, listing(db, ctx, box))


def report(handler, db, ctx, box, data):
    what = _text(data.get('what'), '증상')
    if data.get('target'):
        table, d = _device(db, data['target'])
        if not d:
            raise ValueError('기기를 다시 고르세요.')
        again = db.execute(f"SELECT no FROM fx_tickets WHERE target=? AND status IN ({','.join('?' * len(OPEN))})", (d['id'], *OPEN)).fetchone()
        if again and d.get('qty', 1) == 1:
            db.rollback()
            return handler.fail(409, f'이미 접수된 기기입니다(접수 {again["no"]}번).')
        got = {'target': d['id'], 'kind': PRINTER if table == 'printers' else d['kind'], 'name': d.get('name', ''), 'model': d.get('model', ''), 'mgmt': d.get('mgmtNo', ''), 'place': _place(db, d)}
    else:
        if data.get('kind') not in kinds():
            raise ValueError('기기 종류를 고르세요.')
        got = {'target': '', 'kind': data['kind'], 'name': data['kind'], 'model': '', 'mgmt': '', 'place': _text(data.get('place'), '기기가 있는 곳', limit=100)}
    access = data.get('access') or ''
    if access and access not in ACCESS:
        raise ValueError('컴퓨터 비밀번호를 어떻게 할지 다시 고르세요.')
    if db.execute('SELECT COUNT(*) FROM fx_tickets WHERE by_id=? AND by_name=? AND at>=?', (ctx['uid'], ctx['name'], (datetime.now() - timedelta(days=1)).isoformat())).fetchone()[0] >= 100:
        raise ValueError('하루에 100건까지 신고할 수 있습니다.')
    who = next((x['id'] for x in techs(db, box) if got['kind'] in x['kinds']), '')
    no = db.execute('SELECT COALESCE(MAX(no),0)+1 FROM fx_tickets').fetchone()[0]
    t = {**got, 'id': secrets.token_hex(8), 'no': no, 'what': what, 'by_id': ctx['uid'], 'by_name': ctx['name'], 'at': stamp(), 'status': '접수', 'tech': who, 'access': access if got['kind'] in LOCKED_KINDS else '',
         'was': (d.get('status') or '사용') if got['target'] and d.get('qty', 1) == 1 else ''}
    if got['target']:
        _set_status(db, f'고장 접수 {no}번', got['target'], '점검 필요', only=('사용', '보관'))
    db.execute(f"INSERT INTO fx_tickets({','.join(t)}) VALUES({','.join('?' * len(t))})", list(t.values()))
    for p in grants.holders(db, 'faults'):
        if p['id'] != ctx['uid']:
            reminders.notify(db, p['id'], f'fault:new:{t["id"]}', '기기 고장이 접수되었습니다', f'{t["place"]} {t["name"]}\n{what}')
    return done(handler, db, ctx, box)


def write(handler, db, ctx, box, data):
    t = ticket(db, data.get('id'))
    mine = bool(t) and bool(ctx['uid']) and t['by_id'] == ctx['uid']
    if not t or not (mine or ctx['runs']):
        return handler.fail(404, '접수를 찾을 수 없습니다.')
    status, visit = data.get('status') or '', _date(data.get('visit'))
    text = _text(data.get('text'), '내용', need=not status and not visit)
    if status and status not in (*OPEN, *ENDED):
        raise ValueError('상태를 다시 고르세요.')
    if not ctx['runs'] and (visit or status not in ('', '취소', '접수') or status == '취소' and t['status'] not in OPEN or status == '접수' and t['status'] in OPEN):
        raise ValueError('신고한 선생님은 취소하거나 다시 신고할 수 있습니다.')
    add_note(db, t, 'school', ctx['name'], text, status, visit)
    if not mine:
        tell_reporter(db, t, ctx['name'], text, status, visit)
    return done(handler, db, ctx, box)


def configure(handler, db, box, action, data):
    if handler.trial and action != 'contact' and action != 'tech':
        raise ValueError('체험 학교에서는 밖으로 연결하지 않습니다.')
    l, who, left_there = link(db, box), techs(db, box), ''
    if action == 'contact':
        _put(db, OPTIONS, {'contact': _text(data.get('contact'), '연락처', need=False, limit=60)})
    elif action == 'code':
        if not l.get('key'):
            l = {'key': secrets.token_urlsafe(32), 'url': '', 'on': False}
            _seal(db, box, LINK, l)
            db.commit()
        return handler.reply(200, {'code': relay.script(l['key'])})
    elif action == 'link':
        url = data['url'].strip() if isinstance(data.get('url'), str) else ''
        if not URL.fullmatch(url):
            raise ValueError('주소가 다릅니다. 배포가 끝나면 나오는 「웹 앱」 주소(https://script.google.com/…/exec)를 붙여 넣으세요.')
        if not l.get('key'):
            raise ValueError('먼저 [코드 복사]를 눌러 구글에 붙여 넣으세요.')
        exchange(url, l['key'])                       # raises ValueError with what to fix
        _seal(db, box, LINK, {**l, 'url': url, 'on': True})
    elif action == 'unlink':
        if l.get('on'):
            with _busy:                               # a round under way must not fill it again
                try:                                  # leave nothing behind; the link is dropped here either way
                    exchange(l['url'], l['key'], state={'hash': '', 'school': '', 'techs': [], 'tickets': []})
                except ValueError as e:
                    left_there = str(e)
                db.execute('DELETE FROM settings WHERE key IN (?,?)', (LINK, SYNC))
                db.commit()
        db.execute('DELETE FROM settings WHERE key IN (?,?)', (LINK, SYNC))
    else:
        who = change_tech(db, who, data)
        _seal(db, box, TECHS, who)
    db.commit()
    if action == 'link':
        sync(handler.store)
    if handler.wakes_sender():
        WAKE.set()
    return handler.reply(200, {**settings_view(db, box, bool(handler.trial)), 'leftThere': left_there})


def change_tech(db, who, data):
    do, x = data.get('do'), next((x for x in who if x['id'] == data.get('id')), None)
    if do == 'save':
        name, email = _text(data.get('name'), '기사님 이름이나 업체', limit=30), _text(data.get('email'), '메일', need=False, limit=200)
        if email and not MAIL.fullmatch(email):
            raise ValueError('메일 주소를 다시 확인하세요.')
        picked = data.get('kinds')
        if not isinstance(picked, list) or any(k not in kinds() for k in picked):
            raise ValueError('맡는 기기를 다시 고르세요.')
        picked = [k for k in kinds() if k in picked]
        if x:
            x.update(name=name, email=email, kinds=picked)
        elif len(who) >= MAX_TECHS:
            raise ValueError(f'기사님은 {MAX_TECHS}명까지 둘 수 있습니다.')
        else:
            who.append({'id': secrets.token_hex(6), 'name': name, 'email': email, 'kinds': picked, 'token': secrets.token_urlsafe(32)})
    elif x and do == 'renew':
        x['token'] = secrets.token_urlsafe(32)
    elif x and do == 'remove':
        who.remove(x)
        db.execute("UPDATE fx_tickets SET tech='' WHERE tech=?", (x['id'],))
    else:
        raise ValueError('기사님을 다시 고르세요.')
    return who


# ------------------------------------------------------------------ what leaves the school
def outgoing(db, t, names):
    """One ticket as the technician sees it, with the reporter's name. A device named after a teacher is called by its kind instead."""
    name = t['name'] if not any(n in t['name'] for n in names) else t['kind']
    place = t['place']
    for n in names:
        place = place.replace(n, '○○○')
    thread = [{'at': _ms(n['at']), 'side': n['side'], 'name': n['name'] if n['side'] == 'tech' else '', 'text': n['text'], 'status': n['status'], 'visit': n['visit']} for n in notes(db, t['id'])]
    past = []
    if t['target']:
        for p in db.execute("SELECT * FROM fx_tickets WHERE target=? AND id<>? AND status IN ('완료','수리 불가') ORDER BY no DESC LIMIT 3", (t['target'], t['id'])):
            fix = db.execute("SELECT text FROM fx_notes WHERE ticket=? AND text<>'' ORDER BY at DESC, rowid DESC LIMIT 1", (p['id'],)).fetchone()
            past.append({'date': p['ended'][:10], 'status': p['status'], 'what': p['what'][:200], 'fix': fix['text'][:200] if fix else ''})
    out = {'id': t['id'], 'no': t['no'], 'tech': t['tech'], 'kind': t['kind'], 'name': name, 'model': t['model'], 'mgmt': t['mgmt'], 'place': place, 'what': t['what'], 'by': t['by_name'], 'access': ACCESS.get(t['access'], ''),
           'at': _ms(t['at']), 'status': t['status'], 'visit': t['visit'], 'notes': thread, 'past': past}
    while len(json.dumps(out, ensure_ascii=False).encode()) > MAX_BYTES and (out['past'] or out['notes']):
        (out['past'] or out['notes']).pop(-1 if out['past'] else 0)
    return out


def state(db, box):
    """(everything the relay should hold, how many open tickets did not fit)"""
    if features.load(db)['faults'] == 'off':
        return {'hash': 'off', 'school': '', 'techs': [], 'tickets': []}, 0
    who, names = techs(db, box), {p['name'] for p in staff.staff_public(db) if len(p.get('name', '')) > 1}
    since = (datetime.now() - timedelta(days=SHOW_ENDED_DAYS)).isoformat()
    marks = ','.join('?' * len(OPEN))
    rows = db.execute(f"SELECT * FROM fx_tickets WHERE tech<>'' AND (status IN ({marks}) OR ended>=?) ORDER BY ended<>'', no", (*OPEN, since)).fetchall()
    tickets, size, left = [], 0, 0
    for t in rows:
        one = outgoing(db, t, names)
        size += len(json.dumps(one, ensure_ascii=False).encode())
        if size <= MAX_OUT:
            tickets.append(one)
        elif not t['ended']:
            left += 1
    contact = options(db)['contact']
    out = {'school': ' · '.join(x for x in (tt._school_name(db), contact) if x),
           'techs': [{'id': x['id'], 'name': x['name'], 'email': x['email'], 'hash': hashlib.sha256(x['token'].encode()).hexdigest()} for x in who],
           'tickets': tickets}
    out['hash'] = hashlib.sha256(json.dumps(out, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return out, left


def mails(db, box, url):
    """One short message a technician about new tickets. It names no place or symptom: those are behind the link."""
    if features.load(db)['faults'] == 'off':
        return []
    out, marks = [], ','.join('?' * len(OPEN))
    for x in techs(db, box):
        new = db.execute(f"SELECT COUNT(*) FROM fx_tickets WHERE tech=? AND mailed=0 AND status IN ({marks})", (x['id'], *OPEN)).fetchone()[0]
        if x['email'] and new:
            out.append({'id': x['id'], 'to': x['email'], 'subject': f'기기 고장 접수 {new}건', 'body': f'{tt._school_name(db) or "학교"}에서 기기 고장 {new}건을 접수했습니다.\n\n아래 링크에서 내용을 보고 처리 결과를 적어 주세요.\n{url}?k={x["token"]}\n\n이 링크는 {x["name"]}님 전용입니다. 다른 사람에게 보내지 마세요.'})
    return out


# ------------------------------------------------------------------ calling out
class _Stay(urllib.request.HTTPRedirectHandler):
    """The script answers through a redirect to script.googleusercontent.com. Anything else (a sign-in page) is refused."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not HOSTS.match(newurl):
            raise ValueError('구글이 로그인을 요구합니다. 배포 설정의 「액세스 권한이 있는 사용자」를 「모든 사용자」로 바꿔 주세요.')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def exchange(url, key, **more):
    body = json.dumps({'key': key, 'version': relay.VERSION, **more}, ensure_ascii=False).encode()
    req = urllib.request.Request(url, data=body, headers={'Content-Type': 'application/json; charset=utf-8', 'User-Agent': 'CampusView'})
    try:
        with urllib.request.build_opener(_Stay()).open(req, timeout=TIMEOUT) as res:
            raw = res.read(MAX_ANSWER + 1)
    except urllib.error.HTTPError as e:
        raise ValueError(f'구글 연결이 거절되었습니다({e.code}). 주소와 배포 설정을 확인하세요.') from None
    except (urllib.error.URLError, OSError):
        raise ValueError('구글에 접속하지 못했습니다. 이 서버 PC의 인터넷과 학교 방화벽(script.google.com, script.googleusercontent.com)을 확인하세요.') from None
    try:
        out = json.loads(raw) if len(raw) <= MAX_ANSWER else None
    except ValueError:
        out = None
    if not isinstance(out, dict) or 'ok' not in out:
        raise ValueError('구글 쪽 코드가 답하지 않습니다. 코드를 모두 붙여 넣고 저장한 뒤 「웹 앱」으로 배포했는지 확인하세요.')
    if not out['ok']:
        raise ValueError('구글에 붙여 넣은 코드가 이 서버의 것이 아닙니다. [코드 복사]로 다시 붙여 넣고 새 버전으로 배포하세요.' if out.get('error') == 'key' else '구글 쪽 코드가 요청을 읽지 못했습니다.')
    return out


def take(db, box, found):
    """Write what the technicians sent into the tickets. Returns the ids that are settled, wrong ones included."""
    who, seen = {x['id']: x for x in techs(db, box)}, []
    for n in sorted((n for n in found if isinstance(n, dict) and isinstance(n.get('id'), str) and re.fullmatch(r'[0-9A-Za-z\-]{8,64}', n['id'])), key=lambda n: n['at'] if isinstance(n.get('at'), int) else 0):
        seen.append(n['id'])
        t = ticket(db, n.get('ticket'))
        if not t or n.get('tech') not in who:
            continue
        try:
            at = datetime.fromtimestamp(n['at'] / 1000).isoformat(timespec='seconds')
            text, visit = _text(n.get('text'), '내용', need=False), _date(n.get('visit'))
        except (ValueError, TypeError, KeyError, OverflowError, OSError):
            continue
        # The school closed it or gave it to someone else meanwhile: keep the words, not the status.
        if t['status'] not in OPEN or t['tech'] != n['tech']:
            status = visit = ''
        else:
            status = n['status'] if n.get('status') in TECH_STATUSES else ''
        if (text or status or visit) and add_note(db, t, 'tech', who[n['tech']]['name'], text, status, visit, n['id'], at):
            tell_reporter(db, t, who[n['tech']]['name'], text, status, visit)
    return seen


def sync(store):
    """One round: fetch what technicians wrote, then give the relay the present state if it holds another. '' or what went wrong."""
    box = store.staff_vault
    with _busy:
        with store.connect() as db:
            l = link(db, box)
            if not l.get('on'):
                return ''
        problem, old = '', False
        try:
            got = exchange(l['url'], l['key'])
            old = got.get('version') != relay.VERSION
            with store.connect() as db:
                seen = take(db, box, got.get('notes') or [])
                db.commit()
                (now, left), mail = state(db, box), mails(db, box, l['url'])
                counted = {x['id']: [r['id'] for r in db.execute('SELECT id FROM fx_tickets WHERE tech=? AND mailed=0', (x['id'],))] for x in mail}
            if seen or mail or got.get('hash') != now['hash']:
                got = exchange(l['url'], l['key'], ack=seen, state=now, mail=mail)
                with store.connect() as db:
                    for who in got.get('mailed') or []:
                        db.executemany('UPDATE fx_tickets SET mailed=1 WHERE id=?', [(t,) for t in counted.get(who, [])])
                    db.commit()
            if left:
                problem = f'접수가 너무 많아 {left}건은 기사님 페이지에 넣지 못했습니다. 끝난 접수를 「완료」로 바꿔 주세요.'
        except ValueError as e:
            problem = str(e)
        with store.connect() as db:
            if link(db, box).get('on'):
                _put(db, SYNC, {'at': stamp(), 'error': problem, 'old': old})
                db.commit()
        return problem


def run(store):
    """The background loop of the real school's server. A new ticket wakes it at once."""
    while True:
        try:
            wait = AFTER_ERROR if sync(store) else EVERY
        except Exception as e:                 # one bad round must not end the loop
            print(f'fault relay: {type(e).__name__}', flush=True)
            wait = AFTER_ERROR
        WAKE.wait(wait)
        WAKE.clear()
        time.sleep(1)
