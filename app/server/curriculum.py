"""편제표: what the school must teach, read from the 교육청 form, and what follows from it for the 시수표.

Reading is by headings, not by cell addresses, because every office of education and every year has its own form:
  - the wide form: 과목 and 1학년·2학년·3학년 with 1학기·2학기 below. A number is a subject everyone takes (학교지정); 'a/4/3'
    ('a군/4학점/택3') is a subject to choose: 묶음 a, 4 hours, choose 3
  - the flat form of this program: 학년, 학기, 구분, 교과, 과목, 주당시수, 선택묶음, 고르는 수. An AI's answer pasted in is the same as text
A 편제표 belongs to one 입학연도, so a school year needs up to three of them; each grade keeps its own.

From there, by rules only: 과목군 (묶음 a, choose 3 -> three groups that run at the same time), how many 분반 each subject
opens and in which group, the lines of the 시수표, a sheet for every 교과 to write its teachers in, the notice that
goes with it, and the comparison of the finished 시수표 with the 편제표. Head-counts only; no student names.
"""
import base64
import binascii
import csv
import io
import re

tt = None
staff = None
maker = None

MAX_ENTRIES = 1500
FLAT = ['학년', '학기', '구분', '교과', '과목', '주당시수', '선택묶음', '고르는 수']
FORM_ERROR = ('편제표에서 「과목」과 「1학년·2학년」 머리글을 찾지 못했습니다. 아래 「편제표를 읽지 못할 때」에서 간단 양식에 옮겨 적거나, '
              'AI에게 옮겨 달라고 한 답을 붙여 넣어 주세요.')
CHOICE = re.compile(r'([A-Za-z가-힣]{1,4}?)군?/(\d{1,2})(?:학점|단위|시간)?/(?:택)?(\d{1,2})(?:과목)?')
PICK = re.compile(r'택(\d{1,2})|(\d{1,2})과목?선택')
TOTALS = re.compile(r'소계|합계|총계|총이수|이수학점|이수단위|과목수|필수')
CREATIVE = re.compile(r'창의적?체험활동|^창체')
LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'


def bind(timetable_module, staff_module, maker_module):
    global tt, staff, maker
    tt, staff, maker = timetable_module, staff_module, maker_module


def tight(v):
    return re.sub(r'\s|\(\)', '', str(v or ''))


# ------------------------------------------------------------------ reading
def _entry(grade, term, kind, area, subject, hours, pool='', pick=0):
    return {'grade': grade, 'term': term, 'kind': kind, 'area': area[:20], 'subject': subject[:40], 'hours': hours, 'pool': pool[:8], 'pick': pick}


def _name(v):
    return re.sub(r'\s+', ' ', str(v or '')).strip().rstrip('*').strip()


def _flat(rows):
    """The flat form, or None when these rows are something else."""
    want = {'grade': ('학년',), 'term': ('학기',), 'kind': ('구분',), 'area': ('교과', '교과군', '교과(군)'), 'subject': ('과목', '과목명'),
            'hours': ('주당시수', '시수', '학점', '운영학점', '단위'), 'pool': ('선택묶음', '묶음', '선택군'), 'pick': ('고르는수', '택수', '선택수')}
    for h, head in enumerate(rows[:10]):
        names = [tight(v) for v in head]
        cols = {k: next((i for i, n in enumerate(names) if n in words), None) for k, words in want.items()}
        if any(cols[k] is None for k in ('grade', 'term', 'subject', 'hours')):
            continue
        out, creative, notes = [], {}, []
        for n, line in enumerate(rows[h + 1:], h + 2):
            cell = {k: str(line[i]).strip() if i is not None and i < len(line) else '' for k, i in cols.items()}
            if not any(cell.values()):
                continue
            number = {k: re.fullmatch(r'\D*(\d{1,3})(?:\.0+)?\D*', cell[k]) for k in ('grade', 'hours', 'pick')}
            terms = [int(t) for t in re.findall(r'[12]', cell['term'])]
            if not number['grade'] or not number['hours'] or not terms or not cell['subject']:
                notes.append(f'{n}번째 줄은 학년·학기·과목·주당시수를 알 수 없어 건너뛰었습니다.')
                continue
            grade, hours = int(number['grade'][1]), int(number['hours'][1])
            chosen = '선택' in cell['kind'] or bool(cell['pool'])
            for term in terms:
                if CREATIVE.search(tight(cell['subject'])):
                    creative[(grade, term)] = hours
                else:
                    out.append(_entry(grade, term, 'choice' if chosen else 'fixed', _name(cell['area']), _name(cell['subject']), hours,
                                      (cell['pool'] or '선택') if chosen else '', int(number['pick'][1]) if chosen and number['pick'] else 0))
        return out, creative, notes
    return None


def _wide(rows):
    """The 교육청 form: subjects down, grades and terms across."""
    for h, head in enumerate(rows[:40]):
        names = [tight(v) for v in head]
        subject = next((i for i, n in enumerate(names) if n in ('과목', '과목명', '교과목', '교과목명')), None)
        if subject is None:
            continue
        grades = [(i, int(m[1])) for i, n in enumerate(names) if i > subject for m in [re.match(r'(?:제)?([1-6])학년', n)] if m]
        if not grades:
            continue
        first, cols = h + 1, {}
        for t in range(h + 1, min(h + 4, len(rows))):
            marks = {i: re.match(r'(?:제)?([12])학기', tight(rows[t][i])) for i, _ in grades}
            if any(marks.values()):
                for i, g in grades:
                    if marks[i]:
                        cols.setdefault((g, int(marks[i][1])), []).append(i)
                first = t + 1
                break
        else:                                               # no 학기 row: two columns a grade are the terms, one is the whole year
            for g in {g for _, g in grades}:
                at = [i for i, x in grades if x == g]
                for term in (1, 2):
                    cols[(g, term)] = [at[term - 1] if len(at) == 2 else at[0]]
        area = next((i for i, n in enumerate(names) if n in ('교과(군)', '교과군', '교과', '교과목군')), None)
        kind = next((i for i, n in enumerate(names) if n in ('구분', '편성구분', '이수구분')), None)
        note = [i for i, n in enumerate(names) if n in ('비고', '선택', '선택과목', '선택방법')]
        return _wide_rows(rows, first, subject, area, kind, note, cols)
    return None


def _wide_rows(rows, first, subject, area, kind, note, cols):
    out, creative, notes, unread, now_kind, now_area = [], {}, [], 0, '', ''
    nameless = 0
    unclear, no_pick, last_pick, block = set(), set(), None, 0
    for line in rows[first:]:
        left = tight(''.join(str(v) for v in line[:subject + 1]))
        values = {at: next((tight(line[i]) for i in where if i < len(line) and tight(line[i])), '') for at, where in cols.items()}
        if CREATIVE.search(left):
            for at, v in values.items():
                if re.fullmatch(r'\d{1,3}', v):
                    creative[at] = int(v)
            continue
        if TOTALS.search(left):
            continue
        if kind is not None and tight(line[kind]):
            now_kind = tight(line[kind])
        if area is not None and tight(line[area]):
            now_area = tight(line[area])
        name = _name(line[subject])
        if tight(name) in ('과목', '과목명', '교과목', '교과목명'):      # the heading again, from a cell merged downwards
            continue
        if not name:
            last_pick = None
            nameless += any(re.fullmatch(r'[1-9]\d?', v) or CHOICE.fullmatch(v) for v in values.values())
            continue
        told = next((m for i in note + ([kind] if kind is not None else []) if i < len(line) for m in [PICK.search(tight(line[i]))] if m), None)
        pick = int(told[1] or told[2]) if told else 0
        if (pick, now_kind) != last_pick:
            block, last_pick = block + 1, (pick, now_kind)
        for (grade, term), v in values.items():
            if not v or v == '0' or v == '-':
                continue
            m = CHOICE.fullmatch(v)
            if m:
                out.append(_entry(grade, term, 'choice', now_area, name, int(m[2]), m[1], int(m[3])))
            elif re.fullmatch(r'\d{1,3}(?:\.0+)?', v):
                hours = int(float(v))
                if '선택' in now_kind and '지정' not in now_kind or pick:
                    pool = LETTERS[(block - 1) % 26].lower()
                    out.append(_entry(grade, term, 'choice', now_area, name, hours, pool, pick))
                    if not pick:
                        no_pick.add(name)
                else:
                    out.append(_entry(grade, term, 'fixed', now_area, name, hours))
            else:
                unread += 1
                unclear.add(name)
    if no_pick:
        notes.append(f'선택 과목 {len(no_pick)}개는 몇 과목을 고르는지 적혀 있지 않습니다. 아래 「선택 과목 묶기」에서 과목군 수를 정해 주세요.')
    if nameless:
        notes.append(f'시수는 있는데 과목 이름이 비어 있는 줄이 {nameless}개 있어 읽지 않았습니다. 편제표에 과목 이름을 적어 다시 올려 주세요.')
    if unread:
        notes.append(f'알아보지 못한 칸 {unread}개는 읽지 않았습니다: ' + ', '.join(sorted(unclear)[:8]))
    return out, creative, notes


def _weekly(entries, creative):
    """중학교 편제표 count lessons a term (34, 68, 102). 17 weeks make a term."""
    sizes = [e['hours'] for e in entries]
    if sizes and max(sizes) > 12 and sum(1 for n in sizes if n % 17 == 0) * 2 > len(sizes):
        for e in entries:
            e['hours'] = max(1, round(e['hours'] / 17))
        for k in creative:
            creative[k] = round(creative[k] / 17)
        return ['한 학기 전체 시수로 적힌 편제표라 17주로 나눠 주당 시수로 바꿨습니다.']
    return []


def _finish(found, sheet=''):
    entries, creative, notes = found
    entries = [e for e in entries if e['hours'] > 0]
    notes = _weekly(entries, creative) + notes
    if not entries:
        return None
    if len(entries) > MAX_ENTRIES:
        raise ValueError(f'과목이 너무 많습니다({len(entries)}개). 편제표 한 개만 올려 주세요.')
    bad = next((e for e in entries if not 1 <= e['grade'] <= 6 or e['hours'] > 20 or e['pick'] > 20), None)
    if bad:
        raise ValueError(f'{bad["subject"]}: 학년 {bad["grade"]}, 주당 {bad["hours"]}시간이 맞는지 확인해 주세요.')
    unique = {(e['grade'], e['term'], e['subject'], e['pool']): e for e in entries}
    return {'entries': list(unique.values()), 'creative': creative, 'notes': notes, 'sheet': sheet}


def read_sheets(sheets):
    found = []
    for s in sheets:
        rows = s['rows']
        got = _flat(rows) or _wide(rows)
        done = got and _finish(got, s['name'])
        if done:
            admitted = next((m for line in rows[:6] for v in line for m in [re.search(r'(20\d\d)학년도(?:입학|신입)', tight(v))] if m), None)
            done['admission'] = int(admitted[1]) if admitted else 0
            found.append(done)
    if not found:
        raise ValueError(FORM_ERROR)
    return max(found, key=lambda f: len(f['entries']))


def read_text(text):
    """An answer pasted from an AI chat, or cells copied from Excel."""
    if not isinstance(text, str) or not text.strip() or len(text) > 200000:
        raise ValueError('붙여 넣은 내용이 없거나 너무 깁니다.')
    lines = [v.strip().strip('|') for v in text.splitlines() if v.strip() and not v.strip().startswith('```') and not re.fullmatch(r'[\s|:\-]+', v)]
    start = next((i for i, v in enumerate(lines) if '학년' in v and '학기' in v and '과목' in v), None)
    if start is None:
        raise ValueError('「학년,학기,구분,교과,과목,주당시수,선택묶음,고르는 수」로 시작하는 표를 찾지 못했습니다. AI에게 그 형식으로만 답해 달라고 해 주세요.')
    mark = next((m for m in ('\t', '|', ',') if m in lines[start]), ',')
    rows = [[c.strip() for c in row] for row in csv.reader(io.StringIO('\n'.join(lines[start:])), delimiter=mark)]
    got = _flat(rows)
    out = got and _finish(got)
    if not out:
        raise ValueError('붙여 넣은 표에서 과목을 찾지 못했습니다. 첫 줄이 머리글인지 확인해 주세요.')
    return {**out, 'admission': 0}


# ------------------------------------------------------------------ what is kept
def _load(db):
    return maker._load(db, 'curriculum', {'year': 0, 'term': 0, 'size': 0, 'split': 0, 'grades': {}, 'pools': {}})


def _settings(kept):
    now = tt.now()
    year, month = int(now[:4]), int(now[5:7])
    # from November a school prepares the coming year; January and February still belong to it
    return {'year': kept['year'] or (year + 1 if month >= 11 else year), 'term': kept['term'] or (2 if 7 <= month <= 10 else 1),
            'size': kept['size'] or 28, 'split': kept['split'] or 2}


def _classes(db):
    out = {}
    for c in tt.known_classes(db):
        out.setdefault(maker.class_key(c)[0], []).append(c)
    return {g: sorted(cs, key=maker.class_key) for g, cs in out.items()}


def _pools(kept, term):
    """Every 묶음 of this term with its 과목군 and 분반, filled up with a default where nobody has decided yet."""
    out = []
    for g, item in sorted(kept['grades'].items(), key=lambda x: int(x[0])):
        pools = {}
        for e in item['entries']:
            if e['term'] == term and e['kind'] == 'choice':
                pools.setdefault((e['pool'], e['hours']), []).append(e)
        taken = 0
        for (pool, hours), entries in pools.items():
            pick = max(e['pick'] for e in entries)
            key = f'{g}:{term}:{pool}:{hours}'
            saved = kept['pools'].get(key, {})
            count = pick or 1
            names = saved.get('names') or [(LETTERS[(taken + i) % 26] + ('' if taken + i < 26 else '2')) for i in range(count)]
            taken += len(names)
            subjects = []
            for e in entries:
                was = saved.get('subjects', {}).get(e['subject'], {})
                rooms = (was.get('rooms') or [])[:len(names)]
                subjects.append({'subject': e['subject'], 'area': e['area'], 'people': was.get('people', 0), 'rooms': rooms + [0] * (len(names) - len(rooms))})
            out.append({'key': key, 'grade': int(g), 'pool': pool, 'hours': hours, 'pick': pick, 'names': names, 'subjects': subjects})
    return out


def areas_of(kept):
    return {tight(e['subject']): e['area'] for item in kept['grades'].values() for e in item['entries'] if e['area']}


def view(db, plan):
    kept, classes = _load(db), _classes(db)
    now = _settings(kept)
    grades = []
    for g, item in sorted(kept['grades'].items(), key=lambda x: int(x[0])):
        mine = [e for e in item['entries'] if e['term'] == now['term']]
        fixed = [{'area': e['area'], 'subject': e['subject'], 'hours': e['hours']} for e in mine if e['kind'] == 'fixed']
        pools = {}
        for e in mine:
            if e['kind'] == 'choice':
                pools[(e['pool'], e['hours'])] = max(pools.get((e['pool'], e['hours']), 0), e['pick'])
        chosen = sum(hours * pick for (_, hours), pick in pools.items())
        grades.append({'grade': int(g), 'file': item['file'], 'admission': item['admission'], 'classes': len(classes.get(int(g), [])), 'fixed': fixed,
                       'fixedHours': sum(e['hours'] for e in fixed), 'choiceHours': chosen, 'creative': item['creative'].get(str(now['term']), 0)})
    out = {**now, 'grades': grades, 'pools': _pools(kept, now['term']), 'hasClasses': bool(classes)}
    out['check'] = check(db, kept, plan) if grades and plan['rows'] else None
    return out


# ------------------------------------------------------------------ 과목군과 분반
def split(subjects, count, size):
    """How many 분반 each subject opens and in which of the groups that run at the same time.

    subjects: [(name, people)]. A subject opens as many as its people fill (size a room), and those are spread over the
    groups so that every group has about the same number of seats: a student takes one subject in every group.
    Returns ({name: [분반 per group]}, [people per group]).
    """
    out = {name: [0] * count for name, _ in subjects}
    seats, rooms = [0.0] * count, [0] * count
    parts = []
    for name, people in subjects:
        n = -(-people // size)
        parts += [(people / n, people, name)] * n
    for each, _, name in sorted(parts, key=lambda p: (-p[0], -p[1], p[2])):
        i = min(range(count), key=lambda k: (out[name][k], round(seats[k], 6), rooms[k], k))
        out[name][i] += 1
        seats[i] += each
        rooms[i] += 1
    # the subjects opened once can still change places when that levels the groups
    for _ in range(200):
        hi, lo = max(range(count), key=lambda k: seats[k]), min(range(count), key=lambda k: seats[k])
        gap = seats[hi] - seats[lo]
        best = None
        for name, people in subjects:
            n = sum(out[name])
            if n and out[name][hi] > out[name][lo] and people / n < gap - 1e-6:
                left = abs(gap - 2 * people / n)
                if best is None or left < best[0]:
                    best = (left, name, people / n)
        if not best or best[0] >= gap - 1e-6:
            break
        out[best[1]][hi] -= 1
        out[best[1]][lo] += 1
        seats[hi] -= best[2]
        seats[lo] += best[2]
    return out, [round(s) for s in seats]


def _save_pool(db, kept, data):
    now = _settings(kept)
    pool = next((p for p in _pools(kept, now['term']) if p['key'] == data.get('key')), None)
    names, subjects = data.get('names'), data.get('subjects')
    if not pool:
        raise ValueError('편제표가 바뀌었습니다. 화면을 새로 열어 주세요.')
    if not isinstance(names, list) or not 1 <= len(names) <= 12 or any(not isinstance(n, str) or not maker.GROUP.fullmatch(n) for n in names):
        raise ValueError('과목군 이름은 A, B1, 가, 나2처럼 적어 주세요. 12개까지 둘 수 있습니다.')
    others = {n for p in _pools(kept, now['term']) if p['grade'] == pool['grade'] and p['key'] != pool['key'] and p['key'] in kept['pools'] for n in p['names']}
    twice = [n for n in names if names.count(n) > 1 or n in others]
    if twice:
        raise ValueError(f'{pool["grade"]}학년에 과목군 「{twice[0]}」이(가) 둘 있습니다. 이름을 다르게 적어 주세요.')
    known, clean = {s['subject'] for s in pool['subjects']}, {}
    if not isinstance(subjects, list):
        raise ValueError('과목군 형식이 올바르지 않습니다.')
    for s in subjects:
        if not isinstance(s, dict) or s.get('subject') not in known or not isinstance(s.get('rooms'), list) or len(s['rooms']) != len(names):
            raise ValueError('과목군 형식이 올바르지 않습니다.')
        clean[s['subject']] = {'people': maker._int(s.get('people'), 0, 2000, f'{s["subject"]} 신청 인원'),
                               'rooms': [maker._int(n, 0, 20, f'{s["subject"]} 분반 수') for n in s['rooms']]}
    notes = []
    if data.get('auto') is True:
        people = [(name, v['people']) for name, v in clean.items() if v['people']]
        if not people:
            raise ValueError('과목마다 신청 인원을 먼저 적어 주세요. 그 인원으로 분반 수를 정합니다.')
        rooms, seats = split(people, len(names), now['size'])
        for name, v in clean.items():
            v['rooms'] = rooms.get(name, [0] * len(names))
        notes.append(f'한 분반을 {now["size"]}명까지로 보고 {sum(sum(r) for r in rooms.values())}개 분반으로 나눴습니다. 과목군마다 '
                     + ', '.join(f'{n} {s}명' for n, s in zip(names, seats)) + '이 듣습니다. 학생별 신청 조합까지 맞춘 것은 아니니 겹치는 학생이 없는지 확인해 주세요.')
    kept['pools'][pool['key']] = {'names': names, 'subjects': clean}
    return notes


# ------------------------------------------------------------------ 시수표 뼈대
def fill(db, kept, plan):
    """The lines of the 시수표 the 편제표 asks for. Teachers already written for the same lesson stay."""
    classes, now = _classes(db), _settings(kept)
    if not classes:
        raise ValueError('학년과 학급이 아직 없습니다. 학교 생활 안내의 「학교 정보·교실」에서 학급 수를 먼저 적어 주세요.')
    had = {}
    for r in plan['rows']:
        had.setdefault((tuple(r['classes']), r['subject'], r['group']), []).append(r)
    rows, grades, unopened = [], set(), []

    def add(where, subject, group, hours, count=1):
        old = had.get((tuple(where), subject, group), [])
        if old and sum(r['hours'] for r in old) == hours * count:
            rows.extend(old)
            return
        for i in range(count):
            rows.append({'classes': list(where), 'subject': subject, 'teacher': old[i]['teacher'] if i < len(old) else '', 'hours': hours, 'run': 1, 'group': group})
    pools = {}
    for p in _pools(kept, now['term']):
        pools.setdefault(p['grade'], []).append(p)
    for g, item in kept['grades'].items():
        g = int(g)
        if g not in classes or not any(e['term'] == now['term'] for e in item['entries']):
            continue
        grades.add(g)
        for e in item['entries']:
            if e['term'] == now['term'] and e['kind'] == 'fixed':
                for c in classes[g]:
                    add([c], e['subject'], '', e['hours'])
        for p in pools.get(g, []):
            if not any(sum(s['rooms']) for s in p['subjects']):
                unopened.append(f'{g}학년 묶음 {p["pool"]}')
            for s in p['subjects']:
                for name, n in zip(p['names'], s['rooms']):
                    if n:
                        add(classes[g], s['subject'], name, p['hours'], n)
    if not grades:
        raise ValueError(f'{now["year"]}학년도 {now["term"]}학기 편제표가 없습니다. 학년도와 학기를 확인해 주세요.')
    kept_rows = [r for r in plan['rows'] if maker.class_key(r['classes'][0])[0] not in grades]
    notes = [f'{", ".join(str(g) for g in sorted(grades))}학년 시수표 {len(rows)}줄을 편제표에 맞췄습니다. 교사가 비어 있는 줄은 {sum(1 for r in rows if not r["teacher"])}개입니다.']
    if unopened:
        notes.append('아직 분반을 정하지 않은 선택 과목이 있어 넣지 않았습니다: ' + ', '.join(unopened))
    return sorted(kept_rows + rows, key=maker._row_order), notes


# ------------------------------------------------------------------ 편제표와 시수표 대조
def check(db, kept, plan):
    """What does not agree, and how the hours fall on the teachers of each 교과."""
    now, classes = _settings(kept), _classes(db)
    bad, warn = [], []
    areas = areas_of(kept)
    rows = plan['rows']
    pools = _pools(kept, now['term'])
    for g, item in sorted(kept['grades'].items(), key=lambda x: int(x[0])):
        g = int(g)
        mine = [e for e in item['entries'] if e['term'] == now['term']]
        fixed = {tight(e['subject']): e for e in mine if e['kind'] == 'fixed'}
        chosen = {tight(e['subject']) for e in mine if e['kind'] == 'choice'}
        extra = {}
        for c in classes.get(g, []):
            sums = {}
            for r in rows:
                if c in r['classes'] and not r['group']:
                    sums[tight(r['subject'])] = sums.get(tight(r['subject']), 0) + r['hours']
            for s, e in fixed.items():
                if s not in sums:
                    extra.setdefault((e['subject'], f'편제표는 주 {e["hours"]}시간인데 시수표에 없습니다'), []).append(c)
                elif sums[s] != e['hours']:
                    extra.setdefault((e['subject'], f'편제표는 주 {e["hours"]}시간인데 시수표는 {sums[s]}시간입니다'), []).append(c)
            for r in rows:
                if c in r['classes'] and not r['group'] and tight(r['subject']) not in fixed:
                    extra.setdefault((r['subject'], '선택 과목인데 선택군이 비어 있습니다' if tight(r['subject']) in chosen else '편제표의 이 학기에 없는 과목입니다'), []).append(c)
        for (subject, why), cs in extra.items():
            cs = sorted(set(cs), key=maker.class_key)
            bad.append(f'{g}학년 {subject}: {why}' + ('' if len(cs) == len(classes[g]) else f' ({", ".join(cs[:6])})'))
        groups = {}
        for r in rows:
            if r['group'] and any(maker.class_key(c)[0] == g for c in r['classes']):
                groups.setdefault(r['group'], []).append(r)
                if chosen and tight(r['subject']) not in chosen:
                    bad.append(f'{g}학년 선택군 {r["group"]} {r["subject"]}: 편제표의 이 학기 선택 과목에 없습니다')
        want = sum(p['hours'] * (p['pick'] or len(p['names'])) for p in pools if p['grade'] == g)
        have = sum(max(r['hours'] for r in rs) for rs in groups.values())
        if groups and want != have:
            bad.append(f'{g}학년 선택 과목: 편제표는 주 {want}시간인데 시수표의 선택군을 합치면 {have}시간입니다')
        elif want and not groups:
            warn.append(f'{g}학년 선택 과목 주 {want}시간이 시수표에 아직 없습니다')
    names = {}
    for r in rows:
        if r['group'] and r['teacher']:
            names.setdefault((maker.class_key(r['classes'][0])[0], r['group'], r['subject'], tuple(r['classes'])), []).append(r)
    for (g, group, subject, _), rs in names.items():
        whole = max(r['hours'] for r in rows if r['group'] == group and maker.class_key(r['classes'][0])[0] == g)
        shared = {r['teacher'] for r in rs if r['hours'] < whole}
        if len(shared) > now['split']:
            warn.append(f'{g}학년 선택군 {group} {subject}: {len(shared)}명이 나눠 맡습니다(정한 수 {now["split"]}명)')
    slots = {(x['grade'], x['group']): {tuple(p) for p in x['at']} for x in plan.get('slots', [])}
    teaching = {}
    for r in rows:
        if r['group'] and r['teacher']:
            teaching.setdefault(r['teacher'], {})[(maker.class_key(r['classes'][0])[0], r['group'])] = r['hours']
    for t, mine in sorted(teaching.items()):
        items = sorted(k for k in mine if k in slots)
        for i, a in enumerate(items):
            for b in items[i + 1:]:
                both = slots[a] & slots[b]
                if both and (len(slots[a] | slots[b]) < mine[a] + mine[b] or a[0] == b[0]):
                    bad.append(f'{t} 선생님: {a[0]}학년 {a[1]}와 {b[0]}학년 {b[1]}이(가) {_when(both)}에 겹쳐 함께 맡을 수 없습니다')
    subject_of = {p['name']: p.get('subject', '') for p in tt._staff_list(db)}
    load, area_of = {}, {}
    for r in rows:
        area = areas.get(tight(r['subject'])) or '편제표에 없는 과목'
        a = load.setdefault(area, {'hours': 0, 'empty': 0, 'teachers': {}})
        a['hours'] += r['hours']
        if r['teacher']:
            a['teachers'][r['teacher']] = a['teachers'].get(r['teacher'], 0) + r['hours']
            area_of.setdefault(r['teacher'], set()).add(area)
        else:
            a['empty'] += r['hours']
    whole = {t: sum(a['teachers'].get(t, 0) for a in load.values()) for t in area_of}
    out = []
    for area, a in sorted(load.items(), key=lambda x: -x[1]['hours']):
        # people of this 교과 who have no lesson yet still share its average
        idle = [n for n, s in subject_of.items() if s and n not in whole and (areas.get(tight(s)) == area or tight(s) not in areas and tt._subject_match(s, area))]
        n = len(a['teachers']) + len(idle)
        out.append({'area': area, 'hours': a['hours'], 'empty': a['empty'], 'people': n, 'average': round(a['hours'] / n, 1) if n else 0,
                    'teachers': sorted(({'name': t, 'hours': h, 'all': whole[t]} for t, h in a['teachers'].items()), key=lambda x: (-x['all'], x['name'])), 'idle': sorted(idle)})
    return {'bad': list(dict.fromkeys(bad))[:60], 'warn': list(dict.fromkeys(warn))[:40], 'areas': out}


def _when(at):
    days = {}
    for d, p in sorted(at):
        days.setdefault(d, []).append(str(p))
    return ' '.join(f'{tt.DAY_NAMES[d]}{"·".join(ps)}' for d, ps in days.items())


# ------------------------------------------------------------------ 시수표 작성 안내
def notice(db, kept, plan):
    """What a head of department needs to divide the hours, in words, made from the data that is there."""
    now = _settings(kept)
    out = [f'{now["year"]}학년도 {now["term"]}학기 시수표 작성 안내', '',
           '교과마다 시트가 하나씩 있습니다. 「교사」 칸만 채워 보내 주세요. 학급·과목·시수·선택군은 편제표에 맞춰 두었으니 바꾸지 말아 주세요.', '',
           '1. 같은 선택군은 한꺼번에 진행합니다. 한 선생님이 같은 학년, 같은 선택군의 두 과목을 맡을 수 없습니다.',
           f'2. 선택군의 한 과목은 되도록 한 분이 맡습니다. 나눠 맡을 때는 {now["split"]}명까지로 하고, 줄을 나눠 시수를 적어 주세요(예: 3시간을 2시간과 1시간으로). 두 줄의 합은 원래 시수와 같아야 합니다.',
           f'3. 하루 수업은 {plan["rules"]["maxDay"]}시간을 넘기지 않습니다. 두 학년을 함께 맡으면 선택군 시간이 겹치지 않는지 확인해 주세요.']
    slots = sorted(plan.get('slots', []), key=lambda x: (x['grade'], x['group']))
    if slots:
        out += ['', '선택군 시간'] + [f'  {x["grade"]}학년 {x["group"]}: {_when([tuple(p) for p in x["at"]])}' for x in slots]
        clash = []
        for i, a in enumerate(slots):
            for b in slots[i + 1:]:
                both = {tuple(p) for p in a['at']} & {tuple(p) for p in b['at']}
                if both and a['grade'] != b['grade']:
                    clash.append(f'  {a["grade"]}학년 {a["group"]}와 {b["grade"]}학년 {b["group"]}: {_when(both)}')
        if clash:
            out += ['', '시간이 겹쳐 한 분이 함께 맡을 수 없는 선택군'] + clash
    if plan['fixed']:
        kinds = {}
        for f in plan['fixed']:
            kinds.setdefault((f['subject'], f['cls'] or (f'{f["grade"]}학년' if f['grade'] else '전교')), []).append((f['day'], f['period']))
        out += ['', '수업을 넣지 않는 시간'] + [f'  {who} {name}: {_when(at)}' for (name, who), at in sorted(kinds.items(), key=lambda x: x[0][1])]
    found = check(db, kept, plan)
    if found['areas']:
        out += ['', '교과별 시수'] + [f'  {a["area"]}: 주 {a["hours"]}시간' + (f', {a["people"]}명이면 평균 {a["average"]}시간' if a['people'] else '') for a in found['areas']]
    return '\n'.join(out)


def _sheet_name(area, used):
    base = re.sub(r'[\\/*?:\[\]]', '·', area)[:25] or '기타'
    name, n = base, 2
    while name in used:
        name, n = f'{base} {n}', n + 1
    used.add(name)
    return name


def areas_file(db, kept, plan):
    """One workbook for the departments: the notice, then one sheet for each 교과. Uploading it back fills in the teachers."""
    areas = areas_of(kept)
    parts = {}
    for r in plan['rows']:
        parts.setdefault(areas.get(tight(r['subject'])) or '기타', []).append(r)
    if not parts:
        raise ValueError('시수표가 비어 있습니다. 먼저 [시수표 뼈대 만들기]를 눌러 주세요.')
    used = {'작성 안내'}
    widths = [22, 20, 12, 10, 8, 8]
    # a cell has no line breaks here: one line of the notice is one row
    sheets = [{'name': '작성 안내', 'rows': [[(line, 7 if i == 0 else 0)] for i, line in enumerate(notice(db, kept, plan).split('\n'))], 'widths': [110],
               'page': {'fit': True, 'portrait': True}}]
    for area in sorted(parts, key=lambda a: (a == '기타', a)):
        rows = [[(f'{area} 시수표: 「교사」 칸을 채워 주세요', 7)], [(c, 1) for c in maker.COLUMNS]]
        rows += [[(v, 2) for v in ('·'.join(r['classes']), r['subject'], r['teacher'], str(r['hours']), str(r['run']), r['group'])] for r in parts[area]]
        sheets.append({'name': _sheet_name(area, used), 'rows': rows, 'widths': widths, 'merges': ['A1:F1'], 'freeze': (2, 0), 'page': {'fit': True, 'portrait': True, 'titles': 2}})
    return tt.write_xlsx(sheets)


def flat_file(rows):
    guide = '편제표 간단 양식: 한 줄에 과목 하나. 모두 듣는 과목은 「지정」, 골라 듣는 과목은 「선택」으로 적고 묶음 이름과 고르는 수를 적습니다.'
    widths = [8, 8, 8, 14, 22, 10, 10, 10]
    return tt.write_xlsx([{'name': '편제표', 'rows': [[(guide, 7)], [(c, 1) for c in FLAT]] + [[(str(v), 2) for v in r] for r in rows], 'widths': widths,
                           'heights': {0: tt._title_height(guide, widths)}, 'merges': ['A1:H1'], 'freeze': (2, 0), 'page': {'fit': True, 'portrait': True, 'titles': 2}}])


EXAMPLE = [[1, 1, '지정', '국어', '국어', 4, '', ''], [2, 1, '선택', '과학', '물리학', 4, 'a', 3], [2, 1, '선택', '사회', '세계사', 4, 'a', 3]]


# ------------------------------------------------------------------ requests
def get(handler, db, path):
    kept, plan = _load(db), maker._load(db, 'plan', maker.default_plan())
    kind = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    try:
        if path == '/api/maker/curriculum/template.xlsx':
            return handler.devices.send_file(handler, flat_file(EXAMPLE), '편제표_간단양식.xlsx', kind)
        if path == '/api/maker/curriculum/areas.xlsx':
            return handler.devices.send_file(handler, areas_file(db, kept, plan), '교과별_시수표.xlsx', kind)
        if path == '/api/maker/curriculum/notice':
            return handler.reply(200, {'text': notice(db, kept, plan)})
    except ValueError as e:
        return handler.fail(400, str(e))
    return handler.fail(404, '요청한 기능이 없습니다.')


def mutate(db, path, data):
    """Returns notes for the screen; the caller commits and sends the overview. None: no such request."""
    kept, action = _load(db), path.rsplit('/', 1)[-1]
    notes = []
    if action == 'upload':
        if isinstance(data.get('text'), str):
            found, name = read_text(data['text']), '붙여 넣은 표'
        else:
            try:
                blob = base64.b64decode(str(data.get('file', '')), validate=True)
            except (binascii.Error, ValueError):
                raise ValueError('파일을 읽을 수 없습니다.') from None
            found, name = read_sheets(tt.read_workbook(blob)), str(data.get('fileName') or '편제표')[:80]
        there = sorted({e['grade'] for e in found['entries']})
        want = data.get('grade')
        year = _settings(kept)['year']
        if want is None and found['admission']:
            grade = year - found['admission'] + 1
            if grade in there and len(there) > 1:
                there = [grade]
                notes.append(f'{found["admission"]}학년도 입학생의 편제표라 {year}학년도 {grade}학년에만 넣었습니다. 다른 학년은 그 학년의 편제표를 올려 주세요.')
        elif want is not None:
            want = maker._int(want, 1, 6, '학년')
            if want not in there:
                raise ValueError(f'이 편제표에는 {want}학년 과목이 없습니다.')
            there = [want]
        for g in there:
            kept['grades'][str(g)] = {'file': name, 'admission': found['admission'], 'entries': [e for e in found['entries'] if e['grade'] == g],
                                      'creative': {str(t): n for (gg, t), n in found['creative'].items() if gg == g}}
        notes = [f'{name}에서 {", ".join(str(g) for g in there)}학년 과목 {sum(len(kept["grades"][str(g)]["entries"]) for g in there)}개를 읽었습니다.'] + notes + found['notes']
    elif action == 'settings':
        kept.update(year=maker._int(data.get('year'), 2020, 2100, '학년도'), term=maker._int(data.get('term'), 1, 2, '학기'),
                    size=maker._int(data.get('size'), 5, 60, '분반 인원'), split=maker._int(data.get('split'), 1, 6, '나눠 맡는 인원'))
    elif action == 'pool':
        notes = _save_pool(db, kept, data)
    elif action == 'remove':
        kept['grades'].pop(str(data.get('grade')), None)
    elif action == 'fill':
        plan = maker._load(db, 'plan', maker.default_plan())
        rows, notes = fill(db, kept, plan)
        maker._save(db, 'plan', maker.clean_plan({**plan, 'rows': rows}))
    else:
        return None
    maker._save(db, 'curriculum', kept)
    return notes
