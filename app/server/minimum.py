"""최소 성취수준 보장지도 (최성보): how many lessons a student may miss in each subject, and the dates the work is due.

There is nothing about any student here, not even a number: attendance and marks stay in NEIS.
 * The lessons of the semester are those hours.py counts (timetable, swaps, calendar). Of them the school's share must be
   attended (2/3 unless the school writes another), so the rest is the limit.
 * 공통 과목 are judged by attendance and 성취율, the other 선택 과목 by attendance only (2026학년도 1·2학년, all grades from 2027).
   The rule has changed before, so shares, grades and which subject is 공통 are settings; subject names only give a first guess.
 * The steps of the work (예방지도 …) have dates typed by whoever is in charge; the teachers they concern are told ahead.

Standard library only. Wired into server.py through bind(), turn(), get(), mutate().
"""
import hmac
import json
import re
import secrets
from datetime import date

KEY = 'minimum'
SENT = 'minimumSent'                # which notices went out: ['step|date|days before']
KINDS = {'common': '공통', 'choice': '선택', 'skip': '제외'}
TO = {'common': '공통 과목 선생님', 'teachers': '대상 과목 선생님 모두', 'homeroom': '대상 학년 담임', 'officer': '최성보 담당'}
MAX_STEPS = 12
STEP_ID = re.compile(r'[a-z0-9]{1,12}')
SUBJECT_KEY = re.compile(r'(?:[1-9]|1[0-2])\|[^|\x00-\x1f]{1,40}')
# 공통 과목 as schools write them in a timetable, without spaces and the semester number at the end
COMMON = {'국어', '수학', '영어', '사회', '과학', '한국사', '기본수학', '기본영어', '과학탐구실험', '과탐실', '과탐', '공국', '공수', '공영', '통사', '통과'}
COMMON_ANY_GRADE = re.compile(r'공통(국어|수학|영어)|통합(사회|과학)|한국사|과학탐구실험')
_CTRL = re.compile(r'[\x00-\x1f\x7f]')

tt = staff = hours = reminders = features = grants = None


def bind(timetable_module, staff_module, hours_module, reminders_module, features_module, grants_module):
    global tt, staff, hours, reminders, features, grants
    tt, staff, hours, reminders, features, grants = timetable_module, staff_module, hours_module, reminders_module, features_module, grants_module


def today():
    return hours.today()


# ------------------------------------------------------------------ settings
def default_settings():
    t = today()
    year = t.year if t.month >= 3 else t.year - 1
    step = lambda sid, name, days, to, note: {'id': sid, 'name': name, 'date': '', 'days': days, 'to': to, 'note': note, 'on': True}
    return {'attend': [2, 3], 'score': 40, 'grades': [1, 2] if year <= 2026 else [1, 2, 3], 'kinds': {}, 'steps': [
        step('prevent', '예방지도 시작', [7, 0], ['common', 'homeroom'], '학기 초 진단과 지난 성적을 보고 미리 도울 학생을 살펴 주세요.'),
        step('middle', '학기 중간 점검', [7, 0], ['teachers', 'homeroom'], 'NEIS에서 과목별 결석 시수와 중간 성적을 확인해 주세요.'),
        step('decide', '보충지도 대상 확정', [7, 1], ['teachers', 'officer'], '학기 말 성적과 출석률로 대상을 정해 주세요.'),
        step('finish', '보충지도 마감', [7, 1], ['common', 'officer'], '지도 결과를 정리하고 NEIS에 넣었는지 확인해 주세요.')]}


def _load(db, key, default):
    row = db.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
    try:
        return json.loads(row['value']) if row else default
    except ValueError:
        return default


def settings(db):
    out, saved = default_settings(), _load(db, KEY, {})
    if isinstance(saved, dict):
        out.update({k: v for k, v in saved.items() if k in out})
    return out


def _int(v, lo, hi, what):
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise ValueError(f'{what}은(는) {lo}~{hi} 사이의 숫자로 적어 주세요.')
    return v


def _text(v, limit, what, required=False):
    if not isinstance(v, str):
        raise ValueError(f'{what} 형식이 올바르지 않습니다.')
    v = _CTRL.sub(' ', v).strip()
    if len(v) > limit or required and not v:
        raise ValueError(f'{what}은(는) {limit}자 이내로 적어 주세요.')
    return v


def clean_settings(data, current):
    if not isinstance(data, dict) or set(data) - set(current):
        raise ValueError('최성보 설정 형식이 올바르지 않습니다.')
    out = {**current, **data}
    if not isinstance(out['attend'], list) or len(out['attend']) != 2:
        raise ValueError('출석률 기준이 올바르지 않습니다.')
    part, whole = _int(out['attend'][0], 1, 100, '출석률 기준'), _int(out['attend'][1], 1, 100, '출석률 기준')
    if part > whole:
        raise ValueError('출석률 기준은 1보다 클 수 없습니다.')
    _int(out['score'], 0, 100, '성취율 기준')
    if not isinstance(out['grades'], list) or not out['grades']:
        raise ValueError('대상 학년을 하나 이상 고르세요.')
    out['grades'] = sorted({_int(g, 1, 12, '대상 학년') for g in out['grades']})
    if not isinstance(out['kinds'], dict) or len(out['kinds']) > 600 or \
            any(not SUBJECT_KEY.fullmatch(k) or v not in KINDS for k, v in out['kinds'].items()):
        raise ValueError('과목 구분이 올바르지 않습니다.')
    if not isinstance(out['steps'], list) or len(out['steps']) > MAX_STEPS:
        raise ValueError(f'일정은 {MAX_STEPS}개까지 둘 수 있습니다.')
    steps, ids = [], set()
    for x in out['steps']:
        if not isinstance(x, dict):
            raise ValueError('일정 형식이 올바르지 않습니다.')
        sid = x.get('id') or secrets.token_hex(4)
        if not isinstance(sid, str) or not STEP_ID.fullmatch(sid) or sid in ids:
            raise ValueError('일정 번호가 올바르지 않습니다.')
        ids.add(sid)
        name, day = _text(x.get('name'), 30, '일정 이름', True), x.get('date', '')
        if day != '':
            try:
                if not isinstance(day, str) or len(day) != 10:
                    raise ValueError
                day = date.fromisoformat(day).isoformat()
            except ValueError:
                raise ValueError(f'「{name}」의 날짜를 골라 주세요.') from None
        days, to = x.get('days'), x.get('to')
        if not isinstance(days, list) or not 1 <= len(days) <= 3 or any(isinstance(d, bool) or not isinstance(d, int) or not 0 <= d <= 60 for d in days):
            raise ValueError(f'「{name}」: 며칠 전에 알릴지 0~60 사이 숫자로 1~3개 적어 주세요.')
        if not isinstance(to, list) or not to or any(not isinstance(t, str) or t not in TO for t in to):
            raise ValueError(f'「{name}」을(를) 받을 분을 하나 이상 고르세요.')
        if not isinstance(x.get('on', True), bool):
            raise ValueError('일정 형식이 올바르지 않습니다.')
        steps.append({'id': sid, 'name': name, 'date': day, 'days': sorted(set(days), reverse=True), 'to': [t for t in TO if t in to],
                      'note': _text(x.get('note', ''), 200, '안내 글'), 'on': x.get('on', True)})
    out['steps'] = steps
    return out


# ------------------------------------------------------------------ subjects and limits
def guess(grade, subject):
    name = re.sub(r'\s+', '', subject)
    if COMMON_ANY_GRADE.search(name):
        return 'common'
    return 'common' if grade == 1 and re.sub(r'[0-9ⅠⅡI]+$', '', name) in COMMON else 'choice'


def kind_of(s, grade, subject):
    return s['kinds'].get(f'{grade}|{subject}') or guess(grade, subject)


def limit(total, attend):
    """Lessons a student may miss and still have attended the share: 48 lessons at 2/3 -> 16, 50 -> 16."""
    return total * (attend[1] - attend[0]) // attend[1]


def taught(db):
    """{(class, subject): teachers' codes} of ordinary lessons, and the names of all such subjects (창체 and 동아리 give no credit)."""
    who, subjects, by_grade, classes = {}, set(), {}, tt.known_classes(db)
    for c in classes:
        by_grade.setdefault(int(c.split('-')[0]), set()).add(c)
    for _, row in tt.line(db):
        for x in tt.slots_of(db, row['id']):
            if x['kind'] not in ('수업', '블록'):
                continue
            subjects.add(x['subject'])
            if row['status'] == 'current' and x['teacherId']:
                for c in [x['cls']] if x['cls'] else by_grade.get(x['grade'], ()) if x['grade'] else classes:         # as hours.py counts them
                    who.setdefault((c, x['subject']), set()).add(x['teacherId'])
    return who, subjects


def report(db, s, uid=''):
    counted = hours.report(db)
    if not counted['ready']:
        return {'ready': False}
    who, subjects = taught(db)
    names = {p['id']: p['name'] for p in staff.staff_public(db)}
    rows, seen = [], {}
    for x in counted['rows']:
        grade = int(x['cls'].split('-')[0])
        if x['subject'] not in subjects:
            continue
        kind = kind_of(s, grade, x['subject'])
        if grade in s['grades']:
            seen[f'{grade}|{x["subject"]}'] = {'grade': grade, 'subject': x['subject'], 'kind': kind, 'auto': f'{grade}|{x["subject"]}' not in s['kinds']}
        if grade not in s['grades'] or kind == 'skip' or not x['total']:
            continue
        people = who.get((x['cls'], x['subject']), set())
        rows.append({'cls': x['cls'], 'subject': x['subject'], 'kind': kind, 'total': x['total'], 'done': x['done'],
                     'limit': limit(x['total'], s['attend']), 'teachers': sorted(names[p] for p in people if p in names), 'mine': uid in people})
    return {'ready': True, 'rows': rows, 'subjects': sorted(seen.values(), key=lambda v: (v['grade'], v['subject'])), 'allGrades': counted['grades'],
            'classes': [c for c in counted['classes'] if int(c.split('-')[0]) in s['grades']], 'warnings': counted['warnings'],
            'from': counted['settings']['from'], 'to': counted['settings']['to']}


# ------------------------------------------------------------------ telling the teachers
def recipients(db, s, to):
    out = set()
    if 'common' in to or 'teachers' in to:
        for (cls, subject), people in taught(db)[0].items():
            grade = int(cls.split('-')[0])
            kind = kind_of(s, grade, subject)
            if grade in s['grades'] and (kind == 'common' or kind == 'choice' and 'teachers' in to):
                out |= people
    active = {p['id']: p for p in staff.staff_public(db) if p.get('active') is not False}
    if 'homeroom' in to:
        rooms = {i: tt.class_of(p.get('homeroom') or '') for i, p in active.items()}
        out |= {i for i, room in rooms.items() if room and int(room[0]) in s['grades']}
    if 'officer' in to:
        out |= {p['id'] for p in grants.holders(db, 'minimum')}
    return out & set(active)


def _due(step, t):
    """The notice that belongs to today: the shortest lead time reached, or None."""
    if not step['on'] or not step['date']:
        return None
    left = (date.fromisoformat(step['date']) - t).days
    reached = [d for d in step['days'] if left <= d]
    return min(reached) if reached and left >= 0 else None


def in_use(db):
    f = features.load(db)
    return f['minimum'] == 'on' and f['timetable'] == 'on'


def turn(db):
    """Asked before every answer (server.py), so it looks at the settings first and nearly always stops there."""
    if not db.execute('SELECT 1 FROM settings WHERE key=?', (KEY,)).fetchone() or reminders.local_now().hour < reminders.DAY_HOUR:
        return
    s, t = settings(db), today()
    due = {f'{x["id"]}|{x["date"]}|{d}': x for x in s['steps'] for d in [_due(x, t)] if d is not None}
    if not set(due) - set(_load(db, SENT, [])) or not in_use(db):
        return
    db.execute('BEGIN IMMEDIATE')
    sent = _load(db, SENT, [])                                  # another request may have been faster
    for key, x in due.items():
        if key in sent:
            continue
        day = date.fromisoformat(x['date'])
        left = (day - t).days
        when = f'{day.month}월 {day.day}일({"월화수목금토일"[day.weekday()]})'
        for uid in sorted(recipients(db, s, x['to'])):
            reminders.notify(db, uid, f'minimum:{x["id"]}', f'최성보 {x["name"]}: {"오늘" if not left else f"{left}일 뒤"}', f'{when}. {x["note"]}'.strip(), x['date'])
    known = {f'{x["id"]}|{x["date"]}|' for x in s['steps']}
    kept = sorted(k for k in set(sent) | set(due) if k[:k.rindex('|') + 1] in known)
    db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (SENT, json.dumps(kept)))
    db.commit()


# ------------------------------------------------------------------ requests
def _access(handler, db):
    tier, _, me, _ = tt.roles(handler, db)
    return tier, me, tier == 'admin' or grants.allowed(db, 'minimum', me)


def view(db, me, manage):
    s, t = settings(db), today()
    out = {**report(db, s, me['id'] if me else ''), 'settings': s, 'canManage': manage, 'today': t.isoformat(), 'audiences': TO, 'kinds': KINDS,
           'saved': bool(db.execute('SELECT 1 FROM settings WHERE key=?', (KEY,)).fetchone())}
    if manage:
        out['counts'] = {x['id']: len(recipients(db, s, x['to'])) for x in s['steps']}
        out['exams'] = [{'title': e['title'], 'start': e['start'], 'end': e.get('end') or e['start']} for e in staff.records(db, 'event')
                        if e.get('category') == '시험' and (e.get('end') or e['start']) >= t.isoformat()][:8]
    return out


def export_xlsx(r, s):
    title = f'과목별 결석 한도 · {r["from"]} ~ {r["to"]} · 출석 {s["attend"][0]}/{s["attend"][1]} 이상'
    widths = [8, 20, 8, 11, 11, 11, 24]
    rows = [[(title, 7)], [(h, 1) for h in ('학급', '과목', '구분', '학기 시수', '한 시수', '결석 한도', '선생님')]]
    rows += [[(str(v), 2) for v in (x['cls'], x['subject'], KINDS[x['kind']], x['total'], x['done'], x['limit'], ', '.join(x['teachers']))] for x in r['rows']]
    return tt.write_xlsx([{'name': '결석 한도', 'rows': rows, 'widths': widths, 'heights': {0: tt._title_height(title, widths)}, 'freeze': (2, 2),
                           'merges': [f'A1:{tt._col(len(widths) - 1)}1'], 'page': {'fit': True, 'portrait': True, 'titles': 2}}])


def get(handler, db, path):
    tier, me, manage = _access(handler, db)
    if tier == 'public':
        return handler.fail(401, '교직원 로그인 후 볼 수 있습니다.')
    if path == '/api/minimum/data':
        return handler.reply(200, view(db, me, manage))
    if path == '/api/minimum/export.xlsx':
        s = settings(db)
        r = report(db, s)
        if not r['ready']:
            return handler.fail(404, '확정된 시간표가 없어 시수를 셀 수 없습니다.')
        return handler.devices.send_file(handler, export_xlsx(r, s), f'최성보_결석한도_{today().isoformat()}.xlsx',
                                         'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    return handler.fail(404, '요청한 기능이 없습니다.')


def mutate(handler, db, path, data):
    tier, me, manage = _access(handler, db)
    if not manage:
        return handler.fail(401 if tier == 'public' else 403, '관리자 또는 최성보 담당 선생님만 바꿀 수 있습니다.')
    expected = handler.session(db)['csrf'] if tier == 'admin' else me['csrf']
    if not hmac.compare_digest(handler.headers.get('X-CSRF-Token', ''), expected):
        return handler.fail(403, '요청 인증을 확인할 수 없습니다. 다시 로그인하세요.')
    if path != '/api/minimum/settings':
        return handler.fail(404, '요청한 기능이 없습니다.')
    try:
        new = clean_settings(data.get('settings'), settings(db))
    except ValueError as e:
        return handler.fail(400, str(e))
    db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (KEY, json.dumps(new, ensure_ascii=False)))
    by = 'admin' if tier == 'admin' else f'{json.loads(me["payload"])["name"]}({me["id"]})'
    tt.log(db, by, '최성보 설정', f'출석 {new["attend"][0]}/{new["attend"][1]}, 일정 {sum(1 for x in new["steps"] if x["on"] and x["date"])}개')
    db.commit()
    return handler.reply(200, view(db, me, manage))
