"""당번표: 급식 지도, 교문 지도, 자습 감독, 주번처럼 돌아가며 맡는 일을 고르게 나눕니다. 선생님만 씁니다(학생 자료 없음).

Any signed-in teacher may make a table; the maker and the administrator run it. While it is a draft only they see it. Once it
is open everybody signed in sees it, and every later change counts at once and is told to the people it touches.

  turn      what is handed out: one day, or one week (주번). Written as its date; a week as its Monday
  seat      one place for one person in one turn: (turn, spot id, n)
  days      the chosen weekdays between two dates, without 방학·공휴일·휴업일 of the 학사일정, and settled by hand day by day.
            They are worked out on each read: a holiday entered later takes its duty away by itself
  must      nobody twice in one turn, nobody on a day they are off, nobody who teaches in a period the duty needs, nobody who
            has another open duty at the same hour
  should    the same number of turns for everyone (what an earlier table gave can be carried over), and some days in between
  too few   a seat nobody may take stays empty and is counted. It is never filled against a must

fill() is exact about the numbers: it stops only when no chain of hand-overs can bring the highest and the lowest closer.
Teachers trade duties between themselves: one asks, the other accepts, and the table changes. The maker is told, not asked.

Standard library only, no network.
"""
import hashlib
import json
import random
import re
import secrets
from datetime import date, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

TODAY = None                             # tests pin the date
MAX_TABLES, MAX_SPAN, MAX_TURNS, MAX_SPOTS, MAX_NEED, MAX_SEATS, MAX_OFF, MAX_GAP = 100, 400, 260, 8, 10, 1500, 500, 14
OLD_DAYS = 400                           # a table that ended this long ago is deleted when a new one is made
WEEKDAYS = '월화수목금토일'
XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
HHMM = re.compile(r'(?:[01]\d|2[0-3]):[0-5]\d')
SHORT = re.compile(r'[0-9A-Za-z_-]{1,24}')
_CTRL = re.compile(r'[\x00-\x1f\x7f]')

tt = staff = swaps = bookings = reminders = features = devices = proctor = None


class Conflict(Exception):
    """409: somebody else changed it, or what is there now does not allow it."""


class Missing(Exception):
    """404"""


def bind(timetable_module, staff_module, swaps_module, bookings_module, reminders_module, features_module, devices_module, proctor_module):
    global tt, staff, swaps, bookings, reminders, features, devices, proctor
    tt, staff, swaps, bookings, reminders, features, devices, proctor = \
        timetable_module, staff_module, swaps_module, bookings_module, reminders_module, features_module, devices_module, proctor_module


def today():
    return TODAY or date.today()


def initialize(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS du_tables(id TEXT PRIMARY KEY, owner TEXT NOT NULL, owner_name TEXT NOT NULL, name TEXT NOT NULL,
            plan TEXT NOT NULL, open INTEGER NOT NULL DEFAULT 0, rev INTEGER NOT NULL DEFAULT 1, at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS du_seats(table_id TEXT NOT NULL, turn TEXT NOT NULL, spot TEXT NOT NULL, n INTEGER NOT NULL,
            staff_id TEXT NOT NULL, name TEXT NOT NULL, PRIMARY KEY(table_id, turn, spot, n), UNIQUE(table_id, turn, staff_id));
        CREATE INDEX IF NOT EXISTS du_seats_staff ON du_seats(staff_id, turn);
        CREATE TABLE IF NOT EXISTS du_asks(id TEXT PRIMARY KEY, table_id TEXT NOT NULL, turn TEXT NOT NULL, from_id TEXT NOT NULL,
            to_id TEXT NOT NULL, back TEXT NOT NULL DEFAULT '', at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS du_acks(staff_id TEXT NOT NULL, key TEXT NOT NULL, day TEXT NOT NULL, PRIMARY KEY(staff_id, key));''')


def release(db, sid, kept):
    """staff.release: past duties keep the name, coming ones become empty seats, and the tables they made are the administrator's."""
    now = today()
    db.execute('DELETE FROM du_seats WHERE staff_id=? AND turn>=?', (sid, now.isoformat()))
    db.execute('UPDATE du_seats SET staff_id=? WHERE staff_id=?', (kept, sid))
    db.execute('UPDATE du_tables SET owner=? WHERE owner=?', (kept, sid))
    db.execute('DELETE FROM du_asks WHERE from_id=? OR to_id=?', (sid, sid))
    db.execute('DELETE FROM du_acks WHERE staff_id=?', (sid,))
    for r in db.execute('SELECT id, plan FROM du_tables').fetchall():
        plan = json.loads(r['plan'])
        clean = {**plan, 'who': [p for p in plan['who'] if p != sid], 'off': [o for o in plan['off'] if o['who'] != sid],
                 'carry': {k: v for k, v in plan['carry'].items() if k != sid}}
        if clean != plan:
            db.execute('UPDATE du_tables SET plan=?, rev=rev+1 WHERE id=?', (_dump(clean), r['id']))


def _dump(v):
    return json.dumps(v, ensure_ascii=False, separators=(',', ':'))


# ------------------------------------------------------------------ the plan
def _text(v, limit, what):
    v = _CTRL.sub(' ', v).strip() if isinstance(v, str) else ''
    if not v or len(v) > limit:
        raise ValueError(f'{what}: {limit}자 안으로 적어 주세요.')
    return v


def _int(v, low, high, what):
    if isinstance(v, bool) or not isinstance(v, int) or not low <= v <= high:
        raise ValueError(f'{what}: {low}부터 {high} 사이의 숫자로 적어 주세요.')
    return v


def _day(v, what='날짜'):
    try:
        if not isinstance(v, str) or len(v) != 10:
            raise ValueError
        return date.fromisoformat(v).isoformat()
    except ValueError:
        raise ValueError(f'{what}: 날짜를 골라 주세요.') from None


def _numbers(v, low, high, what):
    if not isinstance(v, list) or any(isinstance(x, bool) or not isinstance(x, int) or not low <= x <= high for x in v):
        raise ValueError(f'{what}: 다시 골라 주세요.')
    return sorted(set(v))


def clean_plan(given, known, carry):
    if not isinstance(given, dict):
        raise ValueError('당번표 형식이 올바르지 않습니다.')
    first, last = _day(given.get('from'), '첫날'), _day(given.get('to'), '마지막 날')
    if last < first:
        raise ValueError('마지막 날은 첫날보다 뒤여야 합니다.')
    if (date.fromisoformat(last) - date.fromisoformat(first)).days >= MAX_SPAN:
        raise ValueError('당번표 하나는 1년까지 만들 수 있습니다.')
    weekdays = _numbers(given.get('weekdays'), 0, 6, '요일')
    if not weekdays:
        raise ValueError('당번이 있는 요일을 고르세요.')
    if given.get('unit') not in ('day', 'week'):
        raise ValueError('하루씩 맡을지 한 주씩 맡을지 고르세요.')
    spots = given.get('spots')
    if not isinstance(spots, list) or not 1 <= len(spots) <= MAX_SPOTS:
        raise ValueError(f'맡을 곳은 1곳부터 {MAX_SPOTS}곳까지 둘 수 있습니다.')
    clean, used = [], set()
    for s in spots:
        if not isinstance(s, dict):
            raise ValueError('맡을 곳 형식이 올바르지 않습니다.')
        sid = s.get('id') if isinstance(s.get('id'), str) and SHORT.fullmatch(s['id']) and s['id'] not in used else secrets.token_hex(4)
        used.add(sid)
        clean.append({'id': sid, 'name': _text(s.get('name'), 20, '맡을 곳'), 'need': _int(s.get('need'), 1, MAX_NEED, '인원')})
    if len({s['name'] for s in clean}) != len(clean):
        raise ValueError('맡을 곳의 이름이 겹칩니다.')
    start, end = given.get('start') or '', given.get('end') or ''
    if any(t and not (isinstance(t, str) and HHMM.fullmatch(t)) for t in (start, end)) or bool(start) != bool(end) or start and end <= start:
        raise ValueError('시각은 12:20처럼 시작과 끝을 함께 적고, 끝을 시작보다 뒤로 두세요.')
    who = given.get('who')
    if not isinstance(who, list) or any(not isinstance(p, str) for p in who):
        raise ValueError('당번을 맡을 선생님을 다시 고르세요.')
    off = given.get('off', [])
    if not isinstance(off, list) or len(off) > MAX_OFF:
        raise ValueError(f'못 하는 때는 {MAX_OFF}개까지 적을 수 있습니다.')
    away = []
    for o in off:
        if not isinstance(o, dict) or not isinstance(o.get('who'), str):
            raise ValueError('못 하는 때 형식이 올바르지 않습니다.')
        if o['who'] not in known:
            continue
        if 'weekday' in o:
            x = {'who': o['who'], 'weekday': _int(o['weekday'], 0, 6, '요일')}
        else:
            x = {'who': o['who'], 'from': _day(o.get('from')), 'to': _day(o.get('to') or o.get('from'))}
            if x['to'] < x['from']:
                raise ValueError('못 하는 기간의 끝은 시작보다 뒤여야 합니다.')
        if x not in away:
            away.append(x)
    byhand = given.get('days', {})
    if not isinstance(byhand, dict) or len(byhand) > MAX_SPAN or any(not isinstance(v, bool) for v in byhand.values()):
        raise ValueError('날짜 형식이 올바르지 않습니다.')
    if not isinstance(given.get('remind', True), bool):
        raise ValueError('알림을 다시 고르세요.')
    return {'from': first, 'to': last, 'weekdays': weekdays, 'unit': given['unit'], 'spots': clean, 'start': start, 'end': end,
            'periods': _numbers(given.get('periods', []), 1, 12, '교시'), 'gap': _int(given.get('gap', 1), 0, MAX_GAP, '사이에 둘 날'),
            'who': [p for p in dict.fromkeys(who) if p in known], 'off': away, 'remind': given.get('remind', True), 'carry': carry,
            'days': {d: v for d, v in sorted((_day(k), v) for k, v in byhand.items()) if first <= d <= last}}


def monday(iso):
    d = date.fromisoformat(iso)
    return (d - timedelta(days=d.weekday())).isoformat()


def calendar(db, plan):
    """({turn: [dates]}, [{date, why}] of the chosen weekdays that fall out)."""
    first, last = date.fromisoformat(plan['from']), date.fromisoformat(plan['to'])
    every = [(first + timedelta(days=k)).isoformat() for k in range((last - first).days + 1)]
    usual = {d for d in every if date.fromisoformat(d).weekday() in plan['weekdays']}
    off, turns, out = bookings.off_days(db, usual), {}, []
    for d in every:
        on = plan['days'].get(d)
        if on is False and d in usual or on is None and d in off:
            out.append({'date': d, 'why': '직접 뺌' if on is False else off[d][1]})
        elif on or on is None and d in usual:
            turns.setdefault(d if plan['unit'] == 'day' else monday(d), []).append(d)
    return turns, out


def people_of(db):
    extra = {p['id']: p.get('position') or '' for p in tt._staff_list(db)}
    return {k: {**p, 'position': extra.get(k, '')} for k, p in proctor.people_of(db).items()}


# ------------------------------------------------------------------ who may sit where
class Board:
    """One table: its seats, who sits there, and why somebody may not."""

    def __init__(self, db, row, plan=None):
        self.id, self.plan = row['id'], plan or json.loads(row['plan'])
        self.turns, self.out = calendar(db, self.plan)
        self.people = people_of(db)
        self.spots = {s['id']: s for s in self.plan['spots']}
        self.seats = [(t, s['id'], n) for t in self.turns for s in self.plan['spots'] for n in range(s['need'])]
        if len(self.turns) > MAX_TURNS or len(self.seats) > MAX_SEATS:
            raise ValueError(f'한 표에는 {MAX_TURNS}번, {MAX_SEATS}자리까지 둘 수 있습니다. 기간을 나눠 주세요.')
        known = set(self.seats)
        self.at, self.names = {}, {}
        for r in db.execute('SELECT * FROM du_seats WHERE table_id=?', (row['id'],)):
            if (r['turn'], r['spot'], r['n']) in known:
                self.at[(r['turn'], r['spot'], r['n'])] = r['staff_id']
                self.names.setdefault(r['staff_id'], r['name'])
        self.pool = [p for p in self.plan['who'] if p in self.people]
        carry = self.plan['carry']
        mean = round(sum(carry.values()) / len(carry)) if carry else 0        # someone new does not have to catch up
        self.before = {p: carry.get(p, mean) for p in {*self.people, *self.at.values()}}
        self.weekday_off, self.away, self.teaching, self.busy = {}, {}, {}, {}
        for o in self.plan['off']:
            if 'weekday' in o:
                self.weekday_off.setdefault(o['who'], set()).add(o['weekday'])
            else:
                self.away.setdefault(o['who'], []).append((o['from'], o['to']))
        if self.plan['periods']:
            weeks = swaps.Weeks(db)                       # the timetable may change between two days of one table
            for d in {d for days in self.turns.values() for d in days}:
                for x in weeks.on(d).get(date.fromisoformat(d).weekday(), []):
                    if x['teacherId'] and x['period'] in self.plan['periods']:
                        self.teaching.setdefault((x['teacherId'], d), x['period'])
        for other in db.execute('SELECT * FROM du_tables WHERE open=1 AND id<>?', (row['id'],)).fetchall():
            theirs = json.loads(other['plan'])
            if self.plan['start'] and theirs['start'] and (theirs['end'] <= self.plan['start'] or theirs['start'] >= self.plan['end']) \
                    or theirs['to'] < self.plan['from'] or theirs['from'] > self.plan['to']:
                continue
            turns = calendar(db, theirs)[0]
            for r in db.execute('SELECT * FROM du_seats WHERE table_id=?', (other['id'],)):
                for d in turns.get(r['turn'], ()):
                    self.busy[(r['staff_id'], d)] = other['name']

    def label(self, who):
        return self.people[who]['label'] if who in self.people else self.names.get(who, '(명렬에 없음)')

    def locked(self, turn):
        """Already begun: a new draw leaves it as it was."""
        return self.turns[turn][0] < today().isoformat()

    def over(self, turn):
        return self.turns[turn][-1] < today().isoformat()

    def why_not(self, who, turn, without=()):
        """Why this person cannot take this turn, or ''. 'without': seats that are being given up in the same move."""
        if who not in self.people:
            return '교직원 명렬에 없음'
        for d in self.turns[turn]:
            wd = date.fromisoformat(d).weekday()
            if wd in self.weekday_off.get(who, ()):
                return f'{WEEKDAYS[wd]}요일은 못 함'
            if any(a <= d <= b for a, b in self.away.get(who, ())):
                return f'{swaps.fmt(d)} 못 함'
            if (who, d) in self.teaching:
                return f'{WEEKDAYS[wd]}요일 {self.teaching[(who, d)]}교시 수업'
            if (who, d) in self.busy:
                return f'{swaps.fmt(d)} {self.busy[(who, d)]}'
        if any(s[0] == turn and p == who and s not in without for s, p in self.at.items()):
            return '이날 이미 맡음' if self.plan['unit'] == 'day' else '이 주에 이미 맡음'
        return ''

    def counts(self):
        out = dict.fromkeys(self.pool, 0)
        for p in self.at.values():
            out[p] = out.get(p, 0) + 1
        return out

    def near(self, who, turn, held=None):
        """Days between this turn and the nearest other one of the same person."""
        d = date.fromisoformat(turn)
        return min((abs((date.fromisoformat(t) - d).days) for t in (held if held is not None else [s[0] for s, p in self.at.items() if p == who]) if t != turn), default=999)

    def close(self, who, turn, held=None):
        """The 'should': fewer days in between than asked. Two weeks running count as next to each other."""
        gap = self.near(who, turn, held)
        return self.plan['gap'] > 0 and gap <= (self.plan['gap'] if self.plan['unit'] == 'day' else 7 * self.plan['gap'])

    def soft(self, who, turn):
        return ['앞뒤 당번과 가까움'] if self.close(who, turn) else []


def fill(board, again, seed):
    """Fill the seats of turns that have not begun: all of them (again), or only the empty and the broken ones."""
    rnd = random.Random(seed)
    free = [s for s in board.seats if not board.locked(s[0])]
    for s in free:
        p = board.at.get(s)
        if p is not None and (again or board.why_not(p, s[0], (s,))):
            del board.at[s]
    empty = [s for s in free if s not in board.at]
    if not board.pool:
        raise ValueError('당번을 맡을 선생님이 없습니다. 「정하기」에서 선생님을 고르세요.')
    kept = set(board.at) if not again else {s for s in board.at if board.locked(s[0])}
    open_to = {t: [p for p in board.pool if not board.why_not(p, t)] for t in {s[0] for s in empty}}
    may = {t: set(ps) for t, ps in open_to.items()}
    total = {p: board.before[p] + n for p, n in board.counts().items() if p in board.before}
    held = {p: {s[0] for s, q in board.at.items() if q == p} for p in board.pool}
    weekday = {}
    for p in board.pool:
        for t in held[p]:
            k = (p, date.fromisoformat(t).weekday())
            weekday[k] = weekday.get(k, 0) + 1

    def cost(p, t):
        return (board.close(p, t, held[p]), weekday.get((p, date.fromisoformat(t).weekday()), 0), -min(board.near(p, t, held[p]), 60))

    def give(s, p):
        t, was = s[0], board.at.get(s)
        wd = date.fromisoformat(t).weekday()
        if was is not None:
            held[was].discard(t)
            total[was] -= 1
            weekday[(was, wd)] -= 1
        board.at[s] = p
        held[p].add(t)
        total[p] += 1
        weekday[(p, wd)] = weekday.get((p, wd), 0) + 1

    # The turn with the least choice first, then by date.
    for s in sorted(empty, key=lambda s: (len(may[s[0]]) - sum(x[0] == s[0] for x in empty), s)):
        found = [p for p in open_to[s[0]] if s[0] not in held[p]]
        if found:
            give(s, min(found, key=lambda p: (total[p], *cost(p, s[0]), rnd.random())))
    mine = {}                                   # the seats this run may move, by person
    for s in empty:
        if s in board.at and s not in kept:
            mine.setdefault(board.at[s], []).append(s)

    def move(s, p):
        mine[board.at[s]].remove(s)
        give(s, p)
        mine.setdefault(p, []).append(s)

    # Even numbers: hand a seat along a chain from somebody high to somebody two or more lower, until there is no such chain.
    stuck = set()
    while True:
        high = max((p for p in board.pool if p not in stuck and mine.get(p)), key=lambda p: total[p], default=None)
        if high is None:
            break
        came, queue, goal = {high: None}, [high], None
        while queue and goal is None:
            p = queue.pop(0)
            for s in mine.get(p, ()):
                for q in open_to[s[0]]:
                    if q in came or s[0] in held[q]:
                        continue
                    came[q] = (p, s)
                    if total[q] <= total[high] - 2:
                        goal = q
                        break
                    queue.append(q)
                if goal is not None:
                    break
        if goal is None:
            stuck.add(high)
            continue
        chain = []
        while came[goal]:
            p, s = came[goal]
            chain.append((s, goal))
            goal = p
        for s, q in chain:                      # nobody is on a chain twice, so each hand-over is still allowed
            move(s, q)
        stuck.clear()

    # Days in between: two people exchange turns when that leaves fewer close ones. Numbers stay as they are.
    seats = [s for xs in mine.values() for s in xs]
    for _ in range(4):
        changed = False
        for a in seats:
            p = board.at[a]
            if not board.close(p, a[0], held[p]):
                continue
            best = None
            for b in seats:
                q = board.at[b]
                if q == p or a[0] == b[0] or q not in may[a[0]] or p not in may[b[0]] or a[0] in held[q] or b[0] in held[p]:
                    continue
                hp, hq = held[p] - {a[0]} | {b[0]}, held[q] - {b[0]} | {a[0]}
                if board.close(p, b[0], hp) or board.close(q, a[0], hq):
                    continue
                score = (-min(board.near(p, b[0], hp), board.near(q, a[0], hq)), b)
                if best is None or score < best[0]:
                    best = (score, b, q)
            if best:
                b, q = best[1], best[2]
                held[p].discard(a[0])
                held[q].discard(b[0])
                held[p].add(b[0])
                held[q].add(a[0])
                board.at[a], board.at[b] = q, p
                changed = True
        if not changed:
            break
    return board


# ------------------------------------------------------------------ storing and telling
def _row(db, tid):
    row = db.execute('SELECT * FROM du_tables WHERE id=?', (tid if isinstance(tid, str) else '',)).fetchone()
    if not row:
        raise Missing('없는 당번표입니다. 지워졌을 수 있습니다.')
    return row


def _store(db, row, board, by='', plan=None, name=None):
    before = _by_person(db, row)
    db.execute('DELETE FROM du_seats WHERE table_id=?', (row['id'],))
    db.executemany('INSERT INTO du_seats VALUES(?,?,?,?,?,?)', [(row['id'], *s, p, board.label(p)) for s, p in board.at.items()])
    db.execute('UPDATE du_tables SET plan=?, name=?, rev=rev+1, at=? WHERE id=?', (_dump(plan or board.plan), name or row['name'], datetime.now().isoformat(timespec='seconds'), row['id']))
    now = _row(db, row['id'])
    return _tell(db, now, before, _by_person(db, now), by) if row['open'] else 0


def _by_person(db, row):
    """{staff id: [(first date, text)]} of the duties still to come."""
    plan, now, out = json.loads(row['plan']), today().isoformat(), {}
    turns, spots = calendar(db, plan)[0], {s['id']: s['name'] for s in plan['spots']}
    for r in db.execute('SELECT * FROM du_seats WHERE table_id=? ORDER BY turn', (row['id'],)):
        days = turns.get(r['turn'])
        if days and days[-1] >= now and r['spot'] in spots:
            out.setdefault(r['staff_id'], []).append((days[0], f'{span(days)} {spots[r["spot"]]}'))
    return out


def span(days):
    return swaps.fmt(days[0]) + (f'~{swaps.fmt(days[-1])}' if len(days) > 1 else '')


def _clock(plan):
    return f'{plan["start"]}~{plan["end"]}' if plan['start'] else ''


def _tell(db, row, old, new, by=''):
    """Each person whose duties differ gets their whole list; 'by' did it and is not told. Returns how many were told."""
    known, told = {p['id'] for p in tt._staff_list(db)}, 0
    for who in sorted(({*old, *new} & known) - {by}):
        was, now = old.get(who, []), new.get(who, [])
        if was == now:
            continue
        title = f'{row["name"]} ' + ('당번이 바뀌었습니다' if was and now else '당번을 맡았습니다' if now else '당번이 없어졌습니다')
        more = f'\n외 {len(now) - 8}번' if len(now) > 8 else ''
        reminders.notify(db, who, f'duties:{row["id"]}', title, ('\n'.join(t for _, t in now[:8]) + more if now else '이 당번표에서 앞으로 맡은 날이 없습니다.'),
                         max(d for d, _ in (*was, *now)))
        told += 1
    return told


# ------------------------------------------------------------------ reads
def context(handler, db):
    tier, _, me, _ = tt.roles(handler, db)
    me = me or staff.current(handler, db)
    return {'tier': tier, 'admin': tier == 'admin', 'uid': me['id'] if me else '', 'name': json.loads(me['payload'])['name'] if me else '관리자'}


def runs(ctx, row):
    return ctx['admin'] or bool(ctx['uid']) and row['owner'] == ctx['uid']


def view(db, ctx, row, **more):
    board, manage = Board(db, row), runs(ctx, row)
    plan, now = board.plan, today().isoformat()
    rows = []
    for t, days in board.turns.items():
        spots = []
        for s in plan['spots']:
            seats = []
            for n in range(s['need']):
                who = board.at.get((t, s['id'], n))
                bad = board.why_not(who, t, ((t, s['id'], n),)) if manage and who and days[-1] >= now else ''
                seats.append({'name': board.label(who) if who else '', 'mine': bool(ctx['uid']) and who == ctx['uid'],
                              **({'who': who or '', 'bad': bad, 'soft': board.soft(who, t) if who and not bad else []} if manage else {})})
            spots.append(seats)
        rows.append({'turn': t, 'days': days, 'text': span(days), 'past': days[-1] < now, 'spots': spots})
    counts, people = board.counts(), []
    for p in {**dict.fromkeys(board.pool), **dict.fromkeys(board.at.values())}:
        x = board.people.get(p, {})
        days = [span(board.turns[s[0]]) for s in sorted(board.at) if board.at[s] == p]
        people.append({'name': board.label(p), 'dept': x.get('dept', ''), 'count': counts.get(p, 0), 'days': days, 'mine': p == ctx['uid'],
                       **({'id': p, 'before': board.before.get(p, 0), 'in': p in board.pool} if manage else {})})
    people.sort(key=lambda x: x['name'])
    out = {'id': row['id'], 'name': row['name'], 'owner': row['owner_name'], 'open': bool(row['open']), 'rev': row['rev'], 'canManage': manage, 'signedIn': bool(ctx['uid']),
           'unit': plan['unit'], 'clock': _clock(plan), 'spots': plan['spots'], 'rows': rows, 'people': people, 'out': board.out,
           'gaps': len([s for s in board.seats if s not in board.at and not board.over(s[0])]), 'held': len(board.at), 'asks': asks(db, ctx, row['id'])}
    if manage:
        out.update(plan=plan, bad=sum(bool(s.get('bad')) for r in rows for x in r['spots'] for s in x), **_school(db))
    return {**out, **more}


def _school(db):
    s, later = tt.settings(db), tt.version(db, status='planned')
    return {'staff': [{'id': k, 'name': p['label'], 'dept': p['dept'], 'position': p['position'], 'homeroom': p['homeroom'], 'teaches': p['teaches']} for k, p in people_of(db).items()],
            'periods': max([tt.periods_for(x, 0, d) for x in (s, tt.with_hours(s, later)) for d in range(x['days'])] or [7])}


def table_list(db, ctx):
    out, now = [], today().isoformat()
    for r in db.execute('SELECT * FROM du_tables').fetchall():
        if not r['open'] and not runs(ctx, r):
            continue
        plan = json.loads(r['plan'])
        turns = calendar(db, plan)[0]
        seats = [x for x in db.execute('SELECT turn, staff_id FROM du_seats WHERE table_id=?', (r['id'],)) if x['turn'] in turns]
        mine = sorted(x['turn'] for x in seats if ctx['uid'] and x['staff_id'] == ctx['uid'] and turns[x['turn']][-1] >= now)
        out.append({'id': r['id'], 'name': r['name'], 'owner': r['owner_name'], 'open': bool(r['open']), 'canManage': runs(ctx, r), 'from': plan['from'], 'to': plan['to'],
                    'past': plan['to'] < now, 'clock': _clock(plan), 'held': len(seats), 'mine': len(mine), 'next': span(turns[mine[0]]) if mine else ''})
    return sorted(out, key=lambda x: (x['past'], x['from'] if not x['past'] else '', x['name']))


def coming(db, uid, until=None):
    """My duties of the open tables that are not over, soonest first."""
    if not uid:
        return []
    now, out, seen = today().isoformat(), [], {}
    for r in db.execute('SELECT s.turn, s.spot, t.* FROM du_seats s JOIN du_tables t ON t.id=s.table_id WHERE t.open=1 AND s.staff_id=? AND s.turn>=? AND s.turn<=? ORDER BY s.turn',
                        (uid, (today() - timedelta(days=6)).isoformat(), until or '9999')).fetchall():
        if r['id'] not in seen:
            plan = json.loads(r['plan'])
            seen[r['id']] = plan, calendar(db, plan)[0]
        plan, turns = seen[r['id']]
        days, spot = turns.get(r['turn']), next((s['name'] for s in plan['spots'] if s['id'] == r['spot']), None)
        if days and days[-1] >= now and spot:
            out.append({'table': r['id'], 'name': r['name'], 'turn': r['turn'], 'days': days, 'text': span(days), 'spot': spot, 'clock': _clock(plan), 'remind': plan['remind']})
    return sorted(out, key=lambda x: (x['days'][0], x['clock']))


def asks(db, ctx, tid=''):
    """Requests I sent or got that can still be settled."""
    out = []
    if not ctx['uid']:
        return out
    boards = {}
    for a in db.execute('SELECT * FROM du_asks WHERE from_id=? OR to_id=? ORDER BY at', (ctx['uid'], ctx['uid'])).fetchall():
        if tid and a['table_id'] != tid:
            continue
        row = db.execute('SELECT * FROM du_tables WHERE id=? AND open=1', (a['table_id'],)).fetchone()
        if not row:
            continue
        board = boards.get(a['table_id']) or boards.setdefault(a['table_id'], Board(db, row))
        if _ask_why(board, a, musts=False):
            continue
        out.append({'id': a['id'], 'table': row['id'], 'tableName': row['name'], 'in': a['to_id'] == ctx['uid'], 'from': board.label(a['from_id']), 'to': board.label(a['to_id']),
                    'give': f'{span(board.turns[a["turn"]])} {_spot(board, a["turn"], a["from_id"])}', 'back': f'{span(board.turns[a["back"]])} {_spot(board, a["back"], a["to_id"])}' if a['back'] else ''})
    return out


def _seat_of(board, turn, who):
    return next((s for s, p in board.at.items() if s[0] == turn and p == who), None)


def _spot(board, turn, who):
    return board.spots[_seat_of(board, turn, who)[1]]['name']


def _ask_why(board, a, musts=True):
    """Why this exchange cannot be done, or ''."""
    if a['turn'] not in board.turns or board.over(a['turn']) or a['back'] and (a['back'] not in board.turns or board.over(a['back'])):
        return '지난 날이거나 당번이 없어진 날입니다'
    mine, theirs = _seat_of(board, a['turn'], a['from_id']), _seat_of(board, a['back'], a['to_id']) if a['back'] else None
    if not mine or a['back'] and not theirs:
        return '그 사이 당번이 바뀌었습니다'
    if not musts:
        return ''
    without = tuple(filter(None, (mine, theirs)))
    why = board.why_not(a['to_id'], a['turn'], without)
    if why:
        return f'{board.label(a["to_id"])} 선생님이 맡을 수 없습니다({why})'
    why = board.why_not(a['from_id'], a['back'], without) if a['back'] else ''
    return f'{board.label(a["from_id"])} 선생님이 맡을 수 없습니다({why})' if why else ''


def options(board, turn, spot, n):
    """Everybody for one seat; those who cannot, with the reason."""
    seat = _seat(board, turn, spot, n)
    counts, out = board.counts(), []
    for p in {**dict.fromkeys(board.pool), **dict.fromkeys(board.people)}:
        if p == board.at.get(seat):
            continue
        why = board.why_not(p, turn, (seat,))
        out.append({'id': p, 'name': board.label(p), 'dept': board.people[p]['dept'], 'total': counts.get(p, 0) + board.before.get(p, 0), 'why': why, 'in': p in board.pool,
                    'soft': [] if why else board.soft(p, turn)})
    return sorted(out, key=lambda x: (bool(x['why']), not x['in'], x['total'], bool(x['soft']), x['name']))


def partners(board, uid, turn):
    """Whom I may ask for this turn: who could take it, and which of their coming turns I could take in return."""
    mine = _seat_of(board, turn, uid)
    if not mine or board.over(turn):
        raise Missing('내가 맡은 앞으로의 당번이 아닙니다. 화면을 새로 열어 주세요.')
    out = []
    for p in {**dict.fromkeys(board.pool), **dict.fromkeys(board.at.values())}:
        if p == uid or p not in board.people:
            continue
        backs = [s for s, q in sorted(board.at.items()) if q == p and s[0] != turn and not board.over(s[0]) and not board.why_not(uid, s[0], (mine, s)) and not board.why_not(p, turn, (mine, s))]
        why = board.why_not(p, turn, (mine,))
        if backs or not why:
            out.append({'id': p, 'name': board.label(p), 'dept': board.people[p]['dept'], 'alone': not why,
                        'backs': [{'turn': s[0], 'text': f'{span(board.turns[s[0]])} {board.spots[s[1]]["name"]}'} for s in backs]})
    return sorted(out, key=lambda x: x['name'])


def _seat(board, turn, spot, n):
    if (turn, spot, n) not in board.seats:
        raise Missing('없어진 자리입니다. 화면을 새로 열어 주세요.')
    return turn, spot, n


def _wanted(handler, name):
    return parse_qs(urlsplit(handler.path).query).get(name, [''])[0]


def get(handler, db, path):
    ctx = context(handler, db)
    if ctx['tier'] == 'public':
        return handler.fail(401, '교직원 로그인을 하면 당번표를 볼 수 있습니다.')
    if features.load(db)['duties'] == 'off':
        return handler.fail(404, '우리 학교는 당번표를 쓰지 않습니다.')
    try:
        if path == '/api/duties/list':
            return handler.reply(200, {'signedIn': bool(ctx['uid']), 'admin': ctx['admin'], 'tables': table_list(db, ctx), 'asks': asks(db, ctx), **_school(db)})
        if path == '/api/duties/mine':
            return handler.reply(200, {'duties': coming(db, ctx['uid'])[:60], 'asks': [a for a in asks(db, ctx) if a['in']]})
        row = _row(db, _wanted(handler, 'id'))
        manage = runs(ctx, row)
        if not row['open'] and not manage:
            return handler.fail(404, '아직 공개하지 않은 당번표입니다.')
        if path == '/api/duties/table':
            return handler.reply(200, view(db, ctx, row))
        if path == '/api/duties/export.xlsx':
            return handler.devices.send_file(handler, export_xlsx(db, row), f'당번표_{row["name"]}{"" if row["open"] else "_초안"}.xlsx', XLSX)
        if path == '/api/duties/partners':
            return handler.reply(200, {'people': partners(Board(db, row), ctx['uid'], _wanted(handler, 'turn'))})
        if path == '/api/duties/options' and manage:
            n = _wanted(handler, 'n')
            return handler.reply(200, {'people': options(Board(db, row), _wanted(handler, 'turn'), _wanted(handler, 'spot'), int(n) if n.isascii() and n.isdigit() else -1)})
    except ValueError as e:
        return handler.fail(400, str(e))
    except Missing as e:
        return handler.fail(404, str(e))
    return handler.fail(404, '페이지를 찾을 수 없습니다.')


# ------------------------------------------------------------------ the notice on the day before and on the day
def alerts(db, uid, now):
    """From 8 o'clock on the school-week day before a duty, and again on its first day."""
    if features.load(db)['duties'] == 'off':
        return []
    day, out = now.date(), []
    ahead = day + timedelta(days={4: 3, 5: 2}.get(day.weekday(), 1))
    done = {r['key'] for r in db.execute('SELECT key FROM du_acks WHERE staff_id=?', (uid,))}
    for x in coming(db, uid, ahead.isoformat()):
        first = x['days'][0]
        if not x['remind'] or not day.isoformat() <= first <= ahead.isoformat():
            continue
        same = first == day.isoformat()
        if not same and now.hour < 8 or same and x['clock'] and f'{now:%H:%M}' >= x['clock'][6:]:
            continue
        key = hashlib.sha256('|'.join((uid, x['table'], x['turn'], x['spot'], str(same))).encode()).hexdigest()[:20]
        if key not in done:
            when = '오늘' if same else '내일' if (date.fromisoformat(first) - day).days == 1 else swaps.fmt(first)
            out.append({'key': key, 'id': key, 'news': True, 'title': f'{when} {x["name"]} 당번입니다'[:80], 'note': ' '.join(filter(None, (x['text'], x['clock'], x['spot']))),
                        'dateText': swaps.fmt(first).split('(')[0], 'when': '당번', 'about': 'duties', 'owner': 'CampusView', 'own': False, 'over': False, 'acked': False})
    return out


def ack(db, uid, keys, now):
    db.execute('DELETE FROM du_acks WHERE day<?', ((now.date() - timedelta(days=30)).isoformat(),))
    db.executemany('INSERT OR IGNORE INTO du_acks VALUES(?,?,?)', [(uid, a['key'], now.date().isoformat()) for a in alerts(db, uid, now) if a['key'] in keys])


# ------------------------------------------------------------------ writes
def mutate(handler, db, path, data):
    ctx = context(handler, db)
    if ctx['tier'] == 'public':
        return handler.fail(401, '교직원 로그인이 필요합니다.')
    if not swaps._csrf(handler, db, swaps.context(handler, db)):
        return handler.fail(403, '요청 인증을 확인할 수 없습니다. 다시 로그인하세요.')
    if features.load(db)['duties'] == 'off':
        return handler.fail(404, '우리 학교는 당번표를 쓰지 않습니다.')
    action = path.removeprefix('/api/duties/')
    try:
        if action not in ACTIONS:
            return handler.fail(404, '페이지를 찾을 수 없습니다.')
        fn, owned = ACTIONS[action]
        db.execute('BEGIN IMMEDIATE')
        if owned:
            row = _row(db, data.get('id'))
            if not runs(ctx, row):
                db.rollback()
                return handler.fail(403, '당번표를 만든 선생님과 관리자만 바꿀 수 있습니다.')
            if data.get('rev') != row['rev']:
                raise Conflict('그 사이 당번표가 바뀌었습니다. 새로 불러왔으니 다시 확인해 주세요.')
            out = fn(db, ctx, row, data)
        else:
            out = fn(db, ctx, data)
        db.commit()
        return handler.reply(200, out)
    except (Conflict, ValueError, Missing) as e:
        db.rollback()
        return handler.fail(409 if isinstance(e, Conflict) else 400 if isinstance(e, ValueError) else 404, str(e))


def create(db, ctx, data):
    """A new table. 'from' continues an earlier one: how often each person was on duty there is added in."""
    for r in db.execute('SELECT id, plan FROM du_tables').fetchall():
        if json.loads(r['plan'])['to'] < (today() - timedelta(days=OLD_DAYS)).isoformat():
            _drop(db, r['id'])
    if db.execute('SELECT COUNT(*) FROM du_tables').fetchone()[0] >= MAX_TABLES:
        raise ValueError(f'당번표는 {MAX_TABLES}개까지 둘 수 있습니다. 오래된 표를 지워 주세요.')
    carry = {}
    if data.get('from'):
        old = _row(db, data['from'])
        if not runs(ctx, old):
            raise ValueError('내가 관리하는 당번표만 이어서 만들 수 있습니다.')
        board = Board(db, old)
        sums = {p: n + board.before[p] for p, n in board.counts().items() if p in board.people}
        low = min(sums.values(), default=0)
        carry = {p: n - low for p, n in sums.items()}
    plan, name = clean_plan(data.get('plan'), set(people_of(db)), carry), _text(data.get('name'), 30, '당번표 이름')
    tid = secrets.token_hex(6)
    db.execute('INSERT INTO du_tables(id,owner,owner_name,name,plan,at) VALUES(?,?,?,?,?,?)', (tid, ctx['uid'] or 'admin', ctx['name'], name, _dump(plan), datetime.now().isoformat(timespec='seconds')))
    return view(db, ctx, _row(db, tid))


def save(db, ctx, row, data):
    old = json.loads(row['plan'])
    plan, name = clean_plan(data.get('plan'), set(people_of(db)), old['carry']), _text(data.get('name', row['name']), 30, '당번표 이름')
    if plan['unit'] != old['unit']:
        if row['open']:
            raise ValueError('공개한 표는 하루씩과 한 주씩을 바꿀 수 없습니다. 새 당번표를 만들어 주세요.')
        db.execute('DELETE FROM du_seats WHERE table_id=?', (row['id'],))
    held = len(Board(db, row, old).at) if plan['unit'] == old['unit'] else 0
    board, left = Board(db, row, plan), set(old['who']) - set(plan['who'])
    for s in [s for s, p in board.at.items() if p in left and not board.locked(s[0])]:
        del board.at[s]                         # taken off the list: their coming seats are to be filled again
    told = _store(db, row, board, ctx['uid'], plan, name)
    return view(db, ctx, _row(db, row['id']), dropped=max(0, held - len(board.at)), told=told)


def assign(db, ctx, row, data):
    if not isinstance(data.get('again'), bool):
        raise ValueError('어떻게 나눌지 고르세요.')
    board = Board(db, row)
    if all(board.locked(t) for t in board.turns):
        raise ValueError('나눌 날이 없습니다. 기간과 요일을 확인해 주세요. 이미 지난 날은 바꾸지 않습니다.')
    fill(board, data['again'], _int(data.get('seed', secrets.randbelow(1 << 30)), 0, 1 << 31, '씨앗'))
    told = _store(db, row, board, ctx['uid'])
    return view(db, ctx, _row(db, row['id']), told=told)


def put(db, ctx, row, data):
    board, n, who = Board(db, row), data.get('n'), data.get('who')
    seat = _seat(board, data.get('turn'), data.get('spot'), n if isinstance(n, int) and not isinstance(n, bool) else -1)
    if board.over(seat[0]):
        raise ValueError('지난 당번은 바꿀 수 없습니다.')
    if who == '':
        board.at.pop(seat, None)
    else:
        if not isinstance(who, str) or who not in board.people:
            raise ValueError('선생님을 고르세요.')
        why = board.why_not(who, seat[0], (seat,))
        if why:
            raise Conflict(f'{board.label(who)} 선생님은 맡을 수 없습니다: {why}.')
        board.at[seat] = who
    told = _store(db, row, board, ctx['uid'])
    return view(db, ctx, _row(db, row['id']), told=told)


def day(db, ctx, row, data):
    """One date in or out by hand."""
    plan, iso = json.loads(row['plan']), _day(data.get('date'))
    if not plan['from'] <= iso <= plan['to'] or not isinstance(data.get('on'), bool):
        raise ValueError('당번표 기간 안의 날짜를 고르세요.')
    if iso < today().isoformat():
        raise ValueError('지난 날은 바꿀 수 없습니다.')
    plan['days'] = {**plan['days'], iso: data['on']}
    board = Board(db, row, plan)
    told = _store(db, row, board, ctx['uid'], plan)
    return view(db, ctx, _row(db, row['id']), told=told)


def publish(db, ctx, row, data):
    board = Board(db, row)
    if not board.at:
        raise ValueError('아직 나누지 않았습니다. [당번 나누기]를 먼저 눌러 주세요.')
    bad = [f'{span(board.turns[s[0]])} {board.label(p)}({board.why_not(p, s[0], (s,))})' for s, p in sorted(board.at.items()) if not board.over(s[0]) and board.why_not(p, s[0], (s,))]
    if bad:
        raise ValueError(f'맡을 수 없는 선생님이 {len(bad)}곳에 있습니다. [빈자리 채우기]를 누르면 다른 분으로 바꿉니다: ' + ', '.join(bad[:3]))
    gaps = sum(s not in board.at and not board.over(s[0]) for s in board.seats)
    if gaps and data.get('gaps') is not True:
        raise Conflict(f'빈자리가 {gaps}곳 있습니다. 빈자리가 있는 채로 공개할지 골라 주세요.')
    db.execute('UPDATE du_tables SET open=1, rev=rev+1 WHERE id=?', (row['id'],))
    now = _row(db, row['id'])
    return view(db, ctx, now, told=0 if row['open'] else _tell(db, now, {}, _by_person(db, now), ctx['uid']))


def hide(db, ctx, row, data):
    told = _tell(db, row, _by_person(db, row), {}, ctx['uid']) if row['open'] else 0
    db.execute('UPDATE du_tables SET open=0, rev=rev+1 WHERE id=?', (row['id'],))
    db.execute('DELETE FROM du_asks WHERE table_id=?', (row['id'],))
    return view(db, ctx, _row(db, row['id']), told=told)


def _drop(db, tid):
    for table, column in (('du_asks', 'table_id'), ('du_seats', 'table_id'), ('du_tables', 'id')):
        db.execute(f'DELETE FROM {table} WHERE {column}=?', (tid,))


def delete(db, ctx, row, data):
    told = _tell(db, row, _by_person(db, row), {}, ctx['uid']) if row['open'] else 0
    _drop(db, row['id'])
    return {'told': told, 'tables': table_list(db, ctx)}


def ask(db, ctx, data):
    """Somebody else for my turn, with or without one of theirs in return. Nothing changes until they accept."""
    row = _row(db, data.get('id'))
    if not ctx['uid'] or not row['open']:
        raise ValueError('공개한 당번표에서 내가 맡은 당번만 바꿔 달라고 할 수 있습니다.')
    a = {'turn': data.get('turn'), 'back': data.get('back') or '', 'from_id': ctx['uid'], 'to_id': data.get('to')}
    if any(not isinstance(v, str) for v in a.values()) or a['to_id'] == ctx['uid']:
        raise ValueError('부탁할 선생님을 고르세요.')
    board = Board(db, row)
    why = _ask_why(board, a)
    if why:
        raise Conflict(why + '.')
    db.execute('DELETE FROM du_asks WHERE table_id=? AND turn=? AND from_id=?', (row['id'], a['turn'], ctx['uid']))
    aid = secrets.token_hex(8)
    db.execute('INSERT INTO du_asks VALUES(?,?,?,?,?,?,?)', (aid, row['id'], a['turn'], a['from_id'], a['to_id'], a['back'], datetime.now().isoformat(timespec='seconds')))
    give = f'{span(board.turns[a["turn"]])} {_spot(board, a["turn"], ctx["uid"])}'
    reminders.notify(db, a['to_id'], f'dutyask:{row["id"]}:{a["turn"]}', f'{row["name"]} 당번을 바꿔 달라는 부탁이 왔습니다',
                     f'{ctx["name"]} 선생님: {give}' + (f'\n대신 맡겠다고 한 날: {span(board.turns[a["back"]])} {_spot(board, a["back"], a["to_id"])}' if a['back'] else '\n대신 맡아 달라고 합니다(맞바꾸지 않음).')
                     + '\n「당번표」에서 답해 주세요.', board.turns[a['turn']][-1])
    return view(db, ctx, row)


def answer(db, ctx, data):
    """yes / no by the one who was asked, or taken back by the one who asked."""
    a = db.execute('SELECT * FROM du_asks WHERE id=?', (data.get('ask') if isinstance(data.get('ask'), str) else '',)).fetchone()
    if not a or not ctx['uid'] or ctx['uid'] not in (a['from_id'], a['to_id']):
        raise Missing('이미 끝난 부탁입니다.')
    row, yes = _row(db, a['table_id']), data.get('yes') is True
    if not row['open'] or yes and ctx['uid'] != a['to_id']:
        raise Missing('이미 끝난 부탁입니다.')
    board, tag = Board(db, row), f'duties:said:{row["id"]}:{a["turn"]}'
    if yes:
        why = _ask_why(board, a)
        if why:
            raise Conflict(why + '.')
        mine, theirs = _seat_of(board, a['turn'], a['from_id']), _seat_of(board, a['back'], a['to_id']) if a['back'] else None
        text = f'{span(board.turns[a["turn"]])} {board.spots[mine[1]]["name"]}: {board.label(a["from_id"])} → {board.label(a["to_id"])}'
        if theirs:
            text += f'\n{span(board.turns[a["back"]])} {board.spots[theirs[1]]["name"]}: {board.label(a["to_id"])} → {board.label(a["from_id"])}'
            db.execute('DELETE FROM du_seats WHERE table_id=? AND turn=? AND spot=? AND n=?', (row['id'], *theirs))
        db.execute('UPDATE du_seats SET staff_id=?, name=? WHERE table_id=? AND turn=? AND spot=? AND n=?', (a['to_id'], board.label(a['to_id']), row['id'], *mine))
        if theirs:
            db.execute('INSERT INTO du_seats VALUES(?,?,?,?,?,?)', (row['id'], *theirs, a['from_id'], board.label(a['from_id'])))
        db.execute('UPDATE du_tables SET rev=rev+1 WHERE id=?', (row['id'],))
        for who in {a['from_id'], row['owner']} - {ctx['uid']}:
            if who in board.people:
                reminders.notify(db, who, tag, f'{row["name"]} 당번을 바꿨습니다', text, board.turns[a['turn']][-1])
    elif ctx['uid'] == a['to_id'] and a['turn'] in board.turns:
        reminders.notify(db, a['from_id'], tag, f'{row["name"]} 당번을 바꾸지 못했습니다', f'{ctx["name"]} 선생님이 {span(board.turns[a["turn"]])} 당번을 바꾸기 어렵다고 했습니다. 다른 분께 부탁해 주세요.', board.turns[a['turn']][-1])
    db.execute('DELETE FROM du_asks WHERE id=?', (a['id'],))
    db.execute('DELETE FROM rm_news WHERE staff_id=? AND tag=? AND acked=0', (a['to_id'], f'dutyask:{row["id"]}:{a["turn"]}'))      # settled: nothing left to answer
    return {'done': yes, 'asks': asks(db, ctx)}


ACTIONS = {'create': (create, False), 'ask': (ask, False), 'answer': (answer, False), 'save': (save, True), 'assign': (assign, True), 'put': (put, True),
           'day': (day, True), 'publish': (publish, True), 'hide': (hide, True), 'delete': (delete, True)}


# ------------------------------------------------------------------ the file
def export_xlsx(db, row):
    board, school = Board(db, row), tt._school_name(db)
    plan = board.plan
    title = f'{school + " " if school else ""}{row["name"]} 당번표' + ('' if row['open'] else ' (초안)')
    head = [('날짜', 1)] + [(s['name'], 1) for s in plan['spots']]
    widths = [26 if plan['unit'] == 'week' else 16] + [max(16, 9 * s['need']) for s in plan['spots']]
    rows = [[(title, 4)], [(' · '.join(filter(None, (f'{swaps.fmt(plan["from"])}~{swaps.fmt(plan["to"])}', _clock(plan), f'관리 {row["owner_name"]}'))), 7)], head]
    for t, days in board.turns.items():
        rows.append([(span(days), 1)] + [(', '.join(board.label(board.at[(t, s['id'], n)]) if (t, s['id'], n) in board.at else '(빈자리)' for n in range(s['need'])), 2) for s in plan['spots']])
    counts = board.counts()
    names = sorted({*board.pool, *board.at.values()}, key=board.label)
    lines = [[(board.label(p), 1), (board.people.get(p, {}).get('dept', ''), 2), (str(counts.get(p, 0)), 2), (', '.join(span(board.turns[s[0]]) for s in sorted(board.at) if board.at[s] == p), 2)] for p in names]
    w2 = [16, 16, 8, 70]
    return tt.write_xlsx([
        {'name': '당번표', 'rows': rows, 'widths': widths, 'heights': {0: 24}, 'freeze': (3, 1), 'page': {'fit': True, 'portrait': sum(widths) < 90, 'titles': 3}},
        {'name': '선생님별', 'rows': [[(title, 4)], [(c, 1) for c in ('이름', '부서', '횟수', '맡은 날')], *lines], 'widths': w2,
         'heights': {0: 24, **{k + 2: tt._row_height(r, w2, 20) for k, r in enumerate(lines)}}, 'freeze': (2, 1), 'page': {'fit': True, 'portrait': False, 'titles': 2}}])
