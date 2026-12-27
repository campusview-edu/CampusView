"""Date-specific timetable changes (확장 지시서 3단계: 날짜별 교체).

The confirmed NEIS timetable (timetable.py) stays as it is. Changes for particular dates are kept apart from it:

* A teacher puts one or more swaps (맞교체) or covers (보강) into a bundle. Each change is checked on a
  "practice timetable" (the base timetable for those dates, the changes already approved, and the earlier
  changes in the bundle) so that no teacher and no class ends up in two places at once.
* The teacher sends the bundle. Every other teacher it touches accepts or declines the changes that involve
  them. A decline sends the bundle back as 「고칠 것 있음」; when it is sent again, only the changes that are
  new are asked again.
* When everyone has accepted, the timetable officer approves (one or many bundles at once). Approval checks the
  bundle again against today's timetable and writes the changes for those dates. 「승인 취소」 takes them back.
* The officer (or the administrator) can also put changes straight in without asking anyone (「바로 반영」).
* A bundle that is not approved when its first lesson starts expires.
* The request form is a printable page, an .xlsx file, or the school's own HWPX form with {{표시}} filled in.

Everything a school may want differently lives in the 'swaps' setting (approval, expiry, form title and the
approval boxes). Standard library only, no network.
"""
import base64
import binascii
import hmac
import io
import json
import re
import secrets
import zipfile
from datetime import date, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

KEY = 'swaps'
tt = None
reminders = None
features = None
bookings = None          # set by server.py
hours = None             # set by server.py: the semester's first and last day
staff = None

STATUS = {'draft': '작성 중', 'asked': '수락 기다림', 'fix': '고칠 것 있음', 'agreed': '승인 기다림', 'approved': '승인됨',
          'rejected': '반려됨', 'cancelled': '취소됨', 'expired': '만료됨', 'revoked': '승인 취소됨'}
OPEN = ('asked', 'fix', 'agreed')
EDITABLE = ('draft', 'fix')
TYPES = {'swap': '교체', 'cover': '보강'}
# 보강 선생님을 늘어놓는 기준. 어느 것을 먼저 볼지는 학교가 정하고, 마지막은 언제나 이름순입니다.
COVER_ORDER = {'subject': '같은 교과', 'count': '이번 학기 보강 적은 순', 'today': '그날 수업 적은 순', 'week': '주당 시수 적은 순',
               'grade': '같은 학년 수업'}
MAX_ITEMS = 40
MAX_WEEKS = 26
MAX_TEXT = 200
TEMPLATE_MAX_BYTES = 5 * 1024 * 1024
TEMPLATE_MAX_UNZIPPED = 30 * 1024 * 1024
FORM_ROWS = 30
WEEKDAYS = '월화수목금토일'
ISO = re.compile(r'\d{4}-\d{2}-\d{2}')
CLS = re.compile(r'([1-9]|1[0-2])-([0-9]{1,2})')
KEY_TEXT = re.compile(r'[^\x00-\x1f\x7f]{1,40}')
ITEM_ID = re.compile(r'[0-9a-f]{8}')
_CTRL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')
TOKEN = re.compile(r'\{(?:<[^>]*>)*\{((?:[^{}<]|<[^>]*>){1,400}?)\}(?:<[^>]*>)*\}')

# Tests set these to pin the clock; a school's server uses its own local time.
TODAY = None
NOW = None


def bind(timetable_module, staff_module):
    global tt, staff
    tt, staff = timetable_module, staff_module


def today():
    return TODAY or date.today()


def local_now():
    return NOW or datetime.now()


def stamp():
    return tt.now()


def initialize(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS sw_bundles(id INTEGER PRIMARY KEY AUTOINCREMENT, status TEXT NOT NULL, direct INTEGER NOT NULL,
            owner TEXT NOT NULL, owner_name TEXT NOT NULL, reason TEXT NOT NULL, items TEXT NOT NULL, created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL, sent_at TEXT, first_at TEXT, decided_at TEXT, decided_by TEXT, note TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS sw_bundles_status ON sw_bundles(status);
        CREATE TABLE IF NOT EXISTS sw_answers(bundle_id INTEGER NOT NULL, item_id TEXT NOT NULL, staff_id TEXT NOT NULL,
            answer TEXT NOT NULL, comment TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY(bundle_id, item_id, staff_id));
        CREATE TABLE IF NOT EXISTS sw_changes(bundle_id INTEGER NOT NULL, seq INTEGER NOT NULL, date TEXT NOT NULL, period INTEGER NOT NULL,
            cls TEXT NOT NULL, grade INTEGER NOT NULL, before_id TEXT NOT NULL, before_name TEXT NOT NULL, before_subject TEXT NOT NULL,
            after_id TEXT NOT NULL, after_name TEXT NOT NULL, after_subject TEXT NOT NULL, kind TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS sw_changes_date ON sw_changes(date);
        CREATE TABLE IF NOT EXISTS sw_template(id INTEGER PRIMARY KEY CHECK(id = 1), name TEXT NOT NULL, data BLOB NOT NULL,
            tokens TEXT NOT NULL, uploaded_at TEXT NOT NULL, uploaded_by TEXT NOT NULL);
    ''')


# ------------------------------------------------------------------ settings (학교마다 다름)
def default_settings():
    return {'requests': 'on', 'approval': 'manager', 'expire': 'lesson', 'title': '수업 교체 신청서',
            'signers': ['담당', '부장', '교감', '교장'], 'coverOrder': list(COVER_ORDER)}


def settings(db):
    row = db.execute('SELECT value FROM settings WHERE key=?', (KEY,)).fetchone()
    out = default_settings()
    if row:
        try:
            saved = json.loads(row['value'])
            if isinstance(saved, dict):
                out.update({k: v for k, v in saved.items() if k in out})
                out['coverOrder'] = [k for k in out['coverOrder'] if k in COVER_ORDER]      # one from another version is left out
        except ValueError:
            pass
    return out


def clean_settings(data, current):
    if not isinstance(data, dict) or set(data) - set(default_settings()):
        raise ValueError('교체 설정 형식이 올바르지 않습니다.')
    out = dict(current)
    choices = {'requests': ('on', 'off'), 'approval': ('manager', 'agreed'), 'expire': ('lesson', 'day')}
    for k, allowed in choices.items():
        if k in data:
            if data[k] not in allowed:
                raise ValueError('교체 설정 값이 올바르지 않습니다.')
            out[k] = data[k]
    if 'title' in data:
        title = _CTRL.sub('', data['title']).strip() if isinstance(data['title'], str) else ''
        if not title or len(title) > 40:
            raise ValueError('신청서 제목은 40자 이내로 적으세요.')
        out['title'] = title
    if 'signers' in data:
        s = data['signers']
        if not isinstance(s, list) or len(s) > 6 or not all(isinstance(x, str) and 0 < len(x.strip()) <= 10 for x in s):
            raise ValueError('결재란은 6칸까지, 칸마다 10자 이내로 적으세요.')
        out['signers'] = [_CTRL.sub('', x).strip() for x in s]
    if 'coverOrder' in data:
        order = data['coverOrder']
        if not isinstance(order, list) or not all(isinstance(x, str) and x in COVER_ORDER for x in order) or len(set(order)) != len(order):
            raise ValueError('보강 선생님 추천 순서가 올바르지 않습니다.')
        out['coverOrder'] = order
    return out


# ------------------------------------------------------------------ the practice timetable
def key_of(x):
    return x['teacherId'] or x['teacher']


def lesson(x):
    """A cell a swap or cover can move: an ordinary lesson with a teacher (not a block, 창체 or 동아리)."""
    return x['kind'] == '수업' and not x['block'] and x['teacher'] and x['cls']


def fmt(iso):
    d = date.fromisoformat(iso)
    return f'{d.month}월 {d.day}일({WEEKDAYS[d.weekday()]})'


class Plan:
    """The timetable on any date: the base timetable for that weekday, then the approved changes for that date in the
    order they were approved. A change whose cell no longer matches (a new base timetable, or an earlier change taken
    back) is stale and skipped."""

    def __init__(self, by_day, approved=(), weeks=None):
        self.weeks = weeks          # Weeks: a date before or after the current timetable uses the one of that day
        self.by_day, self.days, self.approved, self.applied, self.stale = by_day, {}, {}, {}, {}
        for ch in approved:
            self.approved.setdefault(ch['date'], []).append(ch)

    def week_of(self, iso):
        return self.weeks.on(iso) if self.weeks else self.by_day

    def day(self, iso):
        if iso not in self.days:
            self.days[iso] = [dict(x, changed=False) for x in self.week_of(iso).get(date.fromisoformat(iso).weekday(), [])]
            for ch in self.approved.get(iso, []):
                (self.applied if self.apply(ch) else self.stale).setdefault(iso, []).append(ch)
        return self.days[iso]

    def find(self, iso, period, cls, key):
        for x in self.day(iso):
            if x['period'] == period and x['cls'] == cls and lesson(x) and key_of(x) == key:
                return x
        return None

    def lessons_at(self, iso, period, cls):
        return [x for x in self.day(iso) if x['period'] == period and x['cls'] == cls and lesson(x)]

    def busy(self, iso, period, key):
        return [x for x in self.day(iso) if x['period'] == period and x['teacher'] and key_of(x) == key]

    def apply(self, ch):
        x = self.find(ch['date'], ch['period'], ch['cls'], ch['beforeKey'])
        if not x:
            return False
        x.update(teacher=ch['afterName'], teacherId=ch['afterId'], subject=ch['afterSubject'], changed=True)
        return True

    def clashes(self, iso, period):
        """Teachers in two classes, and classes with two teachers, at one period on one date."""
        out, by_teacher, by_class = [], {}, {}
        for x in self.day(iso):
            if x['period'] != period or x['kind'] != '수업':
                continue
            if x['teacher']:
                by_teacher.setdefault(key_of(x), []).append(x)
            if x['cls']:
                by_class.setdefault(x['cls'], []).append(x)
        for items in by_teacher.values():
            classes = sorted({i['cls'] for i in items})
            if len(classes) > 1 and any(i['changed'] for i in items):
                out.append(f'{fmt(iso)} {period}교시에 {items[0]["teacher"]} 선생님이 {", ".join(classes)}에 함께 들어갑니다.')
        for cls, items in by_class.items():
            teachers = sorted({i['teacher'] for i in items if i['teacher']})
            if len(teachers) > 1 and any(i['changed'] for i in items) and not any(i['block'] for i in items):
                out.append(f'{fmt(iso)} {period}교시 {cls}에 {", ".join(teachers)} 선생님이 함께 들어갑니다.')
        return out


def _by_day(db, row):
    by_day = {}
    if row:
        for x in tt.slots_of(db, row['id']):
            by_day.setdefault(x['day'], []).append(x)
    return by_day


class Weeks:
    """The confirmed timetables by date: past ones, the current one and the planned one. Each is read when first asked for."""

    def __init__(self, db):
        self.db, self.line, self.read, self.now = db, tt.line(db), {}, tt.settings(db)

    def row(self, iso):
        return tt.on_day(self.line, iso)

    def settings(self, iso):
        return tt.with_hours(self.now, self.row(iso))

    def on(self, iso):
        row = self.row(iso)
        key = row['id'] if row else None
        if key not in self.read:
            self.read[key] = _by_day(self.db, row)
        return self.read[key]


def base(db, iso=''):
    """The timetable in use now or, with a date, the one of that day."""
    row = Weeks(db).row(iso) if iso else tt.version(db, status='current')
    return row, _by_day(db, row)


def change_row(r):
    return {'date': r['date'], 'period': r['period'], 'cls': r['cls'], 'grade': r['grade'],
            'beforeKey': r['before_id'] or r['before_name'], 'beforeId': r['before_id'], 'beforeName': r['before_name'],
            'beforeSubject': r['before_subject'], 'afterId': r['after_id'], 'afterName': r['after_name'],
            'afterSubject': r['after_subject'], 'kind': r['kind'], 'bundleId': r['bundle_id']}


def approved_changes(db, exclude=None):
    rows = db.execute('''SELECT c.* FROM sw_changes c JOIN sw_bundles b ON b.id = c.bundle_id WHERE b.status = 'approved'
                         ORDER BY b.decided_at, b.id, c.seq''').fetchall()
    return [change_row(r) for r in rows if r['bundle_id'] != exclude]


def cover_counts(db, start, end):
    """{teacher key: {'name', 'count'}}: approved 보강 periods between two dates. When a covered lesson is covered again only
    the teacher who ends up with it counts, and a lesson that comes back to its own teacher counts for nobody."""
    held = {}
    for ch in approved_changes(db):
        if ch['kind'] != '보강' or not start <= ch['date'] <= end:
            continue
        cell, after = (ch['date'], ch['period'], ch['cls']), ch['afterId'] or ch['afterName']
        first = held.pop((*cell, ch['beforeKey']), (ch['beforeKey'],))[0]
        if after != first:
            held[(*cell, after)] = (first, ch['afterName'])
    out, seen = {}, set()
    for (iso, period, _, key), (_, name) in held.items():
        if (key, iso, period) not in seen:
            seen.add((key, iso, period))
            out.setdefault(key, {'name': name, 'count': 0})['count'] += 1
    return out


def build_plan(db, dates=(), exclude=None, by_day=None):
    """(plan, applied, stale) with the approved changes on the given dates already worked out."""
    if by_day is None:
        by_day = base(db)[1]
    plan = Plan(by_day, approved_changes(db, exclude), Weeks(db))
    applied, stale = [], []
    for d in sorted(set(dates)):
        plan.day(d)
        applied += plan.applied.get(d, [])
        stale += plan.stale.get(d, [])
    return plan, applied, stale


# ------------------------------------------------------------------ items: one swap or cover (매주 반복 가능)
def _iso(v, what):
    if not isinstance(v, str) or not ISO.fullmatch(v):
        raise ValueError(f'{what}을 고르세요.')
    try:
        date.fromisoformat(v)
    except ValueError:
        raise ValueError(f'{what}이 올바르지 않습니다.') from None
    return v


def _period(v):
    if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= tt.MAX_PERIODS:
        raise ValueError('교시를 고르세요.')
    return v


def shifts(item):
    first = date.fromisoformat(item['date'])
    last = date.fromisoformat(item.get('until') or item['date'])
    return [timedelta(days=7 * k) for k in range((last - first).days // 7 + 1)]


def changes_of(item):
    out = []
    for shift in shifts(item):
        d1 = (date.fromisoformat(item['date']) + shift).isoformat()
        a = item['teacher']
        if item['type'] == 'swap':
            b = item['teacher2']
            d2 = (date.fromisoformat(item['date2']) + shift).isoformat()
            out.append({'date': d1, 'period': item['period'], 'cls': item['cls'], 'grade': item['grade'],
                        'beforeKey': a['key'], 'beforeId': a['id'], 'beforeName': a['name'], 'beforeSubject': item['subject'],
                        'afterId': b['id'], 'afterName': b['name'], 'afterSubject': item['subject2'], 'kind': '교체'})
            out.append({'date': d2, 'period': item['period2'], 'cls': item['cls'], 'grade': item['grade'],
                        'beforeKey': b['key'], 'beforeId': b['id'], 'beforeName': b['name'], 'beforeSubject': item['subject2'],
                        'afterId': a['id'], 'afterName': a['name'], 'afterSubject': item['subject'], 'kind': '교체'})
        else:
            c = item['cover']
            out.append({'date': d1, 'period': item['period'], 'cls': item['cls'], 'grade': item['grade'],
                        'beforeKey': a['key'], 'beforeId': a['id'], 'beforeName': a['name'], 'beforeSubject': item['subject'],
                        'afterId': c['id'], 'afterName': c['name'], 'afterSubject': item['subject'], 'kind': '보강'})
    return out


def people(item):
    out = [item['teacher']]
    out.append(item['teacher2'] if item['type'] == 'swap' else item['cover'])
    return out


def parties(item, owner):
    """Who must accept this change: everyone in it but the person asking."""
    return [p for p in people(item) if p['id'] and p['id'] != owner]


def check_date(s, row, iso, period, grade, earliest):
    d = date.fromisoformat(iso)
    if d.weekday() >= s['days']:
        raise ValueError(f'{fmt(iso)}은 수업하는 요일이 아닙니다.')
    if period > tt.periods_for(s, grade, d.weekday()):
        raise ValueError(f'{fmt(iso)}에는 {grade}학년 {period}교시가 없습니다.')
    if row and row['base_date'] and iso < row['base_date']:
        raise ValueError(f'{fmt(iso)}은 지금 시간표의 기준일({row["base_date"]}) 전입니다.')
    if earliest and iso < earliest:
        raise ValueError(f'{fmt(iso)}은 지난 날짜입니다.')


def apply_item(plan, item, s, row, earliest):
    """Put one item on the practice timetable, or raise ValueError saying why it does not fit."""
    chs = changes_of(item)
    for ch in chs:
        check_date(plan.weeks.settings(ch['date']) if plan.weeks else s, row, ch['date'], ch['period'], ch['grade'], earliest)
    for ch in chs:
        if not plan.apply(ch):
            raise ValueError(f'{fmt(ch["date"])} {ch["period"]}교시 {ch["cls"]}은 이제 {ch["beforeName"]} 선생님 수업이 아닙니다.')
    for d, p in sorted({(ch['date'], ch['period']) for ch in chs}):
        found = plan.clashes(d, p)
        if found:
            raise ValueError(found[0])
    return chs


def who_is(db, plan, iso, key):
    """id and name for a teacher key (staff id, or the name of a teacher who is not in the staff list)."""
    for p in staff.staff_public(db):
        if p['id'] == key:
            return {'key': key, 'id': key, 'name': p['name']}
    for x in plan.day(iso):
        if x['teacher'] and key_of(x) == key:
            return {'key': key, 'id': x['teacherId'], 'name': x['teacher']}
    return None


def new_item(db, plan, data):
    """Turn what the screen sends into a stored item, reading names and subjects from the practice timetable."""
    if not isinstance(data, dict) or data.get('type') not in TYPES:
        raise ValueError('교체인지 보강인지 고르세요.')
    cls = data.get('cls')
    if not isinstance(cls, str) or not CLS.fullmatch(cls):
        raise ValueError('학급을 고르세요.')
    d1, p1 = _iso(data.get('date'), '날짜'), _period(data.get('period'))
    key = data.get('teacher')
    if not isinstance(key, str) or not KEY_TEXT.fullmatch(key):
        raise ValueError('바꿀 수업을 고르세요.')
    a = plan.find(d1, p1, cls, key)
    if not a:
        raise ValueError(f'{fmt(d1)} {p1}교시 {cls}에 그 선생님 수업이 없습니다.')
    item = {'id': secrets.token_hex(4), 'type': data['type'], 'cls': cls, 'grade': a['grade'], 'date': d1, 'period': p1,
            'teacher': {'key': key, 'id': a['teacherId'], 'name': a['teacher']}, 'subject': a['subject'], 'until': ''}
    until = data.get('until') or ''
    if until:
        until = _iso(until, '반복 끝 날짜')
        if until < d1 or (date.fromisoformat(until) - date.fromisoformat(d1)).days > 7 * (MAX_WEEKS - 1):
            raise ValueError(f'매주 반복은 첫 날짜부터 {MAX_WEEKS}주 안에서 정하세요.')
        item['until'] = until
    if data['type'] == 'swap':
        d2, p2 = _iso(data.get('date2'), '바꿀 날짜'), _period(data.get('period2'))
        if (d2, p2) == (d1, p1):
            raise ValueError('서로 다른 시간을 고르세요.')
        if abs((date.fromisoformat(d2) - date.fromisoformat(d1)).days) > 6:
            raise ValueError('맞교체는 일주일 안의 두 시간끼리 하세요.')
        key2 = data.get('teacher2')
        if key2 is not None and (not isinstance(key2, str) or not KEY_TEXT.fullmatch(key2)):
            raise ValueError('바꿀 상대 수업을 고르세요.')
        cands = [x for x in plan.lessons_at(d2, p2, cls) if key2 is None or key_of(x) == key2]
        if len(cands) != 1:
            raise ValueError(f'{fmt(d2)} {p2}교시 {cls}에서 바꿀 수업을 찾지 못했습니다.')
        b = cands[0]
        if key_of(b) == key:
            raise ValueError('같은 선생님 수업끼리는 바꿀 수 없습니다.')
        item.update(date2=d2, period2=p2, teacher2={'key': key_of(b), 'id': b['teacherId'], 'name': b['teacher']}, subject2=b['subject'])
    else:
        key3 = data.get('cover')
        if not isinstance(key3, str) or not KEY_TEXT.fullmatch(key3):
            raise ValueError('보강할 선생님을 고르세요.')
        c = who_is(db, plan, d1, key3)
        if not c:
            raise ValueError('보강할 선생님을 교직원 명렬에서 고르세요.')
        if c['key'] == key:
            raise ValueError('수업하는 선생님 말고 다른 선생님을 고르세요.')
        item['cover'] = c
    return item


def describe_item(item):
    a = item['teacher']
    if item['type'] == 'swap':
        b = item['teacher2']
        text = (f'{item["cls"]} {fmt(item["date"])} {item["period"]}교시 {item["subject"]}({a["name"]}) ↔ '
                f'{fmt(item["date2"])} {item["period2"]}교시 {item["subject2"]}({b["name"]})')
    else:
        text = f'{item["cls"]} {fmt(item["date"])} {item["period"]}교시 {item["subject"]}({a["name"]}) → 보강 {item["cover"]["name"]}'
    if item.get('until'):
        text += f' · 매주 {fmt(item["until"])}까지'
    return text


# ------------------------------------------------------------------ bundles
def bundle(db, bid):
    return db.execute('SELECT * FROM sw_bundles WHERE id=?', (bid,)).fetchone() if isinstance(bid, int) else None


def items_of(b):
    return json.loads(b['items'])


def answers_of(db, bid):
    return {(r['item_id'], r['staff_id']): dict(r) for r in db.execute('SELECT * FROM sw_answers WHERE bundle_id=?', (bid,))}


def dates_of(items):
    return sorted({ch['date'] for i in items for ch in changes_of(i)})


def form_rows(items):
    rows = []
    for i in items:
        for ch in changes_of(i):
            rows.append({'date': ch['date'], 'dateText': fmt(ch['date']), 'period': ch['period'], 'cls': ch['cls'],
                         'before': f'{ch["beforeSubject"]} {ch["beforeName"]}', 'after': f'{ch["afterSubject"]} {ch["afterName"]}',
                         'kind': ch['kind']})
    return sorted(rows, key=lambda r: (r['date'], r['period'], r['cls']))


def describe(db, b, ctx=None):
    items, ans = items_of(b), answers_of(db, b['id'])
    uid = ctx['uid'] if ctx else ''
    out_items = []
    waiting_me = []
    for i in items:
        ps = []
        for p in parties(i, b['owner']) if not b['direct'] else []:
            a = ans.get((i['id'], p['id']))
            ps.append({'id': p['id'], 'name': p['name'], 'answer': a['answer'] if a else '', 'comment': a['comment'] if a else '',
                       'at': a['at'] if a else ''})
            if p['id'] == uid and not a and b['status'] in ('asked', 'fix'):
                waiting_me.append(i['id'])
        out_items.append({**i, 'text': describe_item(i), 'parties': ps})
    mine = ctx is not None and b['owner'] == uid
    manage = bool(ctx and ctx['manage'])
    return {'id': b['id'], 'status': b['status'], 'statusLabel': STATUS[b['status']], 'direct': bool(b['direct']),
            'owner': b['owner'], 'ownerName': b['owner_name'], 'reason': b['reason'], 'items': out_items,
            'createdAt': b['created_at'], 'sentAt': b['sent_at'], 'firstAt': b['first_at'], 'decidedAt': b['decided_at'],
            'decidedBy': b['decided_by'], 'note': b['note'], 'rows': form_rows(items), 'dates': dates_of(items),
            'canEdit': mine and b['status'] in EDITABLE, 'canCancel': mine and b['status'] in OPEN,
            'canDecide': manage and b['status'] in OPEN, 'canRevoke': manage and b['status'] == 'approved',
            'waitingMe': waiting_me}


def visible(db, b, ctx):
    if ctx['manage'] or b['owner'] == ctx['uid']:
        return True
    return b['status'] != 'draft' and any(p['id'] == ctx['uid'] for i in items_of(b) for p in parties(i, b['owner']))


def practice(db, b):
    """The practice timetable for a bundle (approved changes on every date) and its items, not yet applied."""
    row, by_day = base(db)
    plan, _, _ = build_plan(db, exclude=b['id'] if b else None, by_day=by_day)
    return row, plan, items_of(b) if b else []


def earliest_for(b):
    return None if b['direct'] else today().isoformat()


def recheck(db, b, s):
    """Check a whole bundle again on today's timetable. Returns the changes, or raises ValueError."""
    row, plan, items = practice(db, b)
    if not row:
        raise ValueError('확정된 시간표가 없습니다.')
    out = []
    for i in items:
        try:
            out += apply_item(plan, i, s, row, earliest_for(b))
        except ValueError as e:
            raise ValueError(f'{describe_item(i)}: {e}') from None
    return out


def first_lesson(db, changes, mode):
    starts, weeks = [], Weeks(db)
    for ch in changes:
        tts = weeks.settings(ch['date'])
        t = tts['times'][ch['period'] - 1] if mode == 'lesson' and ch['period'] <= len(tts['times']) and tts['times'][ch['period'] - 1] else '00:00'
        starts.append(f'{ch["date"]}T{t}')
    return min(starts) if starts else None


def sweep(db):
    """Bundles nobody approved before their first lesson start expire (checked whenever someone asks)."""
    now = local_now().strftime('%Y-%m-%dT%H:%M')
    rows = db.execute(f"SELECT id, owner_name FROM sw_bundles WHERE status IN ({','.join('?' * len(OPEN))}) AND first_at IS NOT NULL AND first_at <= ?",
                      (*OPEN, now)).fetchall()
    for r in rows:
        db.execute("UPDATE sw_bundles SET status='expired', updated_at=? WHERE id=?", (stamp(), r['id']))
        tt.log(db, '(자동)', '교체 만료', f'#{r["id"]} {r["owner_name"]} · 승인 전에 첫 수업 시각이 지남')
        tell_step(db, r['id'], 'agreed')
    if rows:
        db.commit()


def approve(db, b, by, s):
    changes = recheck(db, b, s)
    db.execute('DELETE FROM sw_changes WHERE bundle_id=?', (b['id'],))
    db.executemany('INSERT INTO sw_changes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                   [(b['id'], n, c['date'], c['period'], c['cls'], c['grade'], c['beforeId'], c['beforeName'], c['beforeSubject'],
                     c['afterId'], c['afterName'], c['afterSubject'], c['kind']) for n, c in enumerate(changes)])
    db.execute("UPDATE sw_bundles SET status='approved', decided_at=?, decided_by=?, updated_at=? WHERE id=?", (stamp(), by, stamp(), b['id']))
    tell(db, b['id'], changes)
    if bookings:
        bookings.refresh(db, {c['date'] for c in changes})
    tt.log(db, by, '교체 승인' if not b['direct'] else '교체 바로 반영',
           f'#{b["id"]} {b["owner_name"]} · {len(items_of(b))}건 · {", ".join(fmt(d) for d in dates_of(items_of(b))[:5])}')


def settle(db, b, s, tts):
    """After an answer: anyone declined -> 고칠 것 있음; everyone accepted -> 승인 기다림 (or approved, if the school says so)."""
    b = bundle(db, b['id'])
    ans = answers_of(db, b['id'])
    needed = [(i['id'], p['id']) for i in items_of(b) for p in parties(i, b['owner'])]
    if any(ans.get(k, {}).get('answer') == 'no' for k in needed):
        status = 'fix'
    elif all(ans.get(k, {}).get('answer') == 'yes' for k in needed):
        status = 'agreed'
    else:
        status = 'asked'
    if status != b['status']:
        db.execute('UPDATE sw_bundles SET status=?, updated_at=? WHERE id=?', (status, stamp(), b['id']))
    if status == 'agreed' and s['approval'] == 'agreed':
        approve(db, bundle(db, b['id']), '(모두 수락해 바로 반영)', tts)
    return bundle(db, b['id'])


# ------------------------------------------------------------------ telling the teachers
def upcoming(db):
    return sorted({r['date'] for r in db.execute("SELECT DISTINCT c.date FROM sw_changes c JOIN sw_bundles b ON b.id=c.bundle_id "
                                                 "WHERE b.status='approved' AND c.date>=?", (today().isoformat(),))})


def standing(db):
    """The approved changes still to come that fit the timetable of their day."""
    return build_plan(db, upcoming(db))[1]


def tell_moved(db, before):
    """After another timetable was confirmed: tell the teachers whose approved changes no longer fit, or fit again.
    Returns how many no longer fit."""
    after = standing(db)
    lost, back = [c for c in before if c not in after], [c for c in after if c not in before]
    for tag, changes, title, what in (('lost', lost, '승인된 교체가 새 시간표와 맞지 않아 빠졌습니다', '교체가 빠져 그날 시간표대로 수업합니다'),
                                      ('back', back, '빠졌던 교체가 다시 들어갔습니다', '교체한 대로 수업합니다')):
        lines = {}
        for c in sorted(changes, key=lambda c: (c['date'], c['period'], c['cls'])):
            for uid in {c['beforeId'], c['afterId']} - {''}:
                lines.setdefault(uid, []).append(f'{fmt(c["date"])} {c["period"]}교시 {c["cls"]} {c["beforeSubject"]}: {what}')
        for uid, mine in lines.items():
            if reminders:
                more = f'\n외 {len(mine) - 6}건은 시간표에서 확인해 주세요.' if len(mine) > 6 else ''
                reminders.notify(db, uid, f'swap:{tag}', title, '\n'.join(mine[:6]) + more, max(c['date'] for c in changes))
    return len(lost)


def tell_step(db, bid, was, note=''):
    """After a bundle moved on from status `was`: tell whoever has to do something next, and take back what is settled."""
    b = bundle(db, bid)
    if not reminders or not b or b['direct']:
        return
    status, items, ans = b['status'], items_of(b), answers_of(db, bid)
    left = {}
    for i in items if status in ('asked', 'fix') else ():
        for p in parties(i, b['owner']):
            if (i['id'], p['id']) not in ans:
                left.setdefault(p['id'], []).append(describe_item(i))
    until = max(dates_of(items), default='')
    ask, ok, back = (f'{k}:{bid}' for k in ('swapask', 'swapok', 'swapback'))
    for r in db.execute('SELECT DISTINCT staff_id FROM rm_news WHERE tag=? AND acked=0', (ask,)).fetchall():
        if r['staff_id'] not in left:
            db.execute('DELETE FROM rm_news WHERE tag=? AND staff_id=? AND acked=0', (ask, r['staff_id']))
    if status != 'agreed':
        db.execute('DELETE FROM rm_news WHERE tag=? AND acked=0', (ok,))
    if status in ('asked', 'cancelled', 'approved'):
        db.execute('DELETE FROM rm_news WHERE tag=? AND acked=0', (back,))
    if status == was:
        return
    if status == 'asked':
        for uid, mine in left.items():
            reminders.notify(db, uid, ask, f'{b["owner_name"]} 선생님이 수업 교체를 부탁했습니다',
                             '\n'.join(mine[:4]) + (f'\n외 {len(mine) - 4}건' if len(mine) > 4 else '') + f'\n사유: {b["reason"]}\n「시간표」의 「교체」에서 답해 주세요.', until)
    elif status == 'agreed':
        for p in tt.grants.holders(db, 'timetable'):
            reminders.notify(db, p['id'], ok, f'승인할 수업 교체가 있습니다: {b["owner_name"]} 선생님', f'{len(items)}건, 모두 수락했습니다.\n「시간표」의 「교체」에서 승인해 주세요.', until)
    elif status in ('fix', 'rejected', 'expired'):
        title = {'fix': '교체를 거절한 선생님이 있습니다', 'rejected': '교체 요청이 반려되었습니다', 'expired': '교체 요청이 승인 전에 끝났습니다'}[status]
        text = [describe_item(i) for i in items if status != 'fix' or any(a['answer'] == 'no' for (iid, _), a in ans.items() if iid == i['id'])]
        reminders.notify(db, b['owner'], back, title, '\n'.join(text[:4]) + (f'\n{note}' if note else ''), until)


def tell(db, bid, changes, undone=False):
    """One notice per teacher whose lessons changed, for the dates still to come."""
    if not reminders:
        return
    ahead = sorted((c for c in changes if c['date'] >= today().isoformat()), key=lambda c: (c['date'], c['period'], c['cls']))
    lines = {}
    for c in ahead:
        at = f'{fmt(c["date"])} {c["period"]}교시 {c["cls"]}'
        if c['beforeId']:
            lines.setdefault(c['beforeId'], []).append(f'{at} {c["beforeSubject"]}: 원래대로 수업합니다' if undone else f'{at} {c["beforeSubject"]}: {c["afterName"]} 선생님이 대신합니다')
        if c['afterId'] and c['afterId'] != c['beforeId']:
            lines.setdefault(c['afterId'], []).append(f'{at} {c["afterSubject"]}: 이제 맡지 않습니다' if undone else f'{at} {c["afterSubject"]}: 새로 맡은 수업입니다')
    for uid, mine in lines.items():
        more = f'\n외 {len(mine) - 6}건은 시간표에서 확인해 주세요.' if len(mine) > 6 else ''
        reminders.notify(db, uid, f'swap:{bid}', '수업 교체가 취소되었습니다' if undone else '시간표가 바뀌었습니다', '\n'.join(mine[:6]) + more, ahead[-1]['date'])


# ------------------------------------------------------------------ who is asking
def context(handler, db):
    tier, label, me, manage = tt.roles(handler, db)
    if tier == 'admin':
        return {'tier': tier, 'uid': label, 'name': '관리자', 'label': label, 'me': None, 'manage': True}
    if me:
        name = json.loads(me['payload'])['name']
        return {'tier': tier, 'uid': me['id'], 'name': name, 'label': f'{name}({me["id"]})', 'me': me, 'manage': manage}
    return {'tier': tier, 'uid': '', 'name': '', 'label': '', 'me': None, 'manage': False}


def can_request(db, ctx, s, by_day):
    if ctx['tier'] != 'staff' or s['requests'] != 'on':
        return False
    return any(x['teacherId'] == ctx['uid'] for xs in by_day.values() for x in xs)


def _csrf(handler, db, ctx):
    if ctx['tier'] == 'admin':
        expected = handler.session(db)['csrf']
    else:
        expected = ctx['me']['csrf']
    return hmac.compare_digest(handler.headers.get('X-CSRF-Token', ''), expected)


# ------------------------------------------------------------------ reads
def public_settings(s):
    return dict(s)


def get(handler, db, path, ctx=None):
    sweep(db)
    ctx = ctx or context(handler, db)
    s = settings(db)
    q = parse_qs(urlsplit(handler.path).query)
    one = lambda k: q.get(k, [''])[0]
    if path == '/api/swaps/week':
        if not tt.can_see(db, ctx['tier']):
            return handler.fail(401, '교직원 로그인 후 볼 수 있습니다.')
        start = one('start')
        try:
            first = date.fromisoformat(_iso(start, '날짜'))
        except ValueError as e:
            return handler.fail(400, str(e))
        dates = [(first + timedelta(days=k)).isoformat() for k in range(7)]
        plan, applied, stale = build_plan(db, dates)
        old, own, room_of = {}, {}, tt.rooms_for(db, tt.settings(db))[1]
        for iso in dates:                      # days of a past timetable; the screen has the current and the planned one
            row = plan.weeks.row(iso)
            if row and row['status'] != 'current' and row['hours']:
                own[iso] = json.loads(row['hours'])            # periods and times of that day
            if row and row['status'] == 'past':
                old[iso] = [tt.short(x, room_of) for x in plan.week_of(iso).get(date.fromisoformat(iso).weekday(), [])]
        off = {iso: title for iso, (_, title) in bookings.off_days(db, dates).items()} if bookings else {}
        return handler.reply(200, {'dates': dates, 'off': off, 'changes': [{**c, 'day': date.fromisoformat(c['date']).weekday()} for c in applied],
                                   'old': old, 'hours': own, 'stale': len(stale) if ctx['manage'] else 0})
    if ctx['tier'] == 'public':
        return handler.fail(401, '교직원 로그인이 필요합니다.')
    row, by_day = base(db)
    if path == '/api/swaps/me':
        mine = db.execute('SELECT * FROM sw_bundles WHERE owner=? ORDER BY id DESC LIMIT 40', (ctx['uid'],)).fetchall()
        inbox = []
        for b in db.execute("SELECT * FROM sw_bundles WHERE status IN ('asked','fix','agreed','approved') AND owner<>? ORDER BY id DESC LIMIT 200",
                            (ctx['uid'],)):
            if any(p['id'] == ctx['uid'] for i in items_of(b) for p in parties(i, b['owner'])):
                inbox.append(describe(db, b, ctx))
        agreed = db.execute("SELECT COUNT(*) FROM sw_bundles WHERE status='agreed'").fetchone()[0] if ctx['manage'] else 0
        return handler.reply(200, {'me': {'id': ctx['uid'], 'name': ctx['name']}, 'canRequest': can_request(db, ctx, s, by_day),
                                   'canManage': ctx['manage'], 'settings': public_settings(s), 'today': today().isoformat(),
                                   'school': tt._school_name(db),
                                   'hasTemplate': db.execute('SELECT 1 FROM sw_template WHERE id=1').fetchone() is not None,
                                   'baseDate': row['base_date'] if row else None,
                                   'mine': [describe(db, b, ctx) for b in mine], 'inbox': inbox[:40],
                                   'waiting': sum(len(x['waitingMe']) for x in inbox), 'toApprove': agreed})
    if path == '/api/swaps/candidates':
        return candidates(handler, db, ctx, q, s)
    if path in ('/api/swaps/bundle', '/api/swaps/form.xlsx', '/api/swaps/form.hwpx'):
        b = bundle(db, int(one('id'))) if one('id').isdigit() else None
        if not b or not visible(db, b, ctx):
            return handler.fail(404, '교체 요청을 찾지 못했습니다.')
        if path == '/api/swaps/bundle':
            return handler.reply(200, {'bundle': describe(db, b, ctx)})
        info = describe(db, b, ctx)
        name = f'{s["title"]}_{info["dates"][0] if info["dates"] else ""}_{b["id"]}'
        if path == '/api/swaps/form.xlsx':
            return handler.devices.send_file(handler, form_xlsx(db, info, s), name + '.xlsx',
                                             'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        t = db.execute('SELECT * FROM sw_template WHERE id=1').fetchone()
        if not t:
            return handler.fail(404, '학교 신청서 양식(HWPX)이 아직 없습니다. 기본 양식으로 인쇄하세요.')
        return handler.devices.send_file(handler, fill_template(bytes(t['data']), form_values(db, info, s)), name + '.hwpx',
                                         'application/hwp+zip')
    if path == '/api/swaps/manage':
        if not ctx['manage']:
            return handler.fail(403, '관리자 또는 시간표 담당 선생님만 볼 수 있습니다.')
        rows = db.execute("SELECT * FROM sw_bundles WHERE status<>'draft' OR owner=? ORDER BY id DESC LIMIT 200", (ctx['uid'],)).fetchall()
        _, _, stale = build_plan(db, upcoming(db), by_day=by_day)
        t = db.execute('SELECT name, tokens, uploaded_at, uploaded_by FROM sw_template WHERE id=1').fetchone()
        return handler.reply(200, {'settings': s, 'isAdmin': ctx['tier'] == 'admin', 'today': today().isoformat(),
                                   'bundles': [describe(db, b, ctx) for b in rows],
                                   'stale': [{**c, 'dateText': fmt(c['date'])} for c in stale],
                                   'template': {'name': t['name'], 'tokens': json.loads(t['tokens']), 'uploadedAt': t['uploaded_at'],
                                                'uploadedBy': t['uploaded_by']} if t else None,
                                   'tokens': TOKEN_HELP, 'coverChoices': COVER_ORDER})
    return handler.fail(404, '요청한 기능이 없습니다.')


def candidates(handler, db, ctx, q, s):
    """Swap partners and cover teachers for one lesson, on the practice timetable."""
    one = lambda k: q.get(k, [''])[0]
    bid = int(one('bundle')) if one('bundle').isdigit() else None
    b = bundle(db, bid) if bid else None
    if b and (b['owner'] != ctx['uid'] or b['status'] not in EDITABLE):
        return handler.fail(404, '고칠 수 있는 교체 묶음이 아닙니다.')
    try:
        iso, cls, key = _iso(one('date'), '날짜'), one('cls'), one('teacher')
    except ValueError as e:
        return handler.fail(400, str(e))
    period = int(one('period')) if one('period').isdigit() else 0
    d = date.fromisoformat(iso)
    week = [(d - timedelta(days=d.weekday()) + timedelta(days=k)).isoformat() for k in range(7)]
    row, plan, items = practice(db, b)
    try:
        for i in items:
            apply_item(plan, i, s, row, None)
    except ValueError:
        pass
    a = plan.find(iso, period, cls, key)
    if not a:
        return handler.fail(404, '그 시간에 고른 수업이 없습니다.')
    direct = (b['direct'] if b else q.get('direct') == ['1']) and ctx['manage']
    earliest = None if direct else today().isoformat()
    swaps = []
    for d2 in week:
        if earliest and d2 < earliest or (row and row['base_date'] and d2 < row['base_date']):
            continue
        for y in plan.day(d2):
            if y['cls'] != cls or not lesson(y) or key_of(y) == key or (d2, y['period']) == (iso, period):
                continue
            if plan.busy(iso, period, key_of(y)) or plan.busy(d2, y['period'], key):
                continue
            swaps.append({'date': d2, 'dateText': fmt(d2), 'period': y['period'], 'teacher': key_of(y), 'teacherName': y['teacher'],
                          'teacherId': y['teacherId'], 'subject': y['subject'], 'sameDay': d2 == iso})
    swaps.sort(key=lambda x: (not x['sameDay'], x['date'], x['period']))
    teachers = {}
    for p in staff.staff_public(db):
        if p.get('active') is not False:
            teachers[p['id']] = {'key': p['id'], 'name': p['name'], 'subject': p.get('subject', '')}
    for x in plan.day(iso):
        if x['teacher'] and key_of(x) not in teachers:
            teachers[key_of(x)] = {'key': key_of(x), 'name': x['teacher'], 'subject': x['subject']}
    term = hours.settings(db)
    counts = cover_counts(db, term['from'], term['to'])
    weekly, in_grade = {}, set()
    for x in (x for xs in plan.week_of(iso).values() for x in xs):
        if x['teacher'] and x['kind'] in ('수업', '블록'):
            weekly.setdefault(key_of(x), set()).add((x['day'], x['period']))
            if x['grade'] == a['grade']:
                in_grade.add(key_of(x))
    covers = []
    for t in teachers.values():
        if t['key'] == key or plan.busy(iso, period, t['key']):
            continue
        load = len({y['period'] for y in plan.day(iso) if y['teacher'] and key_of(y) == t['key']})
        covers.append({**t, 'lessons': load, 'sameSubject': bool(t['subject']) and t['subject'] == a['subject'],
                       'sameGrade': t['key'] in in_grade, 'weekly': len(weekly.get(t['key'], ())), 'covered': counts.get(t['key'], {}).get('count', 0)})
    rank = {'subject': lambda t: not t['sameSubject'], 'grade': lambda t: not t['sameGrade'], 'today': lambda t: t['lessons'],
            'week': lambda t: t['weekly'], 'count': lambda t: t['covered']}
    order = s['coverOrder']
    # People who teach nothing (office staff) can be chosen, but come after every teacher.
    covers.sort(key=lambda t: (not t['subject'] and not t['weekly'], [rank[k](t) for k in order], t['name'], t['key']))
    return handler.reply(200, {'lesson': {'date': iso, 'dateText': fmt(iso), 'period': period, 'cls': cls, 'subject': a['subject'],
                                          'teacher': key, 'teacherName': a['teacher']},
                               'swaps': swaps[:60], 'covers': covers[:60], 'coverOrder': [COVER_ORDER[k] for k in order] + ['이름순'],
                               'term': {'fromText': fmt(term['from']), 'toText': fmt(term['to']), 'inside': term['from'] <= iso <= term['to']}})


# ------------------------------------------------------------------ 업무데스크 오르빗 (/api/agent/swaps/*, bearer token)
# What the connected teacher may do for themselves on the web, by the same rules. Approving, 바로 반영, the settings and the
# forms stay on the web, for a timetable officer too: a computer that is only connected never gets those rights.
AGENT_GET = ('me', 'candidates')
AGENT_POST = ('item/add', 'item/remove', 'send', 'discard', 'cancel', 'answer')


def _agent(handler, db, path, allowed):
    d = reminders._agent(handler, db)
    if not d:
        return handler.fail(401, reminders.AGENT_OUT)
    if features.load(db)['timetable'] == 'off' or path.removeprefix('/api/agent/swaps/') not in allowed:
        return handler.fail(404, '요청한 기능이 없습니다.')
    name = json.loads(d['payload'])['name']
    return {'tier': 'staff', 'uid': d['staff_id'], 'name': name, 'label': f'{name}({d["staff_id"]})', 'me': None, 'manage': False}


def agent_get(handler, db, path):
    ctx = _agent(handler, db, path, AGENT_GET)
    return ctx and get(handler, db, path.replace('/agent/', '/', 1), ctx)


def agent_post(handler, db, path, data):
    ctx = _agent(handler, db, path, AGENT_POST)
    return ctx and mutate(handler, db, path.replace('/agent/', '/', 1), data, ctx)


# ------------------------------------------------------------------ writes
def mutate(handler, db, path, data, agent=None):
    sweep(db)
    ctx = agent or context(handler, db)
    if ctx['tier'] == 'public':
        return handler.fail(401, '교직원 로그인이 필요합니다.')
    if not agent and not _csrf(handler, db, ctx):
        return handler.fail(403, '요청 인증을 확인할 수 없습니다. 다시 로그인하세요.')
    s = settings(db)
    tts = tt.settings(db)
    try:
        if path == '/api/swaps/item/add':
            direct = data.get('direct') is True
            if direct and not ctx['manage']:
                return handler.fail(403, '바로 반영은 관리자나 시간표 담당 선생님만 할 수 있습니다.')
            b = None
            if data.get('bundleId') is not None:
                b = _own(db, ctx, data.get('bundleId'))
                direct = bool(b['direct'])
            if not direct:
                _, by_day = base(db)
                if not can_request(db, ctx, s, by_day):
                    return handler.fail(403, '교체 요청은 시간표에 수업이 있는 선생님이 교직원 로그인 후 할 수 있습니다.'
                                        if s['requests'] == 'on' else '이 학교는 선생님 교체 요청을 쓰지 않습니다. 시간표 담당 선생님께 말씀해 주세요.')
            if b is None:
                b = db.execute("SELECT * FROM sw_bundles WHERE owner=? AND status='draft' AND direct=? ORDER BY id DESC LIMIT 1",
                               (ctx['uid'], int(direct))).fetchone()
            if b is not None and len(items_of(b)) >= MAX_ITEMS:
                return handler.fail(400, f'한 묶음에는 {MAX_ITEMS}건까지 담을 수 있습니다.')
            row, plan, items = practice(db, b)
            if not row:
                return handler.fail(409, '확정된 시간표가 없습니다.')
            for i in items:
                apply_item(plan, i, tts, row, None)
            item = new_item(db, plan, data.get('item'))
            if not direct and ctx['uid'] not in {p['id'] for p in people(item)}:
                return handler.fail(403, '선생님 수업이 들어간 교체·보강만 요청할 수 있습니다.')
            if not direct and any(not p['id'] for p in people(item)):
                return handler.fail(400, '교직원 명렬에 없는 선생님과의 교체는 시간표 담당 선생님께 부탁해 주세요.')
            apply_item(plan, item, tts, row, None if direct else today().isoformat())
            db.execute('BEGIN IMMEDIATE')
            if b is None:
                cur = db.execute('INSERT INTO sw_bundles(status,direct,owner,owner_name,reason,items,created_at,updated_at,note) VALUES(?,?,?,?,?,?,?,?,?)',
                                 ('draft', int(direct), ctx['uid'], ctx['name'], '', '[]', stamp(), stamp(), ''))
                b = bundle(db, cur.lastrowid)
            db.execute('UPDATE sw_bundles SET items=?, updated_at=? WHERE id=?',
                       (json.dumps(items_of(b) + [item], ensure_ascii=False), stamp(), b['id']))
            db.commit()
            return handler.reply(200, {'bundle': describe(db, bundle(db, b['id']), ctx), 'added': describe_item(item)})
        if path == '/api/swaps/item/remove':
            b = _own(db, ctx, data.get('bundleId'))
            iid = data.get('itemId')
            items = items_of(b)
            if not isinstance(iid, str) or iid not in {i['id'] for i in items}:
                return handler.fail(404, '뺄 교체를 찾지 못했습니다.')
            rest = [i for i in items if i['id'] != iid]
            # Taking one out can make a later one stop fitting, so the rest is checked again from the start.
            row, plan, _ = practice(db, b)
            kept, dropped = [], []
            for i in rest:
                try:
                    apply_item(plan, i, tts, row, None)
                    kept.append(i)
                except ValueError as e:
                    dropped.append(f'{describe_item(i)}: {e}')
            db.execute('BEGIN IMMEDIATE')
            db.execute('UPDATE sw_bundles SET items=?, updated_at=? WHERE id=?', (json.dumps(kept, ensure_ascii=False), stamp(), b['id']))
            db.execute('DELETE FROM sw_answers WHERE bundle_id=? AND item_id NOT IN (%s)' % ','.join('?' * len(kept) or ['NULL']),
                       (b['id'], *[i['id'] for i in kept]))
            db.commit()
            return handler.reply(200, {'bundle': describe(db, bundle(db, b['id']), ctx), 'dropped': dropped})
        if path in ('/api/swaps/send', '/api/swaps/publish'):
            b = _own(db, ctx, data.get('bundleId'))
            reason = data.get('reason', b['reason'])
            if not isinstance(reason, str) or not reason.strip() or len(reason) > MAX_TEXT:
                return handler.fail(400, f'사유를 {MAX_TEXT}자 이내로 적으세요.')
            if not items_of(b):
                return handler.fail(400, '묶음에 교체나 보강을 먼저 담으세요.')
            if (path == '/api/swaps/publish') != bool(b['direct']):
                return handler.fail(400, '이 묶음은 그렇게 보낼 수 없습니다.')
            if b['direct'] and not ctx['manage']:
                return handler.fail(403, '바로 반영은 관리자나 시간표 담당 선생님만 할 수 있습니다.')
            changes = recheck(db, b, tts)
            db.execute('BEGIN IMMEDIATE')
            reason = _CTRL.sub('', reason).strip()
            db.execute('UPDATE sw_bundles SET reason=?, updated_at=? WHERE id=?', (reason, stamp(), b['id']))
            if b['direct']:
                approve(db, bundle(db, b['id']), ctx['label'], tts)
                db.commit()
                return handler.reply(200, {'bundle': describe(db, bundle(db, b['id']), ctx)})
            keep = {i['id'] for i in items_of(b)}
            ans = answers_of(db, b['id'])
            if any(a['answer'] == 'no' and a['item_id'] in keep for a in ans.values()):
                db.rollback()
                return handler.fail(409, '거절된 교체가 남아 있습니다. 그 교체를 빼거나 다른 시간으로 바꿔 다시 담아 주세요.')
            db.execute("UPDATE sw_bundles SET status='asked', sent_at=?, first_at=? WHERE id=?",
                       (stamp(), first_lesson(db, changes, s['expire']), b['id']))
            tt.log(db, ctx['label'], '교체 요청', f'#{b["id"]} {len(keep)}건 · {reason[:60]}')
            was = b['status']
            b = settle(db, b, s, tts)
            tell_step(db, b['id'], was)
            db.commit()
            return handler.reply(200, {'bundle': describe(db, b, ctx)})
        if path == '/api/swaps/discard':
            b = _own(db, ctx, data.get('bundleId'))
            if b['status'] != 'draft':
                return handler.fail(409, '보낸 묶음은 [요청 취소]로 거둡니다.')
            db.execute('DELETE FROM sw_bundles WHERE id=?', (b['id'],))
            db.commit()
            return handler.reply(200, {'ok': True})
        if path == '/api/swaps/cancel':
            b = bundle(db, data.get('bundleId'))
            if not b or b['owner'] != ctx['uid'] or b['status'] not in OPEN:
                return handler.fail(404, '취소할 수 있는 요청이 아닙니다.')
            db.execute("UPDATE sw_bundles SET status='cancelled', updated_at=? WHERE id=?", (stamp(), b['id']))
            tt.log(db, ctx['label'], '교체 요청 취소', f'#{b["id"]}')
            tell_step(db, b['id'], b['status'])
            db.commit()
            return handler.reply(200, {'bundle': describe(db, bundle(db, b['id']), ctx)})
        if path == '/api/swaps/answer':
            b = bundle(db, data.get('bundleId'))
            iid, answer, comment = data.get('itemId'), data.get('answer'), data.get('comment', '')
            if not b or b['status'] not in ('asked', 'fix'):
                return handler.fail(409, '지금은 답할 수 없는 요청입니다.')
            item = next((i for i in items_of(b) if i['id'] == iid), None)
            if not item or ctx['uid'] not in {p['id'] for p in parties(item, b['owner'])}:
                return handler.fail(403, '선생님께 온 교체만 답할 수 있습니다.')
            if answer not in ('yes', 'no') or not isinstance(comment, str) or len(comment) > MAX_TEXT:
                return handler.fail(400, '수락 또는 거절을 고르세요.')
            was = b['status']
            db.execute('BEGIN IMMEDIATE')
            db.execute('INSERT OR REPLACE INTO sw_answers VALUES(?,?,?,?,?,?)',
                       (b['id'], iid, ctx['uid'], answer, _CTRL.sub('', comment).strip(), stamp()))
            tt.log(db, ctx['label'], '교체 수락' if answer == 'yes' else '교체 거절', f'#{b["id"]} {describe_item(item)[:120]}')
            try:
                b = settle(db, b, s, tts)
            except ValueError as e:
                # Everyone agreed but the change no longer fits (the timetable moved on): leave it for the officer.
                db.execute("UPDATE sw_bundles SET status='agreed', updated_at=? WHERE id=?", (stamp(), b['id']))
                tt.log(db, '(자동)', '바로 반영 못 함', f'#{b["id"]} {e}'[:200])
                b = bundle(db, b['id'])
            tell_step(db, b['id'], was)
            db.commit()
            return handler.reply(200, {'bundle': describe(db, b, ctx)})
        if path == '/api/swaps/approve':
            if not ctx['manage']:
                return handler.fail(403, '승인은 관리자나 시간표 담당 선생님만 할 수 있습니다.')
            ids = data.get('bundleIds')
            if not isinstance(ids, list) or not ids or len(ids) > 100 or not all(isinstance(x, int) and not isinstance(x, bool) for x in ids):
                return handler.fail(400, '승인할 요청을 고르세요.')
            results = []
            for bid in ids:
                b = bundle(db, bid)
                if not b or b['status'] != 'agreed':
                    results.append({'id': bid, 'ok': False, 'error': '모두 수락한 요청만 승인할 수 있습니다.'})
                    continue
                try:
                    db.execute('BEGIN IMMEDIATE')
                    approve(db, b, ctx['label'], tts)
                    tell_step(db, bid, 'agreed')
                    db.commit()
                    results.append({'id': bid, 'ok': True})
                except ValueError as e:
                    db.rollback()
                    results.append({'id': bid, 'ok': False, 'error': str(e)})
            return handler.reply(200, {'results': results})
        if path in ('/api/swaps/reject', '/api/swaps/revoke'):
            if not ctx['manage']:
                return handler.fail(403, '관리자나 시간표 담당 선생님만 할 수 있습니다.')
            b = bundle(db, data.get('bundleId'))
            note = data.get('note', '')
            if not isinstance(note, str) or len(note) > MAX_TEXT:
                return handler.fail(400, f'메모는 {MAX_TEXT}자 이내로 적으세요.')
            wanted = OPEN if path.endswith('reject') else ('approved',)
            if not b or b['status'] not in wanted:
                return handler.fail(409, '지금 상태에서는 할 수 없습니다.')
            status = 'rejected' if path.endswith('reject') else 'revoked'
            db.execute('BEGIN IMMEDIATE')
            if status == 'revoked':
                tell(db, b['id'], [{'date': r['date'], 'period': r['period'], 'cls': r['cls'], 'beforeId': r['before_id'], 'beforeSubject': r['before_subject'],
                                    'afterId': r['after_id'], 'afterName': r['after_name'], 'afterSubject': r['after_subject']}
                                   for r in db.execute('SELECT * FROM sw_changes WHERE bundle_id=?', (b['id'],))], undone=True)
            db.execute('DELETE FROM sw_changes WHERE bundle_id=?', (b['id'],))
            db.execute('UPDATE sw_bundles SET status=?, note=?, decided_at=?, decided_by=?, updated_at=? WHERE id=?',
                       (status, _CTRL.sub('', note).strip(), stamp(), ctx['label'], stamp(), b['id']))
            if status == 'rejected':
                tell_step(db, b['id'], b['status'], _CTRL.sub('', note).strip())
            if bookings:
                bookings.refresh(db)
            tt.log(db, ctx['label'], '교체 반려' if status == 'rejected' else '교체 승인 취소', f'#{b["id"]} {b["owner_name"]} {note[:80]}')
            db.commit()
            return handler.reply(200, {'bundle': describe(db, bundle(db, b['id']), ctx)})
        if path == '/api/swaps/settings':
            if not ctx['manage']:
                return handler.fail(403, '관리자나 시간표 담당 선생님만 바꿀 수 있습니다.')
            clean = clean_settings(data.get('settings'), s)
            db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (KEY, json.dumps(clean, ensure_ascii=False)))
            changed = [k for k in clean if clean[k] != s[k]]
            if changed:
                tt.log(db, ctx['label'], '교체 설정', ', '.join(changed))
            db.commit()
            return handler.reply(200, {'settings': clean})
        if path == '/api/swaps/template':
            if not ctx['manage']:
                return handler.fail(403, '관리자나 시간표 담당 선생님만 올릴 수 있습니다.')
            if data.get('remove') is True:
                db.execute('DELETE FROM sw_template')
                tt.log(db, ctx['label'], '신청서 양식 삭제', '기본 양식으로 돌아감')
                db.commit()
                return handler.reply(200, {'template': None})
            name = data.get('fileName')
            if not isinstance(name, str) or not 0 < len(name) <= 120:
                return handler.fail(400, '파일 이름이 올바르지 않습니다.')
            try:
                blob = base64.b64decode(str(data.get('file', '')), validate=True)
            except (binascii.Error, ValueError):
                return handler.fail(400, '파일을 읽을 수 없습니다.')
            tokens = check_template(blob)
            clean_name = _CTRL.sub('', name).strip()
            db.execute('INSERT OR REPLACE INTO sw_template VALUES(1,?,?,?,?,?)',
                       (clean_name, blob, json.dumps(tokens, ensure_ascii=False), stamp(), ctx['label']))
            tt.log(db, ctx['label'], '신청서 양식 올림', f'{clean_name} · 표시 {len(tokens)}개')
            db.commit()
            return handler.reply(200, {'template': {'name': clean_name, 'tokens': tokens, 'uploadedAt': stamp(), 'uploadedBy': ctx['label']}})
    except NotFound as e:
        return handler.fail(404, str(e))
    except ValueError as e:
        if db.in_transaction:
            db.rollback()
        return handler.fail(400, str(e))
    return handler.fail(404, '요청한 기능이 없습니다.')


class NotFound(Exception):
    pass


def _own(db, ctx, bid):
    b = bundle(db, bid)
    if not b or b['owner'] != ctx['uid'] or b['status'] not in EDITABLE:
        raise NotFound('고칠 수 있는 교체 묶음을 찾지 못했습니다.')
    return b


# ------------------------------------------------------------------ request forms
TOKEN_HELP = {
    '학교': '학교 이름', '제목': '신청서 제목', '신청일': '보낸 날', '신청자': '요청한 선생님', '사유': '사유', '기간': '교체 날짜 범위',
    '건수': '바뀌는 수업 수', '상태': '승인됨 등', '승인일': '승인한 날', '승인자': '승인한 사람', '교체목록': '모든 교체를 한 줄로',
    '날짜1': '1번째 줄 날짜(30번째까지)', '교시1': '교시', '학급1': '학급', '전1': '바꾸기 전 과목·선생님', '후1': '바꾼 뒤 과목·선생님',
    '종류1': '교체 또는 보강',
}


def _day(stamp_text):
    return tt.staff.local_day(stamp_text)


def form_values(db, info, s):
    rows = info['rows']
    dates = info['dates']
    values = {'학교': tt._school_name(db), '제목': s['title'], '신청일': _day(info['sentAt'] or info['createdAt']),
              '신청자': info['ownerName'], '사유': info['reason'],
              '기간': (fmt(dates[0]) + (f' ~ {fmt(dates[-1])}' if len(dates) > 1 else '')) if dates else '',
              '건수': str(len(rows)), '상태': info['statusLabel'], '승인일': _day(info['decidedAt']) if info['status'] == 'approved' else '',
              '승인자': (info['decidedBy'] or '') if info['status'] == 'approved' else '',
              '교체목록': ' / '.join(f'{r["dateText"]} {r["period"]}교시 {r["cls"]} {r["before"]} → {r["after"]}' for r in rows)}
    for n in range(1, FORM_ROWS + 1):
        r = rows[n - 1] if n <= len(rows) else None
        values.update({f'날짜{n}': r['dateText'] if r else '', f'교시{n}': str(r['period']) if r else '', f'학급{n}': r['cls'] if r else '',
                       f'전{n}': r['before'] if r else '', f'후{n}': r['after'] if r else '', f'종류{n}': r['kind'] if r else ''})
    return values


def form_xlsx(db, info, s):
    v = form_values(db, info, s)
    signers = s['signers']
    widths = [16, 11, 10, 22, 22, 10, 10]        # the form is A-F wide; G is only for a sixth signer
    title = f'{v["학교"]} {s["title"]}'.strip()
    rest = [('', 2)] * 4        # the other cells of a merged row, so that its frame prints all the way round
    sheet_rows = [[(title, 7)], [],
                  [('결재', 1)] + [(x, 1) for x in signers], [('', 2)] + [('', 2) for _ in signers], [],
                  [('신청일', 1), (v['신청일'], 2), ('신청자', 1), (v['신청자'], 2), ('상태', 1), (v['상태'], 2)],
                  [('사유', 1), (v['사유'], 2)] + rest, [('기간', 1), (v['기간'], 2)] + rest, [],
                  [('날짜', 1), ('교시', 1), ('학급', 1), ('바꾸기 전', 1), ('바꾼 뒤', 1), ('종류', 1)]]
    for r in info['rows']:
        sheet_rows.append([(r['dateText'], 2), (str(r['period']), 2), (r['cls'], 2), (r['before'], 2), (r['after'], 2), (r['kind'], 2)])
    if info['status'] == 'approved':
        sheet_rows += [[], [(f'CampusView 승인: {v["승인일"]} {v["승인자"]}', 0)]]
    return tt.write_xlsx([{'name': '신청서', 'rows': sheet_rows, 'widths': widths,
                           'heights': {0: tt._title_height(title, widths[:6]), 3: 40, 6: tt._row_height([(v['사유'], 2)], [sum(widths[1:6])], 20)},
                           'merges': ['A1:F1', 'B7:F7', 'B8:F8'],
                           'page': {'fit': True, 'portrait': True, 'titles': (10, 10)}}])


def _zip_check(blob):
    if len(blob) > TEMPLATE_MAX_BYTES:
        raise ValueError('양식 파일은 5MB 이하만 올릴 수 있습니다.')
    if blob[:8] == b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1':
        raise ValueError('HWP 파일은 채울 수 없습니다. 한글에서 [다른 이름으로 저장] → 「HWPX 문서」로 저장해 올려 주세요.')
    try:
        z = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        raise ValueError('HWPX 파일이 아닙니다. 한글에서 「HWPX 문서」로 저장해 올려 주세요.') from None
    infos = z.infolist()
    if len(infos) > 500 or sum(i.file_size for i in infos) > TEMPLATE_MAX_UNZIPPED:
        raise ValueError('양식 파일이 너무 큽니다.')
    names = {i.filename for i in infos}
    if 'mimetype' not in names or z.read('mimetype').strip() != b'application/hwp+zip' or not any(_section(n) for n in names):
        raise ValueError('HWPX 파일이 아닙니다. 한글에서 「HWPX 문서」로 저장해 올려 주세요.')
    return z


def _section(name):
    return re.fullmatch(r'Contents/section\d+\.xml', name) is not None


def _tokens_in(xml):
    return [re.sub(r'<[^>]*>', '', m.group(1)).strip() for m in TOKEN.finditer(xml)]


def check_template(blob):
    z = _zip_check(blob)
    found = []
    for name in z.namelist():
        if _section(name):
            xml = z.read(name).decode('utf-8', 'replace')
            if '<!DOCTYPE' in xml or '<!ENTITY' in xml:
                raise ValueError('읽을 수 없는 양식 파일입니다.')
            found += _tokens_in(xml)
    known = [t for t in dict.fromkeys(found) if _known(t)]
    if not known:
        raise ValueError('양식에서 {{신청자}}, {{날짜1}} 같은 표시를 찾지 못했습니다. 채울 칸에 표시를 적어 다시 저장해 올려 주세요.')
    return known


def _known(name):
    return name in TOKEN_HELP or re.fullmatch(r'(날짜|교시|학급|전|후|종류)([1-9]|[12][0-9]|30)', name) is not None


def _xml_text(v):
    return str(v).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def fill_template(blob, values):
    """Copy the HWPX file, putting values where {{표시}} are. A mark that 한글 split over several runs keeps its tags,
    so the document stays well formed; the value goes into the first run."""
    z = _zip_check(blob)

    def fill(m):
        name = re.sub(r'<[^>]*>', '', m.group(1)).strip()
        if name not in values:
            return m.group(0)
        return _xml_text(values[name]) + ''.join(re.findall(r'<[^>]*>', m.group(0)))

    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as w:
        for info in z.infolist():
            data = z.read(info.filename)
            if _section(info.filename):
                data = TOKEN.sub(fill, data.decode('utf-8')).encode('utf-8')
            w.writestr(info, data, compress_type=info.compress_type)
    return out.getvalue()
