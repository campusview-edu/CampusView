"""특별실 예약: a teacher takes an empty period of a room.

A period is free when no lesson of the confirmed timetable (with the approved swaps of that date) is in that room and
nobody has booked it. One room, date and period holds one booking: the database itself refuses a second one, so two
people pressing at the same moment cannot both get it. When a timetable change later puts a lesson into a booked period,
the booking stays and its owner is told once: which of the two moves is for people to settle.

After the last period come the school's own 방과 후 slots (their numbers start at 101, so they never meet a period), and
Saturdays and vacations can be booked too. Vacations and holidays come from the 학사일정: no lessons are held on them.

Which rooms take bookings, how far ahead, how many periods a week, and whether the teacher in charge of the room must
agree are settings. Standard library only, no network.
"""
import json
import re
import secrets
from datetime import date, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

KEY = 'roomBooking'
AUTO_KINDS = ('특별실', '체육·강당')      # rooms that take bookings until the school chooses for itself
MAX_AHEAD = 200
MAX_PURPOSE = 60
KEEP_DAYS = 400
AFTER, MAX_AFTER = 101, 8              # 방과 후 slot numbers
_CTRL = re.compile(r'[\x00-\x1f\x7f]')

tt = staff = swaps = reminders = features = None
hours = None                             # set by server.py: how 학사일정 names are read
TODAY = None                             # tests pin the date


def bind(timetable_module, staff_module, swaps_module, reminders_module, features_module):
    global tt, staff, swaps, reminders, features
    tt, staff, swaps, reminders, features = timetable_module, staff_module, swaps_module, reminders_module, features_module


def today():
    return TODAY or date.today()


def initialize(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS rb_bookings(id TEXT PRIMARY KEY, room_id TEXT NOT NULL, date TEXT NOT NULL, period INTEGER NOT NULL,
            staff_id TEXT NOT NULL, name TEXT NOT NULL, purpose TEXT NOT NULL, series TEXT NOT NULL, status TEXT NOT NULL,
            told INTEGER NOT NULL DEFAULT 0, at TEXT NOT NULL, UNIQUE(room_id, date, period));
        CREATE INDEX IF NOT EXISTS rb_bookings_staff ON rb_bookings(staff_id, date);
        CREATE INDEX IF NOT EXISTS rb_bookings_date ON rb_bookings(date);''')


# ------------------------------------------------------------------ settings
def settings(db):
    out = {'rooms': None, 'ahead': 60, 'weekly': 0, 'approval': 'off', 'saturday': True, 'vacation': True, 'holiday': False,
           'after': [{'id': AFTER, 'name': '방과 후 1', 'time': ''}, {'id': AFTER + 1, 'name': '방과 후 2', 'time': ''}]}
    row = db.execute('SELECT value FROM settings WHERE key=?', (KEY,)).fetchone()
    if row:
        out.update({k: v for k, v in json.loads(row['value']).items() if k in out})
    return out


def clean_settings(db, data, current):
    if not isinstance(data, dict) or not data or set(data) - set(current):
        raise ValueError('예약 설정 형식이 올바르지 않습니다.')
    out = {**current, **data}
    known = {r['id'] for r in staff.records(db, 'room')}
    if out['rooms'] is not None:
        if not isinstance(out['rooms'], list) or not all(isinstance(r, str) for r in out['rooms']):
            raise ValueError('예약을 받을 교실을 다시 고르세요.')
        out['rooms'] = sorted(set(out['rooms']) & known)
    for k, low, high, what in (('ahead', 1, MAX_AHEAD, '며칠 앞까지'), ('weekly', 0, 50, '한 주에 몇 번')):
        if isinstance(out[k], bool) or not isinstance(out[k], int) or not low <= out[k] <= high:
            raise ValueError(f'「{what}」는 {low}부터 {high} 사이의 숫자로 적으세요.')
    if out['approval'] not in ('off', 'manager'):
        raise ValueError('예약 확인 방법을 고르세요.')
    if any(not isinstance(out[k], bool) for k in ('saturday', 'vacation', 'holiday')):
        raise ValueError('토요일·방학·공휴일 예약을 다시 고르세요.')
    out['after'] = clean_after(db, out['after'], current['after'])
    return out


def clean_after(db, given, before):
    if not isinstance(given, list) or len(given) > MAX_AFTER:
        raise ValueError(f'방과 후 시간은 {MAX_AFTER}개까지 둘 수 있습니다.')
    known, out = {a['id'] for a in before}, []
    # A number that was ever used is not given to a new slot: old bookings keep pointing at it.
    fresh = max([AFTER - 1, *known, db.execute('SELECT COALESCE(MAX(period),0) FROM rb_bookings').fetchone()[0]]) + 1
    for a in given:
        if not isinstance(a, dict):
            raise ValueError('방과 후 시간 형식이 올바르지 않습니다.')
        name, time = (_CTRL.sub(' ', a[k]).strip() if isinstance(a.get(k), str) else '' for k in ('name', 'time'))
        if not name or len(name) > 12:
            raise ValueError('방과 후 시간의 이름은 12자 안으로 적어 주세요.')
        if time and not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', time):
            raise ValueError('방과 후 시작 시각은 17:30처럼 적어 주세요.')
        if a.get('id') in known and a['id'] not in [x['id'] for x in out]:
            out.append({'id': a['id'], 'name': name, 'time': time})
        else:
            out.append({'id': fresh, 'name': name, 'time': time})
            fresh += 1
    if len({a['name'] for a in out}) != len(out):
        raise ValueError('방과 후 시간의 이름이 겹칩니다.')
    for a in before:
        if a['id'] not in [x['id'] for x in out] and db.execute('SELECT 1 FROM rb_bookings WHERE period=? AND date>=?', (a['id'], today().isoformat())).fetchone():
            raise ValueError(f'「{a["name"]}」에 앞으로 쓸 예약이 있어 지울 수 없습니다. 예약을 먼저 취소하세요.')
    return out


def period_name(s, p):
    return f'{p}교시' if p < AFTER else next((a['name'] for a in s['after'] if a['id'] == p), '방과 후')


def rooms(db, s):
    """{room id: record} of the rooms that take bookings, in the order of the room list."""
    return {r['id']: r for r in staff.records(db, 'room')
            if (r['id'] in s['rooms'] if s['rooms'] is not None else r.get('kind') in AUTO_KINDS)}


# ------------------------------------------------------------------ who, and what is taken
def context(handler, db):
    tier, label, me, _ = tt.roles(handler, db)
    me = me or staff.current(handler, db)          # an administrator signed in as a teacher too books in their own name
    out = {'tier': tier, 'admin': tier == 'admin', 'uid': '', 'name': '관리자' if tier == 'admin' else '', 'me': me}
    if me:
        out.update(uid=me['id'], name=json.loads(me['payload'])['name'])
    return out


def _runs(ctx, room):
    """The administrator, and the teacher in charge of the room."""
    return ctx['admin'] or bool(ctx['uid']) and (room or {}).get('managerId') == ctx['uid']


def off_days(db, dates):
    """{date: ('vacation' | 'holiday', title)} from the 학사일정. A day that concerns only some grades is a school day here."""
    out, dates = {}, sorted(set(dates))
    for e in staff.records(db, 'event') if dates else ():
        kind = {'방학': 'vacation', '공휴일': 'holiday', '휴업일': 'holiday'}.get(e.get('category'))
        if not kind or hours.CEREMONY.search(e.get('title') or '') or hours.GRADES_IN_NOTE.search(e.get('note') or ''):
            continue
        first = e.get('start') or ''
        for iso in dates:
            if first and first <= iso <= max(first, e.get('end') or first) and out.get(iso, ('',))[0] != 'holiday':
                out[iso] = (kind, e.get('title') or e['category'])
    return out


def closed(s, off, iso):
    """Why this day takes no bookings, or ''."""
    day = date.fromisoformat(iso).weekday()
    if day == 6:
        return '일요일'
    if day == 5 and not s['saturday']:
        return '토요일'
    kind, title = off.get(iso, ('', ''))
    return title if kind and not s[kind] else ''


def lessons(db, dates):
    """{(room id, date, period): [lesson]} with the approved swaps in place."""
    off = off_days(db, dates)
    dates = [iso for iso in dates if iso not in off]
    room_of = tt.rooms_for(db, tt.settings(db))[1]
    plan, out = swaps.build_plan(db)[0], {}
    for iso in sorted(set(dates)):
        for x in plan.day(iso):
            rid = room_of(x)
            if rid:
                out.setdefault((rid, iso, x['period']), []).append(x)
    return out


def periods_on(db, iso):
    s, day = tt.settings_on(db, iso), date.fromisoformat(iso).weekday()
    if day >= s['days']:             # Saturday: the longest weekday, so that any hour of it can be named
        return max(tt.periods_for(s, 0, d) for d in range(s['days']))
    held = [x['period'] for x in swaps.base(db, iso)[1].get(day, [])]
    return max([tt.periods_for(s, 0, day)] + held)


def describe(b, ctx, room, s, taken=()):
    return {'label': period_name(s, b['period']), 'id': b['id'], 'room': b['room_id'], 'roomName': (room or {}).get('name', ''), 'date': b['date'], 'period': b['period'], 'name': b['name'],
            'purpose': b['purpose'], 'series': bool(b['series']), 'waiting': b['status'] == 'wait', 'clash': bool(taken),
            'mine': b['staff_id'] == ctx['uid'] and (bool(ctx['uid']) or ctx['admin']), 'runs': _runs(ctx, room)}


def _day(v):
    try:
        if not isinstance(v, str) or len(v) != 10:
            raise ValueError
        return date.fromisoformat(v).isoformat()
    except ValueError:
        raise ValueError('날짜를 고르세요.') from None


def refresh(db, dates=None):
    """After the timetable changed: tell the owners of bookings that a lesson now sits on. Each clash is told once."""
    now = today().isoformat()
    found = [b for b in db.execute('SELECT * FROM rb_bookings WHERE date>=?', (now,)).fetchall() if dates is None or b['date'] in dates]
    if not found:
        return
    taken, names = lessons(db, [b['date'] for b in found]), {r['id']: r.get('name', '') for r in staff.records(db, 'room')}
    lines, s = {}, settings(db)
    for b in found:
        hit = taken.get((b['room_id'], b['date'], b['period']))
        if bool(hit) == bool(b['told']):
            continue
        db.execute('UPDATE rb_bookings SET told=? WHERE id=?', (1 if hit else 0, b['id']))
        if hit and b['staff_id']:
            lines.setdefault(b['staff_id'], []).append((b['date'], f'{swaps.fmt(b["date"])} {period_name(s, b["period"])} {names.get(b["room_id"], "")}: {hit[0]["cls"]} {hit[0]["subject"]} 수업이 들어왔습니다'))
    for uid, mine in lines.items():
        more = f'\n외 {len(mine) - 6}건' if len(mine) > 6 else ''
        reminders.notify(db, uid, 'room:clash', '예약한 교실에 수업이 생겼습니다', '\n'.join(t for _, t in mine[:6]) + more + '\n예약은 그대로 있습니다. 다른 교실로 옮기거나 수업하는 선생님과 정해 주세요.', max(d for d, _ in mine))


# ------------------------------------------------------------------ reads
def get(handler, db, path):
    ctx = context(handler, db)
    if ctx['tier'] == 'public':
        return handler.fail(401, '교직원 로그인을 하면 교실을 예약할 수 있습니다.')
    if features.load(db)['booking'] == 'off':
        return handler.fail(404, '우리 학교는 특별실 예약을 쓰지 않습니다.')
    s, now = settings(db), today()
    open_rooms, all_rooms = rooms(db, s), {r['id']: r for r in staff.records(db, 'room')}
    if path == '/api/bookings/board':
        q = parse_qs(urlsplit(handler.path).query)
        try:
            iso = _day(q.get('date', [''])[0])
        except ValueError as e:
            return handler.fail(400, str(e))
        one, count, taken = q.get('room', [''])[0], periods_on(db, iso), lessons(db, [iso])
        off, times = off_days(db, [iso]), tt.settings_on(db, iso)['times']
        why = closed(s, off, iso)
        slots = [(p, f'{p}교시', times[p - 1] if p <= len(times) else '') for p in range(1, count + 1)] + [(a['id'], a['name'], a['time']) for a in s['after']]
        booked = {(b['room_id'], b['period']): b for b in db.execute('SELECT * FROM rb_bookings WHERE date=?', (iso,))}
        wanted = {one: all_rooms[one]} if one in all_rooms else {} if one else open_rooms
        # A room taken off the list keeps showing what was booked before.
        out = []
        for rid, r in wanted.items():
            cells = []
            for p, label, clock in slots:
                hit, b = taken.get((rid, iso, p), []), booked.get((rid, p))
                cells.append({'p': p, 'label': label, 'time': clock, 'lessons': [{'c': x['cls'], 's': x['subject'] or x['block'], 't': x['teacher'], 'swp': bool(x.get('changed'))} for x in hit],
                              'booking': describe(b, ctx, r, s, hit) if b else None})
            out.append({'id': rid, 'name': r.get('name', ''), 'place': ' '.join(filter(None, (r.get('building'), r.get('floor')))), 'open': rid in open_rooms, 'cells': cells})
        return handler.reply(200, {'date': iso, 'closed': why, 'off': off.get(iso, ('', ''))[1], 'rooms': out, 'approval': s['approval'],
                                   'last': (now + timedelta(days=s['ahead'])).isoformat(), 'canBook': not why and now.isoformat() <= iso <= (now + timedelta(days=s['ahead'])).isoformat()})
    if path == '/api/bookings/mine':
        rows = db.execute('SELECT * FROM rb_bookings WHERE date>=? ORDER BY date, period', (now.isoformat(),)).fetchall()
        rows = [b for b in rows if b['room_id'] in all_rooms]
        mine = [b for b in rows if b['staff_id'] == ctx['uid']] if ctx['uid'] else []
        taken = lessons(db, [b['date'] for b in mine])
        ask = [b for b in rows if b['status'] == 'wait' and _runs(ctx, all_rooms[b['room_id']])]
        show = lambda b: describe(b, ctx, all_rooms[b['room_id']], s, taken.get((b['room_id'], b['date'], b['period']), ()))
        return handler.reply(200, {'mine': [show(b) for b in mine[:60]], 'waiting': [show(b) for b in ask[:60]], 'rooms': len(open_rooms)})
    if path == '/api/bookings/settings':
        if not ctx['admin']:
            return handler.fail(403, '예약 설정은 관리자만 볼 수 있습니다.')
        return handler.reply(200, {'settings': s, 'rooms': [{'id': r['id'], 'name': r.get('name', ''), 'kind': r.get('kind', ''), 'on': r['id'] in open_rooms, 'manager': bool(r.get('managerId'))} for r in all_rooms.values()]})
    return handler.fail(404, '페이지를 찾을 수 없습니다.')


# ------------------------------------------------------------------ writes
def mutate(handler, db, path, data):
    ctx = context(handler, db)
    if ctx['tier'] == 'public':
        return handler.fail(401, '교직원 로그인이 필요합니다.')
    if not swaps._csrf(handler, db, ctx):
        return handler.fail(403, '요청 인증을 확인할 수 없습니다. 다시 로그인하세요.')
    if features.load(db)['booking'] == 'off':
        return handler.fail(404, '우리 학교는 특별실 예약을 쓰지 않습니다.')
    try:
        if path == '/api/bookings/settings':
            if not ctx['admin']:
                return handler.fail(403, '예약 설정은 관리자만 바꿀 수 있습니다.')
            clean = clean_settings(db, data.get('settings'), settings(db))
            db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (KEY, json.dumps(clean)))
            db.commit()
            return handler.reply(200, {'settings': clean})
        if path == '/api/bookings/book':
            db.execute('BEGIN IMMEDIATE')
            return book(handler, db, ctx, data)
        if path in ('/api/bookings/cancel', '/api/bookings/accept'):
            return settle(handler, db, ctx, path.rsplit('/', 1)[1], data)
    except ValueError as e:
        db.rollback()
        return handler.fail(400, str(e))
    return handler.fail(404, '페이지를 찾을 수 없습니다.')


def book(handler, db, ctx, data):
    s = settings(db)
    room = rooms(db, s).get(data.get('room') if isinstance(data.get('room'), str) else '')
    if not room:
        raise ValueError('예약을 받지 않는 교실입니다.')
    first, wanted = _day(data.get('date')), data.get('periods')
    if not isinstance(wanted, list) or not wanted or len(wanted) > 20 or not all(isinstance(p, int) and not isinstance(p, bool) and p > 0 for p in wanted):
        raise ValueError('교시를 고르세요.')
    purpose = _CTRL.sub(' ', data['purpose']).strip() if isinstance(data.get('purpose'), str) else ''
    if not purpose or len(purpose) > MAX_PURPOSE:
        raise ValueError(f'어디에 쓰는지 {MAX_PURPOSE}자 안으로 적어 주세요.')
    until = _day(data['until']) if data.get('until') else first
    now, last = today().isoformat(), (today() + timedelta(days=s['ahead'])).isoformat()
    if first < now:
        raise ValueError('지난 날짜는 예약할 수 없습니다.')
    if first > last or until > last:
        raise ValueError(f'{swaps.fmt(last)}까지만 예약할 수 있습니다.')
    if until < first:
        raise ValueError('반복이 끝나는 날은 첫 날보다 뒤여야 합니다.')
    d0 = date.fromisoformat(first)
    dates = [(d0 + timedelta(days=7 * k)).isoformat() for k in range((date.fromisoformat(until) - d0).days // 7 + 1)]
    after, off = {a['id'] for a in s['after']}, off_days(db, dates)
    if any(p not in after and p > periods_on(db, first) for p in wanted):
        raise ValueError(f'{swaps.fmt(first)}에는 그 교시가 없습니다.')
    if closed(s, off, first):
        raise ValueError(f'{swaps.fmt(first)}은 예약을 받지 않는 날입니다({closed(s, off, first)}).')
    taken, series = lessons(db, dates), secrets.token_hex(6) if len(dates) > 1 else ''
    # A room nobody is in charge of has nobody to ask, so its bookings stand at once.
    status = 'wait' if s['approval'] == 'manager' and room.get('managerId') and not _runs(ctx, room) else 'ok'
    done, skipped = [], []
    for iso in dates:
        monday = date.fromisoformat(iso) - timedelta(days=date.fromisoformat(iso).weekday())
        shut = closed(s, off, iso)
        if shut:
            skipped.append({'date': iso, 'period': 0, 'text': f'{swaps.fmt(iso)}: 예약을 받지 않는 날({shut})'})
            continue
        for p in sorted(set(wanted)):
            hit = taken.get((room['id'], iso, p))
            why = f'{hit[0]["cls"]} {hit[0]["subject"] or hit[0]["block"]} 수업'.strip() if hit else ''
            if not why and s['weekly'] and ctx['uid'] and not _runs(ctx, room) and db.execute(
                    'SELECT COUNT(*) FROM rb_bookings WHERE staff_id=? AND date BETWEEN ? AND ?',
                    (ctx['uid'], monday.isoformat(), (monday + timedelta(days=6)).isoformat())).fetchone()[0] >= s['weekly']:
                why = f'한 주에 {s["weekly"]}번까지'
            if not why:
                bid = secrets.token_hex(8)
                if db.execute('INSERT OR IGNORE INTO rb_bookings(id,room_id,date,period,staff_id,name,purpose,series,status,at) VALUES(?,?,?,?,?,?,?,?,?,?)',
                              (bid, room['id'], iso, p, ctx['uid'], ctx['name'], purpose, series, status, datetime.now().isoformat(timespec='seconds'))).rowcount:
                    done.append({'id': bid, 'date': iso, 'period': p})
                    continue
                other = db.execute('SELECT name FROM rb_bookings WHERE room_id=? AND date=? AND period=?', (room['id'], iso, p)).fetchone()
                why = f'{other["name"]} 예약'
            skipped.append({'date': iso, 'period': p, 'text': f'{swaps.fmt(iso)} {period_name(s, p)}: {why}'})
    if not done:
        db.rollback()
        return handler.fail(409, '예약하지 못했습니다. ' + ', '.join(x['text'] for x in skipped[:3]))
    db.execute('DELETE FROM rb_bookings WHERE date<?', ((today() - timedelta(days=KEEP_DAYS)).isoformat(),))
    if status == 'wait':
        reminders.notify(db, room['managerId'], f'room:ask:{done[0]["id"]}', '교실 예약을 확인해 주세요',
                         f'{room["name"]} · {ctx["name"]} 선생님\n{swaps.fmt(done[0]["date"])} {period_name(s, done[0]["period"])}' + (f' 외 {len(done) - 1}건' if len(done) > 1 else '') + f'\n{purpose}', done[-1]['date'])
    db.commit()
    return handler.reply(200, {'booked': done, 'skipped': skipped, 'waiting': status == 'wait'})


def settle(handler, db, ctx, action, data):
    b = db.execute('SELECT * FROM rb_bookings WHERE id=?', (data.get('id') if isinstance(data.get('id'), str) else '',)).fetchone()
    if not b:
        return handler.fail(404, '이미 취소된 예약입니다.')
    room = next((r for r in staff.records(db, 'room') if r['id'] == b['room_id']), None)
    own = bool(ctx['uid']) and b['staff_id'] == ctx['uid']
    if not _runs(ctx, room) and not (own and action == 'cancel'):
        return handler.fail(403, '내 예약이나 내가 맡은 교실의 예약만 바꿀 수 있습니다.')
    if b['date'] < today().isoformat():
        raise ValueError('지난 예약은 바꿀 수 없습니다.')
    rows = [b]
    if data.get('series') is True and b['series']:
        rows = db.execute('SELECT * FROM rb_bookings WHERE series=? AND date>=? ORDER BY date, period', (b['series'], b['date'])).fetchall()
    if action == 'accept':
        rows = [r for r in rows if r['status'] == 'wait']
        db.executemany("UPDATE rb_bookings SET status='ok' WHERE id=?", [(r['id'],) for r in rows])
    else:
        db.executemany('DELETE FROM rb_bookings WHERE id=?', [(r['id'],) for r in rows])
    if rows and b['staff_id'] and not own:
        reminders.notify(db, b['staff_id'], f'room:{b["id"]}', '교실 예약이 확인되었습니다' if action == 'accept' else '교실 예약이 취소되었습니다',
                         f'{(room or {}).get("name", "")} {swaps.fmt(b["date"])} {period_name(settings(db), b["period"])}' + (f' 외 {len(rows) - 1}건' if len(rows) > 1 else '') + f'\n{b["purpose"]}', rows[-1]['date'])
    db.commit()
    return handler.reply(200, {'count': len(rows)})
