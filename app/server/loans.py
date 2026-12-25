"""기기 대여: a teacher borrows devices of the 정보화기기 list for some days.

A loan is a booking of a number of units from one day to another. The device record itself never changes: what is free is
counted from the loans each time, so a device that is repaired, moved or deleted later cannot leave a loan in a wrong
state. A group (수량 2대 이상) is lent in part, up to what other loans leave on the busiest day of the period. A loan that
is late keeps its units until someone writes that they came back.

Devices whose status is 「보관」 are lent until the school picks its own list. Broken ones are never lent anew. Borrowers are
signed-in teachers; pupils' names are not asked for. The borrower, the administrator and the holders of the right 'faults'
(기기 고장 담당) write that a device came back.

There is no clock of its own: remind() runs when a teacher's notices are read (reminders.view) and tells that teacher once
on the day the devices are due and once every day after. Standard library only, no network.
"""
import json
import re
import secrets
from datetime import date, timedelta
from urllib.parse import parse_qs, urlsplit

KEY = 'loans'
STORED = '보관'                                 # lent until the school chooses for itself
BROKEN = ('점검 필요', '고장', '폐기 예정')       # never lent anew
MAX_AHEAD, MAX_DAYS, MAX_PURPOSE = 200, 200, 60
MAX_OPEN = 50                                  # loans one teacher may have at a time
SHOW_ENDED, KEEP_DAYS = 100, 400
ONE_DAY_HOUR = 15                              # a loan of a single day is told in the afternoon, not the moment it is made
_CTRL = re.compile(r'[\x00-\x1f\x7f]')

staff = devices = reminders = features = faults = swaps = None


def bind(staff_module, devices_module, reminders_module, features_module, faults_module, swaps_module):
    global staff, devices, reminders, features, faults, swaps
    staff, devices, reminders, features, faults, swaps = staff_module, devices_module, reminders_module, features_module, faults_module, swaps_module


def today():
    return reminders.local_now().date()          # one clock with the notices


def initialize(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS ln_loans(id TEXT PRIMARY KEY, asset_id TEXT NOT NULL, kind TEXT NOT NULL, name TEXT NOT NULL, mgmt TEXT NOT NULL,
            place TEXT NOT NULL, qty INTEGER NOT NULL, start TEXT NOT NULL, due TEXT NOT NULL, staff_id TEXT NOT NULL, who TEXT NOT NULL,
            purpose TEXT NOT NULL, at TEXT NOT NULL, returned TEXT NOT NULL DEFAULT '', returned_by TEXT NOT NULL DEFAULT '', told TEXT NOT NULL DEFAULT '');
        CREATE INDEX IF NOT EXISTS ln_loans_asset ON ln_loans(asset_id, returned);
        CREATE INDEX IF NOT EXISTS ln_loans_staff ON ln_loans(staff_id, returned, due);''')


def off(db):
    """Nothing to lend without the 정보화기기 list."""
    f = features.load(db)
    return f['loans'] == 'off' or f['assets'] == 'off'


# ------------------------------------------------------------------ settings
def settings(db):
    out = {'items': None, 'days': 14, 'ahead': 30}
    row = db.execute('SELECT value FROM settings WHERE key=?', (KEY,)).fetchone()
    if row:
        out.update({k: v for k, v in json.loads(row['value']).items() if k in out})
    return out


def clean_settings(db, data, current):
    if not isinstance(data, dict) or not data or set(data) - set(current):
        raise ValueError('대여 설정 형식이 올바르지 않습니다.')
    out = {**current, **data}
    if out['items'] is not None:
        if not isinstance(out['items'], list) or not all(isinstance(x, str) for x in out['items']):
            raise ValueError('빌려 주는 기기를 다시 고르세요.')
        out['items'] = sorted(set(out['items']) & {d['id'] for d in devices.rows(db, 'assets')})
    for k, low, high, what in (('days', 1, MAX_DAYS, '한 번에 며칠까지'), ('ahead', 0, MAX_AHEAD, '며칠 앞까지')):
        if isinstance(out[k], bool) or not isinstance(out[k], int) or not low <= out[k] <= high:
            raise ValueError(f'「{what}」는 {low}부터 {high} 사이의 숫자로 적으세요.')
    return out


def lent(s, d):
    """Whether the school lends this device at all. A broken one stays on a picked list and is lent again once repaired."""
    return d['id'] in s['items'] if s['items'] is not None else d.get('status') == STORED


# ------------------------------------------------------------------ what is free
def out_now(db):
    """{device id: [(units, first day, last day)]} of the loans that are not back. A late one holds its units through today."""
    out, now = {}, today().isoformat()
    for r in db.execute("SELECT asset_id, qty, start, due FROM ln_loans WHERE returned=''"):
        out.setdefault(r['asset_id'], []).append((r['qty'], r['start'], max(r['due'], now)))
    return out


def left(qty, loans, first, last):
    """Units free on every day from first to last: the busiest day decides, and that is a day on which some loan starts."""
    hits = [x for x in loans if x[1] <= last and x[2] >= first]
    busiest = max(sum(n for n, a, b in hits if a <= day <= b) for day in {first, *(a for _, a, _ in hits if a > first)})
    return max(0, qty - busiest)


def _day(v, what):
    try:
        if not isinstance(v, str) or len(v) != 10:
            raise ValueError
        return date.fromisoformat(v).isoformat()
    except ValueError:
        raise ValueError(f'{what}을 고르세요.') from None


def period(s, given_first, given_last):
    first, last, now = _day(given_first, '빌리는 날'), _day(given_last, '돌려주는 날'), today()
    furthest = (now + timedelta(days=s['ahead'])).isoformat()
    if first < now.isoformat():
        raise ValueError('빌리는 날은 오늘부터 고를 수 있습니다.')
    if first > furthest:
        raise ValueError(f'빌리는 날은 {swaps.fmt(furthest)}까지 고를 수 있습니다.')
    if last < first:
        raise ValueError('돌려주는 날은 빌리는 날보다 앞설 수 없습니다.')
    if (date.fromisoformat(last) - date.fromisoformat(first)).days >= s['days']:
        raise ValueError(f'한 번에 {s["days"]}일까지 빌릴 수 있습니다.')
    return first, last


# ------------------------------------------------------------------ reads
def describe(r, ctx, now, found):
    """found: the device as it is now, or None when it was deleted. The loan keeps the name it was made with."""
    state = 'back' if r['returned'] else 'late' if r['due'] < now else 'out' if r['start'] <= now else 'soon'
    status = (found.get('status') or '사용') if found else ''
    return {'id': r['id'], 'name': r['name'], 'kind': r['kind'], 'mgmt': r['mgmt'], 'place': r['place'], 'qty': r['qty'], 'from': r['start'], 'to': r['due'],
            'who': r['who'], 'purpose': r['purpose'], 'state': state, 'late': (date.fromisoformat(now) - date.fromisoformat(r['due'])).days if state == 'late' else 0,
            'problem': '' if r['returned'] else '기기 목록에서 지워짐' if not found else status if status in BROKEN else '',
            'mine': bool(ctx['uid']) and r['staff_id'] == ctx['uid'], 'returned': r['returned'], 'by': r['returned_by']}


def listing(db, ctx):
    """Every loan for those who take devices back, their own for everyone else."""
    s, now, all_devices = settings(db), today().isoformat(), {d['id']: d for d in devices.rows(db, 'assets')}
    where, args = ('1=1', ()) if ctx['runs'] else ('staff_id=?', (ctx['uid'],))
    rows = db.execute(f"SELECT * FROM ln_loans WHERE {where} AND returned='' ORDER BY due, start, at", args).fetchall()
    rows += db.execute(f"SELECT * FROM ln_loans WHERE {where} AND returned<>'' ORDER BY returned DESC, at DESC LIMIT ?", (*args, SHOW_ENDED)).fetchall()
    return {'loans': [describe(r, ctx, now, all_devices.get(r['asset_id'])) for r in rows], 'runs': ctx['runs'], 'canBorrow': bool(ctx['uid']), 'today': now,
            'items': sum(1 for d in all_devices.values() if lent(s, d)), 'days': s['days'], 'last': (today() + timedelta(days=s['ahead'])).isoformat()}


def get(handler, db, path):
    ctx = faults.context(handler, db)
    if ctx['tier'] == 'public':
        return handler.fail(401, '교직원 로그인을 하면 기기를 빌릴 수 있습니다.')
    if off(db):
        return handler.fail(404, '우리 학교는 기기 대여를 쓰지 않습니다.')
    if path == '/api/loans/list':
        return handler.reply(200, listing(db, ctx))
    s = settings(db)
    if path == '/api/loans/free':
        q = parse_qs(urlsplit(handler.path).query)
        try:
            first, last = period(s, q.get('from', [''])[0], q.get('to', [''])[0])
        except ValueError as e:
            return handler.fail(400, str(e))
        taken, out = out_now(db), []
        for d in devices.rows(db, 'assets'):
            if lent(s, d):
                bad = d.get('status') if d.get('status') in BROKEN else ''
                qty = d.get('qty', 1)
                out.append({'id': d['id'], 'name': d['name'], 'kind': d['kind'], 'model': d.get('model', ''), 'mgmt': d.get('mgmtNo', ''), 'place': faults._place(db, d),
                            'qty': qty, 'left': 0 if bad else left(qty, taken.get(d['id'], ()), first, last), 'problem': bad})
        out.sort(key=lambda x: (not x['left'], devices.ASSET_KINDS.index(x['kind']), x['name'], x['mgmt']))
        return handler.reply(200, {'from': first, 'to': last, 'items': out})
    if path == '/api/loans/settings':
        if not ctx['admin']:
            return handler.fail(403, '대여 설정은 관리자만 볼 수 있습니다.')
        return handler.reply(200, settings_view(db))
    return handler.fail(404, '페이지를 찾을 수 없습니다.')


def settings_view(db):
    s = settings(db)
    found = sorted(devices.rows(db, 'assets'), key=lambda d: (devices.ASSET_KINDS.index(d['kind']), d['name'], d.get('mgmtNo', '')))
    return {'settings': s, 'devices': [{'id': d['id'], 'name': d['name'], 'kind': d['kind'], 'mgmt': d.get('mgmtNo', ''), 'place': faults._place(db, d),
                                        'qty': d.get('qty', 1), 'status': d.get('status') or '사용', 'on': lent(s, d)} for d in found]}


# ------------------------------------------------------------------ writes
def mutate(handler, db, path, data):
    ctx = faults.context(handler, db)
    if ctx['tier'] == 'public':
        return handler.fail(401, '교직원 로그인이 필요합니다.')
    if not swaps._csrf(handler, db, ctx):
        return handler.fail(403, '요청 인증을 확인할 수 없습니다. 다시 로그인하세요.')
    if off(db):
        return handler.fail(404, '우리 학교는 기기 대여를 쓰지 않습니다.')
    try:
        if path == '/api/loans/settings':
            if not ctx['admin']:
                return handler.fail(403, '대여 설정은 관리자만 바꿀 수 있습니다.')
            clean = clean_settings(db, data.get('settings'), settings(db))
            db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (KEY, json.dumps(clean)))
            db.commit()
            return handler.reply(200, settings_view(db))
        if path == '/api/loans/borrow':
            if not ctx['uid']:
                return handler.fail(403, '기기는 선생님 이름으로 빌립니다. 교직원으로 로그인해 주세요.')
            db.execute('BEGIN IMMEDIATE')            # counting what is free and taking it are one step
            return borrow(handler, db, ctx, data)
        if path == '/api/loans/return':
            db.execute('BEGIN IMMEDIATE')
            return give_back(handler, db, ctx, data)
    except ValueError as e:
        db.rollback()
        return handler.fail(400, str(e))
    return handler.fail(404, '페이지를 찾을 수 없습니다.')


def borrow(handler, db, ctx, data):
    s = settings(db)
    d = next((d for d in devices.rows(db, 'assets') if d['id'] == data.get('item')), None)
    if not d or not lent(s, d):
        raise ValueError('빌려 주는 기기가 아닙니다. 기기를 다시 고르세요.')
    if d.get('status') in BROKEN:
        raise ValueError(f'「{d["status"]}」 상태인 기기는 빌릴 수 없습니다.')
    first, last = period(s, data.get('from'), data.get('to'))
    qty = data.get('qty', 1)
    if isinstance(qty, bool) or not isinstance(qty, int) or qty < 1:
        raise ValueError('몇 대를 빌릴지 1 이상의 숫자로 적어 주세요.')
    purpose = _CTRL.sub(' ', data['purpose']).strip() if isinstance(data.get('purpose'), str) else ''
    if not purpose or len(purpose) > MAX_PURPOSE:
        raise ValueError(f'어디에 쓰는지 {MAX_PURPOSE}자 안으로 적어 주세요.')
    if db.execute("SELECT COUNT(*) FROM ln_loans WHERE staff_id=? AND returned=''", (ctx['uid'],)).fetchone()[0] >= MAX_OPEN:
        raise ValueError(f'한 사람이 {MAX_OPEN}건까지 빌릴 수 있습니다. 돌려준 기기를 먼저 [돌려줌]으로 바꿔 주세요.')
    free = left(d.get('qty', 1), out_now(db).get(d['id'], ()), first, last)
    if qty > free:
        db.rollback()
        return handler.fail(409, f'그 기간에는 {free}대만 남아 있습니다. 대수나 날짜를 바꿔 주세요.' if free else '그 기간에는 모두 빌려 갔습니다. 다른 날짜나 기기를 골라 주세요.')
    now = today()
    db.execute("DELETE FROM ln_loans WHERE returned<>'' AND returned<?", ((now - timedelta(days=KEEP_DAYS)).isoformat(),))
    lid = secrets.token_hex(8)
    db.execute('INSERT INTO ln_loans(id,asset_id,kind,name,mgmt,place,qty,start,due,staff_id,who,purpose,at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
               (lid, d['id'], d['kind'], d['name'], d.get('mgmtNo', ''), faults._place(db, d), qty, first, last, ctx['uid'], ctx['name'], purpose, reminders.stamp()))
    db.commit()
    return handler.reply(200, {'id': lid, **listing(db, ctx)})


def give_back(handler, db, ctx, data):
    """Back in the storage room, or, before its first day, called off: then nothing was lent and no record stays."""
    r = db.execute('SELECT * FROM ln_loans WHERE id=?', (data.get('id') if isinstance(data.get('id'), str) else '',)).fetchone()
    own = bool(r) and bool(ctx['uid']) and r['staff_id'] == ctx['uid']
    if r and not own and not ctx['runs']:
        db.rollback()
        return handler.fail(403, '내가 빌린 기기만 돌려줄 수 있습니다.')
    if not r or r['returned']:
        db.rollback()
        return handler.fail(404, '이미 돌려주었거나 취소한 대여입니다.')
    now = today().isoformat()
    early = r['start'] > now
    if early:
        db.execute('DELETE FROM ln_loans WHERE id=?', (r['id'],))
    else:
        db.execute('UPDATE ln_loans SET returned=?, returned_by=? WHERE id=?', (now, ctx['name'], r['id']))
    db.execute('DELETE FROM rm_news WHERE staff_id=? AND tag=? AND acked=0', (r['staff_id'], _tag(r)))      # nothing left to remind of
    if not own:
        reminders.notify(db, r['staff_id'], _tag(r) + ':end', '기기 대여가 취소되었습니다' if early else '빌린 기기를 돌려받았습니다', f'{_what(r)}\n{ctx["name"]} 처리')
    db.commit()
    return handler.reply(200, {'cancelled': early, **listing(db, ctx)})


# ------------------------------------------------------------------ notices
def _tag(r):
    return f'loan:{r["id"]}'


def _what(r):
    return f'{r["name"]} {r["qty"]}대\n{swaps.fmt(r["start"])}부터 {swaps.fmt(r["due"])}까지'


def remind(db, uid):
    """Called whenever this teacher's notices are read: what is due today or late, each once a day. The caller commits."""
    now = today().isoformat()
    due = db.execute("SELECT * FROM ln_loans WHERE staff_id=? AND returned='' AND due<=? AND told<? AND (due<? OR start<due OR ?)",
                     (uid, now, now, now, reminders.local_now().hour >= ONE_DAY_HOUR)).fetchall()
    if not due or off(db):
        return
    for r in due:
        # The web and the tray may ask at the same moment: only one of them changes the row.
        if db.execute("UPDATE ln_loans SET told=? WHERE id=? AND told<? AND returned=''", (now, r['id'], now)).rowcount:
            days = (date.fromisoformat(now) - date.fromisoformat(r['due'])).days
            reminders.notify(db, uid, _tag(r), f'빌린 기기를 돌려주세요({days}일 지남)' if days else '오늘은 빌린 기기를 돌려주는 날입니다',
                             _what(r) + '\n돌려준 뒤 홈의 「빌린 기기」에서 [돌려줌]을 눌러 주세요.')


def release(db, sid, kept):
    """staff.release: what the leaver had not fetched yet is free again. What is still out stays for the person in charge, under the name alone."""
    db.execute("DELETE FROM ln_loans WHERE staff_id=? AND returned='' AND start>?", (sid, today().isoformat()))
    db.execute('UPDATE ln_loans SET staff_id=? WHERE staff_id=?', (kept, sid))


def outstanding(db):
    """{staff_id: ['노트북 2대', ...]}: what people have taken and not brought back, for the list of who left."""
    out = {}
    for r in db.execute("SELECT staff_id, name, qty FROM ln_loans WHERE returned='' AND start<=? ORDER BY due", (today().isoformat(),)):
        out.setdefault(r['staff_id'], []).append(f"{r['name']} {r['qty']}대")
    return out
