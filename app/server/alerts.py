"""학사일정 알림 and the NEIS school-calendar import.

Alerts
  A school keeps its calendar in 학교 생활 안내 → 학사일정 (staff_records kind 'event'). Each school decides in
  학교 설정 which events matter for the timetable ("알림 규칙"): a rule has a name, words looked for in the event's
  category or title, up to three lead times (days before the start), and who is told (the timetable officers and
  the administrator, plus chosen staff). When a lead time comes, the event shows on the web for those people until
  they press [확인]; the next lead time shows it again, and a moved event shows again. Windows notices (tray) are
  stage 4, so nothing here leaves the school server.

NEIS
  The administrator may connect the school once on the server: find the school by name, keep the NEIS open API
  key (encrypted with vault.py, never sent back to a browser), then import a school year of 학사일정. Daily NEIS
  rows are merged into date ranges, Saturday-closure rows are skipped, and a category is guessed from the name.
  Re-importing updates only the events NEIS wrote and nobody changed since: an event the administrator edited
  or deleted stays as the administrator left it. The import is shown first and applied only on a second call.
  The NEIS data is public school information; the request carries only the school code and the key.

Standard library only. Wired into server.py through bind(), initialize(), get(), mutate().
"""
import hashlib
import hmac
import json
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlsplit, parse_qs

tt = None
staff = None
schoolfeed = None     # set by server.py
TODAY = None          # tests pin the date

KEY = 'calendarAlerts'
NEIS_SCHOOL = 'neisSchool'
NEIS_KEY = 'neisKey'
NEIS_IMPORTED = 'neisImported'
NEIS_PENDING = 'neisPending'
NEIS_BASE = 'https://open.neis.go.kr/hub/'
TIMEOUT = 8
MAX_RESPONSE = 4 * 1024 * 1024
PENDING_SECONDS = 30 * 60
ACK_KEEP_DAYS = 400
NEIS_BY = 'NEIS'

RULE_ID = re.compile(r'[a-z0-9]{1,12}')
OFFICE = re.compile(r'[A-Z][0-9]{2}')
SCHOOL_CODE = re.compile(r'[0-9]{7}')
API_KEY = re.compile(r'[A-Za-z0-9]{10,64}')
YMD = re.compile(r'\d{8}')
_CTRL = re.compile(r'[\x00-\x1f\x7f]')

CATEGORIES = ('시험', '수능', '모의고사', '방학', '휴업일', '공휴일', '행사', '기타')


def bind(timetable_module, staff_module):
    global tt, staff
    tt, staff = timetable_module, staff_module


def today():
    return TODAY or date.today()


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def initialize(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS cal_alert_acks(who TEXT NOT NULL, key TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY(who, key));
    ''')


# ------------------------------------------------------------------ settings (학교마다 다름)
def default_settings():
    return {'enabled': True, 'rules': [
        {'id': 'exam', 'name': '지필평가', 'words': ['시험', '고사', '지필'], 'days': [14, 7, 1], 'managers': True, 'staff': [],
         'note': '시험 기간 시간표를 준비하세요.', 'on': True},
        {'id': 'csat', 'name': '수능·모의고사', 'words': ['수능', '대학수학능력', '모의', '학력평가'], 'days': [14, 1], 'managers': True,
         'staff': [], 'note': '그날 시간표와 휴업 여부를 확인하세요.', 'on': True},
        {'id': 'break', 'name': '방학·휴업일', 'words': ['방학', '휴업', '재량'], 'days': [7], 'managers': True, 'staff': [],
         'note': '수업이 없는 날과 바뀌는 시간표를 확인하세요.', 'on': True},
    ]}


def settings(db):
    row = db.execute('SELECT value FROM settings WHERE key=?', (KEY,)).fetchone()
    if not row:
        return default_settings()
    try:
        saved = json.loads(row['value'])
    except ValueError:
        return default_settings()
    out = default_settings()
    if isinstance(saved, dict):
        out.update({k: saved[k] for k in ('enabled', 'rules') if k in saved})
    return out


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


def clean_settings(data, db):
    if not isinstance(data, dict):
        raise ValueError('학사일정 알림 설정 형식이 올바르지 않습니다.')
    enabled = data.get('enabled', True)
    if not isinstance(enabled, bool):
        raise ValueError('알림 켜기 값이 올바르지 않습니다.')
    rules = data.get('rules')
    if not isinstance(rules, list) or len(rules) > 12:
        raise ValueError('알림 규칙은 12개까지 둘 수 있습니다.')
    known = {r['id'] for r in db.execute('SELECT id FROM staff')}
    out, ids = [], set()
    for r in rules:
        if not isinstance(r, dict):
            raise ValueError('알림 규칙 형식이 올바르지 않습니다.')
        rid = r.get('id') or secrets.token_hex(4)
        if not isinstance(rid, str) or not RULE_ID.fullmatch(rid) or rid in ids:
            raise ValueError('알림 규칙 번호가 올바르지 않습니다.')
        ids.add(rid)
        name = _text(r.get('name'), 30, '규칙 이름', True)
        words = r.get('words')
        if isinstance(words, str):
            words = [w for w in re.split(r'[,·\s]+', words) if w]
        if not isinstance(words, list) or not 1 <= len(words) <= 8:
            raise ValueError(f'「{name}」: 찾을 낱말을 1~8개 적어 주세요.')
        words = [_text(w, 20, '찾을 낱말', True) for w in words]
        days = r.get('days')
        if not isinstance(days, list) or not 1 <= len(days) <= 3 or \
                any(isinstance(d, bool) or not isinstance(d, int) or not 0 <= d <= 60 for d in days) or len(set(days)) != len(days):
            raise ValueError(f'「{name}」: 며칠 전에 알릴지 0~60 사이 숫자로 1~3개, 겹치지 않게 적어 주세요.')
        managers, on = r.get('managers', True), r.get('on', True)
        if not isinstance(managers, bool) or not isinstance(on, bool):
            raise ValueError(f'「{name}」: 받는 사람·켜기 값이 올바르지 않습니다.')
        people = r.get('staff') or []
        if not isinstance(people, list) or len(people) > 30 or any(not isinstance(p, str) or p not in known for p in people):
            raise ValueError(f'「{name}」: 받는 선생님은 교직원 명렬에서 30명까지 고를 수 있습니다.')
        if not managers and not people:
            raise ValueError(f'「{name}」: 받는 사람을 한 명 이상 정해 주세요.')
        out.append({'id': rid, 'name': name, 'words': words, 'days': sorted(days, reverse=True), 'managers': managers,
                    'staff': sorted(set(people)), 'note': _text(r.get('note'), 80, '알림 문구'), 'on': on})
    return {'enabled': enabled, 'rules': out}


# ------------------------------------------------------------------ matching and alerts
def _norm(s):
    return re.sub(r'\s+', '', str(s or '')).lower()


def matches(rule, event):
    hay = _norm(event.get('category')) + '|' + _norm(event.get('title'))
    return any(_norm(w) and _norm(w) in hay for w in rule['words'])


def stage_of(rule, start, end, t):
    """The lead time (days) that applies today, or None when it is too early or the event is over."""
    if t > end:
        return None
    stage = None
    for d in rule['days']:          # sorted from the longest lead time
        if t >= start - timedelta(days=d):
            stage = d
    return stage


def _events(db):
    out = []
    for e in staff.records(db, 'event'):
        try:
            start = date.fromisoformat(e['start'])
            end = date.fromisoformat(e.get('end') or e['start'])
        except (KeyError, ValueError):
            continue
        out.append((e, start, max(start, end)))
    return out


def alert_key(event, rule, stage, start, end):
    raw = f'{event["id"]}|{rule["id"]}|{stage}|{start.isoformat()}|{end.isoformat()}'
    return hashlib.sha256(raw.encode()).hexdigest()[:20]


def swaps_between(db, start, end):
    row = db.execute('''SELECT COUNT(*) FROM sw_changes c JOIN sw_bundles b ON b.id=c.bundle_id
                        WHERE b.status='approved' AND c.date BETWEEN ? AND ?''', (start.isoformat(), end.isoformat())).fetchone()
    return row[0]


def recipient(rule, ctx, managers):
    if ctx['tier'] == 'admin':
        return rule['managers']
    if ctx['tier'] != 'staff':
        return False
    return (rule['managers'] and ctx['uid'] in managers) or ctx['uid'] in rule['staff']


def _date_text(d):
    return f'{d.month}월 {d.day}일({"월화수목금토일"[d.weekday()]})'


def describe(db, e, rule, stage, start, end, t):
    left = (start - t).days
    return {'key': alert_key(e, rule, stage, start, end), 'eventId': e['id'], 'title': e['title'], 'category': e.get('category', ''),
            'start': start.isoformat(), 'end': end.isoformat(),
            'dateText': _date_text(start) + (f' ~ {_date_text(end)}' if end != start else ''),
            'daysLeft': left, 'when': '오늘' if left == 0 else (f'D-{left}' if left > 0 else '진행 중'),
            'rule': rule['name'], 'ruleId': rule['id'], 'stage': stage, 'note': rule['note'],
            'swaps': swaps_between(db, start, end)}


def alerts_for(db, ctx):
    """Every alert due today for this viewer (one per event: the first matching rule they receive), with acks."""
    s = settings(db)
    if not s['enabled'] or ctx['tier'] == 'public':
        return []
    managers = {p['id'] for p in tt.grants.holders(db, 'timetable')}
    t = today()
    acked = {r['key'] for r in db.execute('SELECT key FROM cal_alert_acks WHERE who=?', (ctx['uid'],))}
    out = []
    for e, start, end in _events(db):
        for rule in s['rules']:
            if not rule['on'] or not recipient(rule, ctx, managers) or not matches(rule, e):
                continue
            stage = stage_of(rule, start, end, t)
            if stage is not None:
                item = describe(db, e, rule, stage, start, end, t)
                item['acked'] = item['key'] in acked
                out.append(item)
            break
    return sorted(out, key=lambda a: (a['start'], a['title']))


def preview(db, s, horizon=200):
    """Upcoming events with the rule that catches each and when the first alert shows (for the settings screen)."""
    t, out = today(), []
    for e, start, end in _events(db):
        if end < t or start > t + timedelta(days=horizon):
            continue
        rule = next((r for r in s['rules'] if r['on'] and matches(r, e)), None)
        first = start - timedelta(days=rule['days'][0]) if rule else None
        out.append({'id': e['id'], 'title': e['title'], 'category': e.get('category', ''), 'start': start.isoformat(),
                    'end': end.isoformat(), 'dateText': _date_text(start) + (f' ~ {_date_text(end)}' if end != start else ''),
                    'rule': rule['name'] if rule else '', 'firstAlert': max(first, t).isoformat() if first else None})
    return sorted(out, key=lambda x: x['start'])


# ------------------------------------------------------------------ NEIS
def fetch_json(url):
    req = urllib.request.Request(url, headers={'Accept': 'application/json', 'User-Agent': 'CampusView-calendar'})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
        body = res.read(MAX_RESPONSE + 1)
    if len(body) > MAX_RESPONSE:
        raise ValueError('NEIS 응답이 너무 큽니다.')
    return json.loads(body.decode('utf-8'))


FETCH = fetch_json      # tests replace this; nothing in the tests reaches the internet

NEIS_ERRORS = {'ERROR-290': 'NEIS 인증키가 올바르지 않습니다. 인증키를 다시 확인해 주세요.',
               'ERROR-300': 'NEIS에 보낸 값이 빠졌습니다. 학교를 다시 골라 주세요.',
               'ERROR-310': 'NEIS가 요청을 알아보지 못했습니다.',
               'ERROR-337': 'NEIS 인증키의 하루 사용량을 넘었습니다. 내일 다시 시도해 주세요.',
               'INFO-300': '관리자가 이 NEIS 인증키 사용을 막았습니다.'}


class NeisError(Exception):
    pass


def neis_rows(service, params, key):
    """All rows of one NEIS open API service (up to 3 pages of 1000)."""
    rows = []
    for page in (1, 2, 3):
        q = {'Type': 'json', 'pIndex': page, 'pSize': 1000, **params}
        if key:
            q['KEY'] = key
        url = NEIS_BASE + service + '?' + urllib.parse.urlencode(q)
        try:
            body = FETCH(url)
        except (urllib.error.URLError, OSError, TimeoutError):
            raise NeisError('NEIS에 접속하지 못했습니다. 이 서버 PC가 인터넷에 연결되어 있는지 확인해 주세요. '
                            '학교 서버가 밖으로 나갈 수 없으면 학사일정은 지금처럼 직접 입력해 주세요.') from None
        except ValueError:
            raise NeisError('NEIS 응답을 읽지 못했습니다. 잠시 뒤 다시 시도해 주세요.') from None
        if not isinstance(body, dict):
            raise NeisError('NEIS 응답 형식이 예상과 다릅니다.')
        if 'RESULT' in body:
            code = str((body['RESULT'] or {}).get('CODE', ''))
            if code == 'INFO-200':
                return rows
            raise NeisError(NEIS_ERRORS.get(code, f'NEIS가 요청을 받지 않았습니다({code}).'))
        part = body.get(service)
        if not isinstance(part, list) or len(part) < 2 or not isinstance(part[1], dict):
            raise NeisError('NEIS 응답 형식이 예상과 다릅니다.')
        got = part[1].get('row') or []
        if not isinstance(got, list):
            raise NeisError('NEIS 응답 형식이 예상과 다릅니다.')
        rows += [r for r in got if isinstance(r, dict)]
        if len(got) < 1000:
            break
    return rows


def _s(v, limit):
    return _CTRL.sub(' ', v).strip()[:limit] if isinstance(v, str) else ''


def search_schools(name, key):
    rows = neis_rows('schoolInfo', {'SCHUL_NM': name}, key)
    out = []
    for r in rows[:30]:
        office, code = _s(r.get('ATPT_OFCDC_SC_CODE'), 3), _s(r.get('SD_SCHUL_CODE'), 7)
        if OFFICE.fullmatch(office) and SCHOOL_CODE.fullmatch(code):
            out.append({'office': office, 'code': code, 'name': _s(r.get('SCHUL_NM'), 60), 'officeName': _s(r.get('ATPT_OFCDC_SC_NM'), 40),
                        'kind': _s(r.get('SCHUL_KND_SC_NM'), 20), 'address': _s(r.get('ORG_RDNMA'), 120)})
    return out


def guess_category(name, closed):
    n = _norm(name)
    if '수능' in n or '대학수학능력' in n:
        return '수능'
    if '모의' in n or '학력평가' in n:
        return '모의고사'
    if any(w in n for w in ('고사', '시험', '지필')):
        return '시험'
    if '방학' in n:
        return '방학'
    if closed == '공휴일':
        return '공휴일'
    if '휴업' in n or '재량' in n or closed == '휴업일':
        return '휴업일'
    if any(w in n for w in ('입학', '졸업', '체육', '축제', '수학여행', '체험', '수련', '식')):
        return '행사'
    return '기타'


GRADE_FIELDS = ('ONE_GRADE_EVENT_YN', 'TW_GRADE_EVENT_YN', 'THREE_GRADE_EVENT_YN',
                'FR_GRADE_EVENT_YN', 'FIV_GRADE_EVENT_YN', 'SIX_GRADE_EVENT_YN')


def neis_events(rows, grades=3):
    """Daily NEIS rows -> events with date ranges (consecutive days, weekends bridged)."""
    days = []
    for r in rows:
        ymd, name = _s(r.get('AA_YMD'), 8), _s(r.get('EVENT_NM'), 100)
        if not YMD.fullmatch(ymd) or not name or '토요휴업' in _norm(name):
            continue
        try:
            d = date(int(ymd[:4]), int(ymd[4:6]), int(ymd[6:]))
        except ValueError:
            continue
        flags = [str(r.get(f) or '').upper() == 'Y' for f in GRADE_FIELDS[:grades]]
        who = '' if all(flags) or not any(flags) else '대상: ' + '·'.join(str(i + 1) for i, f in enumerate(flags) if f) + '학년'
        closed = _s(r.get('SBTR_DD_SC_NM'), 20)
        days.append((name, who, d, closed, _s(r.get('EVENT_CNTNT'), 120)))
    days.sort(key=lambda x: (x[0], x[1], x[2]))
    events = []
    for name, who, d, closed, content in days:
        last = events[-1] if events else None
        if last and last['_k'] == (name, who):
            gap = (d - last['_end']).days
            between = [last['_end'] + timedelta(days=k) for k in range(1, gap)]
            if gap == 0:
                continue
            if gap >= 1 and all(x.weekday() >= 5 for x in between):
                last['_end'] = d
                continue
        events.append({'_k': (name, who), '_start': d, '_end': d, 'title': name, 'closed': closed,
                       'note': ' · '.join(x for x in (who, content if content and content != name else '') if x)[:200]})
    out = []
    for e in events:
        start, end = e['_start'].isoformat(), e['_end'].isoformat()
        rid = 'n' + hashlib.sha256(f'{e["title"]}|{e["note"]}|{start}'.encode()).hexdigest()[:15]
        out.append({'id': rid, 'start': start, 'end': end if end != start else '', 'title': e['title'][:100],
                    'category': guess_category(e['title'], e['closed']), 'note': e['note']})
    return sorted(out, key=lambda e: (e['start'], e['title']))


def school_year(t=None):
    t = t or today()
    first = date(t.year if t.month >= 3 else t.year - 1, 3, 1)
    return first, date(first.year + 1, 3, 1) - timedelta(days=1)


def _setting(db, key, default=None):
    row = db.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
    if not row:
        return default
    try:
        return json.loads(row['value'])
    except ValueError:
        return default


def _put(db, key, value):
    db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (key, json.dumps(value, ensure_ascii=False)))


def neis_key(db, box):
    token = _setting(db, NEIS_KEY)
    if not token or not box:
        return None
    try:
        return box.decrypt(token)
    except Exception:
        return None


def neis_info(db, box):
    imported = _setting(db, NEIS_IMPORTED, {}) or {}
    return {'school': _setting(db, NEIS_SCHOOL), 'hasKey': bool(_setting(db, NEIS_KEY)),
            'keyReadable': neis_key(db, box) is not None if _setting(db, NEIS_KEY) else None,
            'feed': schoolfeed.state(db),
            'lastImport': imported.get('at'), 'lastRange': imported.get('range'), 'importedCount': len(imported.get('ids', {})),
            'yearFrom': school_year()[0].isoformat(), 'yearTo': school_year()[1].isoformat()}


def plan_import(db, fetched, lo, hi):
    """What applying the fetched events would do, keeping every event a person edited or deleted."""
    imported = (_setting(db, NEIS_IMPORTED, {}) or {}).get('ids', {})
    rows = {r['id']: r for r in db.execute("SELECT id, payload, updated_by FROM staff_records WHERE kind='event'")}
    new_ids = {e['id'] for e in fetched}
    add, update, same, kept, deleted_by_person, remove = [], [], [], [], [], []
    for e in fetched:
        row = rows.get(e['id'])
        if row is None:
            (deleted_by_person if e['id'] in imported else add).append(e)
        elif row['updated_by'] != NEIS_BY:
            kept.append(e)
        else:
            current = json.loads(row['payload'])
            (same if all(current.get(k, '') == e[k] for k in ('start', 'end', 'title', 'category', 'note')) else update).append(e)
    for rid, row in rows.items():
        if rid in imported and rid not in new_ids and row['updated_by'] == NEIS_BY:
            p = json.loads(row['payload'])
            if lo.isoformat() <= p.get('start', '') <= hi.isoformat():
                remove.append({'id': rid, **p})
    return {'add': add, 'update': update, 'same': len(same), 'kept': kept, 'deletedByPerson': deleted_by_person, 'remove': remove}


def apply_import(db, plan, fetched, lo, hi):
    stamp = now()
    imported = _setting(db, NEIS_IMPORTED, {}) or {}
    ids = dict(imported.get('ids', {}))
    count = db.execute("SELECT COUNT(*) FROM staff_records WHERE kind='event'").fetchone()[0]
    room = staff.LIMITS['event'] - count + len(plan['remove'])
    if len(plan['add']) > room:
        raise ValueError(f'학사일정은 {staff.LIMITS["event"]}개까지 저장할 수 있어 {len(plan["add"])}개를 더 넣을 수 없습니다. 지난 일정을 지운 뒤 다시 가져오세요.')
    for e in plan['remove']:
        db.execute("DELETE FROM staff_records WHERE kind='event' AND id=? AND updated_by=?", (e['id'], NEIS_BY))
        ids.pop(e['id'], None)
    for e in plan['add'] + plan['update']:
        pub, _ = staff.clean_record('event', e, db)
        db.execute('INSERT OR REPLACE INTO staff_records VALUES(?,?,?,?,?,?)',
                   ('event', e['id'], staff._dump(pub), None, stamp, NEIS_BY))
    for e in fetched:
        ids[e['id']] = e['start']
    # Forget ids of events long gone so the list does not grow without end.
    cutoff = (today() - timedelta(days=800)).isoformat()
    ids = {k: v for k, v in ids.items() if v >= cutoff}
    _put(db, NEIS_IMPORTED, {'at': stamp, 'range': [lo.isoformat(), hi.isoformat()], 'ids': ids})
    summary = {'added': len(plan['add']), 'updated': len(plan['update']), 'removed': len(plan['remove']),
               'kept': len(plan['kept']), 'deletedByPerson': len(plan['deletedByPerson'])}
    return summary


# ------------------------------------------------------------------ access
def context(handler, db):
    tier, label, me, manage = tt.roles(handler, db)
    if tier == 'admin':
        return {'tier': tier, 'uid': label, 'label': label, 'me': None, 'manage': True}
    if me:
        name = json.loads(me['payload'])['name']
        return {'tier': tier, 'uid': me['id'], 'label': f'{name}({me["id"]})', 'me': me, 'manage': manage}
    return {'tier': tier, 'uid': '', 'label': '', 'me': None, 'manage': False}


def _csrf_ok(handler, db, ctx):
    expected = handler.session(db)['csrf'] if ctx['tier'] == 'admin' else ctx['me']['csrf']
    return hmac.compare_digest(handler.headers.get('X-CSRF-Token', ''), expected)


def _staff_choices(db):
    return [{'id': p['id'], 'name': p['name'], 'dept': p.get('dept', '')}
            for p in sorted(staff.staff_public(db), key=lambda p: p['name']) if p.get('active') is not False]


# ------------------------------------------------------------------ reads
def get(handler, db, path):
    ctx = context(handler, db)
    if path == '/api/alerts/me':
        items = alerts_for(db, ctx)
        return handler.reply(200, {'today': today().isoformat(), 'alerts': items, 'count': sum(1 for a in items if not a['acked'])})
    if path == '/api/alerts/manage':
        if not ctx['manage']:
            return handler.fail(401 if ctx['tier'] == 'public' else 403, '관리자 또는 시간표 담당 선생님만 볼 수 있습니다.')
        s = settings(db)
        out = {'settings': s, 'defaults': default_settings(), 'isAdmin': ctx['tier'] == 'admin', 'today': today().isoformat(),
               'staff': _staff_choices(db), 'managers': [p['id'] for p in tt.grants.holders(db, 'timetable')], 'upcoming': preview(db, s),
               'categories': CATEGORIES}
        if ctx['tier'] == 'admin':
            out['neis'] = neis_info(db, handler.store.staff_vault)
            pending = _setting(db, NEIS_PENDING)
            out['neis']['pending'] = pending['summary'] if pending and pending.get('expires', 0) > time.time() else None
        return handler.reply(200, out)
    if path == '/api/alerts/categories':
        return handler.reply(200, {'categories': CATEGORIES})
    return handler.fail(404, '요청한 기능이 없습니다.')


# ------------------------------------------------------------------ writes
def mutate(handler, db, path, data):
    ctx = context(handler, db)
    if ctx['tier'] == 'public':
        return handler.fail(401, '로그인이 필요합니다.')
    if not _csrf_ok(handler, db, ctx):
        return handler.fail(403, '요청 인증을 확인할 수 없습니다. 다시 로그인하세요.')
    try:
        if path == '/api/alerts/ack':
            keys = data.get('keys')
            if not isinstance(keys, list) or not 1 <= len(keys) <= 100 or any(not isinstance(k, str) for k in keys):
                return handler.fail(400, '확인할 알림을 골라 주세요.')
            mine = {a['key'] for a in alerts_for(db, ctx)}
            stamp = now()
            for k in keys:
                if k in mine:
                    db.execute('INSERT OR REPLACE INTO cal_alert_acks VALUES(?,?,?)', (ctx['uid'], k, stamp))
            cutoff = (datetime.now(timezone.utc) - timedelta(days=ACK_KEEP_DAYS)).isoformat(timespec='seconds')
            db.execute('DELETE FROM cal_alert_acks WHERE at < ?', (cutoff,))
            db.commit()
            items = alerts_for(db, ctx)
            return handler.reply(200, {'alerts': items, 'count': sum(1 for a in items if not a['acked'])})
        if not ctx['manage']:
            return handler.fail(403, '관리자 또는 시간표 담당 선생님만 바꿀 수 있습니다.')
        if path == '/api/alerts/settings':
            if data.get('reset'):
                new = default_settings()
            else:
                new = clean_settings(data.get('settings'), db)
            old = settings(db)
            _put(db, KEY, new)
            tt.log(db, ctx['label'], '학사일정 알림 설정', _settings_summary(old, new))
            db.commit()
            return handler.reply(200, {'settings': new, 'upcoming': preview(db, new)})
        if not path.startswith('/api/alerts/neis/'):
            return handler.fail(404, '요청한 기능이 없습니다.')
        if ctx['tier'] != 'admin':
            return handler.fail(403, 'NEIS 연결과 학사일정 가져오기는 관리자만 할 수 있습니다.')
        return _neis(handler, db, ctx, path, data)
    except NeisError as e:
        return handler.fail(502, str(e))
    except ValueError as e:
        return handler.fail(400, str(e))


def _settings_summary(old, new):
    parts = ['켜짐' if new['enabled'] else '꺼짐']
    parts += [f'{r["name"]}({"·".join(str(d) for d in r["days"])}일 전{"" if r["on"] else ", 끔"})' for r in new['rules']]
    return ', '.join(parts)[:300]


def _neis(handler, db, ctx, path, data):
    box = handler.store.staff_vault
    if path == '/api/alerts/neis/search':
        name = _text(data.get('name'), 40, '학교 이름', True)
        typed = data.get('key')
        key = typed if isinstance(typed, str) and API_KEY.fullmatch(typed) else neis_key(db, box)
        return handler.reply(200, {'schools': search_schools(name, key), 'withKey': bool(key)})
    if path == '/api/alerts/neis/connect':
        school = data.get('school')
        if school is not None:
            if not isinstance(school, dict) or not OFFICE.fullmatch(str(school.get('office', ''))) or \
                    not SCHOOL_CODE.fullmatch(str(school.get('code', ''))):
                raise ValueError('NEIS에서 찾은 학교를 골라 주세요.')
            _put(db, NEIS_SCHOOL, {'office': school['office'], 'code': school['code'], 'name': _text(school.get('name'), 60, '학교 이름', True),
                                   'officeName': _text(school.get('officeName'), 40, '교육청'), 'address': _text(school.get('address'), 120, '주소'),
                                   'at': now()})
            tt.log(db, ctx['label'], 'NEIS 학교 연결', f'{school.get("name", "")} ({school["office"]}·{school["code"]})')
        if data.get('clearKey'):
            db.execute('DELETE FROM settings WHERE key=?', (NEIS_KEY,))
            tt.log(db, ctx['label'], 'NEIS 인증키 지움', '')
        elif data.get('key'):
            key = data['key']
            if not isinstance(key, str) or not API_KEY.fullmatch(key.strip()):
                raise ValueError('NEIS 인증키는 영문·숫자 10~64자입니다. 열린 데이터 광장에서 받은 키를 그대로 붙여 넣어 주세요.')
            if not box:
                return handler.fail(503, '암호화 키를 열 수 없어 인증키를 저장할 수 없습니다. 관리 화면의 암호화 키 안내를 먼저 확인해 주세요.')
            _put(db, NEIS_KEY, box.encrypt(key.strip()))
            tt.log(db, ctx['label'], 'NEIS 인증키 저장', '(값은 기록하지 않음)')
        db.commit()
        return handler.reply(200, {'neis': neis_info(db, box)})
    if path == '/api/alerts/neis/preview':
        school = _setting(db, NEIS_SCHOOL)
        if not school:
            raise ValueError('먼저 NEIS에서 우리 학교를 찾아 연결해 주세요.')
        lo, hi = school_year()
        if data.get('from') or data.get('to'):
            try:
                lo, hi = date.fromisoformat(str(data.get('from'))), date.fromisoformat(str(data.get('to')))
            except ValueError:
                raise ValueError('가져올 기간을 YYYY-MM-DD로 골라 주세요.') from None
        if hi < lo or (hi - lo).days > 400:
            raise ValueError('가져올 기간은 400일 이내로, 끝 날짜가 시작 날짜보다 늦게 골라 주세요.')
        key = neis_key(db, box)
        rows = neis_rows('SchoolSchedule', {'ATPT_OFCDC_SC_CODE': school['office'], 'SD_SCHUL_CODE': school['code'],
                                            'AA_FROM_YMD': lo.strftime('%Y%m%d'), 'AA_TO_YMD': hi.strftime('%Y%m%d')}, key)
        fetched = neis_events(rows)
        plan = plan_import(db, fetched, lo, hi)
        token = secrets.token_hex(12)
        summary = {'from': lo.isoformat(), 'to': hi.isoformat(), 'rows': len(rows), 'events': len(fetched), 'withKey': bool(key),
                   'add': [_brief(e) for e in plan['add']], 'update': [_brief(e) for e in plan['update']],
                   'remove': [_brief(e) for e in plan['remove']], 'kept': [_brief(e) for e in plan['kept']],
                   'deletedByPerson': [_brief(e) for e in plan['deletedByPerson']], 'same': plan['same']}
        _put(db, NEIS_PENDING, {'token': token, 'expires': time.time() + PENDING_SECONDS, 'from': lo.isoformat(), 'to': hi.isoformat(),
                                'fetched': fetched, 'summary': summary})
        db.commit()
        return handler.reply(200, {'token': token, 'summary': summary})
    if path == '/api/alerts/neis/apply':
        pending = _setting(db, NEIS_PENDING)
        token = data.get('token')
        if not pending or not isinstance(token, str) or not hmac.compare_digest(token, pending.get('token', '')) or \
                pending.get('expires', 0) < time.time():
            raise ValueError('미리 본 내용이 없거나 30분이 지났습니다. 다시 「NEIS에서 가져와 확인하기」를 눌러 주세요.')
        lo, hi = date.fromisoformat(pending['from']), date.fromisoformat(pending['to'])
        fetched = pending['fetched']
        plan = plan_import(db, fetched, lo, hi)     # worked out again: someone may have edited events meanwhile
        result = apply_import(db, plan, fetched, lo, hi)
        db.execute('DELETE FROM settings WHERE key=?', (NEIS_PENDING,))
        staff.log_change(db, ctx['label'], 'event', '-', 'NEIS 학사일정 가져오기', {}, result)
        tt.log(db, ctx['label'], 'NEIS 학사일정 가져오기',
               f'{lo.isoformat()}~{hi.isoformat()} 새 일정 {result["added"]}, 바뀜 {result["updated"]}, 빠짐 {result["removed"]}, '
               f'사람이 고쳐 그대로 둠 {result["kept"]}')
        if staff.bookings:
            staff.bookings.refresh(db)
        db.commit()
        return handler.reply(200, {'result': result, 'neis': neis_info(db, box)})
    return handler.fail(404, '요청한 기능이 없습니다.')


def _brief(e):
    return {'start': e.get('start', ''), 'end': e.get('end', ''), 'title': e.get('title', ''), 'category': e.get('category', '')}
