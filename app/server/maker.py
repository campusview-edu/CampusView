"""시간표 자동 만들기: from who teaches what (시수표) to a weekly timetable without overlaps.

Input ("plan"), kept on the server while the timetable officer works on it
  rows    one line per lesson: classes, subject, teacher, hours a week, 연강 length, 선택군 name. Lines with the same
          선택군 name, hours and grade run at the same time (students of those classes split over the subjects). Two
          lines of one subject that only together make up the group's hours are one lesson shared by two teachers.
          The teacher may still be empty while the 시수표 goes round the departments; the search waits for it.
  slots   the times a 선택군 was given beforehand (school-wide 과목군 times). Without them the search chooses.
  fixed   창체·동아리 and other times a grade or a class already has, which no lesson may use
  rules   most lessons a day and in a row for one teacher, the period lunch follows, and 비우는 시간
          (a teacher, a department or everyone, on a day, one period or all day)

Must hold: a class, a teacher and a 과목별 교실 room are in one place at a time; lessons stay inside the school's periods
and out of fixed and 비우는 시간; a subject comes once a day per class where the week allows; a double lesson
does not run over lunch; a teacher stays within the daily limit. Tried for afterwards: no more than the limit in a
row, few idle periods between lessons, an even week.

The search places the hardest lessons first; when no free place is left it takes the cheapest one and puts the
lessons it pushed out back in the queue, remembering which were pushed often. What is left of the time goes to small
moves and exchanges that make the week better. It runs in one background thread.

The result never changes the school timetable by itself. [초안으로 보내기] makes it an ordinary draft in timetable.py,
where it is compared, confirmed with a 기준일, and exported like an uploaded NEIS file.

The 편제표 (what the school must teach) and everything derived from it is in curriculum.py.
The 과목군 made from the students' own choices are in elective.py, which shares the run state below (kind 'elective').

Standard library only. Wired into server.py through bind(), initialize(), get(), mutate().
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

tt = None
staff = None
curriculum = None
elective = None

MAX_ROWS = 2000
MAX_FIXED = 200
MAX_OFF = 300
SECONDS = (2, 180)
MAX_SLOT_GROUPS = 120
GROUP = re.compile(r'[A-Z가나다라마바사아자차카타파하][0-9]?')      # the same as timetable.BLOCK_NAME
CLASS = re.compile(r'(?:[1-9]|1[0-2])-[1-9][0-9]?')
COLUMNS = ['학급', '과목', '교사', '주당 시수', '연강', '선택군']
FIXED_KINDS = ('창체', '동아리')
_CTRL = re.compile(r'[\x00-\x1f\x7f]')

RUN_LOCK = threading.Lock()
IDLE_RUN = {'running': False, 'kind': '', 'stop': False, 'placed': 0, 'total': 0, 'phase': '', 'error': '', 'until': 0.0}
MAX_RUNS = 3                  # at the same time, trial schools included
RUNS = {}                     # database path -> state: a trial school's run is not the real school's


def run_for(store):
    with RUN_LOCK:
        if len(RUNS) > 200:
            for k in [k for k, r in RUNS.items() if not r['running']]:
                del RUNS[k]
        return RUNS.setdefault(str(store.path), dict(IDLE_RUN))


def bind(timetable_module, staff_module, curriculum_module, elective_module=None):
    global tt, staff, curriculum, elective
    tt, staff, curriculum, elective = timetable_module, staff_module, curriculum_module, elective_module


def initialize(db):
    db.execute('CREATE TABLE IF NOT EXISTS mk_state(key TEXT PRIMARY KEY, value TEXT NOT NULL)')


def _load(db, key, default):
    row = db.execute('SELECT value FROM mk_state WHERE key=?', (key,)).fetchone()
    return json.loads(row['value']) if row else default


def _save(db, key, value):
    db.execute('INSERT OR REPLACE INTO mk_state VALUES(?,?)', (key, json.dumps(value, ensure_ascii=False)))


def default_plan():
    return {'rows': [], 'fixed': [], 'slots': [], 'rules': {'maxDay': 6, 'maxRun': 3, 'lunchAfter': 4, 'useRooms': True, 'off': []}}


# ------------------------------------------------------------------ input
def _int(v, lo, hi, what):
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise ValueError(f'{what}은(는) {lo}~{hi} 사이의 숫자로 적어 주세요.')
    return v


def _str(v, limit, what):
    v = _CTRL.sub(' ', v).strip() if isinstance(v, str) else ''
    if not v or len(v) > limit:
        raise ValueError(f'{what}을(를) {limit}자 이하로 적어 주세요.')
    return v


def class_key(c):
    return tuple(int(v) for v in c.split('-'))


def clean_plan(data):
    if not isinstance(data, dict):
        raise ValueError('시간표 만들기 자료 형식이 올바르지 않습니다.')
    rows, fixed, rules = data.get('rows'), data.get('fixed'), data.get('rules')
    if not isinstance(rows, list) or len(rows) > MAX_ROWS or not isinstance(fixed, list) or len(fixed) > MAX_FIXED or not isinstance(rules, dict):
        raise ValueError('시간표 만들기 자료 형식이 올바르지 않습니다.')
    slots = data.get('slots', [])
    if not isinstance(slots, list) or len(slots) > MAX_SLOT_GROUPS:
        raise ValueError('선택군 시간 형식이 올바르지 않습니다.')
    out = {'rows': [], 'fixed': [], 'slots': [], 'rules': {}}
    for i, r in enumerate(rows):
        where = f'시수표 {i + 1}번째 줄'
        classes = r.get('classes') if isinstance(r, dict) else None
        if not isinstance(classes, list) or not 1 <= len(classes) <= 40 or any(not isinstance(c, str) or not CLASS.fullmatch(c) for c in classes):
            raise ValueError(f'{where}: 학급을 1-1처럼 적어 주세요.')
        group = r.get('group') or ''
        if not isinstance(group, str) or (group and not GROUP.fullmatch(group)):
            raise ValueError(f'{where}: 선택군은 A, B1, 가, 나2처럼 한 글자(뒤에 숫자 하나까지)로 적어 주세요.')
        out['rows'].append({'classes': sorted(set(classes), key=class_key), 'subject': _str(r.get('subject'), 40, f'{where}: 과목'),
                            'teacher': _str(r['teacher'], 20, f'{where}: 교사') if r.get('teacher') else '', 'hours': _int(r.get('hours'), 1, 20, f'{where}: 주당 시수'),
                            'run': _int(r.get('run', 1), 1, 4, f'{where}: 연강'), 'group': group})
    for f in fixed:
        if not isinstance(f, dict) or f.get('kind') not in FIXED_KINDS:
            raise ValueError('고정 시간 형식이 올바르지 않습니다.')
        cls = f.get('cls') or ''
        if not isinstance(cls, str) or (cls and not CLASS.fullmatch(cls)):
            raise ValueError('고정 시간의 학급이 올바르지 않습니다.')
        out['fixed'].append({'grade': class_key(cls)[0] if cls else _int(f.get('grade'), 0, 12, '고정 시간의 학년'), 'cls': cls,
                             'day': _int(f.get('day'), 0, 5, '고정 시간의 요일'), 'period': _int(f.get('period'), 1, tt.MAX_PERIODS, '고정 시간의 교시'),
                             'subject': _str(f.get('subject'), 40, '고정 시간 이름'), 'kind': f['kind']})
    seen = set()
    for x in slots:
        if not isinstance(x, dict) or not isinstance(x.get('group'), str) or not GROUP.fullmatch(x['group']) or not isinstance(x.get('at'), list) or len(x['at']) > 40:
            raise ValueError('선택군 시간 형식이 올바르지 않습니다.')
        grade = _int(x.get('grade'), 1, 12, '선택군의 학년')
        at = sorted({(_int(p[0], 0, 5, '선택군의 요일'), _int(p[1], 1, tt.MAX_PERIODS, '선택군의 교시')) for p in x['at'] if isinstance(p, list) and len(p) == 2})
        if at and (grade, x['group']) not in seen:
            seen.add((grade, x['group']))
            out['slots'].append({'grade': grade, 'group': x['group'], 'at': [list(p) for p in at]})
    off = rules.get('off', [])
    if not isinstance(off, list) or len(off) > MAX_OFF:
        raise ValueError(f'비우는 시간은 {MAX_OFF}개까지 둘 수 있습니다.')
    use_rooms = rules.get('useRooms', True)
    if not isinstance(use_rooms, bool):
        raise ValueError('교실 규칙 값이 올바르지 않습니다.')
    out['rules'] = {'maxDay': _int(rules.get('maxDay', 6), 1, 12, '하루 최대 수업'), 'maxRun': _int(rules.get('maxRun', 3), 1, 12, '연속 수업'),
                    'lunchAfter': _int(rules.get('lunchAfter', 4), 0, 12, '점심 전 교시'), 'useRooms': use_rooms, 'off': []}
    for o in off:
        if not isinstance(o, dict) or o.get('type') not in ('teacher', 'dept', 'all'):
            raise ValueError('비우는 시간 형식이 올바르지 않습니다.')
        out['rules']['off'].append({'type': o['type'], 'who': '' if o['type'] == 'all' else _str(o.get('who'), 40, '비우는 시간의 선생님·부서'),
                                    'day': _int(o.get('day'), 0, 5, '비우는 요일'), 'period': _int(o.get('period', 0), 0, tt.MAX_PERIODS, '비우는 교시')})
    return out


def _row_order(r):
    return (class_key(r['classes'][0]), r['group'], r['subject'], r['teacher'])


def _pieces(at, lunch=0):
    """How lessons follow one another, longest first: {(0,1),(0,2),(3,5)} -> [2, 1]. Periods on both sides of lunch are apart."""
    out, last = [], None
    for day, period in sorted(at):
        if last == (day, period - 1) and not (lunch and period == lunch + 1):
            out[-1] += 1
        else:
            out.append(1)
        last = (day, period)
    return sorted(out, reverse=True)


def _parts(at, lunch):
    """(rows, whether they say exactly how these lessons stand). A row is (시수, 연강) and means 'as many of this length as
    fit, the rest one by one', so 2+1+1 takes two rows: (2, 2) and (2, 1)."""
    pieces = _pieces(at, lunch)
    run, same = pieces[0], pieces == _pieces(at)
    if run <= 4 and pieces == [run] * (len(at) // run) + [1] * (len(at) % run):
        return [(len(at), run)], same
    if run <= 4 and len(pieces) <= 5:                       # more than one a day could not be spread over the week
        return [(size * pieces.count(size), size) for size in sorted(set(pieces), reverse=True)], same
    return [(len(at), 1)], False


def _group_letters(names):
    """{(grade, name)} -> {name: letter}. A row takes a short name (GROUP); a timetable may call its groups anything."""
    grades, used, out = {}, {}, {}
    for grade, name in names:
        grades.setdefault(name, set()).add(grade)
    for name in sorted(grades, key=lambda n: (not GROUP.fullmatch(n), n)):
        taken = set().union(*(used.get(g, set()) for g in grades[name]))
        letter = name if GROUP.fullmatch(name) else next((c for c in [name[0].upper()] + [chr(65 + i) for i in range(26)] if GROUP.fullmatch(c) and c not in taken), None)
        if letter is None:
            raise ValueError('한 학년의 선택군이 26개를 넘어 불러올 수 없습니다. 시수표 엑셀을 올려 주세요.')
        out[name] = letter
        for g in grades[name]:
            used.setdefault(g, set()).add(letter)
    return out


def from_current(db, lunch):
    """Who teaches what, read back from the confirmed timetable: rows, fixed times, and what the officer should look at."""
    row = tt.version(db, status='current')
    if not row:
        raise ValueError('확정된 시간표가 없습니다. 시수표 엑셀을 올리거나 직접 적어 주세요.')
    plain, blocks, fixed = {}, {}, []
    for x in tt.slots_of(db, row['id']):
        at = (x['day'], x['period'])
        if x['kind'] in FIXED_KINDS:
            fixed.append({'grade': x['grade'], 'cls': x['cls'], 'day': x['day'], 'period': x['period'], 'subject': x['subject'], 'kind': x['kind']})
        elif not x['teacher'] or not x['cls']:
            continue
        elif x['block']:
            entry = blocks.setdefault((x['grade'], x['block'], x['subject'], x['teacher']), {'classes': set(), 'at': set()})
            entry['classes'].add(x['cls'])
            entry['at'].add(at)
        else:
            plain.setdefault((x['cls'], x['subject'], x['teacher']), set()).add(at)
    rows, notes, unlike = [], [], []
    for (c, s, t), at in plain.items():
        parts, same = _parts(at, lunch)
        rows += [{'classes': [c], 'subject': s, 'teacher': t, 'hours': hours, 'run': run, 'group': ''} for hours, run in parts]
        if not same:
            unlike.append(f'{c} {s} {t}')
    letters = _group_letters({(g, b) for g, b, _, _ in blocks})
    together = {}                                           # subjects of a 선택군 with the same hours move as one, so they share one 연강
    for (g, b, s, t), v in blocks.items():
        together.setdefault((g, b, len(v['at'])), []).append(_parts(v['at'], lunch))
    for (g, b, s, t), v in blocks.items():
        found = together[(g, b, len(v['at']))]
        alike = all(p == found[0][0] and len(p) == 1 for p, _ in found)
        rows.append({'classes': sorted(v['classes'], key=class_key), 'subject': s, 'teacher': t, 'hours': len(v['at']),
                     'run': found[0][0][0][1] if alike else 1, 'group': letters[b]})
        if not alike or not all(same for _, same in found):
            unlike.append(f'{g}학년 선택군 {letters[b]} {s} {t}')
    doubles = sum(1 for r in rows if r['run'] > 1)
    if doubles:
        notes.append(f'이어서 하는 수업 {doubles}줄을 찾아 「연강」에 적었습니다. 따로 하는 시간이 더 있으면 줄을 나눴습니다. 우연히 이어진 수업이면 연강을 1로 고쳐 주세요.')
    if unlike:
        notes.append('이어지는 모양을 「연강」으로 적을 수 없거나 점심을 사이에 두고 이어진 수업입니다. 연강을 확인해 주세요: '
                     + ', '.join(sorted(unlike)[:12]) + (f' 외 {len(unlike) - 12}줄' if len(unlike) > 12 else ''))
    renamed = [f'{b} → {c}' for b, c in sorted(letters.items()) if b != c]
    if renamed:
        notes.append('선택군 이름을 짧게 바꿨습니다: ' + ', '.join(renamed))
    return sorted(rows, key=_row_order), fixed, notes


def read_rows(blob):
    """시수표 엑셀: every sheet whose header names 학급·과목·교사·시수 (one sheet per 교과 when it comes back from the departments)."""
    out = []
    for sheet in tt.read_workbook(blob):
        for h, head in enumerate(sheet['rows'][:10]):
            names = [re.sub(r'\s', '', v) for v in head]
            cols = {}
            for key, words in (('classes', ('학급', '반')), ('subject', ('과목',)), ('teacher', ('교사', '선생님', '담당교사')),
                               ('hours', ('주당시수', '시수')), ('run', ('연강',)), ('group', ('선택군', '블록'))):
                at = next((i for i, n in enumerate(names) if n in words), None)
                if at is not None:
                    cols[key] = at
            if not {'classes', 'subject', 'teacher', 'hours'} <= set(cols):
                continue
            for n, line in enumerate(sheet['rows'][h + 1:], h + 2):
                cell = {k: tt.norm(line[i]) if i < len(line) else '' for k, i in cols.items()}
                if not any(cell.values()):
                    continue
                classes, rest = tt.classes_in(cell['classes'])
                if not classes or rest:
                    raise ValueError(f'「{sheet["name"]}」 {n}행: 학급을 1-1 또는 1-1·1-2처럼 적어 주세요.')
                numbers = {}
                for key, label in (('hours', '주당 시수'), ('run', '연강')):
                    text = cell.get(key, '') or ('1' if key == 'run' else '')
                    if not re.fullmatch(r'[0-9]{1,2}(?:\.0+)?', text):
                        raise ValueError(f'「{sheet["name"]}」 {n}행: {label}을(를) 숫자로 적어 주세요.')
                    numbers[key] = int(float(text))
                out.append({'classes': classes, 'subject': cell['subject'], 'teacher': tt.teacher_name(cell['teacher']),
                            'group': cell.get('group', '').upper(), **numbers})
            break
    if out:
        return out
    raise ValueError('학급·과목·교사·주당 시수 열이 있는 시트를 찾지 못했습니다. [시수표 양식]을 내려받아 채워 주세요.')


def merge_rows(old, new):
    """One department's 시수표 put into the whole one: the lines of the same classes, subject and 선택군 are exchanged.
    A line that came back without a teacher does not wipe out a teacher who is already there."""
    key = lambda r: (tuple(sorted(set(r['classes']), key=class_key)), r['subject'], r['group'])
    had, came = {}, {}
    for r in old:
        had.setdefault(key(r), []).append(r)
    for r in new:
        came.setdefault(key(r), []).append(r)
    take = {k for k, rows in came.items() if all(r['teacher'] for r in rows) or not any(r['teacher'] for r in had.get(k, []))}
    out = [r for k, rows in had.items() if k not in take for r in rows] + [r for k in came if k in take for r in came[k]]
    waiting = sum(1 for rows in came.values() for r in rows if not r['teacher'])
    notes = [f'수업 {len(new)}줄을 합쳤습니다. 새로 생긴 수업 {sum(1 for k in take if k not in had)}가지, 바뀐 수업 {sum(1 for k in take if k in had and had[k] != came[k])}가지입니다.']
    if waiting:
        notes.append(f'올린 파일에 교사가 비어 있는 줄이 {waiting}개 있습니다.')
    return sorted(out, key=_row_order), notes


def template(plan):
    title = '시간표 만들기 시수표: 한 줄에 수업 하나. 선택군이 같은 줄은 같은 시간에 함께 놓습니다(예: A, 나1).'
    widths = [22, 16, 12, 10, 8, 8]
    rows = [[(title, 7)], [(c, 1) for c in COLUMNS]]
    example = plan['rows'] or [{'classes': ['1-1'], 'subject': '국어', 'teacher': '홍길동', 'hours': 4, 'run': 1, 'group': ''}]
    for r in example:
        rows.append([(v, 2) for v in ('·'.join(r['classes']), r['subject'], r['teacher'], str(r['hours']), str(r['run']), r['group'])])
    return tt.write_xlsx([{'name': '시수표', 'rows': rows, 'widths': widths, 'heights': {0: tt._title_height(title, widths)},
                           'merges': [f'A1:{tt._col(len(widths) - 1)}1'], 'freeze': (2, 0),
                           'page': {'fit': True, 'portrait': True, 'titles': 2}}])


# ------------------------------------------------------------------ compiling the problem
class Problem:
    """The plan worked out into places and units. A unit is one lesson (or one 연강) to put on one start place."""

    def __init__(self, db, plan):
        self.s = tt.settings(db)
        self.rules = plan['rules']
        self.days = self.s['days']
        self.P = max([tt.max_periods(self.s, d) for d in range(self.days)] + [1])
        self.errors, self.warnings = [], []
        people = {p['id']: p for p in staff.staff_public(db)}
        self.room_names = {r['id']: r.get('name', '') for r in staff.records(db, 'room')}
        probe = [{'teacher': r['teacher'], 'subject': r['subject']} for r in plan['rows']]
        unknown, ambiguous = tt.match_teachers(db, probe, {})
        if unknown:
            self.warnings.append('교직원 명렬에 없는 이름입니다(그대로 만들 수 있음): ' + ', '.join(unknown[:12]))
        for name in ambiguous:
            self.errors.append(f'{name} 선생님이 여러 명입니다. 교직원 명렬의 담당 과목을 시수표 과목과 맞춰 주세요.')
        self.teacher_name = {}
        rules = [x for x in self.s['subjectRooms'] if x['roomId'] in self.room_names] if self.rules['useRooms'] else []

        def room_of(subject):
            return next((x['roomId'] for x in rules if tt._subject_match(x['subject'], subject)), '')
        empty = [f'{"·".join(r["classes"][:3])} {r["subject"]}' for r in plan['rows'] if not r['teacher']]
        if empty:
            self.errors.append(f'교사를 적지 않은 줄이 {len(empty)}개 있습니다: ' + ', '.join(empty[:6]) + (' 등' if len(empty) > 6 else ''))
        groups = {}
        for i, (r, p) in enumerate(zip(plan['rows'], probe)):
            key = p['teacherId'] or r['teacher'] or f'?{i}'
            self.teacher_name[key] = r['teacher']
            lesson = {'subject': r['subject'], 'teacher': r['teacher'], 'teacherId': p['teacherId'], 'key': key,
                      'classes': r['classes'], 'room': room_of(r['subject'])}
            grades = tuple(sorted({class_key(c)[0] for c in r['classes']}))
            lesson['hours'] = r['hours']
            at = (r['group'], r['hours'], r['run'], grades) if r['group'] else ('', i)
            groups.setdefault(at, {'group': r['group'], 'hours': r['hours'], 'run': r['run'], 'grades': grades, 'parts': []})['parts'].append([lesson])
        self.join_shared(groups)
        self.slots = {(x['grade'], x['group']): {d * self.P + p - 1 for d, p in x['at'] if d < self.days and p <= self.P} for x in plan.get('slots', [])}
        all_classes = sorted({c for r in plan['rows'] for c in r['classes']} | set(tt.known_classes(db)), key=class_key)
        self.blocked = {}                                   # ('c', class) or ('t', teacher) -> {slot}
        for f in plan['fixed']:
            for c in [f['cls']] if f['cls'] else [c for c in all_classes if not f['grade'] or class_key(c)[0] == f['grade']]:
                if f['period'] <= self.P:
                    self.blocked.setdefault(('c', c), set()).add(f['day'] * self.P + f['period'] - 1)
        for o in self.rules['off']:
            if o['period'] > self.P:
                continue
            at = {o['day'] * self.P + p for p in (range(self.P) if not o['period'] else [o['period'] - 1])}
            for key, name in self.teacher_name.items():
                if o['type'] == 'all' or (o['type'] == 'teacher' and o['who'] in (key, name)) or \
                        (o['type'] == 'dept' and people.get(key, {}).get('dept') == o['who']):
                    self.blocked.setdefault(('t', key), set()).update(at)
        self.open = {c: {d * self.P + p for d in range(self.days) for p in range(tt.periods_for(self.s, class_key(c)[0], d))}
                     - self.blocked.get(('c', c), set()) for c in all_classes}
        self.units = []
        for g in groups.values():
            self._units(g)
        self._check()

    @staticmethod
    def join_shared(groups):
        """In a 선택군 of 3 hours, 물리 2h by one teacher and 물리 1h by another are one lesson: put them together in the
        3-hour bundle. Only lines too short on their own are joined, and only when they add up exactly."""
        names = {}
        for at in groups:
            if at[0]:
                names.setdefault((at[0], at[3]), []).append(at)
        for (group, grades), keys in names.items():
            whole = max(at[1] for at in keys)
            short = {}
            for at in keys:
                for part in groups[at]['parts']:
                    if at[1] < whole:
                        short.setdefault((part[0]['subject'], tuple(part[0]['classes'])), []).append((at, part))
            target = next(at for at in keys if at[1] == whole)
            for same in short.values():
                if len(same) > 1 and sum(at[1] for at, _ in same) == whole:
                    groups[target]['parts'].append([part[0] for _, part in same])
                    for at, part in same:
                        groups[at]['parts'].remove(part)
        for at in [at for at, g in groups.items() if not g['parts']]:
            del groups[at]

    def share(self, parts, sizes, label):
        """Which teacher takes which of the group's lessons: [[lesson, ...] for each size]."""
        out = [[] for _ in sizes]
        for part in parts:
            left = [x['hours'] for x in part] if len(part) > 1 else [sum(sizes)]
            for i, size in enumerate(sizes):
                k = max(range(len(part)), key=lambda j: left[j])
                if left[k] < size:
                    self.errors.append(f'{label}: {part[0]["subject"]}을(를) 나눠 맡은 시간과 연강이 맞지 않습니다. 연강을 1로 고쳐 주세요.')
                left[k] -= size
                out[i].append(part[k])
        return out

    def _units(self, g):
        lessons = [x for part in g['parts'] for x in part]
        label = f'선택군 {g["group"]}({"·".join(dict.fromkeys(x["subject"] for x in lessons))})' if g['group'] else f'{lessons[0]["classes"][0]} {lessons[0]["subject"]}'
        if not g['group'] and len(lessons[0]['classes']) > 1:
            self.errors.append(f'{"·".join(lessons[0]["classes"])} {lessons[0]["subject"]}: 여러 반이 함께 듣는 수업은 선택군을 적어 주세요.')
        teachers = [x['key'] for x in lessons]
        rooms = []
        for x in (part[0] for part in g['parts']):          # one room cannot take two subjects of a 선택군: the second goes elsewhere
            if x['room'] in rooms:
                self.warnings.append(f'{label}: {self.room_names[x["room"]]}을(를) 두 과목이 함께 쓸 수 없어, {x["subject"]}은(는) 다른 교실로 봅니다.')
                x['room'] = ''
            elif x['room']:
                rooms.append(x['room'])
        for part in g['parts']:
            for x in part[1:]:
                x['room'] = part[0]['room']
        if len(set(teachers)) < len(teachers):
            self.errors.append(f'{label}: 한 선생님이 같은 선택군의 두 과목을 맡고 있습니다.')
        classes = sorted({c for x in lessons for c in x['classes']}, key=class_key)
        sizes = [g['run']] * (g['hours'] // g['run']) + [1] * (g['hours'] % g['run'])
        sig_of = lambda xs: json.dumps([g['group'], [[x['subject'], x['key'], x['classes']] for x in xs]], ensure_ascii=False)
        taken, day_sig = self.share(g['parts'], sizes, label), sig_of(lessons)
        given = None
        if g['group']:
            for grade in g['grades']:
                if (grade, g['group']) in self.slots:
                    given = self.slots[(grade, g['group'])] if given is None else given & self.slots[(grade, g['group'])]
            if given is not None and len(given) < g['hours']:
                self.errors.append(f'{g["grades"][0]}학년 {label}: 주 {g["hours"]}시간인데 정해 둔 시간은 {len(given)}칸입니다. 조건의 「선택군 시간」을 고쳐 주세요.')
        lunch = self.rules['lunchAfter']
        domains = {}
        for size, mine in zip(sizes, taken):
            who = tuple(sorted({x['key'] for x in mine}))
            if (size, who) in domains:
                continue
            domain = []
            for d in range(self.days):
                for p in range(self.P - size + 1):
                    if size > 1 and p < lunch < p + size:
                        continue
                    at = [d * self.P + p + k for k in range(size)]
                    if given is not None and not given.issuperset(at):
                        continue
                    if all(a in self.open[c] for a in at for c in classes) and not any(a in self.blocked.get(('t', t), ()) for a in at for t in who):
                        domain.append(at[0])
            domains[(size, who)] = domain
            if not domain:
                self.errors.append(f'{label}: 놓을 수 있는 시간이 없습니다. 고정 시간과 비우는 시간을 확인해 주세요.')
        for size, mine in zip(sizes, taken):
            who = tuple(sorted({x['key'] for x in mine}))
            res = [('c', c) for c in classes] + [('t', t) for t in who] + [('r', r) for r in sorted(rooms)]
            self.units.append({'i': len(self.units), 'sig': sig_of(mine), 'daySig': day_sig, 'label': label, 'group': g['group'], 'size': size, 'lessons': mine,
                               'classes': classes, 'teachers': list(who), 'res': res, 'domain': domains[(size, who)],
                               'spread': len(sizes) <= self.days and given is None})

    def _check(self):
        """What can be seen to be impossible before searching."""
        need, used = {}, {}
        for u in self.units:
            at = {a for s in u['domain'] for a in range(s, s + u['size'])}
            for r in u['res']:
                need[r] = need.get(r, 0) + u['size']
                used.setdefault(r, set()).update(at)
        for (kind, k), n in sorted(need.items()):
            if kind == 'c' and n > len(self.open[k]):
                self.errors.append(f'{k}: 수업이 {n}시간인데 놓을 수 있는 시간은 {len(self.open[k])}시간입니다.')
            if kind == 't':
                room = sum(min(self.rules['maxDay'], sum(1 for a in used[(kind, k)] if a // self.P == d)) for d in range(self.days))
                if n > room:
                    self.errors.append(f'{self.teacher_name[k]} 선생님: 수업이 {n}시간인데 하루 최대와 비우는 시간을 지키면 {room}시간까지만 됩니다.')
            if kind == 'r' and n > len(used[(kind, k)]):
                self.warnings.append(f'{self.room_names[k]}: 이 교실을 쓰는 수업이 {n}시간인데 쓸 수 있는 시간은 {len(used[(kind, k)])}시간입니다. '
                                     '일부는 다른 교실에서 한다고 보고 이 교실의 겹침은 확인하지 않습니다.')
                for u in self.units:
                    u['res'] = [r for r in u['res'] if r != (kind, k)]
                    for x in u['lessons']:
                        x['room'] = '' if x['room'] == k else x['room']
        self.errors = list(dict.fromkeys(self.errors))


# ------------------------------------------------------------------ the search
class Search:
    def __init__(self, problem, pins=(), seed=1, run=None):
        self.p, self.P, self.units = problem, problem.P, problem.units
        self.rng, self.run = random.Random(seed), run or dict(IDLE_RUN)
        self.at = {}                                        # (resource, slot) -> unit index
        self.where = [None] * len(self.units)
        self.pinned = set()
        self.pushed = [0] * len(self.units)
        self.mask = {}                                      # (teacher, day) -> bits of periods taught
        self.same = {}                                      # (daySig, day) -> units on that day
        self.by_teacher_day = {}                            # (teacher, day) -> units
        self.cost_of = {}
        for sig, start, size in pins:
            u = next((u for u in self.units if u['sig'] == sig and u['size'] == size and u['i'] not in self.pinned and start in u['domain']), None)
            if u and not self.conflicts(u, start):
                self.place(u, start)
                self.pinned.add(u['i'])

    def place(self, u, start):
        i, d = u['i'], start // self.P
        bits = ((1 << u['size']) - 1) << (start % self.P)
        for r in u['res']:
            for a in range(start, start + u['size']):
                self.at[(r, a)] = i
        for t in u['teachers']:
            self.mask[(t, d)] = self.mask.get((t, d), 0) | bits
            self.by_teacher_day.setdefault((t, d), set()).add(i)
        self.same.setdefault((u['daySig'], d), set()).add(i)
        self.where[i] = start

    def remove(self, u):
        i, start = u['i'], self.where[u['i']]
        d, bits = start // self.P, ((1 << u['size']) - 1) << (start % self.P)
        for r in u['res']:
            for a in range(start, start + u['size']):
                del self.at[(r, a)]
        for t in u['teachers']:
            self.mask[(t, d)] &= ~bits
            self.by_teacher_day[(t, d)].discard(i)
        self.same[(u['daySig'], d)].discard(i)
        self.where[i] = None

    def conflicts(self, u, start):
        """The units that would have to leave for u to take this place; -1 among them means it cannot be had."""
        out = {self.at[(r, a)] for r in u['res'] for a in range(start, start + u['size']) if (r, a) in self.at}
        d = start // self.P
        if u['spread']:
            out |= self.same.get((u['daySig'], d), set())
        out.discard(u['i'])
        for t in u['teachers']:
            here = [j for j in self.by_teacher_day.get((t, d), ()) if j not in out and j != u['i']]
            load = u['size'] + sum(self.units[j]['size'] for j in here)
            for j in sorted((j for j in here if j not in self.pinned), key=lambda j: self.pushed[j]):
                if load <= self.p.rules['maxDay']:
                    break
                out.add(j)
                load -= self.units[j]['size']
            if load > self.p.rules['maxDay']:
                out.add(-1)
        return out

    def day_cost(self, mask):
        """How uncomfortable one teacher's day is: long runs, idle periods, a heavy day."""
        if mask in self.cost_of:
            return self.cost_of[mask]
        n, lunch, run, worst = 0, self.p.rules['lunchAfter'], 0, 0
        for p in range(self.P):
            if p == lunch:
                run = 0
            if mask >> p & 1:
                n, run = n + 1, run + 1
                worst = max(worst, run)
            else:
                run = 0
        gaps = mask.bit_length() - (mask & -mask).bit_length() + 1 - n if mask else 0
        self.cost_of[mask] = 12 * max(0, worst - self.p.rules['maxRun']) + 0.8 * max(0, gaps - 1) + 0.35 * n * n
        return self.cost_of[mask]

    def teacher_cost(self, keys):
        return sum(self.day_cost(self.mask.get(k, 0)) for k in keys)

    def arrange(self, where):
        for u in self.units:
            if self.where[u['i']] is not None:
                self.remove(u)
        for u in self.units:
            if where[u['i']] is not None:
                self.place(u, where[u['i']])

    def fill(self, until, tick):
        """Place every unit, pushing others out when needed. Ends on the fullest arrangement seen."""
        rng, size = self.rng, {}
        for u in self.units:
            for r in u['res']:
                size[r] = size.get(r, 0) + u['size']
        hard = [len(u['domain']) - 2.0 * max(size[r] for r in u['res']) - 6 * (u['size'] - 1) - 3 * len(u['classes']) for u in self.units]
        queue = {u['i'] for u in self.units if self.where[u['i']] is None}
        stuck = set()                                       # units the pinned lessons leave no place at all
        best = (len(queue), list(self.where))
        steps = 0
        while queue:
            steps += 1
            if steps % 40 == 0:
                tick(len(self.units) - len(queue) - len(stuck))
                if time.monotonic() > until or self.run['stop']:
                    break
            sample = rng.sample(sorted(queue), min(len(queue), 12))
            i = min(sample, key=lambda j: hard[j] - 3 * self.pushed[j] + rng.random())
            u = self.units[i]
            choice, low = None, math.inf
            for start in u['domain']:
                out = self.conflicts(u, start)
                if -1 in out or out & self.pinned:
                    continue
                cost = sum(10 * self.units[j]['size'] + 4 * self.pushed[j] for j in out)
                if cost < low:
                    cost += 0.05 * self.teacher_cost([(t, start // self.P) for t in u['teachers']]) + rng.random()
                    if cost < low:
                        choice, low = (start, out), cost
            queue.discard(i)
            if choice is None:
                stuck.add(i)
                continue
            for j in choice[1]:
                self.remove(self.units[j])
                self.pushed[j] += 1
                queue.add(j)
            self.place(u, choice[0])
            if len(queue) + len(stuck) < best[0]:
                best = (len(queue) + len(stuck), list(self.where))
        if sum(w is None for w in self.where) > best[0]:
            self.arrange(best[1])

    def improve(self, until, tick):
        """Moves and one-for-one exchanges that lower the total discomfort; now and then a slightly worse one."""
        rng, heat, steps = self.rng, 3.0, 0
        free = [u for u in self.units if self.where[u['i']] is not None and u['i'] not in self.pinned and len(u['domain']) > 1]
        if not free:
            return
        begin = time.monotonic()
        cost = sum(self.day_cost(m) for m in self.mask.values())
        best = (cost, list(self.where))
        while True:
            steps += 1
            if steps % 100 == 0:
                now = time.monotonic()
                if now > until or self.run['stop']:
                    break
                heat = 3.0 * max(0.01, 1 - (now - begin) / max(0.1, until - begin))
                tick(None)
            u = rng.choice(free)
            old, start = self.where[u['i']], rng.choice(u['domain'])
            if start == old:
                continue
            out = self.conflicts(u, start)
            if len(out) > 1 or -1 in out or out & self.pinned:
                continue
            v = self.units[next(iter(out))] if out else None
            if v and (v['size'] != u['size'] or old not in v['domain']):
                continue
            v_old = self.where[v['i']] if v else None
            keys = {(t, s // self.P) for t in u['teachers'] for s in (old, start)}
            if v:
                keys |= {(t, s // self.P) for t in v['teachers'] for s in (old, v_old)}
            before = self.teacher_cost(keys)
            self.remove(u)
            if v:
                self.remove(v)
            self.place(u, start)
            if v and self.conflicts(v, old):
                self.remove(u)
                self.place(u, old)
                self.place(v, v_old)
                continue
            if v:
                self.place(v, old)
            delta = self.teacher_cost(keys) - before
            if delta <= 0 or rng.random() < math.exp(-delta / heat):
                cost += delta
                if cost < best[0] - 1e-9:
                    best = (cost, list(self.where))
            else:
                self.remove(u)
                if v:
                    self.remove(v)
                self.place(u, old)
                if v:
                    self.place(v, v_old)
        self.arrange(best[1])


def solve(problem, seconds, pins=(), seed=1, tick=lambda n: None, run=None):
    begin = time.monotonic()
    run = dict(IDLE_RUN) if run is None else run
    search = Search(problem, pins, seed, run)
    run['phase'] = '수업 놓는 중'
    search.fill(begin + seconds * 0.75, tick)
    run['phase'] = '더 고르게 다듬는 중'
    search.improve(begin + seconds, tick)
    return search


def result_of(problem, search):
    items, missing = [], []
    for u in problem.units:
        start = search.where[u['i']]
        base = {'id': u['i'], 'sig': u['sig'], 'group': u['group'], 'size': u['size'], 'label': u['label'], 'classes': u['classes'],
                'lessons': [{k: x[k] for k in ('subject', 'teacher', 'teacherId', 'key', 'classes', 'room')} for x in u['lessons']]}
        if start is None:
            missing.append(base)
        else:
            items.append({**base, 'day': start // problem.P, 'period': start % problem.P + 1, 'pin': u['i'] in search.pinned})
    long_runs, gaps, busiest = [], 0, 0
    for (t, d), mask in search.mask.items():
        run = worst = 0
        for p in range(problem.P):
            run = 0 if p == problem.rules['lunchAfter'] else run
            run = run + 1 if mask >> p & 1 else 0
            worst = max(worst, run)
        if worst > problem.rules['maxRun']:
            long_runs.append(f'{problem.teacher_name[t]} {tt.DAY_NAMES[d]}요일 {worst}시간 연속')
        if mask:
            gaps += mask.bit_length() - (mask & -mask).bit_length() + 1 - mask.bit_count()
            busiest = max(busiest, mask.bit_count())
    return {'items': items, 'missing': missing, 'longRuns': sorted(long_runs), 'gaps': gaps, 'busiest': busiest}


def restore(problem, result):
    """The saved result put back on the board, for moves by hand. LookupError when the plan has changed since."""
    search = Search(problem)
    if len(problem.units) != len(result['items']) + len(result['missing']):
        raise LookupError('시수표가 바뀌었습니다. 시간표를 다시 만들어 주세요.')
    for x in result['items']:
        u, start = problem.units[x['id']], x['day'] * problem.P + x['period'] - 1
        if u['sig'] != x['sig'] or u['size'] != x['size'] or start not in u['domain'] or search.conflicts(u, start):
            raise LookupError('시수표나 조건이 바뀌었습니다. 시간표를 다시 만들어 주세요.')
        search.place(u, start)
        if x['pin']:
            search.pinned.add(u['i'])
    if any(problem.units[x['id']]['sig'] != x['sig'] for x in result['missing']):
        raise LookupError('시수표가 바뀌었습니다. 시간표를 다시 만들어 주세요.')
    return search


def taught(u):
    return sorted((x['subject'], x['teacher'], sorted(x['classes'])) for x in u['lessons'])


def try_move(problem, search, u, start):
    """('ok', None) a free place, ('swap', unit) an exchange that works, ('no', reason)."""
    old = search.where[u['i']]
    if start not in u['domain']:
        return 'no', '고정 시간이거나 비우는 시간, 또는 수업이 없는 교시입니다.'
    out = search.conflicts(u, start)
    if not out:
        return 'ok', None
    if -1 in out or len(out) > 1 or out & search.pinned:
        return 'no', '고정한 수업이 있거나 여러 수업과 겹칩니다.'
    v = problem.units[next(iter(out))]
    if taught(v) == taught(u):
        return 'no', '같은 수업이라 바꿔도 시간표가 그대로입니다.'
    if old is None or v['size'] != u['size'] or old not in v['domain']:
        return 'no', f'{v["label"]} 수업과 겹칩니다.'
    v_old = search.where[v['i']]
    search.remove(u)
    search.remove(v)
    search.place(u, start)
    clash = search.conflicts(v, old)
    search.remove(u)
    search.place(u, old)
    search.place(v, v_old)
    return ('no', f'{v["label"]} 수업을 옮길 자리와 겹칩니다.') if clash else ('swap', v)


# ------------------------------------------------------------------ the background run
def _work(store, problem, pins, seconds, seed, by, run):
    def tick(n):
        if n is not None:
            run['placed'] = n
        time.sleep(0.001)                                   # let the web requests through
    try:
        search = solve(problem, seconds, pins, seed, tick, run)
        out = {**result_of(problem, search), 'at': tt.now(), 'by': by}
        with store.connect() as db:
            _save(db, 'result', out)
    except Exception as e:                                  # shown on the screen instead of a run that never ends
        run['error'] = f'시간표를 만드는 중 문제가 생겼습니다({type(e).__name__}). 시수표를 확인하고 다시 시도해 주세요.'
    finally:
        run['running'] = False


def run_state(run, kind=''):
    """What one screen is told: the run of the other kind (시간표 or 선택과목) is not its business."""
    if run['kind'] != kind:
        return {'running': False, 'placed': 0, 'total': 0, 'phase': '', 'error': '', 'left': 0}
    return {**{k: run[k] for k in ('running', 'placed', 'total', 'phase', 'error')},
            'left': max(0, round(run['until'] - time.monotonic())) if run['running'] else 0}


# ------------------------------------------------------------------ requests
def _ready(db, problem, people):
    """What the school already has, for the 준비물 step. The fictional sample staff does not count as a prepared list."""
    row = db.execute("SELECT value FROM settings WHERE key='staffSeeded'").fetchone()
    sample = set(json.loads(row['value']).get('staff', [])) if row else set()
    grades = sorted({class_key(c)[0] for c in problem.open})
    return {'staff': len(people), 'sampleStaff': sum(1 for p in people if p['id'] in sample), 'noSubject': sum(1 for p in people if not p.get('subject')),
            'roomRules': sum(1 for x in problem.s['subjectRooms'] if x['roomId'] in problem.room_names),
            'periods': [{'grade': g, 'days': [tt.periods_for(problem.s, g, d) for d in range(problem.days)]} for g in grades]}


def _overview(db, run):
    plan = {**default_plan(), **_load(db, 'plan', {})}
    problem = Problem(db, plan)
    load, hours = {}, {}
    for u in problem.units:
        for t in u['teachers']:
            load[t] = load.get(t, 0) + u['size']
        for c in u['classes']:
            hours[c] = hours.get(c, 0) + u['size']
    people = tt._staff_list(db)
    return {'plan': plan, 'errors': problem.errors[:40], 'warnings': problem.warnings, 'run': run_state(run), 'result': _load(db, 'result', None),
            'load': sorted(({'name': problem.teacher_name[k], 'hours': n} for k, n in load.items() if problem.teacher_name[k]), key=lambda x: (-x['hours'], x['name'])),
            'classHours': [{'cls': c, 'hours': hours.get(c, 0), 'room': len(problem.open[c])} for c in sorted(problem.open, key=class_key)],
            'days': problem.days, 'periods': problem.P, 'roomNames': problem.room_names,
            'classes': sorted(problem.open, key=class_key), 'teachers': sorted({p['name'] for p in people}),
            'depts': sorted({p.get('dept', '') for p in people} - {''}), 'hasCurrent': tt.version(db, status='current') is not None,
            'hasDraft': tt.version(db, status='draft') is not None, 'curriculum': curriculum.view(db, plan), 'ready': _ready(db, problem, people)}


def get(handler, db, path):
    tier, _, me, manage = tt.roles(handler, db)
    if not tt.can_make(db, me, manage):
        return handler.fail(401 if tier == 'public' else 403, '관리자 또는 시간표 만들기 권한을 받은 선생님만 쓸 수 있습니다.')
    run = run_for(handler.store)
    if path == '/api/maker/data':
        return handler.reply(200, _overview(db, run))
    if path == '/api/maker/run':
        return handler.reply(200, {'run': run_state(run)})
    if path.startswith('/api/maker/curriculum/'):
        return curriculum.get(handler, db, path)
    if path.startswith('/api/maker/elective/'):
        return elective.get(handler, db, path)
    if path == '/api/maker/template.xlsx':
        return handler.devices.send_file(handler, template(_load(db, 'plan', default_plan())), '시간표만들기_시수표.xlsx',
                                         'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    return handler.fail(404, '요청한 기능이 없습니다.')


def mutate(handler, db, path, data):
    auth = tt._authorize(handler, db, making=True)
    if not auth:
        return None
    by, run = auth[1], run_for(handler.store)
    if path == '/api/maker/stop':
        if run['kind'] != 'elective':
            run['stop'] = True
        return handler.reply(200, {'run': run_state(run)})
    if path == '/api/maker/elective/stop':
        return elective.mutate(handler, db, path, data, by)
    if run['running']:
        return handler.fail(409, ('선택과목을 편성하는 중입니다.' if run['kind'] == 'elective' else '시간표를 만드는 중입니다.') + ' 끝나거나 멈춘 뒤에 바꿔 주세요.')
    if path.startswith('/api/maker/elective/'):
        return elective.mutate(handler, db, path, data, by)
    notes = []
    try:
        if path.startswith('/api/maker/curriculum/'):
            notes = curriculum.mutate(db, path, data)
            if notes is None:
                return handler.fail(404, '요청한 기능이 없습니다.')
        elif path == '/api/maker/save':
            _save(db, 'plan', clean_plan(data.get('plan')))
        elif path == '/api/maker/from-current':
            plan = _load(db, 'plan', default_plan())
            rows, fixed, notes = from_current(db, plan['rules']['lunchAfter'])
            _save(db, 'plan', clean_plan({**plan, 'rows': rows, 'fixed': fixed}))
        elif path == '/api/maker/upload':
            try:
                blob = base64.b64decode(str(data.get('file', '')), validate=True)
            except (binascii.Error, ValueError):
                return handler.fail(400, '파일을 읽을 수 없습니다.')
            plan, rows = _load(db, 'plan', default_plan()), read_rows(blob)
            if data.get('merge') is True:
                rows, notes = merge_rows(plan['rows'], rows)
            _save(db, 'plan', clean_plan({**plan, 'rows': rows}))
        elif path == '/api/maker/start':
            return _start(handler, db, by, data)
        elif path in ('/api/maker/options', '/api/maker/move', '/api/maker/pin'):
            return _by_hand(handler, db, path, data)
        elif path == '/api/maker/draft':
            return _to_draft(handler, db, by, tt.roles(handler, db)[3])
        else:
            return handler.fail(404, '요청한 기능이 없습니다.')
        db.commit()
        return handler.reply(200, {**_overview(db, run), 'notes': notes})
    except LookupError as e:
        return handler.fail(409, str(e))
    except ValueError as e:
        return handler.fail(400, str(e))


def _start(handler, db, by, data):
    run = run_for(handler.store)
    seconds = _int(data.get('seconds', 20), *SECONDS, '만드는 시간(초)')
    plan = _load(db, 'plan', default_plan())
    if not plan['rows']:
        raise ValueError('시수표가 비어 있습니다. 먼저 수업을 넣어 주세요.')
    problem = Problem(db, plan)
    if problem.errors:
        raise ValueError('먼저 고쳐 주세요: ' + ' '.join(problem.errors[:3]))
    old = _load(db, 'result', None)
    pins = [(x['sig'], x['day'] * problem.P + x['period'] - 1, x['size']) for x in (old or {}).get('items', []) if x['pin']]
    with RUN_LOCK:
        if run['running']:
            return handler.fail(409, '이미 만드는 중입니다.')
        if sum(r['running'] for r in RUNS.values()) >= MAX_RUNS:
            return handler.fail(409, '지금 다른 시간표를 만들고 있습니다. 잠시 뒤 다시 눌러 주세요.')
        run.update(running=True, kind='', stop=False, placed=0, total=len(problem.units), phase='준비 중', error='', until=time.monotonic() + seconds)
    threading.Thread(target=_work, args=(handler.store, problem, pins, seconds, secrets.randbelow(1 << 30), by, run), daemon=True).start()
    return handler.reply(200, {'run': run_state(run)})


def _by_hand(handler, db, path, data):
    result = _load(db, 'result', None)
    if not result:
        raise LookupError('아직 만든 시간표가 없습니다.')
    problem = Problem(db, _load(db, 'plan', default_plan()))
    search = restore(problem, result)
    uid = data.get('id')
    if type(uid) is not int or not 0 <= uid < len(problem.units):
        raise ValueError('옮길 수업을 골라 주세요.')
    u = problem.units[uid]
    if path == '/api/maker/options':
        out = []
        for d in range(problem.days):
            for p in range(problem.P):
                kind, info = try_move(problem, search, u, d * problem.P + p)
                out.append({'day': d, 'period': p + 1, 'kind': kind, 'text': info if kind == 'no' else info['label'] if info else ''})
        return handler.reply(200, {'options': out})
    if path == '/api/maker/pin':
        if search.where[uid] is None or not isinstance(data.get('pin'), bool):
            raise ValueError('놓인 수업만 고정할 수 있습니다.')
        (search.pinned.add if data['pin'] else search.pinned.discard)(uid)
    else:
        start = _int(data.get('day'), 0, problem.days - 1, '요일') * problem.P + _int(data.get('period'), 1, problem.P, '교시') - 1
        if uid in search.pinned:
            return handler.fail(409, '고정한 수업입니다. 고정을 먼저 풀어 주세요.')
        kind, info = try_move(problem, search, u, start)
        if kind == 'no':
            return handler.fail(409, info)
        old = search.where[uid]
        if old is not None:
            search.remove(u)
        if kind == 'swap':
            search.remove(info)
        search.place(u, start)
        if kind == 'swap':
            search.place(info, old)
    new = {**result_of(problem, search), 'at': result['at'], 'by': result['by']}
    _save(db, 'result', new)
    db.commit()
    return handler.reply(200, {'result': new})


SOURCE = '시간표 만들기'


def slots_from(plan, result):
    slots = []
    for x in result['items']:
        for k in range(x['size']):
            for lesson in x['lessons']:
                for c in lesson['classes']:
                    slots.append({'day': x['day'], 'period': x['period'] + k, 'grade': class_key(c)[0], 'cls': c, 'teacher': lesson['teacher'],
                                  'teacherId': lesson['teacherId'], 'subject': lesson['subject'], 'block': x['group'], 'kind': '블록' if x['group'] else '수업'})
    for f in plan['fixed']:
        slots.append({'day': f['day'], 'period': f['period'], 'grade': f['grade'], 'cls': f['cls'], 'teacher': '', 'teacherId': '',
                      'subject': f['subject'], 'block': '', 'kind': f['kind']})
    return slots


def _to_draft(handler, db, by, manage):
    plan, result = _load(db, 'plan', default_plan()), _load(db, 'result', None)
    if not result:
        raise LookupError('아직 만든 시간표가 없습니다.')
    if result['missing']:
        raise ValueError(f'아직 놓지 못한 수업이 {len(result["missing"])}개 있습니다. 조건을 줄이거나 다시 만들어 주세요.')
    waiting = tt.version(db, status='draft')
    if waiting and not manage and waiting['source'] != SOURCE:      # do not throw away what the timetable officer is checking
        raise LookupError('시간표 담당 선생님이 올린 초안을 확인하고 있습니다. 그 초안을 확정하거나 버린 뒤에 보낼 수 있습니다.')
    restore(Problem(db, plan), result)                      # refuses a result that no longer matches the plan
    slots = slots_from(plan, result)
    db.execute('BEGIN IMMEDIATE')
    hours = tt.drop_drafts(db)
    vid = tt._store_version(db, slots, 'draft', '자동으로 만든 시간표', SOURCE, '', ['자동 만들기'], [], by, hours)
    tt._apply_names(db, vid, {})
    tt.log(db, by, '시간표 만들기', f'초안으로 보냄({len(slots)}칸)')
    db.commit()
    return handler.reply(200, {'draft': tt.preview(db, tt.version(db, vid))})
