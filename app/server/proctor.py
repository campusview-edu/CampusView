"""시험 감독 배정: who watches which exam room in which period.

The exam timetable itself is given (the officer types it in); this module only puts people on the seats. An exam is kept
twice: the draft its officers work on, and the copy that was confirmed, which every signed-in teacher sees. Changing the
draft changes nothing for the others until it is confirmed again, and then only the people it touches are told.

  seat      one place for one supervisor: '<day id>|<period>|<room id>|<n>', room id 'hall' for the corridor, 'roam' for who goes
            round the rooms and 'study' for a study hall. With two or more in a room the first is 정감독, the others 부감독
  minutes   what counts for sharing evenly: the length of the period times the weight the school gives that kind of seat
  limits    for one person in this exam: at most so many periods (never passed by solve()), and rather not as 정감독
  must      nobody is in two places at the same time (other confirmed exams included), nobody sits at a time they are off
  should    even minutes (past exams included), not one's own class, not while one's own subject is examined, not too many
            periods in a row. Each can be turned off; what could not be kept is reported seat by seat.
  too few   a seat nobody may take stays empty and is counted. It is never filled against a must.

solve() fills the seats and then improves them by exchanges, a fixed number of them: the same input and seed give the
same result. It runs outside any database transaction, so other requests go on.

Standard library only, no network.
"""
import base64
import binascii
import json
import math
import random
import re
import secrets
import threading
import time
from datetime import date, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

TODAY = None                             # tests pin the date
MAX_EXAMS, MAX_DAYS, MAX_PERIODS, MAX_PLACES, MAX_OFF, MAX_NEED, MAX_HALLS = 200, 10, 12, 120, 1000, 5, 20
MAX_SEATS, MAX_MINUTES = 2000, 100_000
HALL = 'hall'
EXTRA = {HALL: ('halls', '복도'), 'roam': ('roams', '순회'), 'study': ('studies', '자습')}         # seats outside the exam rooms: how many in a period, name
WEIGHTS = {'main': 100, 'sub': 100, HALL: 100, 'roam': 100, 'study': 100}                    # per cent of the period
GAP = 30                                 # minutes of rest up to which two periods count as one after the other
YEAR_START = (3, 1)                      # a school year: earlier exams are not added up unless the officer picks a date
STEPS, SECONDS, LOOK = 300_000, 8, 80              # exchanges tried, the wall no run goes past, people compared for one seat
HEAVY = 100                              # cost of one broken 'should', against the square of the periods a person has
RULES = {'fair': True, 'homeroom': True, 'subject': True, 'run': True, 'maxRun': 2, 'since': '', 'lessons': True, 'weights': WEIGHTS}
COLUMNS = ['교직원코드', '이름', '누적 감독(분)']
XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
HHMM = re.compile(r'(?:[01]\d|2[0-3]):[0-5]\d')
SHORT = re.compile(r'[0-9A-Za-z_-]{1,24}')
_CTRL = re.compile(r'[\x00-\x1f\x7f]')
RUNNING, RUN_LOCK, MAX_RUNS = set(), threading.Lock(), 3

tt = staff = swaps = reminders = features = devices = None
presence = None                          # set by server.py: who is not here all week


class Conflict(Exception):
    """409: somebody else changed it, or what is there now does not allow it."""


class Missing(Exception):
    """404"""


def bind(timetable_module, staff_module, swaps_module, reminders_module, features_module, devices_module):
    global tt, staff, swaps, reminders, features, devices
    tt, staff, swaps, reminders, features, devices = timetable_module, staff_module, swaps_module, reminders_module, features_module, devices_module


def today():
    return TODAY or date.today()


def initialize(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS px_exams(id TEXT PRIMARY KEY, name TEXT NOT NULL, plan TEXT NOT NULL, shown TEXT,
            rev INTEGER NOT NULL, at TEXT NOT NULL, by TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS px_duties(exam_id TEXT NOT NULL, shown INTEGER NOT NULL, seat TEXT NOT NULL, date TEXT NOT NULL,
            no INTEGER NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL, minutes INTEGER NOT NULL, place TEXT NOT NULL,
            staff_id TEXT NOT NULL, name TEXT NOT NULL, pin INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(exam_id, shown, seat), UNIQUE(exam_id, shown, date, no, staff_id));
        CREATE INDEX IF NOT EXISTS px_duties_staff ON px_duties(staff_id, shown, date);
        CREATE INDEX IF NOT EXISTS px_duties_date ON px_duties(shown, date);
        CREATE TABLE IF NOT EXISTS px_before(staff_id TEXT PRIMARY KEY, minutes INTEGER NOT NULL, at TEXT NOT NULL);''')


def release(db, sid, kept):
    """staff.release: a 교직원코드 is deleted or given to someone new. What is over keeps the name; coming duties become empty seats."""
    now = today().isoformat()
    touched = [r[0] for r in db.execute('SELECT DISTINCT exam_id FROM px_duties WHERE staff_id=?', (sid,))]
    db.execute('DELETE FROM px_duties WHERE staff_id=? AND date>=?', (sid, now))
    db.execute('UPDATE px_duties SET staff_id=? WHERE staff_id=?', (kept, sid))
    db.execute('DELETE FROM px_before WHERE staff_id=?', (sid,))
    for r in db.execute('SELECT id, plan FROM px_exams').fetchall():
        plan = json.loads(r['plan'])
        clean = {**plan, 'who': {k: v for k, v in plan['who'].items() if k != sid}, 'off': [o for o in plan['off'] if o['who'] != sid]}
        if 'limits' in plan:
            clean['limits'] = {k: v for k, v in plan['limits'].items() if k != sid}
        if clean != plan or r['id'] in touched:
            db.execute('UPDATE px_exams SET plan=?, rev=rev+1 WHERE id=?', (_dump(clean), r['id']))


# ------------------------------------------------------------------ input
def _dump(v):
    return json.dumps(v, ensure_ascii=False)


def _text(v, limit, what, required=True):
    v = _CTRL.sub(' ', v).strip() if isinstance(v, str) else ''
    if len(v) > limit or required and not v:
        raise ValueError(f'{what}을(를) {limit}자 안으로 적어 주세요.')
    return v


def _int(v, low, high, what):
    if isinstance(v, bool) or not isinstance(v, int) or not low <= v <= high:
        raise ValueError(f'{what}: {low}부터 {high} 사이의 숫자로 적으세요.')
    return v


def _date(v, what):
    try:
        if not isinstance(v, str) or len(v) != 10:
            raise ValueError
        return date.fromisoformat(v).isoformat()
    except ValueError:
        raise ValueError(f'{what}를 고르세요.') from None


def _list(v, limit, what):
    if not isinstance(v, list) or len(v) > limit or not all(isinstance(x, dict) for x in v):
        raise ValueError(f'{what} 형식이 올바르지 않거나 너무 많습니다({limit}개까지).')
    return v


def _short(v, seen):
    """A stable id made on the screen, or a new one."""
    if not isinstance(v, str) or not SHORT.fullmatch(v) or v in seen or v == HALL:
        v = secrets.token_hex(4)
    seen.add(v)
    return v


def minute(hhmm):
    return int(hhmm[:2]) * 60 + int(hhmm[3:])


def clean_plan(data, known):
    """known: ids in the staff list. Someone who has left it meanwhile just drops out."""
    if not isinstance(data, dict):
        raise ValueError('시험 정보 형식이 올바르지 않습니다.')
    out, ids, dates = {'days': [], 'places': [], 'who': {}, 'off': [], 'limits': {}, 'rules': dict(RULES)}, set(), set()
    for d in _list(data.get('days'), MAX_DAYS, '시험 날짜'):
        day = {'id': _short(d.get('id'), ids), 'date': _date(d.get('date'), '시험 날짜'), 'periods': []}
        if day['date'] in dates:
            raise ValueError(f'{swaps.fmt(day["date"])}이 두 번 있습니다.')
        dates.add(day['date'])
        for p in _list(d.get('periods'), MAX_PERIODS, '교시'):
            where = f'{swaps.fmt(day["date"])} {p.get("no")}교시'
            no, start, end = _int(p.get('no'), 1, MAX_PERIODS, '교시'), p.get('start'), p.get('end')
            if not all(isinstance(t, str) and HHMM.fullmatch(t) for t in (start, end)) or start >= end:
                raise ValueError(f'{where}: 시작과 끝 시각을 09:00, 09:50처럼 적어 주세요.')
            given = p.get('subjects') if isinstance(p.get('subjects'), dict) else {}
            subjects = {g: _text(s, 40, f'{where} 과목', False) for g, s in given.items() if g in {str(n) for n in range(1, 13)}}
            day['periods'].append({'no': no, 'start': start, 'end': end, 'halls': _int(p.get('halls', 0), 0, MAX_HALLS, f'{where} 복도 감독'),
                                   'subjects': {g: s for g, s in sorted(subjects.items()) if s}})
            for key, name in (EXTRA['roam'], EXTRA['study']):
                n = _int(p.get(key, 0), 0, MAX_HALLS, f'{where} {name} 감독')
                if n:                                           # left out at 0, so that an exam confirmed before these existed still equals its draft
                    day['periods'][-1][key] = n
        day['periods'].sort(key=lambda p: p['start'])
        if len({p['no'] for p in day['periods']}) != len(day['periods']):
            raise ValueError(f'{swaps.fmt(day["date"])}에 같은 교시가 두 번 있습니다.')
        for a, b in zip(day['periods'], day['periods'][1:]):
            if b['start'] < a['end']:
                raise ValueError(f'{swaps.fmt(day["date"])} {a["no"]}교시와 {b["no"]}교시의 시간이 겹칩니다.')
        out['days'].append(day)
    out['days'].sort(key=lambda d: d['date'])
    ids, names = set(), set()
    for p in _list(data.get('places'), MAX_PLACES, '고사실'):
        name = _text(p.get('name'), 20, '고사실 이름')
        if name in names:
            raise ValueError(f'고사실 「{name}」이 두 번 있습니다.')
        names.add(name)
        cls = p.get('cls') if isinstance(p.get('cls'), str) and swaps.CLS.fullmatch(p['cls']) else ''
        out['places'].append({'id': _short(p.get('id'), ids), 'name': name, 'cls': cls, 'grade': _int(p.get('grade', 0), 0, 12, f'{name} 학년'),
                              'need': _int(p.get('need', 1), 0, MAX_NEED, f'{name} 감독 수')})
    who = data.get('who', {})
    if not isinstance(who, dict) or any(not isinstance(v, bool) for v in who.values()):
        raise ValueError('감독할 선생님을 다시 고르세요.')
    out['who'] = {k: v for k, v in sorted(who.items()) if k in known}
    periods = {d['id']: {p['no'] for p in d['periods']} for d in out['days']}
    seen = set()
    for o in _list(data.get('off', []), MAX_OFF, '뺄 시간'):
        day, no = o.get('day'), o.get('no', 0)
        if not isinstance(o.get('who'), str) or not isinstance(day, str) or not isinstance(no, int):
            raise ValueError('뺄 시간 형식이 올바르지 않습니다.')
        if o['who'] not in known or day not in periods or no and no not in periods[day]:
            continue                                            # the day, the period or the person is gone
        no = _int(no, 0, MAX_PERIODS, '교시')
        if (o['who'], day, no) not in seen:
            seen.add((o['who'], day, no))
            out['off'].append({'who': o['who'], 'day': day, 'no': no, 'note': _text(o.get('note'), 30, '까닭', False)})
    limits = data.get('limits', {})
    if not isinstance(limits, dict):
        raise ValueError('선생님별 조건 형식이 올바르지 않습니다.')
    for k, v in sorted(limits.items()):
        if not isinstance(v, dict) or not isinstance(v.get('sub', False), bool):
            raise ValueError('선생님별 조건 형식이 올바르지 않습니다.')
        rule = {'max': _int(v.get('max', 0), 0, 99, '맡을 수 있는 교시 수'), 'sub': v.get('sub', False)}
        if k in known and any(rule.values()):
            out['limits'][k] = rule
    rules = data.get('rules', {})
    if not isinstance(rules, dict) or set(rules) - set(RULES) or any(not isinstance(rules.get(k, True), bool) for k in ('fair', 'homeroom', 'subject', 'run', 'lessons')):
        raise ValueError('배정 기준 형식이 올바르지 않습니다.')
    given = rules.get('weights', {})
    if not isinstance(given, dict) or set(given) - set(WEIGHTS):
        raise ValueError('감독 시간을 세는 비율이 올바르지 않습니다.')
    out['rules'].update(rules, weights={k: _int(given.get(k, v), 0, 200, '감독 시간을 세는 비율') for k, v in WEIGHTS.items()})
    _int(out['rules']['maxRun'], 1, MAX_PERIODS, '이어서 맡는 교시 수')
    if out['rules']['since'] != '':
        _date(out['rules']['since'], '누적을 세기 시작할 날짜')
    if len(seats_of(out)) > MAX_SEATS:
        raise ValueError(f'감독 자리가 너무 많습니다. 한 시험에 {MAX_SEATS}자리까지 둘 수 있습니다.')
    return out


# ------------------------------------------------------------------ the school
def people_of(db, iso=''):
    """{id: person} of everyone who could supervise. 'teaches' decides who is in unless the officer says otherwise.
    iso: the first day of the exam, for the lessons they have then."""
    row = swaps.base(db, iso)[0] or tt.version(db, status='planned')
    slots = tt.slots_of(db, row['id']) if row else []
    lessons = {}
    for x in slots:
        if x['teacherId'] and x['subject'] and x['kind'] in ('수업', '블록'):
            lessons.setdefault(x['teacherId'], set()).add((x['grade'] or (int(x['cls'].split('-')[0]) if x['cls'] else 0), x['subject']))
    found = [p for p in tt._staff_list(db) if '휴직' not in (p.get('position') or '') + (p.get('dept') or '')]
    names = [p['name'] for p in found]
    twins = {n for n in names if names.count(n) > 1}
    out = {}
    for p in sorted(found, key=lambda p: (p['name'], p['id'])):
        room = tt.class_of(p.get('homeroom') or '')
        label = p['name'] + (f'({p.get("subject") or p.get("dept") or p["id"]})' if p['name'] in twins else '')
        out[p['id']] = {'id': p['id'], 'name': p['name'], 'label': label, 'dept': p.get('dept', ''), 'subject': p.get('subject', ''),
                        'homeroom': f'{room[0]}-{room[1]}' if room else '', 'lessons': lessons.get(p['id'], set()),
                        'teaches': bool(lessons.get(p['id']) or p.get('subject'))}
    return out


def classes_of(db):
    """The classes of the confirmed timetable; before there is one, those of the school's own list."""
    row = tt.version(db, status='current') or tt.version(db, status='planned')
    found = {x['cls'] for x in tt.slots_of(db, row['id']) if x['cls']} if row else set()
    return sorted(found or set(tt.known_classes(db)), key=lambda c: tuple(int(v) for v in c.split('-')))


def seats_of(plan):
    """[{seat, day, date, no, start, end, minutes, place, grade, cls, n}] in the order of the table.

    A grade without a subject in a period has no exam then, unless no subject at all was written for that period."""
    out, weights = [], {**WEIGHTS, **plan.get('rules', {}).get('weights', {})}
    for d in plan['days']:
        for p in d['periods']:
            base = {'day': d['id'], 'date': d['date'], 'no': p['no'], 'start': p['start'], 'end': p['end']}
            long = minute(p['end']) - minute(p['start'])
            as_ = lambda role: {'role': role, 'long': long, 'minutes': round(long * weights[role] / 100)}
            for place in plan['places']:
                if place['grade'] and p['subjects'] and str(place['grade']) not in p['subjects']:
                    continue
                for n in range(place['need']):
                    out.append({**base, **as_('sub' if n else 'main'), 'seat': f'{d["id"]}|{p["no"]}|{place["id"]}|{n}', 'room': place['id'], 'place': place['name'] + (f'({"부" if n else "정"})' if place['need'] > 1 else ''), 'grade': place['grade'], 'cls': place['cls'], 'n': n})
            for room, (key, name) in EXTRA.items():
                for n in range(p.get(key, 0)):
                    out.append({**base, **as_(room), 'seat': f'{d["id"]}|{p["no"]}|{room}|{n}', 'room': room, 'place': name, 'grade': 0, 'cls': '', 'n': n})
    return out


def _periods(s, slot):
    """The first and last lesson period that fall into an exam period; its own number when the school has no times."""
    hit = [n for n, t in enumerate(s['times'], 1) if t and minute(t) < minute(slot['end']) and minute(t) + s['length'] > minute(slot['start'])]
    return (hit[0], hit[-1]) if hit else (slot['no'], slot['no'])


class Board:
    """An exam with its people: who may sit where, what it costs, and who sits there now."""
    def __init__(self, db, exam_id, plan):
        self.plan, self.rules, self.people = plan, {**RULES, **plan['rules']}, people_of(db, plan['days'][0]['date'] if plan['days'] else '')
        self.seats = seats_of(plan)
        self.index = {x['seat']: i for i, x in enumerate(self.seats)}
        self.slots, self.day_slots = [], []
        for d in plan['days']:
            self.day_slots.append(list(range(len(self.slots), len(self.slots) + len(d['periods']))))
            self.slots += [{'day': d['id'], 'date': d['date'], 'at': len(self.day_slots) - 1, **p} for p in d['periods']]
        of = {(s['day'], s['no']): i for i, s in enumerate(self.slots)}
        self.slot = [of[x['day'], x['no']] for x in self.seats]
        # slots that follow each other without a real break: [[slot, ...], ...] for each day
        self.chains = []
        for day in self.day_slots:
            chains = []
            for s in day:
                if chains and minute(self.slots[s]['start']) - minute(self.slots[chains[-1][-1]]['end']) <= GAP:
                    chains[-1].append(s)
                else:
                    chains.append([s])
            self.chains.append(chains)
        self.pool = [i for i, p in self.people.items() if plan['who'].get(i, p['teaches'])]
        self._blocks(db, exam_id)
        self._own_subjects()
        self.before = before_of(db, exam_id, plan)
        self.unit = max((x['minutes'] for x in self.seats), default=50) or 1
        self.limits, self.count = plan.get('limits', {}), dict.fromkeys(self.people, 0)
        self.at = [None] * len(self.seats)                     # seat -> staff id
        self.where = {}                                        # (staff id, slot) -> seat
        self.load = dict.fromkeys(self.people, 0)
        self.pins, self.gone = set(), {}                       # gone: seat -> stored name of someone no longer in the list

    def _blocks(self, db, exam_id):
        self.block = {}                                        # (staff id, slot) -> why not
        for o in self.plan['off']:
            for i, s in enumerate(self.slots):
                if s['day'] == o['day'] and o['no'] in (0, s['no']):
                    self.block[o['who'], i] = '빼 달라고 한 시간' + (f'({o["note"]})' if o['note'] else '')
        self.part = presence.load(db) if presence else {}
        for i, s in enumerate(self.slots):
            first, last = _periods(tt.settings_on(db, s['date']), s) if self.part else (0, 0)
            for who in self.part:
                if not presence.here(self.part, who, s['date'], first, last):
                    self.block.setdefault((who, i), '학교에 없는 시간')
        if self.rules['lessons']:
            self._lessons(db)
        names = {r['id']: r['name'] for r in db.execute('SELECT id, name FROM px_exams')}
        for i, s in enumerate(self.slots):
            for r in db.execute('SELECT exam_id, staff_id, place FROM px_duties WHERE shown=1 AND exam_id<>? AND date=? AND start<? AND end>?', (exam_id, s['date'], s['end'], s['start'])):
                self.block.setdefault((r['staff_id'], i), f'{names.get(r["exam_id"], "다른 시험")} {r["place"]} 감독')

    def _lessons(self, db):
        """A grade without any exam on a day has its ordinary lessons then: whoever teaches it cannot supervise.

        Days on which no subject was written, or every grade has an exam, are left alone. The swaps of the day count."""
        timetable = None
        for d in self.plan['days']:
            sits = {g for p in d['periods'] for g in p['subjects']}
            if not sits:
                continue
            timetable = timetable or swaps.build_plan(db)[0]
            s = timetable.weeks.settings(d['date'])
            for x in timetable.day(d['date']):
                if not x['teacherId'] or not x['grade'] or str(x['grade']) in sits:
                    continue
                at = s['times'][x['period'] - 1] if x['period'] <= len(s['times']) else ''
                for i, slot in enumerate(self.slots):
                    if slot['day'] != d['id']:
                        continue
                    same = minute(at) < minute(slot['end']) and minute(at) + s['length'] > minute(slot['start']) if at else x['period'] == slot['no']
                    if same:
                        self.block.setdefault((x['teacherId'], i), f'{x["period"]}교시 {x["cls"] or str(x["grade"]) + "학년"} 수업')

    def _own_subjects(self):
        self.own, known = {}, {}                               # (staff id, slot) -> subject
        for i, s in enumerate(self.slots):
            for grade, subject in s['subjects'].items():
                if (grade, subject) not in known:
                    # who teaches it to that grade; when the timetable cannot tell, everyone whose subject it is
                    teach = [p for p, x in self.people.items() if any(g in (0, int(grade)) and tt._subject_match(t, subject) for g, t in x['lessons'])]
                    known[grade, subject] = teach or [p for p, x in self.people.items() if tt._subject_match(x['subject'], subject)]
                for p in known[grade, subject]:
                    self.own.setdefault((p, i), subject)

    # ---- what stands on the board
    def put(self, i, who):
        self.at[i] = who
        self.where[who, self.slot[i]] = i
        self.load[who] = self.load.get(who, 0) + self.seats[i]['minutes']
        self.count[who] = self.count.get(who, 0) + 1

    def clear(self, i):
        who, self.at[i] = self.at[i], None
        if who is not None:
            del self.where[who, self.slot[i]]
            self.load[who] -= self.seats[i]['minutes']
            self.count[who] -= 1
        return who

    def read(self, db, exam_id):
        for r in db.execute('SELECT * FROM px_duties WHERE exam_id=? AND shown=0', (exam_id,)):
            i = self.index.get(r['seat'])
            if i is None:
                continue
            if r['staff_id'] not in self.people:
                self.gone[i] = r['name']
            self.put(i, r['staff_id'])
            if r['pin']:
                self.pins.add(i)
        return self

    def label(self, who, i=None):
        return self.people[who]['label'] if who in self.people else self.gone.get(i, '')

    # ---- the rules
    def why_not(self, who, slot):
        """Why this person may not sit at that time, or ''. Being on another seat of this exam then is not looked at here."""
        if who not in self.people:
            return '명렬에 없거나 쉬는 선생님'
        if not self.plan['who'].get(who, self.people[who]['teaches']):
            return '감독에서 뺀 선생님'
        return self.block.get((who, slot), '')

    def run_of(self, who, slot):
        """How many periods in a row this person has around that slot."""
        chain = next(c for c in self.chains[self.slots[slot]['at']] if slot in c)
        k = a = b = chain.index(slot)
        while a > 0 and (who, chain[a - 1]) in self.where:
            a -= 1
        while b + 1 < len(chain) and (who, chain[b + 1]) in self.where:
            b += 1
        return b - a + 1

    def soft(self, who, i, run=None):
        """The 'should' rules this person on this seat breaks, in words."""
        out, s = [], self.slot[i]
        if self.rules['homeroom'] and self.seats[i]['cls'] and self.people.get(who, {}).get('homeroom') == self.seats[i]['cls']:
            out.append('담임 반')
        if self.rules['subject'] and (who, s) in self.own:
            out.append(f'자기 과목 시험 시간({self.own[who, s]})')
        limit = self.limits.get(who, {})
        if limit.get('sub') and self.seats[i]['role'] == 'main':
            out.append('정감독은 맡지 않기로 함' if '(정)' in self.seats[i]['place'] else '혼자 하는 감독은 맡지 않기로 함')
        if limit.get('max') and self.count[who] > limit['max']:
            out.append(f'{self.count[who]}교시(많아도 {limit["max"]}교시)')
        run = self.run_of(who, s) if run is None else run
        if self.rules['run'] and run > self.rules['maxRun']:
            out.append(f'{run}교시 연속(기준 {self.rules["maxRun"]}교시)')
        return out

    def full(self, who):
        limit = self.limits.get(who, {}).get('max')
        return bool(limit) and self.count[who] >= limit

    def total(self, who):
        return self.before.get(who, 0) + self.load.get(who, 0)

    def lowest(self):
        """The person with the fewest minutes among those who could take some period and have no conditions of their own."""
        free = [p for p in self.pool if p not in self.limits and p not in self.part and any((p, s) not in self.block for s in range(len(self.slots)))]
        return min(free, key=lambda p: (self.total(p), self.people[p]['label']), default=None)

    # ---- one person moved by hand
    def trial(self, i, who):
        """(why not, soft reasons, seat they come from) if `who` took seat i. From another seat at that time it is an exchange."""
        s = self.slot[i]
        why = self.why_not(who, s)
        if why:
            return why, [], None
        other, old = self.where.get((who, s)), self.at[i]
        if other == i:
            return '지금 이 자리', [], None
        if other is not None and other in self.pins:
            return f'{self.seats[other]["place"]}에 고정됨', [], None
        if other is not None and old is not None and self.why_not(old, s):
            return f'{self.seats[other]["place"]} 감독이고, {self.label(old, i)} 선생님을 그 자리로 보낼 수 없음', [], None
        self.clear(i)
        if other is not None:
            self.clear(other)
        self.put(i, who)
        soft = self.soft(who, i)
        self.clear(i)
        if other is not None:
            self.put(other, who)
        if old is not None:
            self.put(i, old)
        return '', soft, other

    def swap_why(self, a, b):
        """Why seats a and b cannot trade their people, or ''."""
        x, y, sa, sb = self.at[a], self.at[b], self.slot[a], self.slot[b]
        if a == b or x is None and y is None or x == y:
            return '바꿀 것이 없음'
        if a in self.pins or b in self.pins:
            return '고정한 칸'
        for who, old, new, target in ((x, sa, sb, b), (y, sb, sa, a)):
            if who is None:
                continue
            why = self.why_not(who, new)
            if why:
                return f'{self.label(who)}: {why}'
            if old != new and (who, new) in self.where:
                return f'{self.label(who)}: 그 시간에 {self.seats[self.where[who, new]]["place"]} 감독'
        return ''

    def swap(self, a, b):
        x, y = self.clear(a), self.clear(b)
        if x is not None:
            self.put(b, x)
        if y is not None:
            self.put(a, y)

    def problems(self):
        """Seats that break a must: possible after the plan or the staff list changed under a finished draft."""
        return {i: why for i, who in enumerate(self.at) if who is not None and (why := self.why_not(who, self.slot[i]))}


def since_of(plan):
    """From when on duties are added up for this exam: the officer's date, or the start of its school year."""
    if plan['rules']['since']:
        return plan['rules']['since']
    first = date.fromisoformat(plan['days'][0]['date']) if plan['days'] else today()
    start = date(first.year, *YEAR_START)
    return (start if start <= first else date(first.year - 1, *YEAR_START)).isoformat()


def before_of(db, exam_id, plan):
    """{staff id: minutes} from the exams confirmed before this one, and what the officer gave as a file."""
    since = since_of(plan)
    first = plan['days'][0]['date'] if plan['days'] else '9999'
    out = {r['staff_id']: r['minutes'] for r in db.execute('SELECT staff_id, minutes FROM px_before WHERE at>=?', (since,))}
    for r in db.execute('''SELECT staff_id, SUM(minutes) AS n FROM px_duties WHERE shown=1 AND exam_id<>? AND exam_id IN
                           (SELECT exam_id FROM px_duties WHERE shown=1 GROUP BY exam_id HAVING MIN(date) BETWEEN ? AND ?) GROUP BY staff_id''', (exam_id, since, first)):
        out[r['staff_id']] = out.get(r['staff_id'], 0) + r['n']
    return out


# ------------------------------------------------------------------ the search
def solve(board, seed=1, steps=STEPS, seconds=SECONDS):
    """Fill every seat that is not pinned. Pinned seats must be free of problems (the caller checks)."""
    rng, seats, slot, rules = random.Random(seed), board.seats, board.slot, board.rules
    until, breath = time.monotonic() + seconds, time.monotonic() + .05
    for i in range(len(seats)):
        if i not in board.pins:
            board.clear(i)
    avail = [[p for p in sorted(board.pool) if (p, s) not in board.block] for s in range(len(board.slots))]
    home = {p: x['homeroom'] for p, x in board.people.items() if x['homeroom']}
    unit, before, load, at, where, own = board.unit, board.before, board.load, board.at, board.where, board.own
    fair, limit = rules['fair'], rules['maxRun'] if rules['run'] else math.inf
    chain_of = {s: chain for day in board.chains for chain in day for s in chain}

    def seat_cost(p, i):
        return HEAVY * ((rules['homeroom'] and seats[i]['cls'] != '' and home.get(p) == seats[i]['cls']) + (rules['subject'] and (p, slot[i]) in own)
                        + 3 * (seats[i]['role'] == 'main' and board.limits.get(p, {}).get('sub', False)))

    def run_cost(p, s):
        if limit == math.inf:
            return 0
        over = run = 0
        for x in chain_of[s]:
            run = run + 1 if (p, x) in where else 0
            over += run > limit
        return HEAVY * over

    def fair_cost(p):
        return ((before.get(p, 0) + load[p]) / unit) ** 2 if fair else 0

    def person_cost(p, some):
        """What p costs through the chains of these slots."""
        out, seen = fair_cost(p), []
        for s in some:
            if chain_of[s] not in seen:
                seen.append(chain_of[s])
                out += run_cost(p, s)
        return out

    # Fill. How many of a period's seats can be taken depends on the period alone, so what stays empty is as little as
    # possible; within a period every room gets its first supervisor before the corridors, and those before a second one.
    order = sorted((i for i in range(len(seats)) if i not in board.pins), key=lambda i: (len(avail[slot[i]]), slot[i], 1 if seats[i]['room'] in EXTRA else min(seats[i]['n'], 1) * 2, seats[i]['n']))
    for i in order:
        best, open_to = None, [p for p in avail[slot[i]] if (p, slot[i]) not in where and not board.full(p)]
        for p in sorted(open_to, key=board.total)[:LOOK] if fair else open_to[:LOOK]:
            old = person_cost(p, (slot[i],))
            board.put(i, p)
            cost = person_cost(p, (slot[i],)) - old + seat_cost(p, i) + rng.random() * .01
            board.clear(i)
            if best is None or cost < best[0]:
                best = (cost, p)
        if best:
            board.put(i, best[1])

    # Improve: another person for a seat, or two seats that trade their people.
    free = [i for i in range(len(seats)) if i not in board.pins and at[i] is not None]
    cost, best, step = 0.0, (0.0, list(at)), 0
    for step in range(steps if free else 0):
        if step % 100 == 0:
            now = time.monotonic()
            if now > until:
                break
            if now > breath:
                time.sleep(.001)                               # let the web requests through
                breath = time.monotonic() + .05
        heat = 2.0 * (1 - step / steps) ** 2 + .01
        i = free[int(rng.random() * len(free))]
        p, s = at[i], slot[i]
        if rng.random() < .5:                                  # somebody else for this seat
            q = avail[s][int(rng.random() * len(avail[s]))]
            j = where.get((q, s))
            if j == i or j in board.pins or j is None and board.full(q):
                continue
            if j is None:
                old = person_cost(p, (s,)) + person_cost(q, (s,)) + seat_cost(p, i)
                board.clear(i)
                board.put(i, q)
                delta = person_cost(p, (s,)) + person_cost(q, (s,)) + seat_cost(q, i) - old
            else:                                              # they sit next door: trade rooms
                delta = seat_cost(p, j) + seat_cost(q, i) - seat_cost(p, i) - seat_cost(q, j)
                if delta or rng.random() < .1:
                    board.swap(i, j)
                else:
                    continue
        else:                                                  # trade with a seat of another period
            j = free[int(rng.random() * len(free))]
            q, t = at[j], slot[j]
            if t == s or p == q or (p, t) in where or (q, s) in where or (p, t) in board.block or (q, s) in board.block:
                continue
            old = person_cost(p, (s, t)) + person_cost(q, (s, t)) + seat_cost(p, i) + seat_cost(q, j)
            board.swap(i, j)
            delta = person_cost(p, (s, t)) + person_cost(q, (s, t)) + seat_cost(p, j) + seat_cost(q, i) - old
        if delta <= 0 or rng.random() < math.exp(-delta / heat):
            cost += delta
            if cost < best[0] - 1e-9:
                best = (cost, list(at))
        elif j is None:
            board.clear(i)
            board.put(i, p)
        else:
            board.swap(i, j)
    for i in free:
        board.clear(i)
    for i in free:
        board.put(i, best[1][i])
    return step


# ------------------------------------------------------------------ keeping it
def _exam(db, eid):
    row = db.execute('SELECT * FROM px_exams WHERE id=?', (eid if isinstance(eid, str) else '',)).fetchone()
    if not row:
        raise Missing('이미 지운 시험입니다. 목록을 새로 열어 주세요.')
    return row


def _fresh(db, data):
    """The exam a change is meant for, if nobody changed it since that screen was loaded. Call inside a transaction."""
    row = _exam(db, data.get('id'))
    if data.get('rev') != row['rev']:
        raise Conflict('그사이 다른 분이 이 시험을 바꾸었습니다. 화면을 새로 불러왔으니 다시 해 주세요.')
    return row


def _rows(board, eid, shown=0):
    return [(eid, shown, x['seat'], x['date'], x['no'], x['start'], x['end'], x['minutes'], x['place'], who, board.label(who, i), int(i in board.pins and not shown))
            for i, (x, who) in enumerate(zip(board.seats, board.at)) if who is not None]


def _store(db, row, board, by, plan=None, name=None):
    db.execute('DELETE FROM px_duties WHERE exam_id=? AND shown=0', (row['id'],))
    db.executemany('INSERT INTO px_duties VALUES(?,?,?,?,?,?,?,?,?,?,?,?)', _rows(board, row['id']))
    db.execute('UPDATE px_exams SET rev=rev+1, at=?, by=?, plan=?, name=? WHERE id=?',
               (datetime.now().isoformat(timespec='seconds'), by, _dump(plan) if plan else row['plan'], name or row['name'], row['id']))


def public_plan(name, plan):
    """What everybody may see: no list of who asked for which hours off."""
    return {'name': name, 'days': plan['days'], 'places': plan['places']}


def _sitting(db, eid, shown):
    return {r['seat']: r for r in db.execute('SELECT * FROM px_duties WHERE exam_id=? AND shown=?', (eid, shown))}


def _state(db, row):
    """'draft' never confirmed, 'open' confirmed, 'changed' confirmed but the draft has moved on."""
    if row['shown'] is None:
        return 'draft'
    facts = lambda shown: {k: (r['date'], r['start'], r['end'], r['minutes'], r['place'], r['staff_id']) for k, r in _sitting(db, row['id'], shown).items()}
    same = json.loads(row['shown']) == public_plan(row['name'], json.loads(row['plan'])) and facts(0) == facts(1)
    return 'open' if same else 'changed'


def _brief(db, row, manage):
    plan = json.loads(row['plan']) if manage else json.loads(row['shown'])
    held = db.execute('SELECT COUNT(*) FROM px_duties WHERE exam_id=? AND shown=?', (row['id'], 0 if manage else 1)).fetchone()[0]
    seats, dates = len(seats_of(plan)), [d['date'] for d in plan['days']]
    return {'id': row['id'], 'name': row['name'] if manage else plan['name'], 'first': dates[0] if dates else '', 'last': dates[-1] if dates else '', 'days': len(dates),
            'seats': seats, 'gaps': seats - held, 'assigned': held, 'state': _state(db, row) if manage else 'open'}


def exam_list(db, manage):
    rows = [_brief(db, r, manage) for r in db.execute('SELECT * FROM px_exams') if manage or r['shown'] is not None]
    return sorted(rows, key=lambda x: (x['first'] or '9999', x['name']), reverse=True)


# ------------------------------------------------------------------ what the screens get
def shown_view(db, row, uid):
    plan, held = json.loads(row['shown']), _sitting(db, row['id'], 1)
    seats = [{'seat': x['seat'], 'day': x['day'], 'no': x['no'], 'room': x['room'], 'name': held[x['seat']]['name'] if x['seat'] in held else '',
              'mine': bool(uid) and x['seat'] in held and held[x['seat']]['staff_id'] == uid} for x in seats_of(plan)]
    return {'id': row['id'], **plan, 'seats': seats, 'people': _by_person(held.values()), 'gaps': sum(not x['name'] for x in seats)}


def _by_person(duties):
    out = {}
    for r in sorted(duties, key=lambda r: (r['date'], r['start'])):
        x = out.setdefault(r['staff_id'], {'name': r['name'], 'count': 0, 'minutes': 0, 'duties': []})
        x['count'] += 1
        x['minutes'] += r['minutes']
        x['duties'].append({'date': r['date'], 'no': r['no'], 'place': r['place']})
    return sorted(out.values(), key=lambda x: x['name'])


def draft_view(db, row):
    plan = json.loads(row['plan'])
    board = Board(db, row['id'], plan).read(db, row['id'])
    bad, seats = board.problems(), []
    for i, (x, who) in enumerate(zip(board.seats, board.at)):
        soft = board.soft(who, i) if who is not None and i not in bad else []
        seats.append({'seat': x['seat'], 'day': x['day'], 'no': x['no'], 'room': x['room'], 'who': who or '', 'name': board.label(who, i) if who else '',
                      'pin': i in board.pins, 'bad': bad.get(i, ''), 'soft': soft})
    low, people, held = board.lowest(), [], {}
    for (p, s), i in sorted(board.where.items(), key=lambda x: x[0][1]):
        held.setdefault(p, []).append(i)
    for p, x in board.people.items():
        mine, note = held.get(p, []), ''
        if plan['rules']['fair'] and mine and low and low != p and board.total(p) - board.total(low) > board.unit:
            note = f'누적 {board.total(p)}분으로, 가장 적은 {board.label(low)} 선생님({board.total(low)}분)보다 많음'
        people.append({'id': p, 'name': x['label'], 'dept': x['dept'], 'subject': x['subject'], 'homeroom': x['homeroom'], 'teaches': x['teaches'],
                       'in': plan['who'].get(p, x['teaches']), 'count': len(mine), 'minutes': board.load[p], 'before': board.before.get(p, 0), 'total': board.total(p), 'note': note,
                       'duties': [{'date': board.seats[i]['date'], 'no': board.seats[i]['no'], 'place': board.seats[i]['place']} for i in mine]})
    return {'id': row['id'], 'name': row['name'], 'rev': row['rev'], 'state': _state(db, row), 'plan': plan, 'seats': seats, 'people': people,
            'raw': {k: [sum(s['role'] == k for s in board.seats), sum(s['long'] for s in board.seats if s['role'] == k)] for k in WEIGHTS},
            'part': sorted(board.people[p]['label'] for p in board.part if p in board.people),
            'gaps': sum(w is None for w in board.at), 'since': since_of(plan), 'pool': len(board.pool), 'unit': board.unit}


def _wanted(handler, name):
    return parse_qs(urlsplit(handler.path).query).get(name, [''])[0]


def _who(handler, db):
    """(tier, own staff id or '', may manage). An administrator signed in as a teacher too also sees their own duties."""
    tier, _, me, manage = tt.roles(handler, db)
    me = me or staff.current(handler, db)
    return tier, me['id'] if me else '', tt.can_make(db, me if tier != 'admin' else None, manage)


def get(handler, db, path):
    tier, uid, manage = _who(handler, db)
    if tier == 'public':
        return handler.fail(401, '교직원 로그인을 하면 감독 배정을 볼 수 있습니다.')
    if features.load(db)['proctor'] == 'off':
        return handler.fail(404, '우리 학교는 시험 감독 배정을 쓰지 않습니다.')
    try:
        if path == '/api/proctor/list':
            return handler.reply(200, {'canManage': manage, 'exams': exam_list(db, manage), **(_school(db) if manage else {})})
        if path == '/api/proctor/mine':
            return handler.reply(200, {'duties': mine(db, uid)})
        if path in ('/api/proctor/exam', '/api/proctor/export.xlsx'):
            row = _exam(db, _wanted(handler, 'id'))
            draft = manage and _wanted(handler, 'shown') != '1'
            if not draft and row['shown'] is None:
                return handler.fail(404, '아직 확정하지 않은 시험입니다.')
            if path.endswith('.xlsx'):
                return handler.devices.send_file(handler, export_xlsx(db, row, draft), f'감독배정_{row["name"] if draft else json.loads(row["shown"])["name"]}{"_초안" if draft and _state(db, row) != "open" else ""}.xlsx', XLSX)
            return handler.reply(200, {'canManage': manage, 'draft': draft, 'me': uid, **(draft_view(db, row) if draft else shown_view(db, row, uid))})
        if not manage:
            return handler.fail(403, '관리자 또는 시간표 권한을 받은 선생님만 쓸 수 있습니다.')
        if path == '/api/proctor/options':
            row = _exam(db, _wanted(handler, 'id'))
            return handler.reply(200, {'rev': row['rev'], **options(Board(db, row['id'], json.loads(row['plan'])).read(db, row['id']), _wanted(handler, 'seat'))})
        if path == '/api/proctor/before.xlsx':
            return handler.devices.send_file(handler, before_xlsx(db), '지난감독_누적.xlsx', XLSX)
    except ValueError as e:
        return handler.fail(400, str(e))
    except Missing as e:
        return handler.fail(404, str(e))
    return handler.fail(404, '페이지를 찾을 수 없습니다.')


def _school(db):
    """What a new exam can start from."""
    s = tt.settings(db)
    times = []
    for k in range(MAX_PERIODS):
        start = s['times'][k] if k < len(s['times']) and HHMM.fullmatch(s['times'][k] or '') else f'{9 + k:02d}:00'
        end = min(minute(start) + s['length'], 24 * 60 - 1)
        times.append({'start': start, 'end': f'{end // 60:02d}:{end % 60:02d}'})
    ahead = today().isoformat()
    return {'classes': classes_of(db), 'times': times, 'before': db.execute('SELECT COUNT(*) FROM px_before').fetchone()[0],
            'events': [{'title': e.get('title', ''), 'start': e['start'], 'end': e.get('end') or e['start']} for e in staff.records(db, 'event')
                       if e.get('category') == '시험' and e.get('start') and (e.get('end') or e['start']) >= ahead][:20]}


def mine(db, uid):
    """My coming duties in confirmed exams."""
    if not uid:
        return []
    names = {r['id']: json.loads(r['shown'])['name'] for r in db.execute('SELECT id, shown FROM px_exams WHERE shown IS NOT NULL')}
    return [{'exam': r['exam_id'], 'name': names[r['exam_id']], 'date': r['date'], 'no': r['no'], 'start': r['start'], 'end': r['end'], 'place': r['place']}
            for r in db.execute('SELECT * FROM px_duties WHERE shown=1 AND staff_id=? AND date>=? ORDER BY date, start LIMIT 60', (uid, today().isoformat())) if r['exam_id'] in names]


def _seat(board, name):
    if not isinstance(name, str) or name not in board.index:
        raise Missing('없어진 자리입니다. 화면을 새로 열어 주세요.')
    return board.index[name]


def options(board, name):
    """Everybody for one seat, those who cannot with the reason, and the seats it can trade with."""
    i, people = _seat(board, name), []
    for p in board.people:
        why, soft, other = board.trial(i, p)
        people.append({'id': p, 'name': board.label(p), 'dept': board.people[p]['dept'], 'total': board.total(p), 'why': why, 'soft': soft,
                       'from': board.seats[other]['place'] if other is not None else ''})
    people.sort(key=lambda x: (bool(x['why']), bool(x['from']), len(x['soft']), x['total'], x['name']))
    return {'seat': name, 'people': people, 'swaps': {x['seat']: board.swap_why(i, j) for j, x in enumerate(board.seats)}}


# ------------------------------------------------------------------ writes
def mutate(handler, db, path, data):
    tier, uid, manage = _who(handler, db)
    if tier == 'public':
        return handler.fail(401, '교직원 로그인이 필요합니다.')
    ctx = swaps.context(handler, db)
    if not swaps._csrf(handler, db, ctx):
        return handler.fail(403, '요청 인증을 확인할 수 없습니다. 다시 로그인하세요.')
    if features.load(db)['proctor'] == 'off':
        return handler.fail(404, '우리 학교는 시험 감독 배정을 쓰지 않습니다.')
    if not manage:
        return handler.fail(403, '관리자 또는 시간표 권한을 받은 선생님만 바꿀 수 있습니다.')
    by, action = ctx['label'], path.removeprefix('/api/proctor/')
    try:
        if action == 'assign':
            return assign(handler, db, by, data)
        if action not in ACTIONS:
            return handler.fail(404, '페이지를 찾을 수 없습니다.')
        db.execute('BEGIN IMMEDIATE')
        out = ACTIONS[action](db, by, data)
        db.commit()
        return handler.reply(200, out)
    except Conflict as e:
        db.rollback()
        return handler.fail(409, str(e))
    except ValueError as e:
        db.rollback()
        return handler.fail(400, str(e))
    except Missing as e:
        db.rollback()
        return handler.fail(404, str(e))


def _view(db, eid, **more):
    return {'canManage': True, 'draft': True, **draft_view(db, _exam(db, eid)), **more}


def create(db, by, data):
    """A new exam. 'from' takes the rooms, the rules and who takes part from an earlier one."""
    if db.execute('SELECT COUNT(*) FROM px_exams').fetchone()[0] >= MAX_EXAMS:
        raise ValueError(f'시험은 {MAX_EXAMS}개까지 둘 수 있습니다. 오래된 시험을 지워 주세요.')
    name = _text(data.get('name'), 40, '시험 이름')
    plan = {'days': data.get('days', []), 'places': data.get('places', []), 'who': {}, 'off': [], 'rules': {}}
    if data.get('from'):
        old = json.loads(_exam(db, data['from'])['plan'])
        plan.update(places=old['places'], who=old['who'], rules=old['rules'], limits=old.get('limits', {}))
    plan, eid = clean_plan(plan, set(people_of(db))), secrets.token_hex(6)
    db.execute('INSERT INTO px_exams VALUES(?,?,?,NULL,1,?,?)', (eid, name, _dump(plan), datetime.now().isoformat(timespec='seconds'), by))
    return _view(db, eid)


def save(db, by, data):
    row = _fresh(db, data)
    name = _text(data.get('name', row['name']), 40, '시험 이름')
    plan = clean_plan(data.get('plan'), set(people_of(db)))
    before = db.execute('SELECT COUNT(*) FROM px_duties WHERE exam_id=? AND shown=0', (row['id'],)).fetchone()[0]
    board = Board(db, row['id'], plan).read(db, row['id'])
    _store(db, row, board, by, plan, name)
    return _view(db, row['id'], dropped=before - sum(w is not None for w in board.at))


def assign(handler, db, by, data):
    """Put people on every seat that is not pinned. The long part runs without holding the database."""
    row = _fresh(db, data)
    seed = _int(data.get('seed', secrets.randbelow(1 << 30)), 0, 1 << 31, '씨앗')
    board = Board(db, row['id'], json.loads(row['plan'])).read(db, row['id'])
    if not board.seats:
        raise ValueError('감독할 자리가 없습니다. 「시험 시간」에 날짜와 교시를, 「고사실」에 교실을 넣어 주세요.')
    if not board.pool:
        raise ValueError('감독할 선생님이 없습니다. 「선생님」에서 감독할 분을 고르세요.')
    stuck = [f'{swaps.fmt(board.seats[i]["date"])} {board.seats[i]["no"]}교시 {board.seats[i]["place"]} {board.label(board.at[i], i)}({why})' for i, why in board.problems().items() if i in board.pins]
    if stuck:
        raise ValueError('고정한 칸 가운데 지킬 수 없는 것이 있습니다. 고정을 풀어 주세요: ' + ', '.join(stuck[:3]))
    key = str(handler.store.path)
    with RUN_LOCK:
        if key in RUNNING or len(RUNNING) >= MAX_RUNS:
            raise Conflict('지금 다른 배정을 하고 있습니다. 잠시 뒤 다시 눌러 주세요.')
        RUNNING.add(key)
    try:
        solve(board, seed)
        db.execute('BEGIN IMMEDIATE')
        _store(db, _fresh(db, data), board, by)
        out = _view(db, row['id'], seed=seed)
        db.commit()
    finally:
        with RUN_LOCK:
            RUNNING.discard(key)
    return handler.reply(200, out)


def _by_hand(change):
    def run(db, by, data):
        row = _fresh(db, data)
        board = Board(db, row['id'], json.loads(row['plan'])).read(db, row['id'])
        change(board, data)
        _store(db, row, board, by)
        return _view(db, row['id'])
    return run


def _put(board, data):
    """Another person on a seat, or nobody ('')."""
    i, who = _seat(board, data.get('seat')), data.get('who')
    if i in board.pins:
        raise Conflict('고정한 칸입니다. 고정을 먼저 풀어 주세요.')
    if who == '':
        board.clear(i)
        return
    if not isinstance(who, str) or who not in board.people:
        raise ValueError('선생님을 고르세요.')
    why, _, other = board.trial(i, who)
    if why:
        raise Conflict(f'{board.label(who)} 선생님은 맡을 수 없습니다: {why}.')
    if other is not None:
        board.swap(i, other)
    else:
        board.clear(i)
        board.put(i, who)


def _swap(board, data):
    a, b = _seat(board, data.get('seat')), _seat(board, data.get('other'))
    why = board.swap_why(a, b)
    if why:
        raise Conflict(f'맞바꿀 수 없습니다. {why}.')
    board.swap(a, b)


def _pin(board, data):
    i = _seat(board, data.get('seat'))
    if not isinstance(data.get('pin'), bool) or board.at[i] is None:
        raise ValueError('선생님이 있는 칸만 고정할 수 있습니다.')
    (board.pins.add if data['pin'] else board.pins.discard)(i)


def _lines(duties):
    return [f'{swaps.fmt(r["date"])} {r["no"]}교시 {r["start"]}~{r["end"]} {r["place"]}' for r in sorted(duties, key=lambda r: (r['date'], r['start']))]


def _tell(db, eid, name, old, new):
    """Each teacher whose duties differ is told their whole list; the others hear nothing. Returns how many were told."""
    now, of = today().isoformat(), lambda rows, who: [r for r in rows if r['staff_id'] == who and r['date'] >= now]
    told = 0
    for who in sorted({r['staff_id'] for r in (*old, *new)} & set(people_of(db))):
        was, now_has = _lines(of(old, who)), _lines(of(new, who))
        if was == now_has:
            continue
        more = f'\n외 {len(now_has) - 8}건' if len(now_has) > 8 else ''
        title = '시험 감독이 바뀌었습니다' if was and now_has else '시험 감독이 정해졌습니다' if now_has else '시험 감독이 없어졌습니다'
        reminders.notify(db, who, f'proctor:{eid}', title, f'{name}\n' + ('\n'.join(now_has[:8]) + more if now_has else '이 시험에서 맡은 감독이 없습니다.'),
                         max(r['date'] for r in (*of(old, who), *of(new, who))))
        told += 1
    return told


def confirm(db, by, data):
    row = _fresh(db, data)
    plan = json.loads(row['plan'])
    board = Board(db, row['id'], plan).read(db, row['id'])
    held = sum(w is not None for w in board.at)
    if not held:
        raise ValueError('배정한 감독이 없습니다. 먼저 감독을 배정해 주세요.')
    bad = [f'{swaps.fmt(board.seats[i]["date"])} {board.seats[i]["no"]}교시 {board.seats[i]["place"]} {board.label(board.at[i], i)}({why})' for i, why in board.problems().items()]
    if bad:
        raise ValueError(f'지킬 수 없는 배정이 {len(bad)}곳 있어 확정할 수 없습니다: ' + ', '.join(bad[:3]))
    if held < len(board.seats) and data.get('gaps') is not True:
        raise Conflict(f'빈자리가 {len(board.seats) - held}곳 있습니다. 빈자리가 있는 채로 확정할지 골라 주세요.')
    old = list(_sitting(db, row['id'], 1).values())
    db.execute('DELETE FROM px_duties WHERE exam_id=? AND shown=1', (row['id'],))
    db.executemany('INSERT INTO px_duties VALUES(?,?,?,?,?,?,?,?,?,?,?,?)', _rows(board, row['id'], 1))
    db.execute('UPDATE px_exams SET shown=?, rev=rev+1, at=?, by=? WHERE id=?', (_dump(public_plan(row['name'], plan)), datetime.now().isoformat(timespec='seconds'), by, row['id']))
    told = _tell(db, row['id'], row['name'], old, list(_sitting(db, row['id'], 1).values()))
    return _view(db, row['id'], told=told)


def _withdraw(db, row):
    told = _tell(db, row['id'], json.loads(row['shown'])['name'], list(_sitting(db, row['id'], 1).values()), []) if row['shown'] else 0
    db.execute('DELETE FROM px_duties WHERE exam_id=? AND shown=1', (row['id'],))
    return told


def hide(db, by, data):
    row = _fresh(db, data)
    told = _withdraw(db, row)
    db.execute('UPDATE px_exams SET shown=NULL, rev=rev+1, at=?, by=? WHERE id=?', (datetime.now().isoformat(timespec='seconds'), by, row['id']))
    return _view(db, row['id'], told=told)


def delete(db, by, data):
    row = _fresh(db, data)
    told = _withdraw(db, row)
    db.execute('DELETE FROM px_duties WHERE exam_id=?', (row['id'],))
    db.execute('DELETE FROM px_exams WHERE id=?', (row['id'],))
    return {'told': told, 'exams': exam_list(db, True)}


# ------------------------------------------------------------------ minutes from before CampusView
def before_xlsx(db):
    """The staff list with the minutes kept so far, to be filled in and sent back."""
    kept = {r['staff_id']: r['minutes'] for r in db.execute('SELECT * FROM px_before')}
    note = 'CampusView에서 확정한 시험은 저절로 더하므로 빼고, 그 전에 한 감독 시간만 분으로 적어 주세요. 빈칸은 0분입니다.'
    rows = [[(note, 7), ('', 7), ('', 7)], [(c, 1) for c in COLUMNS]]
    rows += [[(p['id'], 2), (p['label'], 2), (str(kept[p['id']]) if p['id'] in kept else '', 2)] for p in people_of(db).values() if p['teaches'] or p['id'] in kept]
    return tt.write_xlsx([{'name': '지난 감독 누적', 'rows': rows, 'widths': [16, 24, 18], 'heights': {0: 56}, 'merges': ['A1:C1'], 'freeze': (2, 0),
                           'page': {'fit': True, 'portrait': True, 'titles': 2}}])


def read_before(db, blob):
    """{staff id: minutes}. Every line that cannot be read is named, and then nothing is taken."""
    rows, squeeze = devices.read_xlsx(blob), lambda v: re.sub(r'\s', '', v)
    at = next((k for k, r in enumerate(rows[:10]) if any('누적' in squeeze(c) for c in r) and any(squeeze(c) in ('이름', '성명', '교직원코드') for c in r)), None)
    if at is None:
        raise ValueError('「교직원코드」나 「이름」, 「누적 감독(분)」 칸이 있는 제목 줄을 찾지 못했습니다. 내려받은 양식을 써 주세요.')
    head = [squeeze(c) for c in rows[at]]
    col = {'id': next((k for k, c in enumerate(head) if c == '교직원코드'), None), 'name': next((k for k, c in enumerate(head) if c in ('이름', '성명')), None),
           'minutes': next(k for k, c in enumerate(head) if '누적' in c)}
    people, out, wrong = people_of(db), {}, []
    for n, r in enumerate(rows[at + 1:], at + 2):
        code, name, given = (r[k].strip() if k is not None and k < len(r) else '' for k in (col['id'], col['name'], col['minutes']))
        if not code and not name or not given:
            continue
        found = [code] if code in people else [] if code else [p for p, x in people.items() if name in (x['name'], x['label'])]
        minutes = given.replace(',', '').removesuffix('분').strip()
        if len(found) != 1:
            wrong.append(f'{n}번째 줄 {code or name}: ' + ('같은 이름이 여럿이라 교직원코드가 필요합니다' if found else '명렬에 없습니다'))
        elif not minutes.isascii() or not minutes.isdigit() or int(minutes) > MAX_MINUTES:
            wrong.append(f'{n}번째 줄 {name or code}: 「{given[:20]}」은 분으로 읽을 수 없습니다')
        elif found[0] in out:
            wrong.append(f'{n}번째 줄 {name or code}: 두 번 나옵니다')
        else:
            out[found[0]] = int(minutes)
    if wrong:
        raise ValueError(f'고칠 곳이 {len(wrong)}군데 있어 넣지 않았습니다. ' + ' / '.join(wrong[:5]))
    if not out:
        raise ValueError('누적 분을 적은 줄이 없습니다.')
    return out


def before(db, by, data):
    """Replaces what was given before."""
    if data.get('clear') is True:
        found = {}
    else:
        try:
            blob = base64.b64decode(data.get('file') if isinstance(data.get('file'), str) else '', validate=True)
        except (binascii.Error, ValueError):
            raise ValueError('파일을 읽을 수 없습니다.') from None
        found = read_before(db, blob)
    db.execute('DELETE FROM px_before')
    db.executemany('INSERT INTO px_before VALUES(?,?,?)', [(p, n, today().isoformat()) for p, n in found.items() if n])
    return {'count': len(found), 'before': db.execute('SELECT COUNT(*) FROM px_before').fetchone()[0]}


ACTIONS = {'create': create, 'save': save, 'put': _by_hand(_put), 'swap': _by_hand(_swap), 'pin': _by_hand(_pin), 'confirm': confirm, 'hide': hide, 'delete': delete, 'before': before}


# ------------------------------------------------------------------ the file
def export_xlsx(db, row, draft):
    """「고사실별」 day by day and 「교사별」. The totals over several exams are only in the officer's copy."""
    if draft:
        plan, name = json.loads(row['plan']), row['name'] + (' (초안)' if _state(db, row) != 'open' else '')
        board = Board(db, row['id'], plan).read(db, row['id'])
        sitting = {x['seat']: board.label(w, i) for i, (x, w) in enumerate(zip(board.seats, board.at)) if w is not None}
        people = [{'name': board.people[p]['label'], 'count': sum(w == p for w in board.at), 'minutes': board.load[p], 'total': board.total(p),
                   'at': {(board.seats[i]['date'], board.seats[i]['no']): board.seats[i]['place'] for i, w in enumerate(board.at) if w == p}} for p in board.people if board.load[p] or p in board.pool]
    else:
        plan = json.loads(row['shown'])
        held, name = _sitting(db, row['id'], 1), plan['name']
        sitting = {k: r['name'] for k, r in held.items()}
        people = [{**x, 'at': {(d['date'], d['no']): d['place'] for d in x['duties']}} for x in _by_person(held.values())]
    school = tt._school_name(db)
    title = f'{school + " " if school else ""}{name} 감독 배정'
    seats = {}
    for x in seats_of(plan):
        seats.setdefault((x['day'], x['no'], x['room']), []).append(sitting.get(x['seat'], '(빈자리)'))
    rows, heights, breaks, most = [[(title, 4)]], {0: 24}, [], max([len(d['periods']) for d in plan['days']] or [1])
    rooms = [(p['id'], p['name'], p['grade']) for p in plan['places']] + [(k, name, 0) for k, (key, name) in EXTRA.items() if any(p.get(key) for d in plan['days'] for p in d['periods'])]
    widths = [14] + [22] * most
    for d in plan['days']:
        if len(rows) > 1:
            breaks.append(len(rows))
        rows.append([(swaps.fmt(d['date']), 1)] + [(f'{p["no"]}교시\n{p["start"]}~{p["end"]}', 1) for p in d['periods']])
        heights[len(rows) - 1] = 32
        for rid, room, grade in rooms:
            line = [(room, 1)]
            for p in d['periods']:
                here, subject = seats.get((d['id'], p['no'], rid)), p['subjects'].get(str(grade), '')
                if here and len(here) > 1 and rid not in EXTRA:
                    here = [f'{"부" if n else "정"} {who}' for n, who in enumerate(here)]
                line.append(('\n'.join(filter(None, (subject, ', '.join(here)))), 2) if here else ('', 5))
            heights[len(rows)] = tt._row_height(line, widths, 20)
            rows.append(line)
        rows.append([])
    slots = [(d['date'], p) for d in plan['days'] for p in d['periods']]
    head = [('선생님', 1)] + [(f'{int(iso[5:7])}/{int(iso[8:])}\n{p["no"]}교시', 1) for iso, p in slots] + [('횟수', 1), ('분', 1)] + ([('누적(분)', 1)] if draft else [])
    lines = [[(x['name'], 1)] + [(x['at'].get((iso, p['no']), ''), 6) for iso, p in slots] + [(str(x['count']), 2), (str(x['minutes']), 2)] + ([(str(x['total']), 2)] if draft else []) for x in people]
    return tt.write_xlsx([
        {'name': '고사실별', 'rows': rows, 'widths': widths, 'heights': heights, 'page': {'fit': True, 'portrait': most < 4, 'titles': 1, 'breaks': breaks}},
        {'name': '교사별', 'rows': [[(title, 4)], head, *lines], 'widths': [18] + [8] * len(slots) + [6, 7, 9][:3 if draft else 2], 'heights': {0: 24, 1: 32}, 'freeze': (2, 1),
         'page': {'fit': True, 'portrait': len(slots) < 8, 'titles': 2}}])
