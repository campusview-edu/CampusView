"""체험 학교: anyone can try every screen with a fictional school before the real one is set up.

Each browser that starts a trial gets its own copy of a prepared database (runtime/demo/<id>/campus.sqlite3), so
nothing done in a trial can touch the real school or somebody else's trial. A copy is thrown away when its owner
leaves, after IDLE seconds without use, or when the server starts again.

While the trial cookie is there, server.py answers every web request from the copy. Because a trial needs no password,
everything that reaches outside the copy is refused here (BLOCKED): the network, the server's disk, real accounts, AI keys.
The Windows tray program (/api/agent/...) never belongs to a trial.
"""
import base64
import json
import re
import secrets
import shutil
import sqlite3
import threading
import time
from datetime import date, timedelta
from hashlib import sha256
from http.cookies import SimpleCookie
from pathlib import Path

COOKIE = 'campusview_trial'          # which copy; the browser's scripts cannot read it
MARK = 'campusview_mode'             # readable: lets an open page notice that another tab started or left a trial
IDLE = 4 * 3600
MAX_COPIES = 120                     # 전교 연수에서 모두가 함께 체험해도 남의 체험이 밀려나지 않게
MAX_BYTES = 40 * 1024 * 1024         # one copy, uploads included
MAX_TOTAL = 1600 * 1024 * 1024       # all copies: with many of them each may hold less
MAX_BODY = 12 * 1024 * 1024
STARTS = (80, 900)                   # new trials for one address in this many seconds
KEY = 'demoMode'
ADMIN = 'demo-admin'
ROLES = {'teacher': '선생님', 'officer': '시간표 담당 부장교사', 'admin': '관리자', 'guest': '로그인 전'}
NOT_HERE = '체험 학교에서는 쓸 수 없는 기능입니다. 실제 사용을 시작한 뒤 학교 서버에서 쓸 수 있습니다.'
ENDED = '체험 시간이 끝나 가상 학교를 정리했습니다. 첫 화면에서 다시 시작해 주세요.'
BLOCKED = re.compile(r'/api/(?:plans/(?:settings|test|generate)|alerts/neis/.*|devices/(?:scan|networks)|server-backup|reset(?:/.*)?|server-names|update|update-settings|update-install|update-progress'
                     r'|setup|login|password|staff/(?:login|password)|training/admin/folder|reminders/code|maker/elective/upload)')
FOLDER = re.compile(r'[0-9a-f]{32}')


def _shift(days, at=None):
    return ((at or date.today()) + timedelta(days=days)).isoformat()


class Trials:
    def __init__(self, root, package, make_store, ask):
        """root: where copies live. package: the fictional school's files. make_store(path): opens a database with them.
        ask(store, role_session, method, path, data): one request answered inside the program, without a network."""
        self.root, self.package, self.make_store, self.ask = Path(root), Path(package), make_store, ask
        self.lock, self.building = threading.Lock(), threading.Lock()
        self.copies, self.starts, self.built = {}, {}, None
        if self.root.is_dir():
            for f in self.root.iterdir():            # copies from before this start: nobody can reach them any more
                if f.is_dir() and (FOLDER.fullmatch(f.name) or f.name.startswith('school-')):
                    shutil.rmtree(f, ignore_errors=True)

    def available(self):
        return (self.package / 'seed.json').is_file()

    # -------------------------------------------------------------- the prepared school
    def prepared(self):
        """The folder every copy starts from. Made again each day, because its dates are counted from today."""
        with self.building:
            today = date.today().isoformat()
            if self.built and self.built[0] == today and (self.built[1] / 'campus.sqlite3').is_file():
                return self.built
            folder = self.root / f'school-{secrets.token_hex(8)}'
            folder.mkdir(parents=True)
            store = self.make_store(folder / 'campus.sqlite3')
            with store.connect() as db:              # 열어 두면 요청 백여 번마다 -wal 파일을 만들고 지우지 않습니다(윈도우에서 느림)
                people = fill(store, self.ask, json.loads((self.package / 'demo.json').read_text(encoding='utf-8')))
                db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            old, self.built = self.built, (today, folder, people)
            if old:
                shutil.rmtree(old[1], ignore_errors=True)
            return self.built

    def warm(self, store):
        """Make the prepared school while the server starts, so that the first visitor does not wait for it."""
        with store.connect() as db:
            wanted = self.available() and (shown(db) or not db.execute('SELECT 1 FROM admins').fetchone())
        if wanted:
            self.prepared()

    # -------------------------------------------------------------- one browser's copy
    @staticmethod
    def token(headers):
        try:
            found = SimpleCookie(headers.get('Cookie', '')).get(COOKIE)
            return found.value if found and 20 <= len(found.value) <= 100 else ''
        except Exception:
            return ''

    @staticmethod
    def _name(token):
        return sha256(token.encode()).hexdigest()[:32]

    def find(self, token):
        with self.lock:
            copy = self.copies.get(self._name(token))
            if copy and copy['used'] < time.time() - IDLE:
                copy = None
            if copy:
                copy['used'] = time.time()
            return copy

    def _drop(self, name):
        with self.lock:
            self.copies.pop(name, None)
        shutil.rmtree(self.root / name, ignore_errors=True)

    def may_start(self, address):
        count, seconds = STARTS
        with self.lock:
            recent = [t for t in self.starts.get(address, []) if t > time.time() - seconds]
            self.starts[address] = recent
            if len(recent) >= count:
                return False
            recent.append(time.time())
            return True

    def start(self):
        with self.lock:
            idle = [n for n, c in self.copies.items() if c['used'] < time.time() - IDLE]
            left = sorted((c['used'], n) for n, c in self.copies.items() if n not in idle)
            idle += [n for _, n in left[:max(0, len(left) - MAX_COPIES + 1)]]
        for name in idle:
            self._drop(name)
        _, folder, people = self.prepared()
        token = secrets.token_urlsafe(32)
        name = self._name(token)
        home = self.root / name
        home.mkdir(parents=True)
        src, dst = sqlite3.connect(folder / 'campus.sqlite3', timeout=10), sqlite3.connect(home / 'campus.sqlite3')
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        shutil.copyfile(folder / 'campus.key', home / 'campus.key')
        copy = {'store': self.make_store(home / 'campus.sqlite3'), 'used': time.time(), 'people': people, 'role': 'teacher', 'home': home}
        with self.lock:
            self.copies[name] = copy
        return token, copy

    def leave(self, token):
        if token and self.find(token):
            self._drop(self._name(token))

    def full(self, copy):
        room = min(MAX_BYTES, MAX_TOTAL // max(1, len(self.copies)))
        return sum(f.stat().st_size for f in copy['home'].rglob('*') if f.is_file()) > room


# ------------------------------------------------------------------ setting of the real school
def shown(db):
    row = db.execute('SELECT value FROM settings WHERE key=?', (KEY,)).fetchone()
    return json.loads(row['value']) if row else True


def set_shown(db, value):
    db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (KEY, json.dumps(bool(value))))


# ------------------------------------------------------------------ a school in the middle of a term
def fill(store, ask, data):
    """Turn the bare sample school into one that is in use. Everything goes through the program's own requests, so the
    trial can only hold what a real school could have entered."""
    today = date.today()
    with store.connect() as db:
        rows = [(r['id'], json.loads(r['payload'])) for r in db.execute('SELECT id, payload FROM staff')]
        # Nobody types a password in a trial: the hash fits no password, it only marks the person as registered.
        db.execute("UPDATE staff SET pw_salt=?, pw_hash='-', registered_at=?", (secrets.token_hex(16), today.isoformat()))
        db.execute("INSERT INTO admins VALUES(?,?,'-')", (ADMIN, secrets.token_hex(16)))
        db.execute("INSERT OR REPLACE INTO settings VALUES('staffInitial',?)", (json.dumps({'salt': secrets.token_hex(16), 'hash': '-', 'setAt': today.isoformat()}),))
        db.execute("INSERT OR REPLACE INTO settings VALUES('staffSeeded','{\"staff\":[],\"records\":[]}')")
        db.execute("DELETE FROM staff_records WHERE kind='event'")
        db.execute("UPDATE tt_versions SET base_date=? WHERE status='current'", (_shift(-30),))
        state = json.loads(db.execute('SELECT payload FROM state WHERE id=1').fetchone()['payload'])
        structure = state['structure']
        # The map somebody has already drawn further: rooms, doors and grounds. The sample school itself stays as it is.
        structure['facilities'] = structure.get('facilities', []) + data['map']['facilities']
        state['interiors'] = {**state.get('interiors', {}), **data['map']['interiors']}
        db.execute('UPDATE state SET payload=? WHERE id=1', (json.dumps(state, ensure_ascii=False),))
    part = {b['id']: b for b in structure['buildings']}

    def place(item):
        item = dict(item)
        across, down = item.pop('px', None), item.pop('py', None)
        if across is not None:
            b = part[item['b']]
            item.update(x=round(b['x'] + b['w'] * across / 100, 2), y=round(b['y'] + b['d'] * down / 100, 2))
        return item

    admin = 'admin'
    for e in data['events']:
        ask(store, admin, '/api/staff/admin/save', {'kind': 'event', 'item': {'title': e['title'], 'category': e['category'], 'start': _shift(e['in']),
                                                                             'end': _shift(e['in'] + e['days'] - 1) if e.get('days', 1) > 1 else ''}})
    for p in data['printers']:
        ask(store, admin, '/api/devices/printers', place(p))
    for a in data['assets']:
        ask(store, admin, '/api/devices/assets', place(a))
    for room, seats in data.get('seats', {}).items():
        ask(store, admin, '/api/devices/seats', {'room': room, 'seats': seats})
    for g in data['grants']:
        ask(store, admin, '/api/grants', g)
    if data.get('minimum'):
        ask(store, admin, '/api/features', {'features': {'minimum': 'on'}})
        steps = ask(store, admin, '/api/minimum/data', None)['settings']['steps']
        ask(store, admin, '/api/minimum/settings', {'settings': {'steps': [{**x, 'date': _shift(data['minimum'][x['id']])} for x in steps]}})
    everyone = [sid for sid, _ in rows]
    for r in data['reminders']:
        ask(store, r['by'], '/api/reminders/save', {'title': r['title'], 'note': r['note'], 'date': _shift(r['in']), 'time': r.get('time', ''),
                                                    'leads': r['leads'], 'people': everyone if r['to'] == 'all' else r['to']})
    for t in data['training']:
        ask(store, t['by'], '/api/training/save', {**t['item'], 'start': f'{today.year}-01-01', 'end': f'{today.year}-12-31'})
    for c in data.get('collect', []):
        form = {'form': base64.b64encode((store.package / 'files' / c['form']).read_bytes()).decode()} if c.get('form') else {}
        made = ask(store, c['by'], '/api/collect/save', {**c['item'], **form, 'due': _shift(c['in'])})
        for who, text in c.get('answers', {}).items():
            ask(store, who, '/api/collect/' + ('check' if c['item']['kind'] == 'check' else 'answer'), {'id': made['id'], 'answer': text})
    _covers(store, ask, data.get('covers', []), today)
    _swaps(store, ask, data['swaps'], today)
    for b in data.get('bookings', []):
        _booking(store, ask, b, today)
    for x in data.get('loans', []):
        ask(store, x['by'], '/api/loans/borrow', {'item': _asset(store, x['mgmtNo']), 'qty': x['qty'], 'from': _shift(x['in']), 'to': _shift(x['in'] + x['days'] - 1), 'purpose': x['purpose']})
    f = data.get('faults', {})
    for t in f.get('techs', []):
        ask(store, admin, '/api/faults/tech', {'do': 'save', **t})
    for t in f.get('tickets', []):
        target = _asset(store, t['mgmtNo'])
        made = ask(store, t['by'], '/api/faults/report', {'target': target, 'what': t['what']})['tickets']
        mine = next(x for x in made if x['target'] == target)
        for n in t.get('notes', []):
            ask(store, admin, '/api/faults/note', {'id': mine['id'], **{k: v for k, v in n.items() if k != 'visitIn'}, **({'visit': _shift(n['visitIn'])} if 'visitIn' in n else {})})
    for x in data.get('proctor', []):
        _proctor(store, ask, x, today)
    for x in data.get('duties', []):
        _duties(store, ask, x)
    if data.get('newyear'):
        _newyear(store, ask, data['newyear'])
    if data.get('handover'):
        _handover(store, ask, data['handover'])
    return data['roles']


def _newyear(store, ask, wanted):
    for i in wanted['items']:
        ask(store, 'admin', '/api/staff/admin/save', {'kind': 'onboarding', 'item': {'title': i['title'], 'detail': i['detail'], 'who': i['who'], 'date': _shift(i['in'])}})
    with store.connect() as db:
        box = db.execute('SELECT id FROM tr_collections').fetchone()
    for c in wanted['courses']:
        out = ask(store, 'admin', '/api/staff/admin/save', {'kind': 'course', 'item': {
            **{k: c[k] for k in ('title', 'hours', 'place', 'who')}, 'due': _shift(c['in']), 'collection': box['id'] if box and not c['who'] else ''}})
        for sid in wanted['done'] if not c['who'] else []:
            ask(store, sid, '/api/staff/progress', {'itemId': out['id'], 'done': True})


def _handover(store, ask, wanted):
    """One teacher is asked to write, and a colleague has written a sheet for a part of their work that goes to that teacher."""
    with store.connect() as db:
        duty = {json.loads(r['payload'])['title']: r['id'] for r in db.execute("SELECT id, payload FROM staff_records WHERE kind='duty'")}
    for sid in wanted['ask']:
        ask(store, 'admin', '/api/handover/request', {'staffId': sid})
    for w in wanted['sheets']:
        x = ask(store, w['by'], '/api/handover/add', {'duty': duty[w['duty']], 'title': w['title']})['sheet']
        x = ask(store, w['by'], '/api/handover/save', {'id': x['id'], 'rev': x['rev'], 'body': w['body'], 'done': True})['sheet']
        if w.get('to'):
            ask(store, w['by'], '/api/handover/move', {'id': x['id'], 'rev': x['rev'], 'to': duty[w['to']]})
    ask(store, 'admin', '/api/handover/tell', {})


def _asset(store, mgmt):
    with store.connect() as db:
        return next(r['id'] for r in db.execute('SELECT id, payload FROM assets') if json.loads(r['payload'])['mgmtNo'] == mgmt)


def _booking(store, ask, wanted, today):
    """The first empty period of a room on the next school days."""
    with store.connect() as db:
        rid = next(r['id'] for r in db.execute("SELECT id, payload FROM staff_records WHERE kind='room'") if json.loads(r['payload'])['name'] == wanted['room'])
    for ahead in range(1, 8):
        day = today + timedelta(days=ahead)
        board = ask(store, wanted['by'], f'/api/bookings/board?date={day.isoformat()}&room={rid}', None)
        free = [c['p'] for c in board['rooms'][0]['cells'] if not c['lessons'] and not c['booking']]
        if day.weekday() < 5 and free:
            until = {'until': (day + timedelta(days=7 * (wanted['weeks'] - 1))).isoformat()} if wanted.get('weeks') else {}
            return ask(store, wanted['by'], '/api/bookings/book', {'room': rid, 'date': day.isoformat(), 'periods': free[:1], 'purpose': wanted['purpose'], **until})


def _covers(store, ask, wanted, today):
    """Covers already held, one on each of the last school days, so the counts have something to show."""
    day = today
    for w in wanted:
        for _ in range(14):
            day -= timedelta(days=1)
            with store.connect() as db:
                lessons = db.execute("SELECT s.* FROM tt_slots s JOIN tt_versions v ON v.id=s.version_id WHERE v.status='current' AND s.day=? AND s.teacher_id=? "
                                     "AND s.kind='수업' AND s.block='' ORDER BY s.period", (day.weekday(), w['by'])).fetchall()
            at = {'date': day.isoformat(), 'teacher': w['by']}
            free = next((x for x in lessons if any(c['key'] == w['cover'] for c in ask(
                store, 'admin', f"/api/swaps/candidates?date={at['date']}&period={x['period']}&cls={x['cls']}&teacher={w['by']}&direct=1", None)['covers'])), None)
            if free:
                item = {'type': 'cover', 'cls': free['cls'], 'period': free['period'], 'cover': w['cover'], **at}
                bundle = ask(store, 'admin', '/api/swaps/item/add', {'direct': True, 'item': item})['bundle']
                ask(store, 'admin', '/api/swaps/publish', {'bundleId': bundle['id'], 'reason': w['reason']})
                break


FIXED_HOLIDAYS = {(1, 1), (3, 1), (5, 5), (6, 6), (8, 15), (10, 3), (10, 9), (12, 25)}      # so that no made-up exam falls on one


def _proctor(store, ask, wanted, today):
    """An exam on the next school days, with every class as a room."""
    classes, day, days = ask(store, 'admin', '/api/proctor/list', None)['classes'], today + timedelta(days=wanted['in']), []
    for subjects in wanted['days']:
        while day.weekday() > 4 or (day.month, day.day) in FIXED_HOLIDAYS:
            day += timedelta(days=1)
        days.append({'date': day.isoformat(), 'periods': [{'no': k + 1, 'start': f'{9 + k:02d}:00', 'end': f'{9 + k:02d}:50', 'halls': wanted['halls'], 'subjects': s}
                                                          for k, s in enumerate(subjects)]})
        day += timedelta(days=1)
    x = ask(store, 'admin', '/api/proctor/create', {'name': wanted['name'], 'days': days, 'places': [{'name': c, 'cls': c, 'grade': int(c.split('-')[0]), 'need': 1} for c in classes]})
    if wanted.get('confirmed'):
        x = ask(store, 'admin', '/api/proctor/assign', {'id': x['id'], 'rev': x['rev'], 'seed': 1})
        ask(store, 'admin', '/api/proctor/confirm', {'id': x['id'], 'rev': x['rev'], 'gaps': True})


def _duties(store, ask, wanted):
    """An open 당번표 from tomorrow on, with one teacher's request to trade already waiting."""
    days = [_shift(k) for k in range(1, wanted['days'] + 1)]
    plan = {'weekdays': [0, 1, 2, 3, 4], 'unit': 'day', 'gap': 1, 'off': [], 'days': {d: False for d in days if (int(d[5:7]), int(d[8:])) in FIXED_HOLIDAYS},
            'remind': True, **wanted['plan'], 'from': days[0], 'to': days[-1]}
    x = ask(store, wanted['by'], '/api/duties/create', {'name': wanted['name'], 'plan': plan})
    if not x['rows']:
        return
    x = ask(store, wanted['by'], '/api/duties/assign', {'id': x['id'], 'rev': x['rev'], 'again': True, 'seed': 1})
    ask(store, wanted['by'], '/api/duties/publish', {'id': x['id'], 'rev': x['rev'], 'gaps': True})
    who, to = wanted['trade']
    for turn in [r['turn'] for r in x['rows'] for spot in r['spots'] for s in spot if s['who'] == who]:
        backs = next((p['backs'] for p in ask(store, who, f'/api/duties/partners?id={x["id"]}&turn={turn}', None)['people'] if p['id'] == to), [])
        if backs:
            ask(store, who, '/api/duties/ask', {'id': x['id'], 'turn': turn, 'to': to, 'back': backs[0]['turn']})
            return


def _swaps(store, ask, wanted, today):
    """Requests between teachers for lessons that really are in the sample timetable, on the next school days."""
    made = 0
    for ahead in range(1, 15):
        day = today + timedelta(days=ahead)
        if day.weekday() > 4 or made >= len(wanted):
            continue
        w = wanted[made]
        with store.connect() as db:
            lessons = db.execute("SELECT s.* FROM tt_slots s JOIN tt_versions v ON v.id=s.version_id WHERE v.status='current' AND s.day=? AND s.teacher_id=? "
                                 'ORDER BY s.period', (day.weekday(), w['by'])).fetchall()
        for x in lessons:
            query = f"/api/swaps/candidates?date={day.isoformat()}&period={x['period']}&cls={x['cls']}&teacher={w['by']}"
            found = [c for c in ask(store, w['by'], query, None)['swaps'] if c['teacherId'] and (not w.get('with') or c['teacherId'] == w['with'])]
            if not found:
                continue
            other = found[0]
            item = {'type': 'swap', 'cls': x['cls'], 'date': day.isoformat(), 'period': x['period'], 'teacher': w['by'],
                    'date2': other['date'], 'period2': other['period'], 'teacher2': other['teacher']}
            bundle = ask(store, w['by'], '/api/swaps/item/add', {'item': item})['bundle']
            bundle = ask(store, w['by'], '/api/swaps/send', {'bundleId': bundle['id'], 'reason': w['reason']})['bundle']
            if w.get('answered'):
                bundle = ask(store, other['teacherId'], '/api/swaps/answer', {'bundleId': bundle['id'], 'itemId': bundle['items'][0]['id'], 'answer': 'yes'})['bundle']
            if w.get('approved'):
                ask(store, 'admin', '/api/swaps/approve', {'bundleIds': [bundle['id']]})
            made += 1
            break
