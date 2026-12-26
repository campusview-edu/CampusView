"""학기말 시수·수업일 점검: how many lessons each class really gets this semester, against what it should get.

For every school day between the semester's first and last day the timetable in force on that date is laid out
(the confirmed versions by 기준일, then the approved day-by-day swaps), and the lessons are counted per class and
subject: already held, still to come, and the difference from the target. A target is typed in by the timetable
officer; where none is typed, weekly lessons x 기준 주수 is used and marked as automatic.

Which days count
  off       no school: weekends the school does not use, and calendar events whose category is in offCategories
  nolesson  a school day without ordinary lessons (exams): counted as a 수업일 but not as lessons
  lesson    the ordinary timetable
  as        another weekday's timetable ("수요일에 금요일 수업")
An event meant for some grades ('대상: 2·3학년' in its note, as the NEIS import writes it) counts for those grades
only. Anything the calendar cannot say is settled by a 날짜별 예외, which always wins.

Every number here is worked out again on each read; only the settings are stored. Standard library only.
"""
import json
import re
from datetime import date, timedelta

tt = None
staff = None
swaps = None
TODAY = None          # tests pin the date

KEY = 'hoursCheck'
MAX_DAYS = 250
MAX_TARGETS = 600
MAX_OVERRIDES = 200
CATEGORIES = ('시험', '수능', '모의고사', '방학', '휴업일', '공휴일', '행사', '기타')
KINDS = ('off', 'nolesson', 'lesson', 'as')
CEREMONY = re.compile(r'방학식|개학|종업식|졸업식|입학식')
GRADES_IN_NOTE = re.compile(r'대상:\s*([0-9](?:·[0-9])*)학년')


def bind(timetable_module, staff_module, swaps_module):
    global tt, staff, swaps
    tt, staff, swaps = timetable_module, staff_module, swaps_module


def today():
    return TODAY or date.today()


# ------------------------------------------------------------------ settings
def default_settings():
    t = today()
    if 3 <= t.month <= 7:
        start, end = date(t.year, 3, 1), date(t.year, 7, 31)
    else:
        year = t.year if t.month >= 8 else t.year - 1
        start, end = date(year, 8, 1), date(year, 12, 31)
    return {'from': start.isoformat(), 'to': end.isoformat(), 'weeks': 16, 'schoolDays': 0,
            'offCategories': ['방학', '휴업일', '공휴일'], 'noLessonCategories': ['시험', '수능'], 'targets': {}, 'overrides': []}


def settings(db):
    out = default_settings()
    row = db.execute('SELECT value FROM settings WHERE key=?', (KEY,)).fetchone()
    if row:
        try:
            saved = json.loads(row['value'])
            out.update({k: v for k, v in saved.items() if k in out})
        except (ValueError, AttributeError):
            pass
    return out


def _date(v, what):
    try:
        if not isinstance(v, str) or len(v) != 10:
            raise ValueError
        return date.fromisoformat(v)
    except ValueError:
        raise ValueError(f'{what} 날짜를 골라 주세요.') from None


def _int(v, lo, hi, what):
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise ValueError(f'{what}은(는) {lo}~{hi} 사이의 숫자로 적어 주세요.')
    return v


def clean_settings(data, current):
    if not isinstance(data, dict) or set(data) - set(default_settings()):
        raise ValueError('시수 점검 설정 형식이 올바르지 않습니다.')
    out = {**current, **data}
    start, end = _date(out['from'], '학기 시작'), _date(out['to'], '학기 끝')
    if end < start or (end - start).days > MAX_DAYS:
        raise ValueError(f'학기 끝 날짜는 시작 날짜 뒤, {MAX_DAYS}일 안으로 골라 주세요.')
    _int(out['weeks'], 1, 30, '기준 주수')
    _int(out['schoolDays'], 0, 220, '기준 수업일수')
    for k in ('offCategories', 'noLessonCategories'):
        if not isinstance(out[k], list) or any(c not in CATEGORIES for c in out[k]):
            raise ValueError('일정 분류가 올바르지 않습니다.')
        out[k] = [c for c in CATEGORIES if c in out[k]]
    if set(out['offCategories']) & set(out['noLessonCategories']):
        raise ValueError('한 분류를 「쉬는 날」과 「수업 없는 날」에 함께 넣을 수 없습니다.')
    if not isinstance(out['targets'], dict) or len(out['targets']) > MAX_TARGETS:
        raise ValueError('기준 시수 형식이 올바르지 않습니다.')
    for k, v in out['targets'].items():
        if not isinstance(k, str) or not re.fullmatch(r'(?:[1-9]|1[0-2])\|[^|\x00-\x1f]{1,40}', k):
            raise ValueError('기준 시수의 학년과 과목이 올바르지 않습니다.')
        _int(v, 0, 400, '기준 시수')
    if not isinstance(out['overrides'], list) or len(out['overrides']) > MAX_OVERRIDES:
        raise ValueError(f'날짜별 예외는 {MAX_OVERRIDES}개까지 둘 수 있습니다.')
    clean = []
    for o in out['overrides']:
        if not isinstance(o, dict) or o.get('kind') not in KINDS:
            raise ValueError('날짜별 예외 형식이 올바르지 않습니다.')
        grades = o.get('grades') or []
        if not isinstance(grades, list) or any(isinstance(g, bool) or not isinstance(g, int) or not 1 <= g <= 12 for g in grades):
            raise ValueError('날짜별 예외의 학년이 올바르지 않습니다.')
        note = o.get('note') or ''
        if not isinstance(note, str) or len(note) > 60:
            raise ValueError('날짜별 예외의 메모는 60자 이하로 적어 주세요.')
        item = {'date': _date(o.get('date'), '예외').isoformat(), 'kind': o['kind'], 'grades': sorted(set(grades)), 'note': note.strip()}
        if o['kind'] == 'as':
            item['weekday'] = _int(o.get('weekday'), 0, 5, '바꿀 요일')
        clean.append(item)
    out['overrides'] = sorted(clean, key=lambda o: (o['date'], o['grades']))
    return out


# ------------------------------------------------------------------ which days count
def calendar(db, s, grades, days_per_week):
    """({date: {grade: (kind, weekday)}}, events worth checking by hand, the calendar has holidays)"""
    start, end = date.fromisoformat(s['from']), date.fromisoformat(s['to'])
    events = []
    for e in staff.records(db, 'event'):
        try:
            a = date.fromisoformat(e['start'])
            b = max(a, date.fromisoformat(e.get('end') or e['start']))
        except (KeyError, ValueError):
            continue
        if b < start or a > end:
            continue
        m = GRADES_IN_NOTE.search(e.get('note') or '')
        events.append((a, b, e, [int(g) for g in m.group(1).split('·')] if m else []))
    settled = {o['date'] for o in s['overrides']}
    plan, check = {}, []
    d = start
    while d <= end:
        iso, wd = d.isoformat(), d.weekday()
        row = {g: ('off' if wd >= days_per_week else 'lesson', wd) for g in grades}
        for a, b, e, only in events:
            if not a <= d <= b:
                continue
            cat, ceremony = e.get('category', ''), CEREMONY.search(e.get('title', ''))
            kind = None if ceremony else 'off' if cat in s['offCategories'] else 'nolesson' if cat in s['noLessonCategories'] else None
            if kind:
                for g in only or grades:
                    if g in row and row[g][0] != 'off':
                        row[g] = (kind, wd)
            elif wd < days_per_week and iso not in settled and (ceremony or cat in ('행사', '모의고사', '시험', '수능')):
                check.append({'date': iso, 'title': e.get('title', ''), 'category': cat, 'grades': only})
        for o in s['overrides']:
            if o['date'] == iso:
                for g in o['grades'] or grades:
                    if g in row:
                        row[g] = ('lesson', o['weekday']) if o['kind'] == 'as' else (o['kind'], wd)
        plan[iso] = row
        d += timedelta(days=1)
    return plan, check, any(e.get('category') in ('공휴일', '휴업일') for _, _, e, _ in events)


# ------------------------------------------------------------------ counting
def versions(db):
    """Confirmed timetables by 기준일, the planned one included: [(base date, slots by weekday)], oldest first."""
    out = []
    for r in db.execute("SELECT * FROM tt_versions WHERE status IN ('current','past','planned') "
                        "ORDER BY COALESCE(base_date,''), status='planned', COALESCE(since, confirmed_at), id").fetchall():
        by_day = {}
        for x in tt.slots_of(db, r['id']):
            by_day.setdefault(x['day'], []).append(x)
        out.append((r['base_date'] or '', by_day))
    return out


def class_key(c):
    return tuple(int(v) for v in c.split('-'))


def report(db, s=None):
    s = s or settings(db)
    current = tt.version(db, status='current')
    if not current:
        return {'ready': False, 'settings': s}
    tts = tt.settings(db)
    slots = tt.slots_of(db, current['id'])
    classes = sorted({x['cls'] for x in slots if x['cls']} | set(tt.known_classes(db)), key=class_key)
    by_grade = {}
    for c in classes:
        by_grade.setdefault(class_key(c)[0], []).append(c)
    grades = sorted(by_grade)
    plan, check, has_holidays = calendar(db, s, grades, tts['days'])

    def classes_of(x):
        if x['cls']:
            return (x['cls'],)
        return by_grade.get(x['grade'], ()) if x['grade'] else classes

    approved = swaps.approved_changes(db)
    laid = [(base, by_day, swaps.Plan(by_day, approved)) for base, by_day in versions(db)]
    t = today().isoformat()
    done, left, weekly, teachers = {}, {}, {}, {}
    for iso, row in plan.items():
        if not any(kind == 'lesson' for kind, _ in row.values()):
            continue
        _, by_day, dated = next((v for v in reversed(laid) if v[0] <= iso), laid[0])
        real = date.fromisoformat(iso).weekday()
        seen, taught = set(), set()
        for wd in {wd for kind, wd in row.values() if kind == 'lesson'}:
            for x in dated.day(iso) if wd == real else by_day.get(wd, []):
                for c in classes_of(x):
                    if row.get(class_key(c)[0]) == ('lesson', wd):
                        seen.add((c, x['subject'], x['period']))
                        if x['teacher'] and x['kind'] in ('수업', '블록'):
                            taught.add((x['teacherId'] or x['teacher'], x['teacher'], x['period']))
        tally = done if iso < t else left
        for c, subject, _ in seen:
            tally[(c, subject)] = tally.get((c, subject), 0) + 1
        for key, name, _ in taught:
            entry = teachers.setdefault(key, {'key': key, 'name': name, 'done': 0, 'left': 0})
            entry['done' if iso < t else 'left'] += 1
    for x in slots:
        for c in classes_of(x):
            weekly.setdefault((c, x['subject']), set()).add((x['day'], x['period']))
    # The lessons above already hold the approved covers; this only says how many of them are covers.
    covers = swaps.cover_counts(db, s['from'], s['to'])
    for key, c in covers.items():
        teachers.setdefault(key, {'key': key, 'name': c['name'], 'done': 0, 'left': 0})
    rows = []
    for c, subject in sorted(set(done) | set(left) | set(weekly), key=lambda k: (class_key(k[0]), k[1])):
        n_week, n_done, n_left = len(weekly.get((c, subject), ())), done.get((c, subject), 0), left.get((c, subject), 0)
        typed = s['targets'].get(f'{class_key(c)[0]}|{subject}')
        target = typed if typed is not None else n_week * s['weeks']
        rows.append({'cls': c, 'subject': subject, 'weekly': n_week, 'done': n_done, 'left': n_left, 'total': n_done + n_left,
                     'target': target, 'auto': typed is None, 'diff': n_done + n_left - target})
    days = []
    for g in grades:
        kinds = [(iso, row[g]) for iso, row in plan.items()]
        week = [sum(1 for _, (k, wd) in kinds if k == 'lesson' and wd == w) for w in range(tts['days'])]
        ahead = [sum(1 for iso, (k, wd) in kinds if k == 'lesson' and wd == w and iso >= t) for w in range(tts['days'])]
        total = sum(1 for _, (k, _) in kinds if k != 'off')
        days.append({'grade': g, 'schoolDays': total, 'lessonDays': sum(1 for _, (k, _) in kinds if k == 'lesson'),
                     'noLesson': sum(1 for _, (k, _) in kinds if k == 'nolesson'), 'byWeekday': week,
                     'aheadByWeekday': ahead, 'diff': total - s['schoolDays'] if s['schoolDays'] else None})
    warnings = []
    if not has_holidays:
        warnings.append('이 학기 학사일정에 공휴일·휴업일이 없습니다. 쉬는 날까지 수업일로 세고 있으니 학사일정을 먼저 넣어 주세요.')
    if laid[0][0] > s['from']:
        warnings.append(f'{laid[0][0]} 전에 쓰던 시간표가 남아 있지 않아, 그 전 날짜도 {laid[0][0]} 시간표로 셌습니다.')
    return {'ready': True, 'settings': s, 'today': t, 'classes': classes, 'grades': grades, 'rows': rows, 'days': days,
            'teachers': sorted(({**v, 'total': v['done'] + v['left'], 'covers': covers.get(v['key'], {}).get('count', 0)} for v in teachers.values()), key=lambda v: v['name']),
            'check': check, 'warnings': warnings, 'short': sum(1 for r in rows if r['diff'] < 0), 'weekdays': tts['days']}


def export_xlsx(r):
    title = f'시수 점검 · {r["settings"]["from"]} ~ {r["settings"]["to"]} · {r["today"]} 기준'

    def sheet(name, rows, widths, freeze):      # A4 portrait, one page wide, the two heading rows on every page
        return {'name': name, 'rows': rows, 'widths': widths, 'heights': {0: tt._title_height(title, widths)}, 'freeze': freeze,
                'merges': [f'A1:{tt._col(len(widths) - 1)}1'], 'page': {'fit': True, 'portrait': True, 'titles': 2}}
    body = [[(title, 7)], [(h, 1) for h in ('학급', '과목', '주당', '한 수업', '남은 수업', '합계', '기준', '차이', '기준 정한 방법')]]
    for x in r['rows']:
        low = 3 if x['diff'] < 0 else 2
        body.append([(x['cls'], 2), (x['subject'], 2)] + [(str(x[k]), 2) for k in ('weekly', 'done', 'left', 'total', 'target')]
                    + [(f'{x["diff"]:+d}' if x['diff'] else '0', low), ('주당 시수 × 기준 주수' if x['auto'] else '직접 정함', 2)])
    names = tt.DAY_NAMES[:r['weekdays']]
    days = [[(title, 7)], [(h, 1) for h in ['학년', '수업일수', '수업하는 날', '수업 없는 날'] + [f'{n}요일' for n in names]]]
    for d in r['days']:
        days.append([(str(v), 2) for v in [f'{d["grade"]}학년', d['schoolDays'], d['lessonDays'], d['noLesson'], *d['byWeekday']]])
    people = [[(title, 7)], [(h, 1) for h in ('교사', '한 수업', '남은 수업', '합계', '그중 보강')]]
    people += [[(str(v), 2) for v in (p['name'], p['done'], p['left'], p['total'], p['covers'])] for p in r['teachers']]
    return tt.write_xlsx([sheet('학급별 시수', body, [8, 16, 8, 10, 10, 8, 8, 8, 22], (2, 2)),
                          sheet('수업일', days, [8, 10, 12, 13] + [8] * len(names), (0, 0)),
                          sheet('교사별 시수', people, [12, 10, 10, 8, 10], (0, 0))])


# ------------------------------------------------------------------ requests
def get(handler, db, path):
    tier, _, _, manage = tt.roles(handler, db)
    if tier == 'public':
        return handler.fail(401, '교직원 로그인 후 볼 수 있습니다.')
    if path == '/api/hours/report':
        return handler.reply(200, {**report(db), 'canManage': manage})
    if path == '/api/hours/export.xlsx':
        r = report(db)
        if not r['ready']:
            return handler.fail(404, '확정된 시간표가 없어 시수를 셀 수 없습니다.')
        return handler.devices.send_file(handler, export_xlsx(r), f'시수점검_{r["today"]}.xlsx',
                                         'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    return handler.fail(404, '요청한 기능이 없습니다.')


def mutate(handler, db, path, data):
    auth = tt._authorize(handler, db)
    if not auth:
        return None
    if path != '/api/hours/settings':
        return handler.fail(404, '요청한 기능이 없습니다.')
    try:
        new = clean_settings(data.get('settings'), settings(db))
    except ValueError as e:
        return handler.fail(400, str(e))
    db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (KEY, json.dumps(new, ensure_ascii=False)))
    tt.log(db, auth[1], '시수 점검 설정', f'{new["from"]}~{new["to"]}, 기준 {new["weeks"]}주, 예외 {len(new["overrides"])}일')
    db.commit()
    return handler.reply(200, {**report(db, new), 'canManage': True})
