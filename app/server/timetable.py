"""Timetable (stage 2 of the timetable/admin extension): import, view and export the base timetable.

NEIS is the school's official timetable. CampusView never becomes a second original: the timetable
officer exports the timetable from NEIS (or edits the Excel file CampusView exported) and uploads it.
Every upload becomes a *draft*. The preview names unknown teachers, same-name teachers, classes the school
does not have, lessons outside the school's periods, and overlaps (one teacher in two classes, one class
with two teachers), and lists what differs from the current timetable. Only a draft without overlaps or
out-of-range lessons can be confirmed; confirming makes it *current* and keeps the old one as *past*.
A 기준일 still to come makes it *planned* instead: everyone can look at it, dates from that day on already use it, and
turn() makes it current with the first request of that day.

Only the weekly base timetable lives here. Day-by-day swaps and cover lessons (stage 3) will be kept in
their own table so they never change the base timetable.

Reading rules (layouts) follow the ones the work-dashboard app uses for the same school files, rewritten
for the standard library:
  학급 묶음   "1학년 1반"(1-1) head, 월~금 to the right, 1교시~ below, cells "과목<newline>선생님"
  교사 묶음   teacher head, 월~금 to the right, 1교시~ below, cells "103<newline>국어"
  주간 시간표  one sheet: a row of days (월월월…) over a row of periods (1 2 3…), a row per teacher,
              cells "103 국어" (two-row variant: block letter or subject above, class below)
  표준 목록   header 교사·요일·교시·반·과목(·블록·구분), one lesson per row
"A_사문" is a block (moving class) A. Several sheets are merged; a sheet whose lessons clash with the
sheets already read is skipped and named in the warnings.

Every school sets its own days, periods per grade and weekday, period times, subject rooms, who may see
the timetable, and which staff members manage it (학교 설정 > 시간표).

Standard library only. Wired into server.py through bind(), initialize(), get(), mutate().
"""
import base64
import binascii
import hmac
import io
import functools
import json
import re
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit, parse_qs

TODAY = None      # tests pin the date
reminders = None
swaps = None      # app/server/swaps.py, set by server.py
bookings = None   # app/server/bookings.py, set by server.py
staff = None      # app/server/staff.py, set by bind()

KEY = 'timetable'
DAY_NAMES = ['월', '화', '수', '목', '금', '토']
STD_COLUMNS = ['교사', '요일', '교시', '반', '과목', '블록', '구분']
KINDS = ('수업', '블록', '창체', '동아리')
SOURCES = ('NEIS 내보내기', '고친 엑셀', '기타')
MAX_PERIODS = 12
BLOCK_NAME = '[A-Z가나다라마바사아자차카타파하][0-9]?'      # a 선택군: A, B2, 가, 나1
MAX_SLOTS = 8000
KEEP_PAST = 10
MAX_AHEAD = 366
LOG_KEEP = 2000
EDIT_MARK = '[CampusView 편집용]'
VIEW_MARK = '[CampusView 보기용]'
EXPORT_SHEETS = {'class': '학급별', 'teacher': '교사별'}
XLSX_MAX_BYTES = 8 * 1024 * 1024
XLSX_MAX_UNZIPPED = 60 * 1024 * 1024
MAX_ROWS, MAX_COLS, MAX_SHEETS = 3000, 200, 30
STAFF_ID = re.compile(r'[A-Za-z0-9_-]{1,20}')
RECORD_ID = re.compile(r'[0-9a-z]{1,24}')
DATE = re.compile(r'\d{4}-\d{2}-\d{2}')
_CTRL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')


def bind(staff_module):
    global staff
    staff = staff_module


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def today():
    return TODAY or date.today()


# ------------------------------------------------------------------ storage
def initialize(db, seed_path=None):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS tt_versions(id INTEGER PRIMARY KEY AUTOINCREMENT, status TEXT NOT NULL,
            label TEXT NOT NULL, source TEXT NOT NULL, file_name TEXT NOT NULL, layouts TEXT NOT NULL,
            base_date TEXT, notes TEXT NOT NULL, names TEXT NOT NULL, created_at TEXT NOT NULL,
            created_by TEXT NOT NULL, confirmed_at TEXT, confirmed_by TEXT);
        CREATE TABLE IF NOT EXISTS tt_slots(version_id INTEGER NOT NULL, day INTEGER NOT NULL, period INTEGER NOT NULL,
            grade INTEGER NOT NULL, cls TEXT NOT NULL, teacher TEXT NOT NULL, teacher_id TEXT NOT NULL,
            subject TEXT NOT NULL, block TEXT NOT NULL, kind TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS tt_slots_version ON tt_slots(version_id);
        CREATE TABLE IF NOT EXISTS tt_change_log(seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL,
            by TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL);
    ''')
    if 'since' not in {r[1] for r in db.execute('PRAGMA table_info(tt_versions)')}:        # when it became the current one
        db.execute('ALTER TABLE tt_versions ADD COLUMN since TEXT')
    if 'hours' not in {r[1] for r in db.execute('PRAGMA table_info(tt_versions)')}:        # its own periods and times, see HOURS
        db.execute('ALTER TABLE tt_versions ADD COLUMN hours TEXT')
    if seed_path and Path(seed_path).exists() and not db.execute("SELECT 1 FROM settings WHERE key='timetableSeeded'").fetchone():
        # Fictional sample school only (schools/sample/timetable-seed.json); a real school starts empty.
        seed = json.loads(Path(seed_path).read_text(encoding='utf-8') or '{}')
        if seed.get('settings'):
            wanted = dict(seed['settings'])
            if staff and seed.get('subjectRooms'):
                by_name = {r.get('name'): r['id'] for r in staff.records(db, 'room')}
                wanted['subjectRooms'] = [{'subject': x['subject'], 'roomId': by_name[x['room']]}
                                          for x in seed['subjectRooms'] if x.get('room') in by_name]
            db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (KEY, json.dumps(clean_settings(wanted, db, check_staff=False), ensure_ascii=False)))
        if seed.get('rows') and not db.execute('SELECT 1 FROM tt_versions').fetchone():
            found = parse_sheets([{'name': '표준 목록', 'rows': [STD_COLUMNS] + seed['rows']}])
            vid = _store_version(db, found['slots'], 'current', seed.get('label', '샘플 시간표'), '기타', 'sample',
                                 found['layouts'], [seed.get('note', 'CampusView 시연용 가상 시간표입니다.')], '샘플 자료')
            _apply_names(db, vid, {})
            db.execute('UPDATE tt_versions SET base_date=?, confirmed_at=?, confirmed_by=? WHERE id=?',
                       (seed.get('baseDate'), now(), '샘플 자료', vid))
        db.execute("INSERT OR REPLACE INTO settings VALUES('timetableSeeded', '1')")


def log(db, by, action, detail):
    db.execute('INSERT INTO tt_change_log(at,by,action,detail) VALUES(?,?,?,?)', (now(), by, action, detail[:300]))
    db.execute('DELETE FROM tt_change_log WHERE seq <= (SELECT MAX(seq) FROM tt_change_log) - ?', (LOG_KEEP,))


def _store_version(db, slots, status, label, source, file_name, layouts, notes, by, hours=None):
    cur = db.execute('INSERT INTO tt_versions(status,label,source,file_name,layouts,base_date,notes,names,created_at,created_by,hours) '
                     'VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                     (status, label, source, file_name, json.dumps(layouts, ensure_ascii=False), None,
                      json.dumps(notes, ensure_ascii=False), '{}', now(), by, hours))
    vid = cur.lastrowid
    db.executemany('INSERT INTO tt_slots VALUES(?,?,?,?,?,?,?,?,?,?)',
                   [(vid, s['day'], s['period'], s['grade'], s['cls'], s['teacher'], s.get('teacherId', ''),
                     s['subject'], s['block'], s['kind']) for s in slots])
    return vid


IN_USE = 'COALESCE(since, confirmed_at) DESC, id DESC'       # newest first


def version(db, vid=None, status=None):
    if vid is not None:
        row = db.execute('SELECT * FROM tt_versions WHERE id=?', (vid,)).fetchone()
    else:
        row = db.execute('SELECT * FROM tt_versions WHERE status=? ORDER BY id DESC LIMIT 1', (status,)).fetchone()
    return row


def line(db):
    """Which confirmed timetable each day belongs to: [(from this day on, row)], oldest first, the planned one last.
    What came into use later wins from its 기준일 on, so one confirmed again with an earlier 기준일 hides the one it corrects."""
    out, planned = [], version(db, status='planned')
    rows = db.execute(f"SELECT * FROM tt_versions WHERE status IN ('current','past') ORDER BY {IN_USE}").fetchall()
    for r in ([planned] if planned else []) + rows:
        start = r['base_date'] or ''
        if r['status'] == 'current':
            start = min(start, today().isoformat())     # before 1.2.11 a 기준일 still to come was in use at once
        if not out or start < out[-1][0]:
            out.append((start, r))
    return out[::-1]


def on_day(rows, iso):
    """The row of line() a day belongs to, or None before the first timetable."""
    found = [r for start, r in rows if start <= iso]
    if found:
        return found[-1]
    return rows[0][1] if rows and rows[0][1]['status'] != 'planned' else None         # days before the oldest one we know


def slots_of(db, vid):
    return [{'day': r['day'], 'period': r['period'], 'grade': r['grade'], 'cls': r['cls'], 'teacher': r['teacher'],
             'teacherId': r['teacher_id'], 'subject': r['subject'], 'block': r['block'], 'kind': r['kind']}
            for r in db.execute('SELECT * FROM tt_slots WHERE version_id=? ORDER BY day, period, grade, cls, teacher', (vid,))]


def previous_of(db, row):
    """The confirmed version this one is compared with: for one not in use yet the current one, otherwise the one before it."""
    if row is None:
        return None
    if row['status'] in ('draft', 'planned'):
        return version(db, status='current')
    # By the time each came into use, not by id: a planned one may be older than the one it follows.
    rows = db.execute(f"SELECT * FROM tt_versions WHERE status IN ('current','past') ORDER BY {IN_USE}").fetchall()
    at = [r['id'] for r in rows].index(row['id'])
    return rows[at + 1] if at + 1 < len(rows) else None


def describe(row):
    if row is None:
        return None
    return {'id': row['id'], 'status': row['status'], 'label': row['label'], 'source': row['source'],
            'fileName': row['file_name'], 'layouts': json.loads(row['layouts']), 'baseDate': row['base_date'],
            'notes': json.loads(row['notes']), 'createdAt': row['created_at'], 'createdBy': row['created_by'],
            'confirmedAt': row['confirmed_at'], 'confirmedBy': row['confirmed_by'], 'hours': json.loads(row['hours']) if row['hours'] else None}


# ------------------------------------------------------------------ settings
def default_settings():
    return {'days': 5, 'defaultPeriods': 7, 'periods': {}, 'times': [], 'length': 50,
            'subjectRooms': [], 'visibility': 'staff', 'managers': []}


# Periods and times belong to a timetable: a draft or a planned one may bring its own, which become the school's settings the
# day it comes into use, and a past one keeps those of its time. None: the same as the school's settings now.
HOURS = ('days', 'defaultPeriods', 'periods', 'times', 'length')


def with_hours(s, row):
    return {**s, **json.loads(row['hours'])} if row and row['status'] != 'current' and row['hours'] else s


def settings_on(db, iso):
    return with_hours(settings(db), on_day(line(db), iso))


def settings(db):
    row = db.execute('SELECT value FROM settings WHERE key=?', (KEY,)).fetchone()
    out = default_settings()
    if row:
        try:
            saved = json.loads(row['value'])
            if isinstance(saved, dict):
                out.update({k: v for k, v in saved.items() if k in out})
        except ValueError:
            pass
    return out


def periods_for(s, grade, day):
    """How many periods grade has on day (0 = Monday). Grade 0 (whole school) uses the largest."""
    if grade and str(grade) in s['periods']:
        return s['periods'][str(grade)][day]
    if not grade and s['periods']:
        return max([s['defaultPeriods']] + [v[day] for v in s['periods'].values()])
    return s['defaultPeriods']


def max_periods(s, day):
    return max([s['defaultPeriods']] + [v[day] for v in s['periods'].values()])


def _int(v, lo, hi, what):
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise ValueError(f'{what}은(는) {lo}~{hi} 사이의 숫자로 정하세요.')
    return v


def clean_settings(data, db, check_staff=True, current=None):
    if not isinstance(data, dict):
        raise ValueError('시간표 설정 형식이 올바르지 않습니다.')
    unknown = set(data) - set(default_settings())
    if unknown:
        raise ValueError('알 수 없는 설정입니다: ' + ', '.join(sorted(unknown)))
    out = dict(current or default_settings())
    if 'days' in data:
        out['days'] = _int(data['days'], 5, 6, '수업 요일 수')
    if 'defaultPeriods' in data:
        out['defaultPeriods'] = _int(data['defaultPeriods'], 1, MAX_PERIODS, '기본 교시 수')
    if 'periods' in data:
        p = data['periods']
        if not isinstance(p, dict) or len(p) > 12:
            raise ValueError('학년별 교시 수 형식이 올바르지 않습니다.')
        clean = {}
        for g, days in p.items():
            if not isinstance(g, str) or not re.fullmatch(r'[1-9]|1[0-2]', g) or not isinstance(days, list) or len(days) != 6:
                raise ValueError('학년별 교시 수는 학년마다 월~토 6개 값으로 적으세요.')
            clean[g] = [_int(v, 0, MAX_PERIODS, f'{g}학년 교시 수') for v in days]
        out['periods'] = clean
    if 'times' in data:
        t = data['times']
        if not isinstance(t, list) or len(t) > MAX_PERIODS or not all(isinstance(x, str) and re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d|', x) for x in t):
            raise ValueError('교시 시작 시각은 08:40처럼 적으세요.')
        out['times'] = t
    if 'length' in data:
        out['length'] = _int(data['length'], 20, 120, '수업 시간(분)')
    if 'subjectRooms' in data:
        rules = data['subjectRooms']
        if not isinstance(rules, list) or len(rules) > 100:
            raise ValueError('과목별 교실 규칙 형식이 올바르지 않습니다.')
        clean = []
        rooms = {r['id'] for r in staff.records(db, 'room')} if staff else set()
        for r in rules:
            if not isinstance(r, dict) or not isinstance(r.get('subject'), str) or not isinstance(r.get('roomId'), str):
                raise ValueError('과목별 교실 규칙 형식이 올바르지 않습니다.')
            subject = _CTRL.sub('', r['subject']).strip()[:40]
            if not subject or not RECORD_ID.fullmatch(r['roomId']) or (check_staff and r['roomId'] not in rooms):
                raise ValueError('과목 이름과 교실을 고르세요.')
            clean.append({'subject': subject, 'roomId': r['roomId']})
        out['subjectRooms'] = clean
    if 'visibility' in data:
        if data['visibility'] not in ('all', 'staff'):
            raise ValueError('시간표를 볼 수 있는 사람 설정이 올바르지 않습니다.')
        out['visibility'] = data['visibility']
    if 'managers' in data:
        m = data['managers']
        if not isinstance(m, list) or len(m) > 50 or not all(isinstance(x, str) and STAFF_ID.fullmatch(x) for x in m):
            raise ValueError('시간표 담당 선생님 목록이 올바르지 않습니다.')
        if check_staff:
            known = {r['id'] for r in db.execute('SELECT id FROM staff')}
            if any(x not in known for x in m):
                raise ValueError('교직원 명렬에 없는 선생님이 있습니다.')
        out['managers'] = sorted(set(m))
    return out


# ------------------------------------------------------------------ cell text rules
def norm(s):
    return re.sub(r'\s+', ' ', s or '').strip()


DAY_RE = re.compile(r'^(월|화|수|목|금|토)(요일)?$')
BLOCK_LETTER = re.compile(r'^([A-Z]|[가나다라마바사아자차카타파하])$')
FIXED_MARK = re.compile(r'^\[고정\]\s*(?:([1-9]|1[0-2])\s*학년|전체|([1-9])\s*-\s*([0-9]{1,2}))$')


def class_of(text):
    """'2학년 4반' '2-4' '2학년4반' -> (2, 4)"""
    t = norm(text)
    m = re.fullmatch(r'([1-9])\s*학년\s*([0-9]{1,2})\s*반', t) or re.fullmatch(r'([1-9])\s*-\s*([0-9]{1,2})(?:\s*반)?', t)
    return (int(m.group(1)), int(m.group(2))) if m else None


_CLASS_TRIES = [re.compile(r'([1-9])\s*학년\s*([0-9]{1,2})\s*반'),
                re.compile(r'(?:^|(?<=[\s·,/]))([1-9])\s*-\s*([0-9]{1,2})(?=[\s·,/]|$)'),
                re.compile(r'(?:^|(?<=[\s·,/]))([1-6])(0[1-9]|1[0-9])(?=[\s·,/]|$)')]


def classes_in(text):
    """Class marks inside a cell ('103', '2-4', '2학년 4반', '3-1·3-2') and the rest of the text (the subject)."""
    t = norm(text)
    for rx in _CLASS_TRIES:
        found = list(rx.finditer(t))
        if found:
            ids = []
            for m in found:
                cid = f'{int(m.group(1))}-{int(m.group(2))}'
                if cid not in ids:
                    ids.append(cid)
            rest = norm(re.sub(r'[·,/]', ' ', rx.sub(' ', t)))
            return ids, rest
    return [], t


def period_of(text):
    """'3교시(10:40)' '3교시' '3' -> (3, '10:40')"""
    m = re.fullmatch(r'([0-9]{1,2})\s*(?:교시)?(?:\s*\(?\s*([0-9]{1,2})\s*[:시]\s*([0-9]{2})?\s*\)?)?', norm(text))
    if not m or not 1 <= int(m.group(1)) <= MAX_PERIODS:
        return None
    start = f'{int(m.group(2)):02d}:{m.group(3) or "00"}' if m.group(2) else ''
    return int(m.group(1)), start


def subject_of(text):
    """'A_사문' -> ('사문', 'A'), '가1_사문' -> ('사문', '가1')"""
    t = norm(text)
    m = re.fullmatch(rf'({BLOCK_NAME})_(.+)', t)
    return (m.group(2), m.group(1)) if m else (t, '')


def parse_cell(raw):
    """'과목<newline>선생님' · '과목(선생님)' · '과목 선생님' -> (subject, block, [teachers])"""
    text = (raw or '').replace('\r', '').strip()
    if not text:
        return None
    lines = [x.strip() for x in text.split('\n') if x.strip()]
    subject, teachers = lines[0], ','.join(lines[1:])
    if len(lines) == 1:
        paren = re.fullmatch(r'(.+?)\s*[(（]\s*([가-힣 ,·]{2,})\s*[)）]', subject)
        spaced = re.fullmatch(r'(\S+)\s+([가-힣]{2,4}(?:\s*[,·]\s*[가-힣]{2,4})*)', subject)
        if paren:
            subject, teachers = paren.group(1), paren.group(2)
        elif spaced:
            subject, teachers = spaced.group(1), spaced.group(2)
    names = [x.strip() for x in re.split(r'[,·/]|\s+', teachers) if re.fullmatch(r'[가-힣A-Za-z]{2,5}', x.strip())]
    sj, block = subject_of(subject)
    return sj, block, names


def is_free(subject):
    return not subject or bool(re.fullmatch(r'\[?(공강|자습|없음)\]?', subject))


def teacher_name(text):
    first = next((x.strip() for x in (text or '').replace('\r', '').split('\n') if x.strip()), '')
    return re.sub(r'\s*(선생님|교사)$', '', re.sub(r'\s*[(（][^)）]*[)）]\s*$', '', norm(first)))


def fixed_word(t):
    t = norm(t)
    return '창체' if re.match(r'창체|자율|진로활동', t) else '동아리' if t.startswith('동아리') else ''


def hours_in(text):
    m = re.search(r'[(（]\s*([0-9]{1,2})\s*[)）]\s*$', norm(text))
    return int(m.group(1)) if m else None


def looks_teacher(s):
    return bool(re.fullmatch(r'[가-힣]{2,4}', teacher_name(s))) and not class_of(s) and not DAY_RE.fullmatch(norm(s)) \
        and teacher_name(s) not in ('교사', '교시', '요일', '학급', '시수', '담임', '과목')


# ------------------------------------------------------------------ layouts
def _found(layout):
    return {'layout': layout, 'entries': [], 'fixed': [], 'periods': {}, 'unknown': 0, 'expected': {}}


def _entry(out, teacher, day, period, cls, subject, block):
    out['entries'].append({'teacher': teacher, 'day': day, 'period': period, 'cls': cls, 'subject': subject, 'block': block})


def _cell(rows, r, c):
    return rows[r][c] if 0 <= r < len(rows) and 0 <= c < len(rows[r]) else ''


def read_blocks(rows, mode):
    """'학급 묶음' / '교사 묶음': a head with days to the right and periods below it."""
    out = _found(mode)
    is_head = (lambda t: bool(class_of(t))) if mode == '학급 묶음' else looks_teacher
    for r, row in enumerate(rows):
        for c, head in enumerate(row):
            if not head or not is_head(head):
                continue
            days = []
            for k in range(c + 1, len(row)):
                m = DAY_RE.fullmatch(norm(row[k]))
                if not m or len(days) >= 6:
                    break
                days.append((k, DAY_NAMES.index(m.group(1))))
            if len(days) < 4:
                continue
            periods = []
            for k in range(r + 1, len(rows)):
                p = period_of(_cell(rows, k, c))
                if not p or len(periods) >= MAX_PERIODS:
                    break
                periods.append((k, p))
            if len(periods) < 3:
                continue
            if mode == '교사 묶음' and hours_in(head) is not None:
                out['expected'][teacher_name(head)] = hours_in(head)
            for _, (no, start) in periods:
                if not out['periods'].get(no):
                    out['periods'][no] = start
            for col, day in days:
                for pr, (no, _) in periods:
                    raw = _cell(rows, pr, col).strip()
                    if not raw:
                        continue
                    if mode == '학급 묶음':
                        g, n = class_of(head)
                        cell = parse_cell(raw)
                        if not cell or is_free(cell[0]):
                            continue
                        fixed = fixed_word(cell[0])
                        if fixed and not cell[2]:
                            out['fixed'].append({'kind': fixed, 'grade': g, 'cls': f'{g}-{n}', 'day': day, 'period': no})
                            continue
                        for t in cell[2] or ['']:
                            _entry(out, t, day, no, f'{g}-{n}', cell[0], cell[1])
                    else:
                        ids, rest = classes_in(raw.replace('\n', ' '))
                        if not ids:
                            if fixed_word(raw) or is_free(norm(raw)):
                                continue
                            out['unknown'] += 1
                            continue
                        sj, block = subject_of(rest or '수업')
                        for cid in ids:
                            _entry(out, teacher_name(head), day, no, cid, sj, block)
    return out


def read_matrix(rows):
    """'주간 시간표': a row of days over a row of periods, then a row (or two rows) per teacher."""
    out = _found('주간 시간표')
    for r in range(len(rows) - 1):
        cols = []
        for c, v in enumerate(rows[r]):
            m, p = DAY_RE.fullmatch(norm(v)), period_of(_cell(rows, r + 1, c))
            if m and p:
                cols.append((c, DAY_NAMES.index(m.group(1)), p[0]))
        if len(cols) < 15:
            continue
        name_col = min(c for c, _, _ in cols) - 1
        if name_col < 0:
            continue
        for _, _, p in cols:
            out['periods'].setdefault(p, '')
        seen_fixed = set()

        def add_fixed(kind, grade, day, period, cls=''):
            key = (kind, grade, cls, day, period)
            if key not in seen_fixed:
                seen_fixed.add(key)
                out['fixed'].append({'kind': kind, 'grade': grade, 'cls': cls, 'day': day, 'period': period})
        has_class = lambda t: bool(classes_in(t.replace('\n', ' '))[0])
        k = r + 2
        while k < len(rows):
            head = _cell(rows, k, name_col)
            fm = FIXED_MARK.fullmatch(norm(head))
            if fm:
                grade = int(fm.group(1) or fm.group(2) or 0)
                cls = f'{int(fm.group(2))}-{int(fm.group(3))}' if fm.group(2) else ''
                for c, day, p in cols:
                    kind = fixed_word(_cell(rows, k, c))
                    if kind:
                        add_fixed(kind, grade, day, p, cls)
                k += 1
                continue
            if not looks_teacher(head):
                k += 1
                continue
            teacher = teacher_name(head)
            if hours_in(head) is not None:
                out['expected'][teacher] = hours_in(head)
            top = [_cell(rows, k, c).strip() for c, _, _ in cols]
            bot = [_cell(rows, k + 1, c).strip() for c, _, _ in cols]
            paired = k + 1 < len(rows) and teacher_name(_cell(rows, k + 1, name_col)) == teacher \
                and not any(has_class(x) for x in top) and any(has_class(x) for x in bot)
            for i, (c, day, p) in enumerate(cols):
                if not paired:
                    raw = top[i]
                    if not raw:
                        continue
                    ids, rest = classes_in(raw.replace('\n', ' '))
                    if not ids:
                        kind = fixed_word(raw)
                        if kind:
                            add_fixed(kind, 0, day, p)
                        elif not is_free(norm(raw)):
                            out['unknown'] += 1
                        continue
                    sj, block = subject_of(rest or '수업')
                    for cid in ids:
                        _entry(out, teacher, day, p, cid, sj, block)
                    continue
                t, b = norm(top[i]), bot[i]
                ids, rest = classes_in(b.replace('\n', ' ')) if b else ([], '')
                if not ids:
                    kind = fixed_word(t) or fixed_word(b)
                    if kind:
                        add_fixed(kind, 0, day, p)
                    elif (t or b) and not is_free(t or norm(b)):
                        out['unknown'] += 1
                    continue
                letter = BLOCK_LETTER.fullmatch(t)
                sj, block = (f'{letter.group(1)}블록', letter.group(1)) if letter else subject_of(t or rest or '수업')
                for cid in ids:
                    _entry(out, teacher, day, p, cid, sj, block)
            k += 2 if paired else 1
        break
    return out


HEAD_RE = {'teacher': r'교사|교사명|선생님|성명|이름|담당|담당 교사', 'day': r'요일', 'period': r'교시',
           'cls': r'반|학급|학반', 'subject': r'과목|과목명', 'block': r'블록|묶음|블록 구분', 'kind': r'구분|종류'}


def read_list(rows):
    """'표준 목록': 교사·요일·교시·반·과목(·블록·구분) header, one lesson per row."""
    out = _found('표준 목록')
    for r in range(min(len(rows), 30)):
        col = {}
        for c, v in enumerate(rows[r]):
            t = norm(v)
            for k, rx in HEAD_RE.items():
                if k not in col and re.fullmatch(rx, t):
                    col[k] = c
        if any(k not in col for k in ('teacher', 'day', 'period', 'cls', 'subject')):
            continue
        at = lambda row, k: norm(row[col[k]]) if k in col and col[k] < len(row) else ''
        for row in rows[r + 1:]:
            dm, p = DAY_RE.fullmatch(at(row, 'day')), period_of(at(row, 'period'))
            if not dm or not p:
                continue
            day, kind, cls_text, subject = DAY_NAMES.index(dm.group(1)), at(row, 'kind'), at(row, 'cls'), at(row, 'subject')
            ids, _ = classes_in(cls_text)
            if kind in ('창체', '동아리') and not ids:
                g = re.fullmatch(r'([1-9]|1[0-2])\s*학년', cls_text)
                out['fixed'].append({'kind': kind, 'grade': int(g.group(1)) if g else 0, 'cls': '', 'day': day, 'period': p[0]})
                continue
            if kind == '공강' or is_free(subject) and kind != '창체' and kind != '동아리' and subject:
                continue
            if not ids:
                out['unknown'] += 1
                continue
            out['periods'].setdefault(p[0], p[1])
            if kind in ('창체', '동아리') and not at(row, 'teacher'):
                for cid in ids:
                    out['fixed'].append({'kind': kind, 'grade': int(cid.split('-')[0]), 'cls': cid, 'day': day, 'period': p[0]})
                continue
            sj, block = subject_of(subject or kind or '수업')
            block = re.sub(r'\s*블록$', '', at(row, 'block')) or block
            for cid in ids:
                _entry(out, teacher_name(at(row, 'teacher')), day, p[0], cid, sj, block)
        break
    return out


def _clashes_between(a, b):
    def index(found):
        by_cls, by_teacher = {}, {}
        for f in found:
            for e in f['entries']:
                if not e['teacher'] or e['block'] or is_free(e['subject']):
                    continue
                by_cls.setdefault((e['cls'], e['day'], e['period']), set()).add(e['teacher'])
                by_teacher.setdefault((e['teacher'], e['day'], e['period']), set()).add(e['cls'])
        return by_cls, by_teacher
    (ac, at), (bc, bt) = index(a), index(b)
    return sum(1 for k, v in ac.items() if k in bc and not v & bc[k]) + sum(1 for k, v in at.items() if k in bt and not v & bt[k])


def parse_sheets(sheets, prefer=None):
    """sheets: [{'name', 'rows'}] -> {'slots', 'layouts', 'periods', 'warnings', 'sheets'} (raises ValueError if nothing)."""
    marked = [s for s in sheets if s['rows'] and s['rows'][0] and str(s['rows'][0][0]).startswith('[CampusView')]
    if marked:
        # A file CampusView exported: only the editable sheet is read, the others are views of the same lessons.
        editable = [s for s in marked if str(s['rows'][0][0]).startswith(EDIT_MARK)]
        if editable:
            sheets = editable
        else:
            sheets = [s for s in sheets if not (s['rows'] and s['rows'][0] and str(s['rows'][0][0]).startswith(VIEW_MARK))]
            if not sheets:
                raise ValueError('보기용 시트(학급별·교사별 등)만 있는 파일은 다시 올릴 수 없습니다. NEIS 원본 파일이나 「엑셀로 내려받기」의 전체판 시트가 포함된 파일을 올려 주세요.')
    per_sheet = []
    for s in sheets:
        found = [f for f in (read_matrix(s['rows']), read_blocks(s['rows'], '학급 묶음'), read_blocks(s['rows'], '교사 묶음'),
                             read_list(s['rows'])) if f['entries'] or f['fixed']]
        if found:
            per_sheet.append((s['name'], found))
    order = [x for x in per_sheet if x[0] == prefer] + [x for x in per_sheet if x[0] != prefer]
    used, skipped = [], []
    for name, found in order:
        if sum(_clashes_between(u, found) for _, u in used):
            skipped.append(name)
        else:
            used.append((name, found))
    if not any(f['entries'] for _, found in used for f in found):
        raise ValueError('시간표 모양을 찾지 못했습니다. 이런 표를 읽을 수 있습니다: ① 반 이름(1학년 1반·1-1) 칸 오른쪽에 월~금, '
                         '아래에 1교시~ ② 선생님 이름 칸 오른쪽에 월~금, 아래에 1교시~ ③ 위에 요일 줄(월월월…)과 교시 줄(1 2 3…), '
                         '줄마다 선생님 ④ 표준 목록(머리 줄에 교사·요일·교시·반·과목).')
    slots, seen, layouts, periods, unknown, expected = [], set(), [], {}, 0, {}
    for _, found in used:
        for f in found:
            if f['layout'] not in layouts:
                layouts.append(f['layout'])
            unknown += f['unknown']
            expected.update(f['expected'])
            for no, start in f['periods'].items():
                if not periods.get(no):
                    periods[no] = start
            for e in f['entries']:
                if is_free(e['subject']):
                    continue
                kind = '블록' if e['block'] else (fixed_word(e['subject']) or '수업')
                s = {'day': e['day'], 'period': e['period'], 'grade': int(e['cls'].split('-')[0]), 'cls': e['cls'],
                     'teacher': e['teacher'][:40], 'subject': e['subject'][:40], 'block': e['block'][:4], 'kind': kind}
                key = (s['day'], s['period'], s['cls'], s['teacher'], s['subject'], s['block'])
                if key not in seen:
                    seen.add(key)
                    slots.append(s)
            for x in f['fixed']:
                s = {'day': x['day'], 'period': x['period'], 'grade': x['grade'], 'cls': x['cls'], 'teacher': '',
                     'subject': x['kind'], 'block': '', 'kind': x['kind']}
                key = (s['day'], s['period'], s['cls'] or f'g{s["grade"]}', '', s['kind'], '')
                if key not in seen:
                    seen.add(key)
                    slots.append(s)
    if len(slots) > MAX_SLOTS:
        raise ValueError(f'수업 칸이 너무 많습니다({len(slots)}개). 한 학교의 시간표 파일인지 확인하세요.')
    warnings = []
    if skipped:
        warnings.append('서로 다른 수업이 적힌 시트가 있어 읽지 않았습니다: ' + ', '.join(skipped)
                        + '. 다른 시트를 읽으려면 그 시트만 남겨 올려 주세요.')
    if unknown:
        warnings.append(f'반을 알아보지 못한 칸 {unknown}개는 읽지 않았습니다(연수·협의회 등).')
    counted = {}
    for s in slots:
        if s['teacher'] and s['kind'] in ('수업', '블록'):
            counted.setdefault(s['teacher'], set()).add((s['day'], s['period']))
    for name, hours in expected.items():
        if name in counted and len(counted[name]) != hours:
            warnings.append(f'{name} 선생님: 파일에 적힌 시수는 {hours}시간인데 읽은 수업은 {len(counted[name])}시간입니다.')
    return {'slots': slots, 'layouts': layouts, 'periods': {str(k): v for k, v in sorted(periods.items())},
            'warnings': warnings, 'sheets': [n for n, _ in used]}


# ------------------------------------------------------------------ xlsx reading (all sheets, merged cells)
def _date_styles(root, ns):
    """Numbers of the cell styles that show a number as a date or a time."""
    codes = {int(x.get('numFmtId')): x.get('formatCode') or '' for x in root.findall('m:numFmts/m:numFmt', ns)}

    def is_date(n):
        if n not in codes:
            return 14 <= n <= 22 or 27 <= n <= 36 or 45 <= n <= 47 or 50 <= n <= 58      # built in, the last two groups for Korean Excel
        if re.search(r'\[[hms]+\]', codes[n], re.I):
            return False                                                                # a length of time, not a moment
        return bool(re.search(r'[ymdhs]', re.sub(r'"[^"]*"|\\.|\[[^\]]*\]|_.|General', '', codes[n]), re.I))
    return {i for i, xf in enumerate(root.findall('m:cellXfs/m:xf', ns)) if is_date(int(xf.get('numFmtId') or 0))}


def _shown(text, dated, base):
    """A stored number as a person reads it: 46093 -> 2026-03-12 in a date cell, 0.30000000000000004 -> 0.3."""
    try:
        v = float(text)
        if dated and 0 <= v < 2958466:
            moment = base + timedelta(seconds=round(v * 86400))
            clock = moment.strftime('%H:%M')
            return clock if v < 1 else moment.date().isoformat() + ('' if v == int(v) else ' ' + clock)
        return text if len(text) < 16 else f'{v:.15g}'
    except (ValueError, OverflowError):
        return text


def read_workbook(blob, shown=False):
    """The visible sheets as rows of text. shown: dates and long decimals as a person sees them (collect.py)."""
    if len(blob) > XLSX_MAX_BYTES:
        raise ValueError('엑셀 파일은 8MB 이하만 올릴 수 있습니다.')
    try:
        z = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        raise ValueError('xlsx 형식의 엑셀 파일이 아닙니다. NEIS에서 내려받은 파일이 .xls이면 엑셀에서 열어 '
                         '「Excel 통합 문서(*.xlsx)」로 저장해 올려 주세요.') from None
    if sum(i.file_size for i in z.infolist()) > XLSX_MAX_UNZIPPED:
        raise ValueError('엑셀 파일 내용이 너무 큽니다.')
    ns = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main',
          'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
          'p': 'http://schemas.openxmlformats.org/package/2006/relationships'}
    M = '{%s}' % ns['m']

    def xml(name):
        data = z.read(name)
        if b'<!DOCTYPE' in data or b'<!ENTITY' in data:
            raise ValueError('지원하지 않는 엑셀 파일입니다.')
        return ET.fromstring(data)

    def col_index(ref):
        idx = 0
        for ch in re.match(r'([A-Z]+)', ref).group(1):
            idx = idx * 26 + ord(ch) - 64
        return idx - 1

    try:
        wb = xml('xl/workbook.xml')
        rels = {x.get('Id'): x.get('Target') for x in xml('xl/_rels/workbook.xml.rels').findall('p:Relationship', ns)}
        shared = []
        if 'xl/sharedStrings.xml' in z.namelist():
            shared = [''.join(t.text or '' for t in si.iter(M + 't')) for si in xml('xl/sharedStrings.xml').findall('m:si', ns)]
        dated = _date_styles(xml('xl/styles.xml'), ns) if shown and 'xl/styles.xml' in z.namelist() else set()
        since_1904 = shown and (props := wb.find('m:workbookPr', ns)) is not None and props.get('date1904') in ('1', 'true')
        base = datetime(1904, 1, 1) if since_1904 else datetime(1899, 12, 30)
        out = []
        for sheet in wb.findall('m:sheets/m:sheet', ns)[:MAX_SHEETS]:
            if sheet.get('state') in ('hidden', 'veryHidden'):
                continue
            target = rels[sheet.get('{%s}id' % ns['r'])].lstrip('/')
            root = xml(target if target.startswith('xl/') else 'xl/' + target)
            grid = {}
            for row in root.iter(M + 'row'):
                r = int(row.get('r', len(grid) + 1)) - 1
                if r >= MAX_ROWS:
                    break
                for c in row.findall('m:c', ns):
                    ci = col_index(c.get('r', 'A1'))
                    if ci >= MAX_COLS:
                        continue
                    t, v = c.get('t'), c.find('m:v', ns)
                    if t == 's':
                        val = shared[int(v.text)] if v is not None else ''
                    elif t == 'inlineStr':
                        val = ''.join(x.text or '' for x in c.iter(M + 't'))
                    elif t == 'b':
                        val = 'TRUE' if v is not None and v.text == '1' else 'FALSE'
                    else:
                        val = v.text if v is not None and v.text else ''
                        if re.fullmatch(r'-?\d+\.0+', val):
                            val = val.split('.')[0]
                        if shown and t in (None, 'n'):
                            val = _shown(val, int(c.get('s') or 0) in dated, base)
                    if val != '':
                        grid[(r, ci)] = _CTRL.sub('', val)
            for mc in root.iter(M + 'mergeCell'):
                m = re.fullmatch(r'([A-Z]+)(\d+):([A-Z]+)(\d+)', mc.get('ref', ''))
                if not m:
                    continue
                c1, r1, c2, r2 = col_index(m.group(1)), int(m.group(2)) - 1, col_index(m.group(3)), int(m.group(4)) - 1
                val = grid.get((r1, c1), '')
                if val and (r2 - r1 + 1) * (c2 - c1 + 1) <= 400:
                    for rr in range(r1, min(r2, MAX_ROWS - 1) + 1):
                        for cc in range(c1, min(c2, MAX_COLS - 1) + 1):
                            grid.setdefault((rr, cc), val)
            if not grid:
                continue
            n_rows, n_cols = max(r for r, _ in grid) + 1, max(c for _, c in grid) + 1
            rows = [[grid.get((r, c), '') for c in range(n_cols)] for r in range(n_rows)]
            out.append({'name': sheet.get('name', '')[:40], 'rows': rows})
        return out
    except (KeyError, AttributeError, ET.ParseError, IndexError, TypeError):
        raise ValueError('엑셀 파일을 읽을 수 없습니다.') from None


# ------------------------------------------------------------------ checks
def _staff_list(db):
    return [s for s in staff.staff_public(db) if s.get('active') is not False]


@functools.lru_cache(maxsize=4096)        # the same few subjects, thousands of times a request
def _subject_match(a, b):
    a, b = norm(a), norm(b)
    return bool(a and b and (a.startswith(b) or b.startswith(a)))


def handed(s):
    """Key in `names` of a lesson given to somebody with 「수업 넘기기」: the person was picked, not only the name."""
    return f'{s["teacher"]}|{s.get("cls", "")}|{s["subject"]}|{s.get("block", "")}'          # maker.py asks before there are classes


def lessons_of(db, sid):
    """How many lessons the timetable in use has for somebody (the screen offers 「수업 넘기기」)."""
    row = version(db, status='current')
    return sum(x['teacherId'] == sid for x in slots_of(db, row['id'])) if row else 0


def hand_over(db, row, who, parts):
    """The lessons of a timetable with some of who's given to others: (slots, names, how many). parts: (class, subject, block) -> staff id."""
    people = {p['id']: p['name'] for p in _staff_list(db)}
    if not parts or any(not isinstance(v, str) or v not in people for v in parts.values()):
        raise ValueError('수업을 받을 선생님을 교직원 명렬에서 고르세요.')
    if who in parts.values():
        raise ValueError('넘기는 선생님과 받는 선생님이 같습니다.')
    given, count = {people[v] for v in parts.values()}, Counter(people.values())
    names, out, seen, moved = json.loads(row['names']), [], set(), 0
    for x in slots_of(db, row['id']):
        to = parts.get((x['cls'], x['subject'], x['block'])) if (x['teacherId'] or x['teacher']) == who else None
        if to:
            x, moved = {**x, 'teacher': people[to], 'teacherId': to}, moved + 1
            names[handed(x)] = to
        elif x['teacherId'] and (x['teacher'] in given or count[x['teacher']] > 1):
            names.setdefault(handed(x), x['teacherId'])          # a namesake keeps the lessons already linked
        key = tuple(x[k] for k in ('day', 'period', 'cls', 'teacher', 'teacherId', 'subject', 'block'))
        if key not in seen:                                      # both were in the same lesson before
            seen.add(key)
            out.append(x)
    if not moved:
        raise ValueError('넘길 수업이 없습니다. 화면을 다시 열어 주세요.')
    return out, names, moved


def match_teachers(db, slots, names):
    """Fill teacherId. names: {teacher name: staff id or ''} chosen in the preview for unresolved names.
    Returns (unknown names, {ambiguous name: [candidate staff]})."""
    by_name = {}
    for s in _staff_list(db):
        by_name.setdefault(s['name'], []).append(s)
    unknown, ambiguous = set(), {}
    for s in slots:
        s['teacherId'] = ''
        if not s['teacher']:
            continue
        chosen = next((names[k] for k in (handed(s), s['teacher']) if k in names), None)
        if chosen is not None:
            s['teacherId'] = chosen
            continue
        cands = by_name.get(s['teacher'], [])
        if len(cands) == 1:
            s['teacherId'] = cands[0]['id']
        elif not cands:
            unknown.add(s['teacher'])
        else:
            fit = [c for c in cands if _subject_match(c.get('subject', ''), s['subject'])]
            if len(fit) == 1:
                s['teacherId'] = fit[0]['id']
            else:
                ambiguous[s['teacher']] = [{'id': c['id'], 'name': c['name'], 'dept': c.get('dept', ''), 'subject': c.get('subject', '')} for c in cands]
    return sorted(unknown), ambiguous


def known_classes(db):
    out = []
    for g in staff.school(db).get('grades', []):
        for c in g.get('classes', []):
            out.append(f'{g["grade"]}-{c["no"]}')
    return out


def analyze(db, slots, s):
    """Overlaps, lessons outside the school's periods and classes the school does not have."""
    teacher_at, class_at = {}, {}
    for x in slots:
        if x['kind'] not in ('수업',):
            continue
        if x['teacher']:
            teacher_at.setdefault((x['teacherId'] or x['teacher'], x['day'], x['period']), []).append(x)
        class_at.setdefault((x['cls'], x['day'], x['period']), []).append(x)
    clashes = []
    for (who, d, p), items in teacher_at.items():
        classes = sorted({i['cls'] for i in items})
        if len(classes) > 1:
            clashes.append({'type': 'teacher', 'day': d, 'period': p, 'teacher': items[0]['teacher'], 'classes': classes,
                            'text': f'{DAY_NAMES[d]} {p}교시: {items[0]["teacher"]} 선생님이 {", ".join(classes)} 두 반 이상에 있습니다.'})
    for (cls, d, p), items in class_at.items():
        teachers = sorted({i['teacher'] or '(교사 없음)' for i in items})
        if len(teachers) > 1:
            clashes.append({'type': 'class', 'day': d, 'period': p, 'cls': cls, 'teachers': teachers,
                            'text': f'{DAY_NAMES[d]} {p}교시: {cls}에 {", ".join(teachers)} 선생님이 함께 있습니다.'})
    outside = []
    for x in slots:
        limit = periods_for(s, x['grade'], x['day']) if x['day'] < s['days'] else 0
        if x['period'] > limit:
            outside.append(x)
    classes = known_classes(db)
    missing = sorted({x['cls'] for x in slots if x['cls'] and classes and x['cls'] not in classes},
                     key=lambda c: tuple(int(v) for v in c.split('-')))
    return {'clashes': sorted(clashes, key=lambda c: (c['day'], c['period'], c['text']))[:200], 'clashCount': len(clashes),
            'outside': [{'day': x['day'], 'period': x['period'], 'cls': x['cls'] or f'{x["grade"]}학년', 'subject': x['subject']}
                        for x in outside[:100]], 'outsideCount': len(outside), 'missingClasses': missing}


def suggested_periods(slots, s):
    """Periods per grade and weekday as read from the file (for 「읽은 교시 수를 이 시간표에 쓰기」)."""
    out = {}
    for x in slots:
        if not x['grade']:
            continue
        row = out.setdefault(str(x['grade']), [0] * 6)
        row[x['day']] = max(row[x['day']], x['period'])
    return out


def cell_maps(slots):
    """Text of every class, teacher and room cell, to find what changed between two versions."""
    by_class, by_teacher = {}, {}
    for x in slots:
        label = (f'{x["block"]}_' if x['block'] else '') + x['subject']
        if x['cls']:
            by_class.setdefault((x['cls'], x['day'], x['period']), set()).add(f'{label} {x["teacher"]}'.strip())
        else:
            by_class.setdefault((f'{x["grade"]}학년' if x['grade'] else '전체', x['day'], x['period']), set()).add(label)
        if x['teacher']:
            by_teacher.setdefault((x['teacherId'] or x['teacher'], x['day'], x['period']), set()).add(f'{x["cls"]} {label}')
    return by_class, by_teacher


def diff(old, new):
    oc, ot = cell_maps(old)
    nc, nt = cell_maps(new)
    changes = []
    for key in sorted(set(oc) | set(nc), key=lambda k: (k[1], k[2], k[0])):
        a, b = ', '.join(sorted(oc.get(key, ()))), ', '.join(sorted(nc.get(key, ())))
        if a != b:
            changes.append({'cls': key[0], 'day': key[1], 'period': key[2], 'before': a, 'after': b})
    teachers = {}
    names = {x['teacherId'] or x['teacher']: x['teacher'] for x in old + new if x['teacher']}
    for key in set(ot) | set(nt):
        if ot.get(key) != nt.get(key):
            teachers[key[0]] = teachers.get(key[0], 0) + 1
    return {'changes': changes, 'count': len(changes),
            'teachers': sorted(({'key': k, 'name': names.get(k, k), 'count': v} for k, v in teachers.items()), key=lambda t: (-t['count'], t['name']))}


def changed_keys(db, row):
    prev = previous_of(db, row)
    if not prev:
        return {'class': [], 'teacher': []}
    oc, ot = cell_maps(slots_of(db, prev['id']))
    nc, nt = cell_maps(slots_of(db, row['id']))
    return {'class': sorted(f'{k[0]}|{k[1]}|{k[2]}' for k in set(oc) | set(nc) if oc.get(k) != nc.get(k)),
            'teacher': sorted(f'{k[0]}|{k[1]}|{k[2]}' for k in set(ot) | set(nt) if ot.get(k) != nt.get(k)),
            'previous': prev['id']}


def _md(iso):
    d = date.fromisoformat(iso)
    return f'{d.month}월 {d.day}일'


def affected(db, row):
    """Everyone whose own lessons differ from the timetable before (everyone in it, the first time)."""
    changed = changed_keys(db, row)
    return {k.split('|')[0] for k in changed['teacher']} if 'previous' in changed else {x['teacherId'] for x in slots_of(db, row['id'])}


def _tell(db, who, title, note):
    if reminders:
        for uid in sorted(who & {p['id'] for p in _staff_list(db)}):
            reminders.notify(db, uid, 'timetable', title, note)


def tell_teachers(db, row, also=()):
    """After a timetable is confirmed or planned. also: people who were told of a plan this one replaces."""
    day, first = _md(row['base_date']), previous_of(db, row) is None
    note = f'{day}부터 쓰는 「{row["label"]}」입니다.' + ('' if first else ' 바뀐 칸은 시간표에 노란색으로 보입니다.')
    title = '새 시간표가 나왔습니다' if first else '내 시간표가 바뀌었습니다'
    if row['status'] == 'planned':
        title = title if first else f'{day}부터 내 시간표가 바뀝니다'
        note += ' 그날까지는 지금 시간표를 씁니다. 시간표의 「보는 주」에서 새 시간표를 골라 미리 볼 수 있습니다.'
    who = affected(db, row) - {sid for sid, d in staff.leaving(db).items() if d <= (row['base_date'] or '')}
    _tell(db, who, title, note)
    _tell(db, set(also) - who, '예정된 새 시간표가 고쳐졌습니다', f'{day}부터 쓰는 「{row["label"]}」에서 선생님 수업은 지금 시간표와 같습니다.')


def _drop(db, vid):
    db.execute('DELETE FROM tt_slots WHERE version_id=?', (vid,))
    db.execute('DELETE FROM tt_versions WHERE id=?', (vid,))


def drop_drafts(db):
    """A new draft takes the place of the old one but keeps the periods and times written for it (or for the planned one,
    which it is most likely a correction of)."""
    plan = version(db, status='planned')
    hours = plan['hours'] if plan else None
    for old in db.execute("SELECT id, hours FROM tt_versions WHERE status='draft'").fetchall():
        hours = old['hours']
        _drop(db, old['id'])
    return hours


def _put_in_use(db, vid):
    s, row = settings(db), version(db, vid)
    db.execute("UPDATE tt_versions SET status='past', hours=? WHERE status='current'", (json.dumps({k: s[k] for k in HOURS}, ensure_ascii=False),))
    if row['hours']:
        db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (KEY, json.dumps(with_hours(s, row), ensure_ascii=False)))
    db.execute("UPDATE tt_versions SET status='current', hours=NULL, since=? WHERE id=?", (datetime.now(timezone.utc).isoformat(), vid))
    for old in db.execute(f"SELECT id FROM tt_versions WHERE status='past' ORDER BY {IN_USE} LIMIT -1 OFFSET ?", (KEEP_PAST,)).fetchall():
        _drop(db, old['id'])


def turn(db):
    """The planned timetable becomes the current one on its 기준일. server.py asks before every answer, so nothing has to
    run at midnight and a server that was off that day catches up."""
    due = "SELECT * FROM tt_versions WHERE status='planned' AND base_date<=?"
    if not db.execute(due, (today().isoformat(),)).fetchone():
        return
    db.execute('BEGIN IMMEDIATE')
    row = db.execute(due, (today().isoformat(),)).fetchone()        # another request may have been faster
    if row:
        _put_in_use(db, row['id'])
        tell_teachers(db, version(db, row['id']))
        if bookings:
            bookings.refresh(db)
        log(db, '(자동)', '예약한 시간표 시작', f'{row["label"]} · 기준일 {row["base_date"]}')
    db.commit()


def _apply_names(db, vid, names):
    slots = slots_of(db, vid)
    unknown, ambiguous = match_teachers(db, slots, names)
    db.execute('UPDATE tt_slots SET teacher_id=? WHERE version_id=?', ('', vid))
    for x in slots:
        if x['teacherId']:
            db.execute('UPDATE tt_slots SET teacher_id=? WHERE version_id=? AND day=? AND period=? AND cls=? AND teacher=? AND subject=? AND block=?',
                       (x['teacherId'], vid, x['day'], x['period'], x['cls'], x['teacher'], x['subject'], x['block']))
    db.execute('UPDATE tt_versions SET names=? WHERE id=?', (json.dumps(names, ensure_ascii=False), vid))
    return slots, unknown, ambiguous


def relink(db):
    """After the roster changed: lessons that had no teacher on the roster yet find theirs by name.
    Existing links stay, and so does a name someone left open on purpose in the preview."""
    if not db.execute("SELECT 1 FROM tt_slots WHERE teacher_id='' AND teacher<>'' LIMIT 1").fetchone():
        return
    for v in db.execute('SELECT id, names FROM tt_versions').fetchall():
        names = json.loads(v['names'])
        loose = [x for x in slots_of(db, v['id']) if x['teacher'] and not x['teacherId'] and x['teacher'] not in names]
        match_teachers(db, loose, {})
        for x in loose:
            if x['teacherId']:
                db.execute("UPDATE tt_slots SET teacher_id=? WHERE version_id=? AND day=? AND period=? AND cls=? AND teacher=? AND subject=? AND block=? AND teacher_id=''",
                           (x['teacherId'], v['id'], x['day'], x['period'], x['cls'], x['teacher'], x['subject'], x['block']))


def preview(db, row):
    s = with_hours(settings(db), row)
    slots = slots_of(db, row['id'])
    names = json.loads(row['names'])
    unknown, ambiguous = match_teachers(db, slots, names)
    check = analyze(db, slots, s)
    cur = version(db, status='current')
    d = diff(slots_of(db, cur['id']), slots) if cur else None
    blockers = []
    no_staff = not _staff_list(db)
    if check['clashCount'] and no_staff:       # two people of one name look like one person in two rooms
        blockers.append(f'겹치는 수업이 {check["clashCount"]}곳 있습니다. 교직원 명렬이 비어 있어 이름이 같은 선생님을 나누지 못했을 수 있습니다. '
                        '명렬을 먼저 올리고 이 화면을 다시 열면 이 초안을 새로 확인합니다.')
    elif check['clashCount']:
        blockers.append(f'겹치는 수업 {check["clashCount"]}곳을 NEIS나 엑셀에서 고친 뒤 다시 올려 주세요.')
    if check['outsideCount']:
        blockers.append(f'정해 둔 교시 수를 넘는 수업이 {check["outsideCount"]}개 있습니다. 이 시간표의 교시 수를 늘리거나 파일을 고쳐 주세요.')
    if ambiguous:
        blockers.append('같은 이름의 선생님이 있어 누구인지 골라 주세요: ' + ', '.join(sorted(ambiguous)))
    return {'version': describe(row), 'slotCount': len(slots),
            'lessonCount': sum(1 for x in slots if x['kind'] in ('수업', '블록')),
            'teacherCount': len({x['teacherId'] or x['teacher'] for x in slots if x['teacher']}),
            'classCount': len({x['cls'] for x in slots if x['cls']}),
            'unknownTeachers': unknown, 'ambiguous': ambiguous, 'names': names, **check,
            'suggestedPeriods': suggested_periods(slots, s), 'settings': public_settings(s), 'diff': d, 'blockers': blockers, 'canConfirm': not blockers, 'noStaff': no_staff}


# ------------------------------------------------------------------ rooms
def rooms_for(db, s):
    """(room list, function slot -> room id). Subject rules first, then the classroom of the class."""
    rooms = staff.records(db, 'room')
    by_class = {}
    for r in rooms:
        for text in (r.get('name', ''), r.get('use', '')):
            c = class_of(re.sub(r'\s*교실$', '', norm(text)))
            if c:
                by_class.setdefault(f'{c[0]}-{c[1]}', r['id'])
    known = {r['id'] for r in rooms}
    rules = [x for x in s['subjectRooms'] if x['roomId'] in known]

    def room_of(x):
        for rule in rules:
            if _subject_match(rule['subject'], x['subject']):
                return rule['roomId']
        return '' if x['kind'] == '블록' else by_class.get(x['cls'], '')
    return [{'id': r['id'], 'name': r.get('name', ''), 'kind': r.get('kind', '')} for r in rooms], room_of


# ------------------------------------------------------------------ access
grants = None                       # set by server.py


def roles(handler, db):
    """(tier, who, staff row, can manage)."""
    tier, who, me = staff.viewer_tier(handler, db)
    manage = tier == 'admin' or grants.allowed(db, 'timetable', me)
    return tier, who, me, manage


def can_make(db, me, manage):
    return manage or grants.allowed(db, 'maker', me)


def can_see(db, tier):
    return settings(db)['visibility'] == 'all' or tier != 'public'


# ------------------------------------------------------------------ reads
def public_settings(s):
    return {k: s[k] for k in ('days', 'defaultPeriods', 'periods', 'times', 'length', 'visibility')}


def short(x, room_of):
    return {'d': x['day'], 'p': x['period'], 'g': x['grade'], 'c': x['cls'], 't': x['teacher'], 'tid': x['teacherId'],
            's': x['subject'], 'b': x['block'], 'k': x['kind'], 'r': room_of(x)}


def view_data(db, row, s):
    rooms, room_of = rooms_for(db, s)
    slots = slots_of(db, row['id']) if row else []
    teachers = {}
    for x in slots:
        if x['teacher']:
            teachers.setdefault(x['teacherId'] or x['teacher'], {'key': x['teacherId'] or x['teacher'], 'id': x['teacherId'], 'name': x['teacher'], 'subjects': set()})['subjects'].add(x['subject'])
    staff_by_id = {p['id']: p for p in staff.staff_public(db)}
    for t in teachers.values():
        p = staff_by_id.get(t['id'])
        t['dept'] = p.get('dept', '') if p else ''
        t['subjects'] = sorted(t['subjects'])
    classes = sorted({x['cls'] for x in slots if x['cls']} | set(known_classes(db)), key=lambda c: tuple(int(v) for v in c.split('-')))
    return {'version': describe(row), 'settings': public_settings(s),
            'slots': [short(x, room_of) for x in slots],
            'teachers': sorted(teachers.values(), key=lambda t: (t['name'], t['dept'])), 'classes': classes,
            'rooms': rooms, 'changed': changed_keys(db, row) if row else {'class': [], 'teacher': []}}


def get(handler, db, path):
    tier, who, me, manage = roles(handler, db)
    s = settings(db)
    query = parse_qs(urlsplit(handler.path).query)
    if path == '/api/timetable/data':
        base = {'canManage': manage, 'canMake': can_make(db, me, manage), 'me': me['id'] if me else None, 'tier': tier}
        if not can_see(db, tier):
            return handler.reply(200, {**base, 'hidden': True, 'version': None, 'settings': public_settings(s)})
        out, plan = view_data(db, version(db, status='current'), s), version(db, status='planned')
        if plan:
            following = view_data(db, plan, with_hours(s, plan))
            out['next'] = {k: following[k] for k in ('version', 'settings', 'slots', 'teachers', 'classes', 'changed')}
        return handler.reply(200, {**base, 'hidden': False, **out})
    if path == '/api/timetable/standard':
        # The read-only copy for the work-dashboard app: the 7 standard columns and a revision number.
        if not can_see(db, tier):
            return handler.fail(401, '교직원 로그인 후 볼 수 있습니다.')
        row = version(db, status='current')
        rev = str(row['id']) if row else '0'
        if query.get('rev') == [rev] or handler.headers.get('If-None-Match') == f'"tt-{rev}"':
            handler.send_response(304)
            handler.headers_common()
            handler.send_header('ETag', f'"tt-{rev}"')
            handler.end_headers()
            return None
        return handler.reply(200, {'rev': int(rev), 'baseDate': row['base_date'] if row else None,
                                   'columns': STD_COLUMNS, 'rows': standard_rows(slots_of(db, row['id'])) if row else []})
    if path == '/api/timetable/export.xlsx':
        if not can_see(db, tier):
            return handler.fail(401, '교직원 로그인 후 볼 수 있습니다.')
        sheet = query.get('sheet', [''])[0]
        if sheet and sheet not in EXPORT_SHEETS:
            return handler.fail(400, '내려받을 시트 종류가 올바르지 않습니다.')
        vid = query.get('version', [''])[0]
        row = version(db, int(vid)) if vid.isdigit() else version(db, status='current')
        if not row or (row['status'] == 'draft' and not manage):
            return handler.fail(404, '내보낼 시간표가 없습니다.')
        body = export_xlsx(db, row, with_hours(s, row), only=sheet or None)
        suffix = f'_{EXPORT_SHEETS[sheet]}' if sheet else ''
        name = f'시간표{suffix}_{row["base_date"] or staff.local_day(row["created_at"])}_v{row["id"]}.xlsx'
        return handler.devices.send_file(handler, body, name, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    if path == '/api/timetable/manage':
        if not manage:
            return handler.fail(401 if tier == 'public' else 403, '관리자 또는 시간표 담당 선생님만 볼 수 있습니다.')
        draft = version(db, status='draft')
        out = {'settings': s, 'isAdmin': tier == 'admin', 'draft': preview(db, draft) if draft else None, 'today': today().isoformat(),
               'current': describe(version(db, status='current')), 'planned': describe(version(db, status='planned')),
               'versions': [describe(r) for r in db.execute(f"SELECT * FROM tt_versions WHERE status IN ('current','past') ORDER BY {IN_USE} LIMIT 20")],
               'staff': [{'id': p['id'], 'name': p['name'], 'dept': p.get('dept', ''), 'subject': p.get('subject', '')} for p in _staff_list(db)],
               'rooms': rooms_for(db, s)[0], 'schoolClasses': known_classes(db),
               'log': [dict(r) for r in db.execute('SELECT at, by, action, detail FROM tt_change_log ORDER BY seq DESC LIMIT 50')]}
        if tier == 'admin' and out['draft']:             # only the administrator knows who is about to leave
            going, taught = staff.leaving(db), {x['teacherId'] for x in slots_of(db, draft['id'])}
            out['draft']['leaving'] = [{'name': p['name'], 'date': going[p['id']]} for p in out['staff'] if p['id'] in going and p['id'] in taught]
        return handler.reply(200, out)
    return handler.fail(404, '요청한 기능이 없습니다.')


def standard_rows(slots):
    rows = []
    for x in slots:
        if x['kind'] in ('창체', '동아리') and not x['teacher']:
            where = x['cls'] or (f'{x["grade"]}학년' if x['grade'] else '전체')
            rows.append(['', DAY_NAMES[x['day']], str(x['period']), where, x['subject'], '', x['kind']])
        else:
            rows.append([x['teacher'], DAY_NAMES[x['day']], str(x['period']), x['cls'], x['subject'], x['block'], x['kind']])
    return rows


# ------------------------------------------------------------------ writes
def _authorize(handler, db, making=False):
    tier, who, me, manage = roles(handler, db)
    if not (can_make(db, me, manage) if making else manage):
        handler.fail(401 if tier == 'public' else 403, '관리자 또는 권한을 받은 선생님만 바꿀 수 있습니다.')
        return None
    if tier == 'admin':
        session = handler.session(db)
        ok = hmac.compare_digest(handler.headers.get('X-CSRF-Token', ''), session['csrf'])
    else:
        ok = hmac.compare_digest(handler.headers.get('X-CSRF-Token', ''), me['csrf'])
    if not ok:
        handler.fail(403, '요청 인증을 확인할 수 없습니다. 다시 로그인하세요.')
        return None
    if tier == 'admin':
        return tier, who
    return tier, f'{json.loads(me["payload"])["name"]}({me["id"]})'


def mutate(handler, db, path, data):
    auth = _authorize(handler, db)
    if not auth:
        return None
    tier, by = auth
    try:
        if path == '/api/timetable/import':
            try:
                blob = base64.b64decode(str(data.get('file', '')), validate=True)
            except (binascii.Error, ValueError):
                return handler.fail(400, '파일을 읽을 수 없습니다.')
            source = data.get('source', 'NEIS 내보내기')
            name = data.get('fileName', '')
            if source not in SOURCES or not isinstance(name, str) or len(name) > 120:
                return handler.fail(400, '가져오기 요청이 올바르지 않습니다.')
            prefer = data.get('sheet') if isinstance(data.get('sheet'), str) else None
            found = parse_sheets(read_workbook(blob), prefer)
            db.execute('BEGIN IMMEDIATE')
            hours = drop_drafts(db)
            label = re.sub(r'\.xls[xm]?$', '', _CTRL.sub('', name).strip(), flags=re.I)[:60] or '가져온 시간표'      # teachers read this name
            vid = _store_version(db, found['slots'], 'draft', label, source, _CTRL.sub('', name)[:120], found['layouts'],
                                 found['warnings'], by, hours)
            _apply_names(db, vid, {})
            log(db, by, '가져오기', f'{name} ({source}, {len(found["slots"])}칸, {"·".join(found["layouts"])})')
            db.commit()
            return handler.reply(200, {'draft': preview(db, version(db, vid)), 'sheets': found['sheets'], 'periods': found['periods']})
        if path == '/api/timetable/handover':
            who, given = data.get('from'), data.get('parts')
            if not isinstance(who, str) or not who or not isinstance(given, list) or len(given) > 300 or \
                    any(not isinstance(g, dict) or any(not isinstance(g.get(k), str) for k in ('cls', 'subject', 'block', 'to')) for g in given):
                return handler.fail(400, '수업 넘기기 형식이 올바르지 않습니다.')
            db.execute('BEGIN IMMEDIATE')
            row = version(db, data.get('versionId')) if type(data.get('versionId')) is int else None
            if not row or row['status'] not in ('current', 'planned'):
                raise LookupError('이 시간표는 이미 바뀌었습니다. 화면을 다시 열어 주세요.')
            if version(db, status='draft') and data.get('replace') is not True:
                db.rollback()
                return handler.fail(409, '확정하지 않은 초안이 있습니다. 그 초안을 버리고 새로 만들지 확인해 주세요.')
            slots, names, moved = hand_over(db, row, who, {(g['cls'], g['subject'], g['block']): g['to'] for g in given})
            drop_drafts(db)
            vid = _store_version(db, slots, 'draft', row['label'], '수업 넘기기', row['file_name'], ['수업 넘기기'],
                                 ['NEIS 시간표에서도 선생님을 바꿔 주세요. 그대로 두면 다음에 NEIS 파일을 올릴 때 예전 이름으로 돌아갑니다.'], by, row['hours'])
            _apply_names(db, vid, names)
            log(db, by, '수업 넘기기', f'{row["label"]} · {moved}칸')
            db.commit()
            return handler.reply(200, {'moved': moved})
        if path == '/api/timetable/names':
            row = _draft(db, data)
            names = data.get('names')
            if not isinstance(names, dict) or len(names) > 200:
                return handler.fail(400, '선생님 연결 형식이 올바르지 않습니다.')
            known = {p['id'] for p in _staff_list(db)}
            clean = {}
            for k, v in names.items():
                if not isinstance(k, str) or len(k) > 40 or not isinstance(v, str) or (v and v not in known):
                    return handler.fail(400, '교직원 명렬에 있는 선생님을 고르세요.')
                clean[k] = v
            _apply_names(db, row['id'], {**json.loads(row['names']), **clean})
            db.commit()
            return handler.reply(200, {'draft': preview(db, version(db, row['id']))})
        if path == '/api/timetable/hours':
            db.execute('BEGIN IMMEDIATE')
            row = version(db, data.get('versionId')) if type(data.get('versionId')) is int else None
            if not row or row['status'] not in ('draft', 'planned'):
                raise LookupError('이 시간표는 이미 바뀌었습니다. 화면을 다시 열어 주세요.')
            given, now_s = data.get('hours'), settings(db)
            if given is not None and (not isinstance(given, dict) or set(given) - set(HOURS)):
                raise ValueError('교시 수와 시작 시각의 형식이 올바르지 않습니다.')
            clean = clean_settings(given or {}, db, current=now_s)
            own = {k: clean[k] for k in HOURS}
            db.execute('UPDATE tt_versions SET hours=? WHERE id=?', (json.dumps(own, ensure_ascii=False) if any(own[k] != now_s[k] for k in HOURS) else None, row['id']))
            p = preview(db, version(db, row['id']))
            if row['status'] == 'planned' and p['outsideCount']:
                db.rollback()
                return handler.fail(409, f'예약한 시간표에 이 교시 수를 넘는 수업이 {p["outsideCount"]}개 있어 저장하지 않았습니다.')
            log(db, by, '교시 수·시각', f'{row["label"]}: ' + ('따로 정함' if version(db, row['id'])['hours'] else '학교 설정과 같게'))
            db.commit()
            return handler.reply(200, {'ok': True})
        if path == '/api/timetable/confirm':
            row = _draft(db, data)
            base_date, label = data.get('baseDate'), data.get('label', row['label'])
            if not isinstance(base_date, str) or not DATE.fullmatch(base_date):
                return handler.fail(400, '기준일을 고르세요.')
            try:
                date.fromisoformat(base_date)
            except ValueError:
                return handler.fail(400, '기준일이 올바르지 않습니다.')
            if not isinstance(label, str) or not label.strip() or len(label) > 60:
                return handler.fail(400, '시간표 이름은 60자 이내로 적으세요.')
            later = base_date > today().isoformat()
            if later and (date.fromisoformat(base_date) - today()).days > MAX_AHEAD:
                return handler.fail(400, '기준일은 1년 안에서 고르세요.')
            p = preview(db, row)
            if not p['canConfirm']:
                return handler.reply(409, {'error': ' '.join(p['blockers']), 'draft': p})
            db.execute('BEGIN IMMEDIATE')
            _apply_names(db, row['id'], p['names'])       # the roster may have changed since the upload
            fits = swaps.standing(db) if swaps else None
            waiting, told = version(db, status='planned') if later else None, set()
            if waiting:
                if data.get('replace') is not True:
                    db.rollback()
                    return handler.fail(409, f'{_md(waiting["base_date"])}부터 쓰기로 예약한 「{waiting["label"]}」이 이미 있습니다. 그 예약을 바꿀지 확인해 주세요.')
                told = affected(db, waiting)
                _drop(db, waiting['id'])
            db.execute("UPDATE tt_versions SET status='planned', label=?, base_date=?, confirmed_at=?, confirmed_by=? WHERE id=?",
                       (_CTRL.sub('', label).strip(), base_date, now(), by, row['id']))
            if not later:
                _put_in_use(db, row['id'])
            tell_teachers(db, version(db, row['id']), told)
            lost = swaps.tell_moved(db, fits) if swaps else 0
            if bookings:
                bookings.refresh(db)
            changed = p['diff']['count'] if p['diff'] else p['slotCount']
            log(db, by, '예약 확정' if later else '확정', f'{label} · 기준일 {base_date} · 바뀐 칸 {changed}개')
            db.commit()
            return handler.reply(200, {'planned' if later else 'current': describe(version(db, row['id'])), 'lostSwaps': lost})
        if path == '/api/timetable/unplan':
            db.execute('BEGIN IMMEDIATE')
            row = version(db, status='planned')
            if not row or data.get('versionId') != row['id']:
                raise LookupError('취소할 예약이 없습니다. 이미 시작했거나 다른 사람이 바꿨습니다.')
            if version(db, status='draft'):
                return handler.fail(409, '예약을 취소하면 그 시간표는 초안으로 돌아갑니다. 지금 있는 초안을 먼저 확정하거나 버려 주세요.')
            _tell(db, affected(db, row), '예정된 새 시간표가 취소되었습니다', f'{_md(row["base_date"])}부터 쓰려던 「{row["label"]}」 예약이 취소되었습니다. 지금 시간표를 그대로 씁니다.')
            fits = swaps.standing(db) if swaps else None
            db.execute("UPDATE tt_versions SET status='draft', base_date=NULL, confirmed_at=NULL, confirmed_by=NULL WHERE id=?", (row['id'],))
            if bookings:
                bookings.refresh(db)
            lost = swaps.tell_moved(db, fits) if swaps else 0
            log(db, by, '예약 취소', f'{row["label"]} · 기준일 {row["base_date"]}')
            db.commit()
            return handler.reply(200, {'ok': True, 'lostSwaps': lost})
        if path == '/api/timetable/discard':
            row = _draft(db, data)
            _drop(db, row['id'])
            log(db, by, '초안 버림', row['label'])
            db.commit()
            return handler.reply(200, {'ok': True})
        if path == '/api/timetable/settings':
            incoming = data.get('settings')
            if not isinstance(incoming, dict):
                return handler.fail(400, '시간표 설정 형식이 올바르지 않습니다.')
            current = settings(db)
            if tier != 'admin' and any(k in incoming and incoming[k] != current[k] for k in ('managers', 'visibility')):
                return handler.fail(403, '시간표 담당 선생님과 볼 수 있는 사람은 관리자만 바꿀 수 있습니다.')
            clean = clean_settings(incoming, db, current=current)
            db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (KEY, json.dumps(clean, ensure_ascii=False)))
            changed = [k for k in clean if clean[k] != current[k]]
            if changed:
                log(db, by, '설정', ', '.join(changed))
            if 'subjectRooms' in changed and bookings:
                bookings.refresh(db)
            db.commit()
            return handler.reply(200, {'settings': clean})
    except LookupError as e:
        return handler.fail(404, str(e))
    except ValueError as e:
        return handler.fail(400, str(e))
    return handler.fail(404, '요청한 기능이 없습니다.')


def _draft(db, data):
    row = version(db, status='draft')
    if not row or data.get('versionId') != row['id']:
        raise LookupError('확인할 초안이 없습니다. 시간표를 다시 가져와 주세요.')
    return row


# ------------------------------------------------------------------ xlsx export
def _x(v):
    return _CTRL.sub('', str(v)).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def _col(i):
    s, i = '', i + 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


# style ids: 0 plain, 1 head, 2 cell, 3 changed cell, 4 title, 5 no period, 6 cell that shrinks long text,
# 7 title that wraps inside its merged cells
_STYLES = ('<fonts count="3"><font><sz val="10"/><name val="맑은 고딕"/></font><font><b/><sz val="10"/><name val="맑은 고딕"/></font>'
           '<font><b/><sz val="13"/><name val="맑은 고딕"/></font></fonts>'
           '<fills count="5"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
           '<fill><patternFill patternType="solid"><fgColor rgb="FFDCE6F2"/></patternFill></fill>'
           '<fill><patternFill patternType="solid"><fgColor rgb="FFFFF2A8"/></patternFill></fill>'
           '<fill><patternFill patternType="solid"><fgColor rgb="FFEDEDED"/></patternFill></fill></fills>'
           '<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border><border><left style="thin"><color rgb="FFB7C3D0"/></left>'
           '<right style="thin"><color rgb="FFB7C3D0"/></right><top style="thin"><color rgb="FFB7C3D0"/></top><bottom style="thin"><color rgb="FFB7C3D0"/></bottom><diagonal/></border></borders>'
           '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="8">'
           '<xf numFmtId="49" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
           '<xf numFmtId="49" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyNumberFormat="1" applyAlignment="1"><alignment horizontal="center" vertical="center" wrapText="1"/></xf>'
           '<xf numFmtId="49" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyNumberFormat="1" applyAlignment="1"><alignment horizontal="center" vertical="center" wrapText="1"/></xf>'
           '<xf numFmtId="49" fontId="0" fillId="3" borderId="1" xfId="0" applyFill="1" applyBorder="1" applyNumberFormat="1" applyAlignment="1"><alignment horizontal="center" vertical="center" wrapText="1"/></xf>'
           '<xf numFmtId="49" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1" applyNumberFormat="1"/>'
           '<xf numFmtId="49" fontId="0" fillId="4" borderId="1" xfId="0" applyFill="1" applyBorder="1" applyNumberFormat="1"/>'
           '<xf numFmtId="49" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyNumberFormat="1" applyAlignment="1"><alignment horizontal="center" vertical="center" shrinkToFit="1"/></xf>'
           '<xf numFmtId="49" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1" applyNumberFormat="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf></cellXfs>')


def _page_xml(page):
    """A4 landscape at 100% with narrow margins; `breaks` = number of rows above each new page.

    Optional: `fit` prints one page wide (never enlarged) with page numbers, `portrait` turns the paper.
    Excel ignores manual breaks when the page height is fitted too, but keeps them with fitToHeight="0".
    `scale` (percent, instead of `fit`) with `col_breaks` = numbers of columns left of each new page splits a wide sheet
    side by side, with page numbers."""
    breaks, col_breaks = page.get('breaks', []), page.get('col_breaks', [])
    fit, scale = page.get('fit'), page.get('scale')
    bottom, footer = ('0.55', '0.25') if fit or scale else ('0.31', '0')
    xml = (f'<printOptions horizontalCentered="1"/><pageMargins left="0.39" right="0.39" top="0.31" bottom="{bottom}" header="0" footer="{footer}"/>'
           '<pageSetup paperSize="9"' + (f' scale="{scale}"' if scale else '')
           + (' pageOrder="overThenDown"' if col_breaks else '')
           + f' orientation="{"portrait" if page.get("portrait") else "landscape"}"' + (' fitToWidth="1" fitToHeight="0"/>' if fit else '/>'))
    if fit or scale:
        xml += '<headerFooter><oddFooter>&amp;C&amp;A  &amp;P / &amp;N</oddFooter></headerFooter>'
    if breaks:
        xml += (f'<rowBreaks count="{len(breaks)}" manualBreakCount="{len(breaks)}">'
                + ''.join(f'<brk id="{r}" max="16383" man="1"/>' for r in breaks) + '</rowBreaks>')
    if col_breaks:
        xml += (f'<colBreaks count="{len(col_breaks)}" manualBreakCount="{len(col_breaks)}">'
                + ''.join(f'<brk id="{c}" max="1048575" man="1"/>' for c in col_breaks) + '</colBreaks>')
    return xml


def _print_names(sheets):
    """What repeats on every printed page ('page': {'titles': number of rows or (first, last) row, 'title_cols': number of
    columns})."""
    names = ''
    for i, s in enumerate(sheets):
        page = s.get('page', {})
        n, cols = page.get('titles'), page.get('title_cols')
        if n:
            quoted = "'" + _x(s['name'].replace("'", "''")) + "'!"
            first, last = n if isinstance(n, tuple) else (1, n)
            names += (f'<definedName name="_xlnm.Print_Titles" localSheetId="{i}">' + (f'{quoted}$A:${_col(cols - 1)},' if cols else '')
                      + f'{quoted}${first}:${last}</definedName>')
    return f'<definedNames>{names}</definedNames>' if names else ''


def _lines(text, width):
    """About how many lines a wrapped cell needs (Korean letters are two column units wide)."""
    room, total = max(2, width - 1), 0
    for part in str(text).split('\n'):
        used, n = 0, 1
        for word in part.split(' '):
            size = sum(2 if ord(ch) > 0x2e7f else 1 for ch in word)
            if used and used + 1 + size <= room:
                used += 1 + size
                continue
            n += 1 if used else 0
            n += (size - 1) // room if size else 0
            used = (size - 1) % room + 1 if size else 0
        total += n
    return total


def _row_height(row, widths, least=30):
    return max([least] + [_lines(cell[0], w) * 14.5 + 2 for cell, w in zip(row, widths)])


def _title_height(text, widths):
    return max(22, _lines(text, sum(widths) / 1.4) * 19 + 3)      # the title font is 13pt bold, cells are 10pt


def _day_pages(counts, name_width, width, last_width):
    """Whole days per A4 landscape page for a table with `counts` periods a day -> (days on each page, print scale %).

    The fewest pages side by side that keep the 10pt text at 7.5pt or more. A column unit prints about 5.55pt wide and the paper
    has 786pt between the margins; 3% slack, because one column too many would land on a page of its own."""
    for n in range(1, len(counts) + 1):
        size, extra = divmod(len(counts), n)
        groups = [size + (i < extra) for i in range(n)]
        widest, at = 0, 0
        for g in groups:
            widest = max(widest, name_width + width * sum(counts[at:at + g]) + (last_width if at + g == len(counts) else 0))
            at += g
        scale = int(786 / (widest * 5.55) * 97)
        if scale >= 75:
            break
    return groups, min(100, scale)


def write_xlsx(sheets):
    """sheets: [{'name', 'rows': [[(text, style)]], 'widths': [int], 'heights': {row: pt}, 'merges': ['A1:H1'], 'freeze': (rows, cols),
    'page': {'breaks': [row], 'fit': bool, 'portrait': bool, 'titles': rows, ...see _page_xml and _print_names}}]  (without 'page' the sheet prints landscape as before)"""
    ns = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    rel = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   + ''.join(f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(len(sheets)))
                   + '</Types>')
        z.writestr('_rels/.rels', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr('xl/workbook.xml', f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="{ns}" xmlns:r="{rel}"><sheets>'
                   + ''.join(f'<sheet name="{_x(s["name"])}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, s in enumerate(sheets)) + f'</sheets>{_print_names(sheets)}</workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + ''.join(f'<Relationship Id="rId{i + 1}" Type="{rel}/worksheet" Target="worksheets/sheet{i + 1}.xml"/>' for i in range(len(sheets)))
                   + f'<Relationship Id="rId{len(sheets) + 1}" Type="{rel}/styles" Target="styles.xml"/></Relationships>')
        z.writestr('xl/styles.xml', f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="{ns}">{_STYLES}</styleSheet>')
        for i, s in enumerate(sheets):
            cols = ''.join(f'<col min="{c + 1}" max="{c + 1}" width="{w}" customWidth="1"/>' for c, w in enumerate(s.get('widths', [])))
            data = ''
            for r, row in enumerate(s['rows']):
                ht = s.get('heights', {}).get(r)
                data += f'<row r="{r + 1}"' + (f' ht="{ht}" customHeight="1"' if ht else '') + '>'
                for c, cell in enumerate(row):
                    text, style = cell if isinstance(cell, tuple) else (cell, 0)
                    if text in ('', None) and not style:
                        continue
                    data += f'<c r="{_col(c)}{r + 1}" t="inlineStr" s="{style}"><is><t xml:space="preserve">{_x(text or "")}</t></is></c>'
                data += '</row>'
            fr, fc = s.get('freeze', (0, 0))
            pane = ''
            if fr or fc:
                pane = (f'<sheetViews><sheetView workbookViewId="0"><pane xSplit="{fc}" ySplit="{fr}" topLeftCell="{_col(fc)}{fr + 1}" '
                        'activePane="bottomRight" state="frozen"/></sheetView></sheetViews>')
            merges = ''.join(f'<mergeCell ref="{m}"/>' for m in s.get('merges', []))
            z.writestr(f'xl/worksheets/sheet{i + 1}.xml', f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="{ns}">'
                       + ('<sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>' if s.get('page', {}).get('fit') else '')
                       + pane + (f'<cols>{cols}</cols>' if cols else '') + f'<sheetData>{data}</sheetData>'
                       + (f'<mergeCells count="{len(s["merges"])}">{merges}</mergeCells>' if merges else '')
                       + (_page_xml(s['page']) if 'page' in s else '<pageSetup orientation="landscape" fitToWidth="1" fitToHeight="0"/>')
                       + '</worksheet>')
    return buf.getvalue()


def _school_name(db):
    row = db.execute("SELECT value FROM settings WHERE key='branding'").fetchone()
    try:
        return (json.loads(row['value']).get('name') or '').strip() if row else ''
    except (ValueError, AttributeError):
        return ''


def _label(x):
    return (f'{x["block"]}_' if x['block'] else '') + x['subject']


def export_xlsx(db, row, s, only=None):
    if only is not None and only not in EXPORT_SHEETS:
        raise ValueError('내려받을 시트 종류가 올바르지 않습니다.')
    slots = slots_of(db, row['id'])
    prev = previous_of(db, row)
    changed = changed_keys(db, row)
    ch_class, ch_teacher = set(changed['class']), set(changed['teacher'])
    days = list(range(s['days']))
    cols = [(d, p) for d in days for p in range(1, max_periods(s, d) + 1)]
    school_name = _school_name(db)
    stamp = (f'{school_name + " " if school_name else ""}시간표 · {row["label"]} · 기준일 {row["base_date"] or "(미확정 초안)"} · '
             f'버전 {row["id"]}' + (f' · 노란 칸은 버전 {prev["id"]}과 달라진 칸' if prev else ''))
    rooms, room_of = rooms_for(db, s)
    room_name = {r['id']: r['name'] for r in rooms}
    sheets = []

    # 전체판 (editable: a CampusView export is read back from this sheet only)
    teachers = {}
    for x in slots:
        if x['teacher']:
            teachers.setdefault((x['teacher'], x['teacherId']), []).append(x)
    n = len(cols)
    widths = [12] + [7] * n + [5]
    # A whole week on one A4 page came out at 5pt, so whole days go on pages side by side, each with the teachers' names.
    # Only the paper is split: the table stays one, because this sheet is read back (it is known by the mark in A1).
    counts = [max_periods(s, d) for d in days]
    groups, scale = _day_pages(counts, widths[0], 7, widths[-1])
    starts = [1 + sum(counts[:sum(groups[:i])]) for i in range(len(groups))]       # first column of each page
    ends = [c - 1 for c in starts[1:]] + [n + 1]
    top, merges, title_height = [(EDIT_MARK, 2)] + [('', 0)] * (n + 1), [], 30
    for a, b in zip(starts, ends):
        text = stamp + ('. 고쳐서 다시 올리면 이 시트를 읽습니다.' if a == 1 else '')
        top[a] = (text, 7)
        merges.append(f'{_col(a)}1:{_col(b)}1')
        title_height = max(title_height, _title_height(text, widths[a:b + 1]))
    rows = [top,
            [('교사', 1)] + [(DAY_NAMES[d], 1) for d, _ in cols] + [('시수', 1)],
            [('', 1)] + [(str(p), 1) for _, p in cols] + [('', 1)]]
    heights = {0: title_height}
    for (name, tid), items in sorted(teachers.items(), key=lambda t: (t[0][0], t[0][1])):
        line = [(name, 1)]
        for d, p in cols:
            here = [x for x in items if x['day'] == d and x['period'] == p]
            if not here:
                line.append(('', 2 if p <= max_periods(s, d) else 5))
                continue
            classes = '·'.join(sorted({x['cls'] for x in here}, key=lambda c: tuple(int(v) for v in c.split('-'))))
            text = f'{classes}\n{"/".join(sorted({_label(x) for x in here}))}'
            line.append((text, 3 if f'{tid or name}|{d}|{p}' in ch_teacher else 2))
        line.append((str(len({(x['day'], x['period']) for x in items if x['kind'] in ('수업', '블록')})), 2))
        heights[len(rows)] = _row_height(line, widths)
        rows.append(line)
    fixed = {}
    for x in slots:
        if x['kind'] in ('창체', '동아리') and not x['teacher']:
            fixed.setdefault((x['grade'], x['cls']), {})[(x['day'], x['period'])] = x['subject']
    for grade, cls in sorted(fixed, key=lambda k: (k[0], k[1] and tuple(int(v) for v in k[1].split('-')) or ())):
        head = f'[고정] {cls}' if cls else f'[고정] {grade}학년' if grade else '[고정] 전체'
        line = [(head, 1)] + [(fixed[(grade, cls)].get(c, ''), 2) for c in cols] + [('', 2)]
        heights[len(rows)] = _row_height(line, widths, 18)
        rows.append(line)
    teacherless = sum(1 for x in slots if not x['teacher'] and x['kind'] in ('수업', '블록'))
    if teacherless:
        rows.append([])
        rows.append([('', 0), (f'교사 이름이 없는 수업 {teacherless}개는 「학급별」 시트에만 있습니다. 이 파일을 다시 올리면 그 수업은 빠집니다.', 0)])
    sheets.append({'name': '전체판', 'rows': rows, 'widths': widths, 'heights': heights,
                   'merges': merges, 'freeze': (3, 1),
                   'page': {'scale': scale, 'col_breaks': starts[1:], 'titles': 3, 'title_cols': 1}})

    def block_sheet(name, heads, cell_of, changed_of):
        widths = [12] + [16] * len(days)
        title = f'{VIEW_MARK} {stamp}. 보기용 시트라 다시 올려도 읽지 않습니다.'
        rows, heights, breaks = [[(title, 7)], []], {0: _title_height(title, widths), 1: 8}, []
        max_p = max([max_periods(s, d) for d in days] or [1])
        # What fits on one A4 portrait page below the repeated title, in points before Excel shrinks the sheet to the
        # page width (a column unit is about 5.3pt); 5% slack because printers differ.
        room = 770 / min(1, 535 / (sum(widths) * 5.3)) * .95 - heights[0] - heights[1]
        used = 0
        for head, key in heads:
            block = [[(head, 1)] + [(DAY_NAMES[d], 1) for d in days]]
            for p in range(1, max_p + 1):
                line = [(f'{p}교시' + (f'\n{s["times"][p - 1]}' if p - 1 < len(s['times']) and s['times'][p - 1] else ''), 1)]
                for d in days:
                    text = cell_of(key, d, p)
                    style = 3 if changed_of(key, d, p) else 2
                    line.append((text, style) if text or p <= max_periods(s, d) else ('', 5))
                block.append(line)
            tall = [_row_height(line, widths, 30 if i else 18) for i, line in enumerate(block)]
            if used and used + sum(tall) > room:      # keep one timetable on one page
                breaks.append(len(rows))
                used = 0
            for line, height in zip(block, tall):
                heights[len(rows)] = height
                rows.append(line)
            heights[len(rows)] = 14
            rows.append([])
            used += sum(tall) + 14
        return {'name': name, 'rows': rows, 'widths': widths, 'heights': heights, 'merges': [f'A1:{_col(len(days))}1'],
                'page': {'fit': True, 'portrait': True, 'titles': 2, 'breaks': breaks}}

    def class_cell(cls, d, p):
        grade = int(cls.split('-')[0])
        here = [x for x in slots if x['day'] == d and x['period'] == p and (x['cls'] == cls or (not x['cls'] and x['grade'] in (0, grade)))]
        return '\n'.join(sorted({(_label(x) + (f' {x["teacher"]}' if x['teacher'] else '')) for x in here}))

    def class_changed(cls, d, p):
        grade = int(cls.split('-')[0])
        return any(k in ch_class for k in (f'{cls}|{d}|{p}', f'{grade}학년|{d}|{p}', f'전체|{d}|{p}'))
    classes = sorted({x['cls'] for x in slots if x['cls']}, key=lambda c: tuple(int(v) for v in c.split('-')))
    sheets.append(block_sheet('학급별', [(f'{c.split("-")[0]}학년 {c.split("-")[1]}반', c) for c in classes], class_cell, class_changed))
    order = sorted(teachers, key=lambda t: (t[0], t[1]))
    sheets.append(block_sheet('교사별', [(name, (name, tid)) for name, tid in order],
                              lambda k, d, p: '\n'.join(sorted({f'{x["cls"]} {_label(x)}' for x in teachers[k] if x['day'] == d and x['period'] == p})),
                              lambda k, d, p: f'{k[1] or k[0]}|{d}|{p}' in ch_teacher))
    by_room = {}
    for x in slots:
        rid = room_of(x)
        if rid:
            by_room.setdefault(rid, []).append(x)
    room_heads = [(f'교실: {room_name[r]}', r) for r in sorted(by_room, key=lambda r: room_name[r])]
    sheets.append(block_sheet('교실별', room_heads,
                              lambda r, d, p: '\n'.join(sorted({f'{x["cls"]} {_label(x)} {x["teacher"]}'.strip() for x in by_room[r] if x['day'] == d and x['period'] == p})),
                              lambda r, d, p: any(f'{x["cls"]}|{d}|{p}' in ch_class for x in by_room[r] if x['day'] == d and x['period'] == p)))
    std = [[(f'{VIEW_MARK} {stamp}. 업무 대시보드 등에서 읽는 표준 목록입니다.', 7)], [(c, 1) for c in STD_COLUMNS]]
    std += [[(v, 0) for v in r] for r in standard_rows(slots)]
    widths = [10, 6, 6, 8, 14, 6, 8]
    sheets.append({'name': '표준 목록', 'rows': std, 'widths': widths, 'heights': {0: _title_height(std[0][0][0], widths)},
                   'merges': ['A1:G1'], 'freeze': (2, 0), 'page': {'fit': True, 'portrait': True, 'titles': 2}})
    if only:
        target = EXPORT_SHEETS[only]
        sheets = [sh for sh in sheets if sh['name'] == target]
    return write_xlsx(sheets)
