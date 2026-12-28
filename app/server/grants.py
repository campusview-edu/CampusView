"""Who may do what beyond their own work ("권한"): given to 부장교사, a 직위, a 부서, or one person.

A rule names a group, not today's members: it is checked against the staff list every time, so a teacher
who moves to another department gains or loses the right by that change alone. The administrator always
has every right and is the only one who can give them. People chosen for 'timetable' stay in the
timetable settings' `managers`, where earlier versions kept them.
"""
import json

KEY = 'grants'
HEAD = '부장'                        # the word in 직위 that marks a head teacher, as in roster.py
CAPS = {
    'maker': ('시간표 만들기', '시수표와 조건을 넣어 시간표를 짜고 초안으로 보냅니다. 확정은 할 수 없습니다.'),
    'timetable': ('일과 담당(시간표 관리·확정)', '시간표를 만들고 확정합니다. NEIS 시간표 올리기, 교체 승인과 바로 반영, 여러 선생님 하루 비우기, 바뀐 수업 이력, 시간표 설정, 학사일정 알림을 모두 맡습니다.'),
    'faults': ('기기 고장 담당', '고장 신고를 모두 보고, 기사님에게 맡기고, 진행 상태를 적습니다. 새 신고가 들어오면 알림을 받습니다. 기기 대여 목록을 모두 보고 돌려받은 기기를 적습니다.'),
    'minimum': ('최성보 담당', '최소 성취수준 보장지도의 기준과 챙길 날을 정하고, 담당에게 가는 알림을 받습니다. 「사용할 기능」에서 최성보를 켠 학교에서 씁니다.'),
    'cctv': ('CCTV 위치 보기', '지도와 목록에서 CCTV의 위치·방향·상태를 봅니다. 고치는 것은 관리자만 합니다.'),
}
TYPES = {'head': '부장교사', 'position': '직위', 'dept': '부서', 'person': '개인'}
MAX_RULES = 100

staff = timetable = features = None


def bind(staff_module, timetable_module, features_module):
    global staff, timetable, features
    staff, timetable, features = staff_module, timetable_module, features_module


def _saved(db):
    row = db.execute('SELECT value FROM settings WHERE key=?', (KEY,)).fetchone()
    return json.loads(row['value']) if row else {}


def rules(db, cap):
    found = list(_saved(db).get(cap, []))
    if cap == 'timetable':
        found += [{'type': 'person', 'who': x} for x in timetable.settings(db)['managers']]
    return found


def fits(rule, sid, person):
    kind, who = rule['type'], rule['who']
    if kind == 'person':
        return sid == who
    if kind == 'head':
        return HEAD in (person.get('position') or '')
    return (person.get(kind) or '').strip() == who


def allowed(db, cap, me):
    """me: the signed-in teacher's staff row, or None."""
    if me is None:
        return False
    person = json.loads(me['payload'])
    return any(fits(r, me['id'], person) for r in rules(db, cap))


def _people(db):
    return [p for p in staff.staff_public(db) if p.get('active') is not False]


def holders(db, cap):
    given = rules(db, cap)
    return [p for p in _people(db) if any(fits(r, p['id'], p) for r in given)]


def forget(value, sid):
    """staff.release: a 교직원코드 that is deleted or given to someone new takes no right along."""
    return {cap: [r for r in given if (r['type'], r['who']) != ('person', sid)] for cap, given in value.items()}


def empty(db):
    """Rights that nobody has, or will have once those about to leave are gone: the person left, or the 부서 has a new name."""
    going = staff.leaving(db)
    people, names = [p for p in _people(db) if p['id'] not in going], {p['id']: p['name'] for p in staff.staff_public(db)}
    return [f'{CAPS[cap][0]} ({_label(r, names)})' for cap in CAPS for r in rules(db, cap) if not any(fits(r, p['id'], p) for p in people)]


def _label(rule, names):
    if rule['type'] == 'head':
        return '부장교사 모두'
    return f"{TYPES[rule['type']]}: {names.get(rule['who'], rule['who']) if rule['type'] == 'person' else rule['who']}"


def overview(db):
    people = _people(db)
    names = {p['id']: p['name'] for p in staff.staff_public(db)}         # those who left too: a right may still carry their name
    caps = []
    for cap, (name, note) in CAPS.items():
        given = rules(db, cap)
        caps.append({'id': cap, 'name': name, 'note': note,
                     'rules': [{**r, 'label': _label(r, names), 'count': sum(1 for p in people if fits(r, p['id'], p))} for r in given],
                     'people': sorted(p['name'] for p in people if any(fits(r, p['id'], p) for r in given))})
    sample = db.execute("SELECT value FROM settings WHERE key='staffSeeded'").fetchone()
    sample = set(json.loads(sample['value']).get('staff', [])) if sample else set()
    return {'caps': caps, 'cctv': features.load(db)['cctv'], 'realStaff': sum(1 for p in people if p['id'] not in sample),
            'heads': sum(1 for p in people if HEAD in (p.get('position') or '')),
            'depts': sorted({(p.get('dept') or '').strip() for p in people} - {''}),
            'positions': sorted({(p.get('position') or '').strip() for p in people} - {''}),
            'staff': sorted(({'id': p['id'], 'name': p['name'], 'note': ' · '.join(x for x in (p.get('dept'), p.get('position')) if x)} for p in people), key=lambda p: p['name'])}


def get(handler, db):
    if not handler.require_admin(db):
        return None
    return handler.reply(200, overview(db))


def save(handler, db, session, data):
    """{'cap': ..., 'rules': [{'type', 'who'}]} replaces who holds that right."""
    cap, given = data.get('cap'), data.get('rules')
    if cap not in CAPS or not isinstance(given, list) or len(given) > MAX_RULES:
        return handler.fail(400, '권한 설정 형식이 올바르지 않습니다.')
    now = overview(db)
    before = rules(db, cap)
    known = {'head': {''}, 'dept': set(now['depts']), 'position': set(now['positions']), 'person': {p['id'] for p in now['staff']}}
    clean = []
    for r in given:
        if not isinstance(r, dict) or r.get('type') not in TYPES or not isinstance(r.get('who'), str):
            return handler.fail(400, '권한 설정 형식이 올바르지 않습니다.')
        r = {'type': r['type'], 'who': r['who']}
        # a department that is empty for now may stay, but a new rule must name something in the staff list
        if r['who'] not in known[r['type']] and r not in before:
            return handler.fail(400, '교직원 명렬에 없는 부서·직위·선생님입니다. 화면을 새로 열어 다시 골라 주세요.')
        if r not in clean:
            clean.append(r)
    names = {p['id']: p['name'] for p in staff.staff_public(db)}
    if cap == 'timetable':
        s = timetable.settings(db)
        s['managers'] = sorted(r['who'] for r in clean if r['type'] == 'person')
        db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (timetable.KEY, json.dumps(s, ensure_ascii=False)))
    kept = [r for r in clean if cap != 'timetable' or r['type'] != 'person']
    db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (KEY, json.dumps({**_saved(db), cap: kept}, ensure_ascii=False)))
    staff.log_change(db, 'admin:' + session['username'], 'grants', cap, '권한',
                     {CAPS[cap][0]: ', '.join(_label(r, names) for r in before)}, {CAPS[cap][0]: ', '.join(_label(r, names) for r in clean)})
    db.commit()
    return handler.reply(200, overview(db))
