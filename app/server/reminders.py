"""기한 알림: any teacher sets a deadline, picks the teachers it concerns, and everyone picked is told as it comes near.

A reminder has a title, a due date (and, if wanted, a time), the moments to tell people ("leads"), and recipients from
the staff list. It is seen by its owner and its recipients only; the administrator account is not a teacher, so it
neither makes nor reads reminders. Recipients press [확인] (hide until the next moment) or [완료] (stop for me).

Leads
  'd7' … 'd0'     that many days before the due date, at DAY_HOUR in the morning (d0 = the morning itself)
  'm180' … 'm0'   that many minutes before the due time (only when a time is set)
  After the deadline passes, people who are not done see it as 'over' for OVER_DAYS more days.

News (rm_news) is something the program itself tells one teacher, such as 'your timetable changed' (notify()). It travels
with the alerts, so the tray shows it the same way, and it has nothing to finish: reading it is all.

The tray program (app/tray) is one of these teachers' computers. The teacher signs in on the web, gets a one-time
code (CODE_SECONDS), and types it into the tray, which receives its own token. The token reaches /api/agent/* only,
i.e. this module and training.py (/api/agent/training/*); it is stored hashed, can be taken back on the web, and stops working when the teacher's password
changes or is reset. Nothing leaves the school server.
업무데스크 오르빗 (github.com/sced9120/work-dashboard) connects the same way and uses the same /api/agent/* routes, so
changing what they take or answer breaks both programs.

Standard library only. Wired into server.py through bind(), initialize(), get(), mutate(), agent_get(), agent_post().
"""
import hashlib
import hmac
import json
import re
import secrets
import time
from datetime import date, datetime, timedelta, timezone

staff = loans = bell = duties = schoolfeed = None      # set by server.py
NOW = None            # tests pin the local clock

DAY_HOUR = 8
OVER_DAYS = 7
KEEP_DAYS = 120       # finished deadlines are deleted this long after they were due
CODE_SECONDS = 10 * 60
DEVICE_DAYS = 400
MAX_OPEN = 200
MAX_PEOPLE = 300
MAX_DEVICES = 5
MAX_LEADS = 6
CODE_CHARS = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'

LEAD = re.compile(r'd([0-9]{1,2})|m([0-9]{1,4})')
HHMM = re.compile(r'([01][0-9]|2[0-3]):[0-5][0-9]')
ITEM_ID = re.compile(r'[0-9a-f]{16}')
KEY = re.compile(r'[0-9a-f]{20}')
_CTRL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')
WEEKDAYS = '월화수목금토일'


def bind(staff_module):
    global staff
    staff = staff_module


def local_now():
    return NOW or datetime.now()


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def initialize(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS rm_items(id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL, note TEXT NOT NULL,
            due_date TEXT NOT NULL, due_time TEXT NOT NULL, leads TEXT NOT NULL, closed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS rm_items_due ON rm_items(closed, due_date);
        CREATE TABLE IF NOT EXISTS rm_people(item_id TEXT NOT NULL, staff_id TEXT NOT NULL, done_at TEXT, acked TEXT NOT NULL DEFAULT '',
            PRIMARY KEY(item_id, staff_id));
        CREATE INDEX IF NOT EXISTS rm_people_staff ON rm_people(staff_id);
        CREATE TABLE IF NOT EXISTS rm_codes(code_hash TEXT PRIMARY KEY, staff_id TEXT NOT NULL, expires REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS rm_devices(id TEXT PRIMARY KEY, staff_id TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
            pw_salt TEXT NOT NULL, created_at TEXT NOT NULL, seen_at TEXT NOT NULL, expires REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS rm_news(id TEXT PRIMARY KEY, staff_id TEXT NOT NULL, tag TEXT NOT NULL, title TEXT NOT NULL, note TEXT NOT NULL,
            until TEXT NOT NULL, acked INTEGER NOT NULL DEFAULT 0, at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS rm_news_staff ON rm_news(staff_id, acked);
    ''')


# ------------------------------------------------------------------ input
def _text(v, limit, what, required=False):
    if v is None:
        v = ''
    if not isinstance(v, str):
        raise ValueError(f'{what} 형식이 올바르지 않습니다.')
    v = _CTRL.sub(' ', v).strip()
    if len(v) > limit:
        raise ValueError(f'{what}은(는) {limit}자 이하로 적어 주세요.')
    if required and not v:
        raise ValueError(f'{what}을(를) 적어 주세요.')
    return v


def lead_order(lead):
    """Sort key: how long before the deadline, longest first."""
    m = LEAD.fullmatch(lead)
    return -(int(m.group(1)) * 1440 + 1) if m.group(1) is not None else -int(m.group(2))


def clean(data, people_ids, owner, old=None):
    title = _text(data.get('title'), 80, '제목', True)
    note = _text(data.get('note'), 500, '내용')
    due, at = data.get('date'), data.get('time') or ''
    try:
        if not isinstance(due, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', due):
            raise ValueError
        day = date.fromisoformat(due)
    except ValueError:
        raise ValueError('기한 날짜를 골라 주세요.') from None
    if not isinstance(at, str) or (at and not HHMM.fullmatch(at)):
        raise ValueError('기한 시각은 16:30처럼 적어 주세요.')
    if (day - local_now().date()).days > 730:
        raise ValueError('기한은 2년 안의 날짜로 골라 주세요.')
    if deadline(due, at) <= local_now() and not (old and (old['due_date'], old['due_time']) == (due, at)):
        raise ValueError('기한이 이미 지났습니다. 앞으로의 날짜와 시각을 골라 주세요.')
    leads = data.get('leads')
    if not isinstance(leads, list) or not 1 <= len(leads) <= MAX_LEADS or len(set(map(str, leads))) != len(leads):
        raise ValueError(f'언제 알릴지 1~{MAX_LEADS}개 골라 주세요.')
    for lead in leads:
        m = LEAD.fullmatch(lead) if isinstance(lead, str) else None
        if not m or (m.group(1) is not None and int(m.group(1)) > 60) or (m.group(2) is not None and int(m.group(2)) > 1440):
            raise ValueError('알릴 때 값이 올바르지 않습니다.')
        if m.group(2) is not None and not at:
            raise ValueError('몇 시간·몇 분 전에 알리려면 기한 시각도 정해 주세요.')
    people = data.get('people')
    if not isinstance(people, list) or not 1 <= len(people) <= MAX_PEOPLE or any(not isinstance(p, str) for p in people):
        raise ValueError('알림을 받을 선생님을 한 명 이상 골라 주세요.')
    people = sorted(set(people))
    if any(p not in people_ids for p in people):
        raise ValueError('교직원 명렬에 없는 선생님이 있습니다. 화면을 새로 열어 다시 골라 주세요.')
    return {'title': title, 'note': note, 'due_date': due, 'due_time': at, 'leads': sorted(leads, key=lead_order), 'people': people}


# ------------------------------------------------------------------ when
def deadline(due, at):
    """The moment it is over. A deadline without a time lasts until the end of that day."""
    d = date.fromisoformat(due)
    if not at:
        return datetime(d.year, d.month, d.day) + timedelta(days=1)
    return datetime(d.year, d.month, d.day, int(at[:2]), int(at[3:]))


def fires_at(lead, due, at):
    m = LEAD.fullmatch(lead)
    if m.group(1) is not None:
        d = date.fromisoformat(due) - timedelta(days=int(m.group(1)))
        return datetime(d.year, d.month, d.day, DAY_HOUR)
    return deadline(due, at) - timedelta(minutes=int(m.group(2)))


def stage_of(item, t):
    """The latest moment that has come: a lead, 'over', or None (too early, or long past)."""
    end = deadline(item['due_date'], item['due_time'])
    if t >= end + timedelta(days=OVER_DAYS):
        return None
    if t >= end:
        return 'over'
    come = [(fires_at(x, item['due_date'], item['due_time']), x) for x in json.loads(item['leads'])]
    come = [c for c in come if c[0] <= t]
    return max(come, key=lambda c: c[0])[1] if come else None


def alert_key(item, stage):
    return hashlib.sha256(f'{item["id"]}|{stage}|{item["due_date"]}|{item["due_time"]}'.encode()).hexdigest()[:20]


def when_text(item, t):
    """How close it is: 'D-3', '오늘', '2시간 남음', '지남'."""
    end = deadline(item['due_date'], item['due_time'])
    if t >= end:
        return '지남'
    days = (date.fromisoformat(item['due_date']) - t.date()).days
    if days:
        return f'D-{days}'
    if not item['due_time']:
        return '오늘'
    left = int((end - t).total_seconds() // 60)
    return f'{left // 60}시간 남음' if left >= 60 else f'{max(left, 1)}분 남음'


def date_text(item):
    d = date.fromisoformat(item['due_date'])
    return f'{d.month}월 {d.day}일({WEEKDAYS[d.weekday()]})' + (f' {item["due_time"]}' if item['due_time'] else '')


# ------------------------------------------------------------------ news
def notify(db, uid, tag, title, note, until=''):
    """Tell one teacher once. An unread notice with the same tag is replaced. The caller commits."""
    today = local_now().date()
    db.execute('DELETE FROM rm_news WHERE staff_id=? AND tag=? AND acked=0', (uid, tag))
    db.execute('DELETE FROM rm_news WHERE until < ?', ((today - timedelta(days=30)).isoformat(),))
    db.execute('INSERT INTO rm_news(id,staff_id,tag,title,note,until,at) VALUES(?,?,?,?,?,?,?)',
               (secrets.token_hex(10), uid, tag, title[:80], note[:500], max(until, (today + timedelta(days=OVER_DAYS)).isoformat()), stamp()))


def news_of(db, uid):
    t = local_now().date()
    out = []
    for r in db.execute('SELECT * FROM rm_news WHERE staff_id=? AND acked=0 AND until>=? ORDER BY at DESC, rowid DESC LIMIT 50', (uid, t.isoformat())):
        made = datetime.fromisoformat(r['at']).astimezone().date()
        out.append({'key': r['id'], 'id': r['id'], 'news': True, 'title': r['title'], 'note': r['note'], 'dateText': f'{made.month}월 {made.day}일', 'when': '새 소식', 'about': r['tag'].split(':')[0],
                    'owner': 'CampusView', 'own': False, 'over': False, 'acked': False})
    return out


# ------------------------------------------------------------------ reads
def directory(db):
    return [{'id': p['id'], 'name': p['name'], 'dept': p.get('dept', ''), 'position': p.get('position', ''), 'subject': p.get('subject', '')}
            for p in sorted(staff.staff_public(db), key=lambda p: (p.get('dept', ''), p['name'])) if p.get('active') is not False]


def _names(db):
    return {p['id']: p['name'] for p in staff.staff_public(db)}


def view(db, uid):
    """Everything one teacher sees: alerts due now, and the reminders they made or receive."""
    loans.remind(db, uid)
    t, names = local_now(), _names(db)
    rows = db.execute('''SELECT i.*, p.done_at, p.acked, p.staff_id AS mine, (SELECT COUNT(*) FROM rm_people WHERE item_id=i.id) AS total,
                           (SELECT COUNT(*) FROM rm_people WHERE item_id=i.id AND done_at IS NOT NULL AND done_at<>'') AS done_count FROM rm_items i
                         LEFT JOIN rm_people p ON p.item_id=i.id AND p.staff_id=?
                         WHERE i.owner=? OR p.staff_id IS NOT NULL ORDER BY i.due_date, i.due_time, i.title''', (uid, uid)).fetchall()
    alerts, items = bell.alerts(db, uid, t) + duties.alerts(db, uid, t) + news_of(db, uid), []
    for r in rows:
        own = r['owner'] == uid
        item = {'id': r['id'], 'title': r['title'], 'note': r['note'], 'date': r['due_date'], 'time': r['due_time'], 'leads': json.loads(r['leads']),
                'dateText': date_text(r), 'when': when_text(r, t), 'over': t >= deadline(r['due_date'], r['due_time']),
                'owner': names.get(r['owner'], '(명렬에 없음)'), 'own': own, 'receiving': r['mine'] is not None,
                'done': bool(r['done_at']), 'closed': bool(r['closed']), 'total': r['total'], 'doneCount': r['done_count']}
        if own:
            # who has finished is for the person who asked, not for the other recipients
            item['people'] = [{'id': x['staff_id'], 'name': names.get(x['staff_id'], '(명렬에 없음)'), 'done': bool(x['done_at']), 'seen': bool(x['acked'])}
                              for x in db.execute('SELECT * FROM rm_people WHERE item_id=? ORDER BY staff_id', (r['id'],))]
        items.append(item)
        if r['mine'] is None or r['done_at'] or r['closed']:
            continue
        stage = stage_of(r, t)
        if stage is None:
            continue
        key = alert_key(r, stage)
        alerts.append({'key': key, 'id': r['id'], 'title': r['title'], 'note': r['note'], 'dateText': item['dateText'], 'when': item['when'],
                       'owner': item['owner'], 'own': own, 'over': item['over'], 'acked': key in r['acked'].split(',')})
    return {'alerts': alerts, 'count': sum(1 for a in alerts if not a['acked']), 'items': items, 'bell': bell.state(db, uid)}


# ------------------------------------------------------------------ writes (the same for the web and the tray)
def sweep(db):
    cutoff = (local_now().date() - timedelta(days=KEEP_DAYS)).isoformat()
    db.execute('DELETE FROM rm_items WHERE due_date < ?', (cutoff,))
    db.execute('DELETE FROM rm_people WHERE item_id NOT IN (SELECT id FROM rm_items)')


def write(db, uid, action, data):
    """Apply one action for a teacher. ValueError -> 400, LookupError -> 404."""
    if action == 'ack':
        keys = data.get('keys')
        if not isinstance(keys, list) or not 1 <= len(keys) <= 200 or any(not isinstance(k, str) or not KEY.fullmatch(k) for k in keys):
            raise ValueError('확인할 알림을 골라 주세요.')
        db.executemany('UPDATE rm_news SET acked=1 WHERE id=? AND staff_id=?', [(k, uid) for k in keys])
        bell.ack(db, uid, keys, local_now())
        duties.ack(db, uid, keys, local_now())
        for a in view(db, uid)['alerts']:
            if a['key'] in keys and not a['acked']:
                row = db.execute('SELECT acked FROM rm_people WHERE item_id=? AND staff_id=?', (a['id'], uid)).fetchone()
                kept = [k for k in row['acked'].split(',') if k][-MAX_LEADS:] + [a['key']]
                db.execute('UPDATE rm_people SET acked=? WHERE item_id=? AND staff_id=?', (','.join(kept), a['id'], uid))
        return None
    if action == 'bell':
        bell.choose(db, uid, data.get('minutes'))
        return None
    if action == 'save':
        rid = data.get('id')
        old = None
        if rid:
            old = _own(db, uid, rid)
        known = {p['id'] for p in directory(db)}
        if old and isinstance(data.get('people'), list):     # someone already on it who has since left the list just drops out
            gone = {r['staff_id'] for r in db.execute('SELECT staff_id FROM rm_people WHERE item_id=?', (rid,))} - known
            data = {**data, 'people': [p for p in data['people'] if not isinstance(p, str) or p not in gone]}
        item = clean(data, known, uid, old)
        at = stamp()
        if old:
            db.execute('UPDATE rm_items SET title=?, note=?, due_date=?, due_time=?, leads=?, closed=0, updated_at=? WHERE id=?',
                       (item['title'], item['note'], item['due_date'], item['due_time'], json.dumps(item['leads']), at, rid))
            before = {r['staff_id'] for r in db.execute('SELECT staff_id FROM rm_people WHERE item_id=?', (rid,))}
            for p in before - set(item['people']):
                db.execute('DELETE FROM rm_people WHERE item_id=? AND staff_id=?', (rid, p))
            new = set(item['people']) - before
            if (old['due_date'], old['due_time']) != (item['due_date'], item['due_time']):
                db.execute("UPDATE rm_people SET done_at=NULL, acked='' WHERE item_id=?", (rid,))   # a moved deadline asks everyone again
        else:
            if db.execute('SELECT COUNT(*) FROM rm_items WHERE owner=? AND closed=0', (uid,)).fetchone()[0] >= MAX_OPEN:
                raise ValueError(f'끝나지 않은 기한은 {MAX_OPEN}개까지 둘 수 있습니다. 끝난 것을 먼저 정리해 주세요.')
            sweep(db)
            rid, new = secrets.token_hex(8), set(item['people'])
            db.execute('INSERT INTO rm_items(id,owner,title,note,due_date,due_time,leads,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)',
                       (rid, uid, item['title'], item['note'], item['due_date'], item['due_time'], json.dumps(item['leads']), at, at))
        db.executemany('INSERT INTO rm_people(item_id, staff_id) VALUES(?,?)', [(rid, p) for p in sorted(new)])
        return rid
    if action == 'done':
        rid, done = data.get('id'), data.get('done', True)
        if not isinstance(rid, str) or not isinstance(done, bool):
            raise ValueError('기한을 골라 주세요.')
        if db.execute('UPDATE rm_news SET acked=1 WHERE id=? AND staff_id=?', (rid, uid)).rowcount:
            return rid          # trays before 1.2.10 show [완료] on news too
        cur = db.execute('UPDATE rm_people SET done_at=? WHERE item_id=? AND staff_id=?', (stamp() if done else None, rid, uid))
        if not cur.rowcount:
            raise LookupError('받은 기한이 없습니다. 만든 선생님이 지웠을 수 있습니다.')
        return rid
    if action in ('close', 'delete'):
        row = _own(db, uid, data.get('id'))
        if action == 'close':
            closed = data.get('closed', True)
            if not isinstance(closed, bool):
                raise ValueError('마감 값이 올바르지 않습니다.')
            db.execute('UPDATE rm_items SET closed=?, updated_at=? WHERE id=?', (int(closed), stamp(), row['id']))
        else:
            db.execute('DELETE FROM rm_people WHERE item_id=?', (row['id'],))
            db.execute('DELETE FROM rm_items WHERE id=?', (row['id'],))
        return row['id']
    raise LookupError('요청한 기능이 없습니다.')


def _own(db, uid, rid):
    row = db.execute('SELECT * FROM rm_items WHERE id=? AND owner=?', (rid, uid)).fetchone() if isinstance(rid, str) and ITEM_ID.fullmatch(rid) else None
    if not row:
        raise LookupError('내가 만든 기한이 아니거나 이미 지운 기한입니다.')
    return row


def _run(handler, db, uid, action, data):
    try:
        db.execute('BEGIN IMMEDIATE')
        rid = write(db, uid, action, data)
        db.commit()
    except LookupError as e:
        db.rollback()
        return handler.fail(404, str(e))
    except ValueError as e:
        db.rollback()
        return handler.fail(400, str(e))
    return handler.reply(200, {'id': rid, **view(db, uid)})


# ------------------------------------------------------------------ web (교직원 로그인)
def devices_of(db, uid):
    return [{'id': r['id'], 'name': r['name'], 'createdAt': r['created_at'], 'seenAt': r['seen_at']}
            for r in db.execute('SELECT * FROM rm_devices WHERE staff_id=? AND expires>? ORDER BY created_at', (uid, time.time()))]


def get(handler, db, path):
    if path != '/api/reminders/me':
        return handler.fail(404, '요청한 기능이 없습니다.')
    tier, _, me = staff.viewer_tier(handler, db)
    if not me:
        # An administrator who is also signed in as a teacher in this browser still has their own reminders.
        me = staff.current(handler, db)
    if not me:
        return handler.reply(200, {'signedIn': False, 'alerts': [], 'count': 0, 'items': [], 'people': [], 'devices': []})
    # The teacher's own CSRF token: while an administrator is signed in too, /api/staff/session leaves it out.
    return handler.reply(200, {'signedIn': True, 'me': me['id'], 'csrfToken': me['csrf'], **view(db, me['id']), 'people': directory(db), 'devices': devices_of(db, me['id'])})


def mutate(handler, db, path, data):
    me = staff.current(handler, db)
    if not me:
        return handler.fail(401, '교직원 로그인을 하면 기한 알림을 쓸 수 있습니다.')
    if not hmac.compare_digest(handler.headers.get('X-CSRF-Token', ''), me['csrf']):
        return handler.fail(403, '요청 인증을 확인할 수 없습니다. 다시 로그인하세요.')
    action = path.removeprefix('/api/reminders/')
    if action == 'code':
        code = ''.join(secrets.choice(CODE_CHARS) for _ in range(8))
        db.execute('DELETE FROM rm_codes WHERE expires<=? OR staff_id=?', (time.time(), me['id']))
        db.execute('INSERT INTO rm_codes VALUES(?,?,?)', (_hash(code), me['id'], time.time() + CODE_SECONDS))
        db.commit()
        return handler.reply(200, {'code': code, 'minutes': CODE_SECONDS // 60})
    if action == 'device-remove':
        db.execute('DELETE FROM rm_devices WHERE id=? AND staff_id=?', (str(data.get('id', '')), me['id']))
        db.commit()
        return handler.reply(200, {'devices': devices_of(db, me['id'])})
    return _run(handler, db, me['id'], action, data)


# ------------------------------------------------------------------ tray (/api/agent/*, bearer token)
def _hash(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _agent(handler, db):
    kind, _, token = handler.headers.get('Authorization', '').partition(' ')
    if kind != 'Bearer' or not 20 <= len(token) <= 100:
        return None
    row = db.execute('''SELECT d.*, s.payload FROM rm_devices d JOIN staff s ON s.id=d.staff_id
                        WHERE d.token_hash=? AND d.expires>? AND s.pw_hash IS NOT NULL AND s.pw_salt=d.pw_salt''',
                     (_hash(token), time.time())).fetchone()
    if not row or json.loads(row['payload']).get('active') is False:
        return None
    return row


AGENT_OUT = '이 PC의 연결이 끊어졌습니다. CampusView의 「기한 알림」에서 연결 번호를 다시 받아 주세요.'


def agent_get(handler, db, path):
    d = _agent(handler, db)
    if not d:
        return handler.fail(401, AGENT_OUT)
    if path == '/api/agent/timetable':          # 오르빗: only the lessons of this teacher
        return handler.reply(200, bell.my_weeks(db, d['staff_id'], local_now().date()))
    if path.startswith('/api/agent/school'):    # 오르빗: 학교 정보, 학사일정, 급식, 학급 시간표
        return schoolfeed.agent_get(handler, db, path)
    if path != '/api/agent/me':
        return handler.fail(404, '요청한 기능이 없습니다.')
    if d['seen_at'][:15] != stamp()[:15]:       # at most one write every ten minutes per computer
        db.execute('UPDATE rm_devices SET seen_at=? WHERE id=?', (stamp(), d['id']))
        db.commit()
    return handler.reply(200, {'me': d['staff_id'], 'name': json.loads(d['payload'])['name'], **view(db, d['staff_id']), 'people': directory(db)})


def agent_post(handler, db, path, data):
    if path == '/api/agent/connect':
        if not handler.store.allowed_attempt(handler.client_address[0]):
            return handler.fail(429, '연결 시도가 많습니다. 15분 뒤 다시 시도하세요.')
        code = re.sub(r'[\s-]', '', str(data.get('code', ''))).upper()
        try:
            name = _text(data.get('name'), 40, 'PC 이름') or 'PC'
        except ValueError as e:
            return handler.fail(400, str(e))
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('''SELECT c.staff_id, s.payload, s.pw_salt FROM rm_codes c JOIN staff s ON s.id=c.staff_id
                            WHERE c.code_hash=? AND c.expires>? AND s.pw_hash IS NOT NULL''', (_hash(code), time.time())).fetchone()
        if not row or json.loads(row['payload']).get('active') is False:
            db.commit()
            return handler.fail(401, '연결 번호가 맞지 않거나 10분이 지났습니다. CampusView에서 번호를 다시 받아 주세요.')
        token, uid = secrets.token_urlsafe(32), row['staff_id']
        db.execute('DELETE FROM rm_codes WHERE code_hash=?', (_hash(code),))
        old = db.execute('SELECT id FROM rm_devices WHERE staff_id=? ORDER BY created_at DESC, rowid DESC LIMIT -1 OFFSET ?', (uid, MAX_DEVICES - 1)).fetchall()
        db.executemany('DELETE FROM rm_devices WHERE id=?', [(r['id'],) for r in old])
        db.execute('INSERT INTO rm_devices VALUES(?,?,?,?,?,?,?,?)',
                   (secrets.token_hex(8), uid, _hash(token), name, row['pw_salt'], stamp(), stamp(), time.time() + DEVICE_DAYS * 86400))
        staff.log_access(db, handler, uid, '트레이 연결', name)
        db.commit()
        return handler.reply(200, {'token': token, 'name': json.loads(row['payload'])['name']})
    d = _agent(handler, db)
    if not d:
        return handler.fail(401, AGENT_OUT)
    if path == '/api/agent/disconnect':
        db.execute('DELETE FROM rm_devices WHERE id=?', (d['id'],))
        db.commit()
        return handler.reply(200, {'ok': True})
    return _run(handler, db, d['staff_id'], path.removeprefix('/api/agent/'), data)
