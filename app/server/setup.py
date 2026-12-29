"""학교 시작하기: the steps from an empty server to a school in use, and how far this school has come.

What can be seen in the data counts as done by itself; the rest the administrator marks. A step may be put off
("나중에"), which only means that the screen no longer asks for it. Fictional sample data never counts.
"""
import ipaddress
import json
import re

KEY = 'setupSteps'
#        step        the feature it belongs to (features.py), or None
STEPS = {'admin': None, 'brand': None, 'features': None, 'map': None, 'staff': 'staff', 'password': 'staff', 'classes': 'staff', 'timetable': 'timetable',
         'calendar': 'staff', 'devices': 'assets', 'grants': 'staff', 'lock': None, 'lan': None, 'notice': None}

timetable = grants = staff = None

# 초안을 만들 때와 같은 규칙(design-kit/engine/spec.js의 NONROOM). 두 화면의 실 수가 같아야 합니다.
NOT_A_ROOM = re.compile(r'(^|[\s·(])(계단실?|엘리베이터|승강기|복도|화장실|현관|통로)(\s*\d+)?\)?$')


def bind(timetable_module, grants_module, staff_module):
    global timetable, grants, staff
    timetable, grants, staff = timetable_module, grants_module, staff_module


def saved(db):
    row = db.execute('SELECT value FROM settings WHERE key=?', (KEY,)).fetchone()
    value = json.loads(row['value']) if row else {}
    return value if isinstance(value, dict) else {}


def _count(db, sql, *args):
    return db.execute(sql, args).fetchone()[0]


def _setting(db, key):
    row = db.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
    return json.loads(row['value']) if row else None


def facts(handler, db):
    """{step: what is there now, in words}. A step with nothing yet is left out."""
    out = {'admin': '관리자 계정이 있습니다.'}
    brand = db.execute('SELECT name, body FROM school_brand WHERE id=1').fetchone()
    if brand and brand['name']:
        out['brand'] = f'{brand["name"]}' + (' · 교표 있음' if brand['body'] else '')
    revision, payload = db.execute('SELECT revision, payload FROM state WHERE id=1').fetchone()
    if revision > max(1, _setting(db, 'mapResetRevision') or 0):     # an emptied map (reset.py) is not a drawn one
        state = json.loads(payload)
        buildings = [b for b in state['structure']['buildings'] if not b.get('deleted')]
        rooms = sum(1 for items in state['interiors'].values() for r in items
                    if r['type'] not in ('stairs', 'corridor', 'door', 'restroom') and not NOT_A_ROOM.search(str(r.get('name', ''))))
        out['map'] = f'건물 {len(buildings)}동' + (f' · 실 {rooms}개' if rooms else '')
    sample = set((_setting(db, 'staffSeeded') or {}).get('staff', []))
    people = sum(1 for r in db.execute('SELECT id FROM staff') if r['id'] not in sample)
    if people:
        out['staff'] = f'교직원 {people}명'
    if _setting(db, 'staffInitial'):
        signed = _count(db, 'SELECT COUNT(*) FROM staff WHERE pw_hash IS NOT NULL')
        out['password'] = '초기 비밀번호를 정했습니다.' + (f' {signed}명이 등록을 마쳤습니다.' if signed else '')
    grades = (_setting(db, 'staffSchool') or {}).get('grades') or []
    if grades and '가상 학교' not in (_setting(db, 'staffSchool') or {}).get('note', '') or handler.trial:
        out['classes'] = f'{len(grades)}개 학년 {sum(len(g["classes"]) for g in grades)}학급'
    row = timetable.version(db, status='current')
    if row and (row['source'] != 'sample' and row['file_name'] != 'sample' or handler.trial):
        out['timetable'] = f'{row["label"]} (기준일 {row["base_date"] or "-"})'
    elif timetable.version(db, status='planned'):
        row = timetable.version(db, status='planned')
        out['timetable'] = f'{row["label"]} ({row["base_date"]}부터 쓰기로 예약)'
    elif timetable.version(db, status='draft'):
        out['timetableDraft'] = '올린 초안이 확정을 기다립니다.'
    events = _count(db, "SELECT COUNT(*) FROM staff_records WHERE kind='event' AND updated_by<>'샘플 자료'")
    if events:
        out['calendar'] = f'일정 {events}개'
    assets, printers = _count(db, 'SELECT COUNT(*) FROM assets'), _count(db, 'SELECT COUNT(*) FROM printers')
    if assets or printers:
        out['devices'] = f'기기 {assets}줄 · 프린터 {printers}대'
    given = [grants.CAPS[c][0] for c in grants.CAPS if grants.rules(db, c)]
    if given:
        out['grants'] = '나눠 준 권한: ' + ', '.join(given)
    if handler.view_lock(db):
        out['lock'] = '조회 비밀번호가 켜져 있습니다.'
    if not ipaddress.ip_address(handler.server_address()).is_loopback:
        out['lan'] = '학교망 공유로 켜져 있습니다.'
    return out


def year(db):
    """{step of 새 학년 준비: what it still needs, or what is already waiting for its day}."""
    out, going, plan, lost = {}, staff.leaving(db), timetable.version(db, status='planned'), grants.empty(db)
    if going:
        out['staff'] = f'{timetable._md(min(going.values()))}부터 {len(going)}명이 휴직·퇴직·전출로 빠지기로 되어 있습니다.' if len(set(going.values())) == 1 else f'{len(going)}명이 적어 둔 날에 휴직·퇴직·전출로 빠집니다.'
    if plan:
        out['timetable'] = f'{plan["label"]}: {timetable._md(plan["base_date"])}부터 쓰기로 예약했습니다.'
    if lost:
        out['grants'] = '맡을 분이 없거나 곧 없어지는 권한이 있습니다: ' + ', '.join(lost)
    return out


def view(handler, db):
    kept, now = saved(db), facts(handler, db)
    done = {k: bool((kept.get('done') or {}).get(k)) or k in now for k in STEPS}
    return {'steps': list(STEPS), 'features': {k: v for k, v in STEPS.items() if v}, 'done': done, 'auto': {k: k in now for k in STEPS}, 'facts': now, 'year': year(db),
            'later': {k: True for k in (kept.get('later') or {}) if k in STEPS and not done[k]}, 'hidden': bool(kept.get('hidden')), 'port': handler.server_port()}


def save(handler, db, data):
    kept = saved(db)
    if isinstance(data.get('hidden'), bool) and set(data) == {'hidden'}:
        kept['hidden'] = data['hidden']
    elif data.get('step') in STEPS and set(data) in ({'step', 'done'}, {'step', 'later'}):
        field = 'done' if 'done' in data else 'later'
        if not isinstance(data[field], bool):
            return handler.fail(400, '설정 형식이 올바르지 않습니다.')
        marks = kept.setdefault(field, {})
        marks[data['step']] = True
        if not data[field]:
            del marks[data['step']]
    else:
        return handler.fail(400, '설정 형식이 올바르지 않습니다.')
    db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (KEY, json.dumps(kept)))
    db.commit()
    return handler.reply(200, view(handler, db))
