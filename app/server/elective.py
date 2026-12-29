"""선택과목 수업군 편성: 학생 수요조사 → 모든 학생이 고른 과목을 다 듣는 과목군 안 → 채택하면 「선택 과목 묶기」에 들어갑니다.

학생은 번호와 고른 과목만 저장합니다. 파일에 이름 열이 있어도 읽지 않고, 저장하거나 기록에 남기지 않습니다.
푸는 것은 elective_solve.py, 다시 확인하는 것은 elective_check.py입니다. 외부 서비스는 쓰지 않습니다.

저장: mk_state의 'elective' 한 줄. {'학년도:학기:학년': {'survey', 'options', 'result', 'adopted'}}.
탐색은 시간표 만들기와 같은 실행 상태를 씁니다(kind='elective'). 그래서 도는 동안에는 편제표·시수표를 바꾸거나 학교를 초기화할 수 없습니다.
"""
import base64
import binascii
import csv
import difflib
import hashlib
import hmac
import io
import json
import random
import re
import secrets
import threading
import time
import unicodedata
import zipfile

tt = None
maker = None
curriculum = None
solve = None
check = None

MAX_FILE = 2 * 1024 * 1024
MAX_UNZIPPED = 10 * 1024 * 1024        # 1500 students fill a few MB
UPLOAD_PATHS = frozenset(('/api/maker/elective/upload',))
UPLOAD_BODY = MAX_FILE * 4 // 3 + 64 * 1024      # the file as base64, or the pasted text, inside JSON
TOO_BIG = '수요조사 파일은 2MB 이하만 올릴 수 있습니다.'
MAX_TEXT = 400000
MAX_STUDENTS = 1500
MAX_ERRORS = 30
SECONDS = (5, 180)
SUGGEST_EACH = 1.5         # seconds for trying one change: a change that helps shows it quickly
NAME_HEADS = ('이름', '성명', '성함', '학생명')
CHOICE = r'(?:선택과목|선택|과목)\d{0,2}'
LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ가나다라마바사아자차카타파하'
XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
TRIAL = '체험 학교에서는 선택과목 편성을 쓸 수 없습니다. 학생 자료를 받지 않습니다.'


def bind(timetable_module, maker_module, curriculum_module, solve_module, check_module):
    global tt, maker, curriculum, solve, check
    tt, maker, curriculum, solve, check = timetable_module, maker_module, curriculum_module, solve_module, check_module


def upload_refusal(handler, db, path):
    """(status, message) when the headers alone show that the upload will not be taken, else None (server.mutate)."""
    tier, _, me, manage = tt.roles(handler, db)
    if not tt.can_make(db, me, manage):
        return 401 if tier == 'public' else 403, '관리자 또는 권한을 받은 선생님만 바꿀 수 있습니다.'
    csrf = handler.session(db)['csrf'] if tier == 'admin' else me['csrf']
    if not hmac.compare_digest(handler.headers.get('X-CSRF-Token', ''), csrf):
        return 403, '요청 인증을 확인할 수 없습니다. 다시 로그인하세요.'
    if int(handler.headers.get('Content-Length') or 0) > UPLOAD_BODY:
        return 413, TOO_BIG
    return None


# ------------------------------------------------------------------ the 묶음 of one grade
def blocks(kept, term, grade):
    """Each 묶음 with as many 과목군 as a student picks, named A~F, then G~I, unless the school has named them."""
    mine = [p for p in curriculum._pools(kept, term) if p['grade'] == grade]
    used, chosen = set(), {}
    for p in mine:
        count = p['pick'] or len(p['names'])
        saved = kept['pools'].get(p['key'], {}).get('names') or []
        if len(saved) == count and len(set(saved)) == count and not used & set(saved):
            chosen[p['key']] = saved
            used |= set(saved)
    out = []
    for p in mine:
        count = p['pick'] or len(p['names'])
        names = chosen.get(p['key'])
        if names is None:
            names = [c for c in LETTERS if c not in used][:count]
            used |= set(names)
        label = p['pool'] if sum(q['pool'] == p['pool'] for q in mine) == 1 else f'{p["pool"]}(주 {p["hours"]}시간)'
        out.append({'key': p['key'], 'pool': p['pool'], 'label': label, 'hours': p['hours'], 'pick': count, 'names': names,
                    'decided': bool(p['pick']) or p['key'] in kept['pools'],        # a 편제표 without 「택n」: the school says it
                    'subjects': [s['subject'] for s in p['subjects']]})
    return out


def _usable(pools):
    if not pools:
        raise ValueError('이 학년·학기의 편제표에 고르는 과목이 없습니다. 편제표를 먼저 올려 주세요.')
    for p in pools:
        if not p['decided']:
            raise ValueError(f'묶음 {p["label"]}: 몇 과목을 고르는지 편제표에 없습니다. 아래 「선택 과목 묶기」에서 과목군 수를 맞추고 [저장]을 눌러 주세요.')
        if not 1 <= p['pick'] <= 12 or len(p['names']) != p['pick']:
            raise ValueError(f'묶음 {p["label"]}: 과목군은 12개까지 만들 수 있습니다.')
        if len(p['subjects']) < p['pick']:
            raise ValueError(f'묶음 {p["label"]}: 과목이 {len(p["subjects"])}개인데 {p["pick"]}과목을 고르게 되어 있습니다. 편제표를 확인해 주세요.')


# ------------------------------------------------------------------ the survey
def template(pools, grade):
    heads = ['번호'] + [f'묶음 {p["label"]} 선택{i + 1}' for p in pools for i in range(p['pick'])]
    title = f'{grade}학년 선택과목 수요조사: 한 줄에 학생 한 명. 번호(학번)와 고른 과목 이름을 「고를 과목」 시트와 똑같이 적습니다. 이름은 적지 않아도 됩니다.'
    widths = [12] + [18] * (len(heads) - 1)
    rows = [[(title, 7)], [(c, 1) for c in heads]] + [[('', 2) for _ in heads] for _ in range(3)]
    listed = [[('묶음', 1), ('고르는 수', 1), ('과목', 1)]]
    listed += [[(p['label'], 2), (str(p['pick']), 2), (s, 2)] for p in pools for s in p['subjects']]
    return tt.write_xlsx([
        {'name': '수요조사', 'rows': rows, 'widths': widths, 'merges': [f'A1:{tt._col(len(heads) - 1)}1'], 'freeze': (2, 1),
         'heights': {0: tt._title_height(title, widths)}},
        {'name': '고를 과목', 'rows': listed, 'widths': [16, 12, 28]}])


def _same(v):
    """How two spellings of one subject are compared: Ⅰ and I, spaces and middle dots do not matter."""
    return re.sub(r'[\s·ㆍ・.]', '', unicodedata.normalize('NFKC', str(v))).casefold()


def _head(rows):
    for h, line in enumerate(rows[:10]):
        cells = [re.sub(r'\s', '', str(v)) for v in line]
        at = next((i for i, v in enumerate(cells) if v in ('번호', '학번', '학생번호')), None)
        if at is not None:
            return h, at, cells
    return None


def read_students(rows, pools):
    """(students, a name column was there). ValueError lists what is wrong, line by line; nothing is kept then."""
    found = _head(rows)
    if not found:
        raise ValueError('「번호」(또는 「학번」) 머리글을 찾지 못했습니다. 수요조사 양식을 받아 채워 주세요.')
    h, at_number, heads = found
    labels = {re.sub(r'\s', '', p['label']): p['key'] for p in pools}
    choices, class_at, names_seen = [], None, False
    for i, head in enumerate(heads):
        if i == at_number:
            continue
        if any(w in head for w in NAME_HEADS):
            names_seen = True                                # never read below
            continue
        # a 묶음 may be called 선택1 or A1: the label is looked up whole, never cut out of the head by its digits
        label = next((v for v in sorted(labels, key=len, reverse=True)
                      if head.startswith('묶음' + v) and re.fullmatch(r'(?:제\d{1,2})?' + CHOICE, head[2 + len(v):])), None)
        if label is not None:
            choices.append((i, labels[label]))
        elif re.fullmatch(r'제?\d{0,2}' + CHOICE, head):
            choices.append((i, None))
        elif head.startswith('묶음') and re.search(CHOICE + '$', head):
            raise ValueError(f'「{head[:30]}」 열의 묶음이 지금 편제표에 없습니다. 수요조사 양식을 새로 받아 주세요.')
        elif head in ('반', '학급'):
            class_at = i
    if not choices:
        raise ValueError('고른 과목을 적은 열(「선택1」처럼)을 찾지 못했습니다. 수요조사 양식을 받아 채워 주세요.')
    known = {}
    for p in pools:
        for s in p['subjects']:
            known.setdefault(_same(s), []).append((p['key'], s))
    students, errors, seen = [], [], {}
    for n, line in enumerate(rows[h + 1:], h + 2):
        cell = lambda i: str(line[i]).strip() if i is not None and i < len(line) else ''
        number, picked = cell(at_number), [(key, cell(i)) for i, key in choices if cell(i)]
        if not number and not picked:
            continue
        if len(students) + len(errors) >= MAX_STUDENTS:
            raise ValueError(f'학생은 한 번에 {MAX_STUDENTS}명까지 올릴 수 있습니다.')
        number = re.sub(r'\s', '', number)
        if class_at is not None and number and '-' not in number and len(number) <= 3:
            number = f'{re.sub(r"[^0-9]", "", cell(class_at))}-{number}'
        # the cell is not repeated in the message: it may hold a name
        if not re.fullmatch(r'\d{1,10}|\d{1,2}-\d{1,2}(?:-\d{1,3})?', number):
            errors.append(f'{n}번째 줄: 번호를 숫자(예: 20105)로 적어 주세요.')
            continue
        if number in seen:
            errors.append(f'{n}번째 줄: 번호 {number}이(가) {seen[number]}번째 줄과 겹칩니다.')
            continue
        seen[number] = n
        picks, wrong = {p['key']: [] for p in pools}, False
        for key, value in picked:
            there = [(k, s) for k, s in known.get(_same(value), []) if key is None or k == key]
            if len(there) != 1:
                wrong = True
                if there:
                    errors.append(f'{n}번째 줄(번호 {number}): 「{there[0][1]}」은(는) 여러 묶음에 있습니다. 양식의 「묶음 … 선택」 열에 적어 주세요.')
                else:
                    near = difflib.get_close_matches(value, [s for p in pools if key in (None, p['key']) for s in p['subjects']], 1, 0.5)
                    errors.append(f'{n}번째 줄(번호 {number}): 「{value[:20]}」 과목이 편제표{"의 이 묶음" if key else ""}에 없습니다.'
                                  + (f' 「{near[0]}」인가요?' if near else ''))
                continue
            picks[there[0][0]].append(there[0][1])
        if wrong:
            continue
        for p in pools:
            mine = picks[p['key']]
            if len(set(mine)) != len(mine):
                errors.append(f'{n}번째 줄(번호 {number}): 묶음 {p["label"]}에 같은 과목을 두 번 적었습니다.')
                wrong = True
            elif len(mine) != p['pick']:
                errors.append(f'{n}번째 줄(번호 {number}): 묶음 {p["label"]}은 {p["pick"]}과목을 골라야 하는데 {len(mine)}과목입니다.')
                wrong = True
        if not wrong:
            students.append({'no': number, 'picks': picks})
    if errors:
        more = f'\n그 밖에 {len(errors) - MAX_ERRORS}건이 더 있습니다.' if len(errors) > MAX_ERRORS else ''
        raise ValueError(f'고칠 곳이 {len(errors)}건 있어 아무것도 저장하지 않았습니다.\n' + '\n'.join(errors[:MAX_ERRORS]) + more)
    if not students:
        raise ValueError('학생이 한 명도 없습니다. 머리글 아래에 학생을 한 줄씩 적어 주세요.')
    return students, names_seen


def _rows_of(data):
    if isinstance(data.get('text'), str):
        text = data['text']
        if not text.strip() or len(text) > MAX_TEXT:
            raise ValueError('붙여 넣은 내용이 없거나 너무 깁니다.')
        lines = [v for v in text.splitlines() if v.strip()]
        head = next((v for v in lines[:10] if '번호' in v or '학번' in v), '')
        try:
            return list(csv.reader(io.StringIO('\n'.join(lines)), delimiter='\t' if '\t' in head else ','))
        except csv.Error:                                   # a quote that is never closed
            raise ValueError('붙여 넣은 표를 읽을 수 없습니다. 따옴표를 지우고 다시 붙여 넣어 주세요.') from None
    try:
        blob = base64.b64decode(str(data.get('file', '')), validate=True)
    except (binascii.Error, ValueError):
        raise ValueError('파일을 읽을 수 없습니다.') from None
    if len(blob) > MAX_FILE:
        raise ValueError(TOO_BIG)
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
                raise ValueError('엑셀 파일 내용이 너무 큽니다.')
    except zipfile.BadZipFile:
        pass                                                # read_workbook says what is wrong
    for sheet in tt.read_workbook(blob):
        if _head(sheet['rows']):
            return sheet['rows']
    raise ValueError('「번호」(또는 「학번」) 머리글이 있는 시트를 찾지 못했습니다. 수요조사 양식을 받아 채워 주세요.')


# ------------------------------------------------------------------ what is kept
def _all(db):
    return maker._load(db, 'elective', {})


def _key(now, grade):
    return f'{now["year"]}:{now["term"]}:{grade}'


def _context(db, grade):
    kept = curriculum._load(db)
    now = curriculum._settings(kept)
    return kept, now, blocks(kept, now['term'], grade)


def _fits(students, pools):
    """The saved survey still says what the 편제표 asks."""
    want = {p['key']: p for p in pools}
    return all(set(s['picks']) == set(want) and all(len(v) == want[k]['pick'] and set(v) <= set(want[k]['subjects']) for k, v in s['picks'].items())
               for s in students)


def _demand(students, pool):
    out = {s: 0 for s in pool['subjects']}
    for one in students:
        for s in one['picks'][pool['key']]:
            out[s] += 1
    return out


def _rooms(students, pools, cap, chosen):
    """분반 수 per subject: what its people fill, unless the officer asked for another number."""
    out = {}
    for p in pools:
        for s, people in _demand(students, p).items():
            asked = chosen.get(p['key'], {}).get(s)
            out.setdefault(p['key'], {})[s] = asked if asked is not None and people else solve.need_rooms(people, cap)
    return out


def teachers_of(plan, pools, grade):
    """{key: {subject: [teachers]}} for the subjects whose every lesson in the 시수표 has one whole teacher, and the rest."""
    known, unknown = {}, []
    rows = [r for r in plan['rows'] if r['group'] and maker.class_key(r['classes'][0])[0] == grade]
    for p in pools:
        for s in p['subjects']:
            mine = [r for r in rows if r['subject'] == s]
            if mine and all(r['teacher'] and r['hours'] == p['hours'] for r in mine):
                known.setdefault(p['key'], {})[s] = sorted({r['teacher'] for r in mine})
            else:
                unknown.append(s)
    return known, unknown


def _mark(pools, students, cap, rooms, teachers):
    text = json.dumps([[(p['key'], p['names'], p['subjects'], p['hours'], p['pick']) for p in pools], students, cap, rooms, teachers],
                      ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()[:24]


def _inputs(db, grade, entry, pools):
    survey = entry.get('survey')
    if not survey or not pools or not _fits(survey['students'], pools):
        return None
    options = entry.get('options', {})
    cap = options.get('cap') or curriculum._settings(curriculum._load(db))['size']
    rooms = _rooms(survey['students'], pools, cap, options.get('rooms', {}))
    auto = _rooms(survey['students'], pools, cap, {})
    # the numbers typed by hand that are not what the program would take itself
    fixed = {k: [{'subject': s, 'rooms': n, 'auto': auto[k][s]} for s, n in v.items() if n != auto[k][s]] for k, v in rooms.items()}
    teachers, unknown = teachers_of(maker._load(db, 'plan', maker.default_plan()), pools, grade)
    return {'students': survey['students'], 'cap': cap, 'rooms': rooms, 'auto': auto, 'fixed': fixed, 'teachers': teachers, 'unknown': unknown,
            'fp': _mark(pools, survey['students'], cap, rooms, teachers)}


# ------------------------------------------------------------------ solving
def _problem(pool, students, rooms, cap, teachers, seed_order=None):
    index = {s: i for i, s in enumerate(pool['subjects'])}
    return solve.Problem(len(pool['names']), pool['subjects'], [rooms[s] for s in pool['subjects']], cap,
                         [[index[s] for s in one['picks'][pool['key']]] for one in students],
                         {index[s]: t for s, t in teachers.items()})


def _natural(no):
    return [int(v) for v in no.split('-')]


def _named(pool, students, found):
    """A layout of the solver -> {'rooms': {subject: [per group]}, 'seats': {번호: [[subject, 반] per group]}}."""
    x, seats = found
    there = {}
    for i, row in enumerate(seats):
        for g, s in enumerate(row):
            there.setdefault((s, g), []).append(i)
    number = [[None] * len(pool['names']) for _ in students]
    for s, row in enumerate(x):
        first = 1
        for g, count in enumerate(row):
            people = sorted(there.get((s, g), []), key=lambda i: _natural(students[i]['no']))
            for n, i in enumerate(people):
                number[i][g] = first + n * count // len(people)
            first += count
    return {'rooms': {name: list(x[s]) for s, name in enumerate(pool['subjects'])},
            'seats': {one['no']: [[pool['subjects'][seats[i][g]], number[i][g]] for g in range(len(pool['names']))] for i, one in enumerate(students)}}


def _checking(pools, cap, teachers):
    return [{'key': p['key'], 'label': f'묶음 {p["label"]}', 'names': p['names'], 'cap': cap, 'teachers': teachers.get(p['key'], {})} for p in pools]


def _stuck(problem, result, seed):
    """Why this 묶음 has too few plans, as far as the search can say."""
    out = {'combos': [], 'left': 0, 'pairs': []}
    names = problem.subjects
    one = [s for s in range(len(names)) if problem.demand[s] and problem.rooms[s] == 1]
    pairs = {}
    for picks, n in problem.types.items():
        for i, a in enumerate(picks):
            for b in picks[i + 1:]:
                if a in one and b in one:
                    pairs[a, b] = pairs.get((a, b), 0) + n
    out['pairs'] = [{'subjects': [names[a], names[b]], 'students': n} for (a, b), n in sorted(pairs.items(), key=lambda x: (-x[1], x[0]))[:6]]
    if not result['found'] and result['best']:
        left = solve.unseated(problem, result['best'][1], random.Random(seed))
        out['left'] = sum(left.values())
        out['combos'] = [{'subjects': [names[s] for s in combo], 'students': n} for combo, n in sorted(left.items(), key=lambda x: (-x[1], x[0]))[:8]]
    return out


def _suggest(pool, students, rooms, cap, teachers, have, stuck, deadline, seed, run):
    """One change at a time, tried for real: what would give more plans than there are now."""
    wanted = {s: c['students'] for c in stuck['combos'] for s in c['subjects']}
    for p in stuck['pairs']:
        for s in p['subjects']:
            wanted[s] = wanted.get(s, 0) + p['students']
    demand = _demand(students, pool)
    subjects = sorted((s for s in pool['subjects'] if demand[s]), key=lambda s: (-wanted.get(s, 0), rooms[s], -demand[s]))
    changes = [('teacher', s, 0) for s in subjects if s in teachers]
    changes += [('rooms', s, rooms[s] + 1) for s in subjects[:6]] + [('cap', '', cap + n) for n in (1, 2, 4) if cap + n <= 60]
    changes += [('rooms', s, rooms[s] + 1) for s in subjects[6:]] + [('cap', '', cap + 8)] * (cap + 8 <= 60)
    out = []
    for n, (kind, subject, value) in enumerate(changes):
        left = deadline - time.monotonic()
        if left <= 0 or run['stop'] or sum(x['count'] >= 2 for x in out) >= 3:
            break
        new_rooms, new_cap, new_teachers = dict(rooms), cap, dict(teachers)
        if kind == 'rooms':
            new_rooms[subject] = value
        elif kind == 'cap':
            new_cap = value
        else:
            del new_teachers[subject]
        problem = _problem(pool, students, new_rooms, new_cap, new_teachers)
        if problem.reasons():
            continue
        search = solve.Search(problem, seed + n, lambda: run['stop'], lambda: time.sleep(0.001))
        search.run(time.monotonic() + min(left, SUGGEST_EACH), want=2, patience=0)
        good = _good(pool, students, new_cap, new_teachers, search.found.values())
        if good > have:
            out.append({'key': pool['key'], 'kind': kind, 'subject': subject, 'value': value, 'count': min(good, 2)})
    return sorted(out, key=lambda x: -x['count'])[:5]


def _good(pool, students, cap, teachers, found):
    """How many of these layouts the separate check accepts."""
    return sum(not check.verify(_checking([pool], cap, {pool['key']: teachers}), _only(students, pool), {pool['key']: _named(pool, students, x)})
               for x in found)


def _only(students, pool):
    return [{'no': s['no'], 'picks': {pool['key']: s['picks'][pool['key']]}} for s in students]


def work(pools, inputs, seconds, seed, run=None):
    """The whole search for one grade. Returns what is saved as the result."""
    run = dict(maker.IDLE_RUN) if run is None else run
    begin = time.monotonic()
    students, cap = inputs['students'], inputs['cap']
    per, found, told = seconds * 0.7 / len(pools), {}, {}
    for n, p in enumerate(pools):
        run['phase'] = f'묶음 {p["label"]} 편성 중'
        teachers = inputs['teachers'].get(p['key'], {})
        problem = _problem(p, students, inputs['rooms'][p['key']], cap, teachers)
        result = solve.solve(problem, per, seed + n, lambda: run['stop'], lambda: time.sleep(0.001))
        plans = solve.pick_plans(result['found'], len(p['names']))
        found[p['key']] = [_named(p, students, x) for x in plans]
        told[p['key']] = {'count': len(plans), 'complete': bool(result['complete']), 'reasons': result['reasons'],
                          'stuck': _stuck(problem, result, seed) if len(plans) < 2 else None}
        # too few plans with numbers typed by hand: would the program's own numbers do better?
        typed = inputs['fixed'].get(p['key'])
        if len(plans) < 2 and typed and not run['stop']:
            run['phase'] = f'묶음 {p["label"]}: 분반 수를 자동으로 두면 어떤지 확인하는 중'
            own = _problem(p, students, inputs['auto'][p['key']], cap, teachers)
            again = solve.solve(own, min(per, 5.0), seed + n, lambda: run['stop'], lambda: time.sleep(0.001))
            told[p['key']].update(fixed=typed, auto=min(2, _good(p, students, cap, teachers, solve.pick_plans(again['found'], len(p['names'])))))
        run['placed'] = n + 1
    # one plan of the grade takes one plan of every 묶음
    total = min(len(v) for v in found.values())
    size = 0 if not total else max(len(v) for v in found.values())
    plans, rejected = [], 0
    for j in range(size):
        plan = {k: v[min(j, len(v) - 1)] for k, v in found.items()}
        if check.verify(_checking(pools, cap, inputs['teachers']), students, plan):
            rejected += 1
        else:
            plans.append(plan)
    suggestions = []
    if len(plans) < 2 and not run['stop']:
        short = sorted((p for p in pools if told[p['key']]['count'] < (1 if not plans else 2)), key=lambda p: told[p['key']]['count'])
        for n, p in enumerate(short):
            run['phase'] = '어디를 바꾸면 풀리는지 알아보는 중'
            left = max(3.0, begin + seconds - time.monotonic())
            suggestions += _suggest(p, students, inputs['rooms'][p['key']], cap, inputs['teachers'].get(p['key'], {}), told[p['key']]['count'],
                                    told[p['key']]['stuck'] or {'combos': [], 'pairs': []}, time.monotonic() + left / (len(short) - n), seed, run)
    empty = [k for k, v in told.items() if not v['count']]
    if len(plans) >= 2:
        status, proven = 'ok', True
    elif plans:
        status, proven = 'one', all(v['complete'] for v in told.values() if v['count'] < 2)
    else:
        status, proven = 'none', any(told[k]['complete'] for k in empty)
    return {'fp': inputs['fp'], 'cap': cap, 'rooms': inputs['rooms'], 'plans': plans, 'pools': told, 'status': status, 'proven': proven,
            'rejected': rejected, 'suggestions': suggestions, 'stopped': bool(run['stop']), 'took': round(time.monotonic() - begin, 1)}


def _work(store, key, pools, inputs, seconds, seed, by, run):
    try:
        result = {**work(pools, inputs, seconds, seed, run), 'at': tt.now(), 'by': by}
        with store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            state = _all(db)
            if key in state:
                state[key]['result'] = result
                maker._save(db, 'elective', state)
            db.commit()
    except Exception as e:                                  # shown on the screen instead of a run that never ends
        print(f'elective: {type(e).__name__}', flush=True)
        run['error'] = f'편성하는 중 문제가 생겼습니다({type(e).__name__}). 다시 시도해 주세요.'
    finally:
        run['running'] = False


# ------------------------------------------------------------------ what the screen shows
def _summary(pools, students, plan):
    """One plan of the grade in numbers and tables."""
    out, sizes, sections, busiest = [], [], 0, 0
    for p in pools:
        made = plan[p['key']]
        count = {}
        for seat in made['seats'].values():
            for subject, number in seat:
                count[subject, number] = count.get((subject, number), 0) + 1
        groups, first = [{'name': n, 'parts': []} for n in p['names']], {s: 1 for s in p['subjects']}
        for g, group in enumerate(groups):
            for s in p['subjects']:
                n = made['rooms'][s][g]
                if n:
                    here = [count.get((s, first[s] + i), 0) for i in range(n)]
                    group['parts'].append({'subject': s, 'sizes': here})
                    first[s] += n
                    sizes += here
                    sections += n
            busiest = max(busiest, sum(len(x['sizes']) for x in group['parts']))
        out.append({'key': p['key'], 'label': p['label'], 'groups': groups})
    return {'pools': out, 'sections': sections, 'largest': max(sizes, default=0), 'smallest': min(sizes, default=0), 'rooms': busiest,
            'checked': len(students)}


def _moved(pools, one, two):
    index = lambda p, m: [m[p['key']]['rooms'][s] for s in p['subjects']]
    return sum(solve.distance(index(p, one), index(p, two), len(p['names'])) for p in pools)


def view(db, grade, run):
    kept, now, pools = _context(db, grade)
    entry = _all(db).get(_key(now, grade), {})
    grades = sorted({p['grade'] for p in curriculum._pools(kept, now['term'])})
    out = {'grade': grade, 'grades': grades, 'year': now['year'], 'term': now['term'], 'pools': pools, 'run': maker.run_state(run, 'elective'),
           'cap': entry.get('options', {}).get('cap') or now['size'], 'survey': None, 'result': None, 'adopted': None, 'oldResult': False}
    survey = entry.get('survey')
    if not survey:
        return out
    inputs = _inputs(db, grade, entry, pools)
    out['survey'] = {'count': len(survey['students']), 'at': survey['at'], 'fits': bool(inputs)}
    if not inputs:
        return out
    out['cap'] = inputs['cap']
    typed = entry.get('options', {}).get('rooms', {})
    out['subjects'] = {p['key']: [{'subject': s, 'people': people, 'rooms': inputs['rooms'][p['key']][s], 'least': solve.need_rooms(people, inputs['cap']),
                                   'asked': typed.get(p['key'], {}).get(s) if people else None}
                                  for s, people in _demand(inputs['students'], p).items()] for p in pools}
    out['teachers'] = {'checked': sorted({s for v in inputs['teachers'].values() for s in v}), 'unchecked': sorted(set(inputs['unknown']))}
    result = entry.get('result')
    if result and result['fp'] == inputs['fp']:
        plans = [_summary(pools, inputs['students'], m) for m in result['plans']]
        for i, m in enumerate(result['plans'][1:], 1):
            plans[i]['moved'] = _moved(pools, result['plans'][0], m)
        out['result'] = {**{k: result[k] for k in ('status', 'proven', 'rejected', 'suggestions', 'stopped', 'took', 'at', 'pools', 'fp')}, 'plans': plans}
    else:
        out['oldResult'] = bool(result)
    adopted = entry.get('adopted')
    if adopted:
        index = next((i for i, m in enumerate((result or {}).get('plans', [])) if result['fp'] == adopted['fp'] and i == adopted['index']), None)
        out['adopted'] = {'at': adopted['at'], 'index': index, 'matches': _matches(kept, pools, adopted, survey['students']),
                          'kept': adopted['kept'], 'teachers': adopted['teachers']}
    return out


def _matches(kept, pools, adopted, students):
    """The pools on the screen and the survey are still what the 배정표 was made for."""
    if adopted['students'] != hashlib.sha256(json.dumps(students, sort_keys=True).encode()).hexdigest() or set(adopted['plan']) != {p['key'] for p in pools}:
        return False
    for p in pools:
        saved = kept['pools'].get(p['key'], {})
        if saved.get('names') != adopted['names'][p['key']]:
            return False
        if any(saved.get('subjects', {}).get(s, {}).get('rooms') != rooms for s, rooms in adopted['plan'][p['key']]['rooms'].items()):
            return False
    return True


# ------------------------------------------------------------------ adopting
def _keep_teachers(pool, made, plan_rows, grade):
    """The order of the groups under which most lessons that already have a teacher stay where they are (curriculum.fill keeps
    a teacher by subject and group). Only the names move; who sits with whom does not change."""
    had = {}
    for r in plan_rows:
        if r['teacher'] and r['group'] and maker.class_key(r['classes'][0])[0] == grade:
            had[r['subject'], r['group']] = had.get((r['subject'], r['group']), 0) + 1
    k = len(pool['names'])
    order = list(range(k))
    score = lambda o: sum(min(made['rooms'][s][o[g]], had.get((s, pool['names'][g]), 0)) for s in pool['subjects'] for g in range(k))
    better = True
    while better:
        better = False
        for a in range(k):
            for b in range(a + 1, k):
                new = order[:]
                new[a], new[b] = new[b], new[a]
                if score(new) > score(order):
                    order, better = new, True
    rooms = {s: [made['rooms'][s][g] for g in order] for s in pool['subjects']}
    # 반 numbers run in group order, so they are given again
    renumber, first = {}, {s: 1 for s in pool['subjects']}
    for new, old in enumerate(order):
        for s in pool['subjects']:
            start = 1 + sum(made['rooms'][s][:old])
            for i in range(made['rooms'][s][old]):
                renumber[s, start + i] = first[s] + i
            first[s] += made['rooms'][s][old]
    seats = {no: [[seat[g][0], renumber[seat[g][0], seat[g][1]]] for g in order] for no, seat in made['seats'].items()}
    return {'rooms': rooms, 'seats': seats}


def adopt(db, grade, index, mark):
    kept, now, pools = _context(db, grade)
    state = _all(db)
    entry = state.get(_key(now, grade), {})
    inputs = _inputs(db, grade, entry, pools)
    result = entry.get('result')
    if not inputs or not result or result['fp'] != inputs['fp'] or mark != inputs['fp']:
        raise LookupError('수요조사나 편제표, 조건이 바뀌었습니다. 안을 다시 만들어 주세요.')
    if type(index) is not int or not 0 <= index < len(result['plans']):
        raise ValueError('채택할 안을 골라 주세요.')
    plan = maker._load(db, 'plan', maker.default_plan())
    made = {p['key']: _keep_teachers(p, result['plans'][index][p['key']], plan['rows'], grade) for p in pools}
    bad = check.verify(_checking(pools, inputs['cap'], inputs['teachers']), inputs['students'], made)
    if bad:
        raise ValueError('검산에서 걸려 채택하지 않았습니다: ' + bad[0])
    for p in pools:
        demand = _demand(inputs['students'], p)
        kept['pools'][p['key']] = {'names': p['names'], 'subjects': {s: {'people': demand[s], 'rooms': made[p['key']]['rooms'][s]} for s in p['subjects']}}
    maker._save(db, 'curriculum', kept)
    # how many of the teachers already written will still stand on the same lesson
    had = [r for r in plan['rows'] if r['teacher'] and r['group'] and maker.class_key(r['classes'][0])[0] == grade]
    opens = {(s, p['names'][g]): n for p in pools for s, rooms in made[p['key']]['rooms'].items() for g, n in enumerate(rooms)}
    seen, stay = {}, 0
    for r in had:
        at = (r['subject'], r['group'])
        seen[at] = seen.get(at, 0) + 1
        stay += seen[at] <= opens.get(at, 0)
    entry['adopted'] = {'fp': inputs['fp'], 'index': index, 'at': tt.now(), 'plan': made, 'names': {p['key']: p['names'] for p in pools},
                        'students': hashlib.sha256(json.dumps(inputs['students'], sort_keys=True).encode()).hexdigest(),
                        'kept': stay, 'teachers': len(had)}
    maker._save(db, 'elective', state)


def assignment_file(pools, made):
    """배정표: every student's subject and 반 in each group, and every 반's list of numbers. Numbers only."""
    names = [(p, g, n) for p in pools for g, n in enumerate(p['names'])]
    numbers = sorted({no for p in pools for no in made[p['key']]['seats']}, key=_natural)
    rows = [[('번호', 1)] + [(f'{n}군', 1) for _, _, n in names]]
    for no in numbers:
        rows.append([(no, 2)] + [('{} {}반'.format(*made[p['key']]['seats'][no][g]), 2) for p, g, _ in names])
    classes = {}
    for no in numbers:
        for p, g, n in names:
            classes.setdefault((n, *made[p['key']]['seats'][no][g]), []).append(no)
    listed = [[('과목군', 1), ('과목', 1), ('반', 1), ('인원', 1), ('학생 번호', 1)]]
    order = {n: i for i, (_, _, n) in enumerate(names)}
    for (n, subject, number), who in sorted(classes.items(), key=lambda x: (order[x[0][0]], x[0][1], x[0][2])):
        listed.append([(n, 2), (subject, 2), (f'{number}반', 2), (str(len(who)), 2), (', '.join(who), 2)])
    return tt.write_xlsx([{'name': '학생별 배정', 'rows': rows, 'widths': [12] + [20] * len(names), 'freeze': (1, 1), 'page': {'fit': True, 'titles': 1}},
                          {'name': '반별 명단', 'rows': listed, 'widths': [10, 22, 8, 8, 110], 'freeze': (1, 0), 'page': {'fit': True, 'titles': 1}}])


# ------------------------------------------------------------------ requests
def _grade(v):
    v = int(v) if isinstance(v, str) and re.fullmatch('[1-6]', v) else v
    return maker._int(v, 1, 6, '학년')


def get(handler, db, path):
    """maker.get has checked who is asking."""
    if handler.trial:
        return handler.fail(403, TRIAL)
    run = maker.run_for(handler.store)
    rest = path[len('/api/maker/elective/'):]
    if rest == 'run':
        return handler.reply(200, {'run': maker.run_state(run, 'elective')})
    m = re.fullmatch(r'(template|assignment)/([1-6])\.xlsx|([1-6])', rest)
    if not m:
        return handler.fail(404, '요청한 기능이 없습니다.')
    grade = int(m[2] or m[3])
    if m[3]:
        return handler.reply(200, view(db, grade, run))
    kept, now, pools = _context(db, grade)
    try:
        if m[1] == 'template':
            _usable(pools)
            return handler.devices.send_file(handler, template(pools, grade), f'{grade}학년_선택과목_수요조사.xlsx', XLSX)
        entry = _all(db).get(_key(now, grade), {})
        adopted = entry.get('adopted')
        if not adopted or not entry.get('survey'):
            raise ValueError('채택한 안이 없습니다.')
        if not _matches(kept, pools, adopted, entry['survey']['students']):
            raise ValueError('채택한 뒤에 편제표, 수요조사 또는 분반 표가 바뀌어 배정표가 맞지 않습니다. 안을 다시 만들어 채택해 주세요.')
        return handler.devices.send_file(handler, assignment_file(pools, adopted['plan']), f'{grade}학년_분반_배정표.xlsx', XLSX)
    except ValueError as e:
        return handler.fail(400, str(e))


def mutate(handler, db, path, data, by):
    """maker.mutate has checked who is asking, and that nothing is being searched (except for stop)."""
    if handler.trial:
        return handler.fail(403, TRIAL)
    run = maker.run_for(handler.store)
    action = path[len('/api/maker/elective/'):]
    try:
        if action == 'stop':
            if run.get('kind') == 'elective':
                run['stop'] = True
            return handler.reply(200, {'run': maker.run_state(run, 'elective')})
        if action not in ('upload', 'start', 'adopt', 'clear'):
            return handler.fail(404, '요청한 기능이 없습니다.')
        grade = _grade(data.get('grade'))
        if action == 'start':
            return _start(handler, db, grade, data, by, run)
        if action == 'upload':
            # the file is opened and read before the database is locked
            read_for = _context(db, grade)[2]
            _usable(read_for)
            students, names = read_students(_rows_of(data), read_for)
        db.execute('BEGIN IMMEDIATE')
        kept, now, pools = _context(db, grade)
        state, key, extra = _all(db), _key(now, grade), {}
        if run['running']:                                  # a search may have started since maker.mutate looked
            raise LookupError('만드는 중입니다. 끝나거나 멈춘 뒤에 바꿔 주세요.')
        if action == 'upload':
            if pools != read_for:
                raise LookupError('읽는 동안 편제표가 바뀌었습니다. 다시 올려 주세요.')
            # a new survey: the plans and the 배정표 of the old one no longer belong to anybody
            state[key] = {'survey': {'at': tt.now(), 'students': students}}
            # numbers of students who have long moved on are not kept: this year and the one before
            state = {k: v for k, v in state.items() if int(k.split(':')[0]) >= now['year'] - 1}
            extra = {'count': len(students), 'namesSkipped': names}
            tt.log(db, by, '선택과목 편성', f'{grade}학년 수요조사 {len(students)}명을 올림')
        elif action == 'clear':
            if state.pop(key, None) is not None:
                tt.log(db, by, '선택과목 편성', f'{grade}학년 수요조사를 지움')
        else:
            adopt(db, grade, data.get('plan'), data.get('fp'))
            tt.log(db, by, '선택과목 편성', f'{grade}학년 {data["plan"] + 1}안을 채택함')
        if action != 'adopt':
            maker._save(db, 'elective', state)
        db.commit()
        return handler.reply(200, {**view(db, grade, run), **extra})
    except LookupError as e:
        db.rollback()
        return handler.fail(409, str(e))
    except ValueError as e:
        db.rollback()
        return handler.fail(400, str(e))


def _start(handler, db, grade, data, by, run):
    seconds = maker._int(data.get('seconds', 30), *SECONDS, '찾는 시간(초)')
    db.execute('BEGIN IMMEDIATE')
    kept, now, pools = _context(db, grade)
    _usable(pools)
    state, key = _all(db), _key(now, grade)
    entry = state.get(key)
    if not entry or not entry.get('survey'):
        raise ValueError('수요조사를 먼저 올려 주세요.')
    if not _fits(entry['survey']['students'], pools):
        raise ValueError('수요조사를 올린 뒤에 편제표가 바뀌었습니다. 양식을 새로 받아 다시 올려 주세요.')
    cap = maker._int(data.get('cap', now['size']), 5, 60, '한 분반 정원')
    asked, rooms = data.get('rooms', {}), {}
    if not isinstance(asked, dict):
        raise ValueError('분반 수 형식이 올바르지 않습니다.')
    for p in pools:
        mine = asked.get(p['key'], {})
        if not isinstance(mine, dict) or set(mine) - set(p['subjects']):
            raise ValueError('분반 수 형식이 올바르지 않습니다.')
        for s, n in mine.items():
            rooms.setdefault(p['key'], {})[s] = maker._int(n, 0, 40, f'{s} 분반 수')
    entry['options'] = {'cap': cap, 'rooms': rooms}
    entry.pop('result', None)
    inputs = _inputs(db, grade, entry, pools)
    with maker.RUN_LOCK:
        if run['running']:
            db.rollback()
            return handler.fail(409, '이미 만드는 중입니다.')
        if sum(r['running'] for r in maker.RUNS.values()) >= maker.MAX_RUNS:
            db.rollback()
            return handler.fail(409, '지금 다른 시간표를 만들고 있습니다. 잠시 뒤 다시 눌러 주세요.')
        run.update(running=True, kind='elective', stop=False, placed=0, total=len(pools), phase='준비 중', error='', until=time.monotonic() + seconds)
    try:
        maker._save(db, 'elective', state)
        db.commit()
        threading.Thread(target=_work, args=(handler.store, key, pools, inputs, seconds, secrets.randbelow(1 << 30), by, run), daemon=True).start()
    except Exception:
        run['running'] = False
        raise
    return handler.reply(200, {'run': maker.run_state(run, 'elective')})
