"""다음 업무분장: next year's table beside this year's, and only what differs between them.

The administrator takes this year's 업무분장 as a file, changes it and gives it back. Each new line is tied to the duties it
comes from (was): by the column 「올해 업무」, by the same name, or by a word both names share, which is only a guess and is
marked as one. So a duty may be cut in two, two may become one, and 인수인계 장 (handover.py) follow to where the work went.

Nothing changes until the day the new holders are told (handover.turn) or until the administrator says so. Until then only
administrators see it. Standard library only, no network.
"""
import base64
import json
import re
import secrets
from datetime import date

KEY = 'dutyNext'
PATIENCE = 200                # days
HEAD = ('업무', '부서', '담당자', '메모', '올해 업무')
_JOIN = re.compile(r'[\s·・,/&+()\[\]「」‧ㆍ-]+|및')
staff = handover = devices = None


def bind(staff_module, handover_module, devices_module):
    global staff, handover, devices
    staff, handover, devices = staff_module, handover_module, devices_module


def _load(db):
    row = db.execute('SELECT value FROM settings WHERE key=?', (KEY,)).fetchone()
    return json.loads(row['value']) if row else None


def _keep(db, plan):
    db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (KEY, json.dumps(plan, ensure_ascii=False)))


def _plain(text):
    return _JOIN.sub('', text).lower()


# Words that stand in many duties and say nothing about which one it is.
COMMON = {'업무', '관리', '운영', '담당', '총괄', '지도', '교육', '학교', '학생', '계획', '지원', '기타', '학년', '1학년', '2학년', '3학년', '4학년', '5학년', '6학년'}


def _words(text):
    return {w.lower() for w in _JOIN.split(text) if len(w) > 1 and w not in COMMON}


def _near(a, b):
    """How much two names share: the letters of the words that stand in both, or in a longer word of the other."""
    one, two = _words(a), _words(b)
    return sum(len(w) for w in one if any(w in x for x in two)) + sum(len(x) for x in two - one if any(x in w for w in one))


# ------------------------------------------------------------------ the file
def form(db):
    people = handover._people(db)
    names = [p['name'] for p in people.values()]
    rows = [list(HEAD)] + [[d['title'], d.get('team', ''), _label(people[d['staffId']], names) if d.get('staffId') in people else '', d.get('note', ''), d['title']] for d in staff.records(db, 'duty')]
    guide = [['다음 업무분장 만드는 법'], ['1. 「업무분장」 시트를 내년에 맞게 고칩니다. 줄을 더하거나 지워도 됩니다.'], ['2. 「올해 업무」는 그 일을 올해 어느 업무에서 하던 것인지 적는 칸입니다. 이 칸을 보고 인수인계 장이 새 담당에게 갑니다.'],
             ['3. 업무 하나를 둘로 나누면 줄을 복사해 업무 이름을 고치고 「올해 업무」는 그대로 둡니다.'], ['4. 둘을 하나로 합치면 「올해 업무」에 두 이름을 ; 으로 이어 적습니다.'],
             ['5. 새로 생긴 업무는 「올해 업무」를 비웁니다. 이름이 같은 선생님은 「이름(부서)」로 적습니다.']]
    return devices.write_xlsx([{'name': '업무분장', 'rows': rows, 'widths': [34, 16, 18, 34, 40]}, {'name': '작성 방법', 'rows': guide, 'widths': [100], 'header': False}])


def _label(p, names):
    return p['name'] + (f'({p["dept"]})' if names.count(p['name']) > 1 and p.get('dept') else '')


def _who(people, text):
    """(교직원코드, '') or ('', the name as written)."""
    m = re.fullmatch(r'(.+?)\s*[(（](.+)[)）]', text)
    name, dept = (m[1], m[2]) if m else (text, '')
    found = [p['id'] for p in people.values() if p.get('active') is not False and p['name'] == name and (not dept or p.get('dept') == dept)]
    return (found[0], '') if len(found) == 1 else ('', text)


def upload(db, data):
    try:
        blob = base64.b64decode(data.get('file') or '', validate=True)
    except (ValueError, TypeError):
        raise ValueError('파일을 읽을 수 없습니다.') from None
    table = [[str(c or '').strip() for c in r] for r in devices.read_xlsx(blob)]
    at = next((i for i, r in enumerate(table[:20]) if '업무' in r and '담당자' in r), None)
    if at is None:
        raise ValueError('「업무」와 「담당자」 칸이 있는 줄을 찾지 못했습니다. [엑셀로 받기]로 받은 파일을 고쳐 올려 주세요.')
    column = {name: table[at].index(name) for name in HEAD if name in table[at]}
    people, old, rows = handover._people(db), handover._duties(db), []
    by_name = {}
    for d in old.values():
        by_name.setdefault(_plain(d['title']), []).append(d['id'])
    for n, line in enumerate(table[at + 1:], at + 2):
        cell = {k: line[i] if i < len(line) else '' for k, i in column.items()}
        if not any(cell.values()):
            continue
        sid, unknown = _who(people, cell['담당자']) if cell['담당자'] else ('', '')
        try:
            item = staff.clean_record('duty', {'title': cell['업무'], 'team': cell.get('부서', ''), 'staffId': sid, 'note': cell.get('메모', ''), 'order': len(rows) + 1}, db)[0]
        except ValueError as e:
            raise ValueError(f'{n}행: {e}') from None
        said = [x.strip() for x in re.split(r'[;\n]', cell.get('올해 업무', '')) if x.strip()]
        was = [i for x in said for i in by_name.get(_plain(x), [])]
        lost = [x for x in said if _plain(x) not in by_name]
        rows.append({'key': f'n{len(rows)}', 'item': item, 'unknown': unknown, 'was': list(dict.fromkeys(was)), 'guess': False, 'lost': lost})
    if not rows:
        raise ValueError('업무가 한 줄도 없습니다. 「업무」 칸을 채워 주세요.')
    if len(rows) > staff.LIMITS['duty']:
        raise ValueError(f'업무는 {staff.LIMITS["duty"]}개까지 넣을 수 있습니다.')
    _tie(rows, old, by_name)
    for r in rows:                                         # 「이나래」, of whom there are two: the one who does this work now
        now = {old[i].get('staffId') for i in r['was']} - {''}
        if r['unknown'] and len(now) == 1 and handover._name(people, *now) == r['unknown'] and handover._active(people, *now):
            r['item']['staffId'], r['unknown'] = now.pop(), ''
    _keep(db, {'rows': rows, 'sheets': {}, 'made': staff.today().isoformat(), 'knew': list(old)})
    return {'next': view(db)}


def _tie(rows, old, by_name):
    """Lines without 「올해 업무」. Two duties of one name are told apart by their teacher or by turn, so neither is counted twice."""
    used, whole = {i for r in rows for i in r['was']}, set()
    whole.update(i for r in rows for i in r['was'] if _plain(old[i]['title']) == _plain(r['item']['title']))
    for r in rows:
        if not r['was'] and not r['lost']:
            same = [i for i in by_name.get(_plain(r['item']['title']), []) if i not in used]
            same.sort(key=lambda i: old[i].get('staffId') != r['item'].get('staffId') or not r['item'].get('staffId'))
            r['was'] = same[:1]
            used.update(same[:1])
            whole.update(same[:1])
    for r in rows:
        if not r['was']:
            close = [i for i, d in old.items() if i not in whole and _near(d['title'], r['item']['title'])]
            if close:
                r['was'], r['guess'] = close, True


# ------------------------------------------------------------------ what differs
def _targets(plan, old, sheets):
    """{sheet: key of the line it goes to, or ''}: what the administrator chose, else the only line, else the one with the nearest name."""
    keys, out = {r['key'] for r in plan['rows']}, {}
    for s in sheets:
        if s['duty_id'] not in old:
            continue
        chosen = plan['sheets'].get(s['id'])
        to = [r for r in plan['rows'] if s['duty_id'] in r['was']]
        if chosen is not None and (chosen == '' or chosen in keys):
            out[s['id']] = chosen
        elif len(to) < 2:
            out[s['id']] = to[0]['key'] if to else ''
        else:
            score = sorted(((_plain(r['item']['title']) == _plain(s['title'])) * 1000 + _near(s['title'], r['item']['title']), r['key']) for r in to)
            out[s['id']] = score[-1][1] if score[-1][0] > score[-2][0] else ''
    return out


def _kept_ids(rows, old):
    """{line: the duty it simply goes on as}. The others are new duties."""
    out, uses = {}, {}
    for r in rows:
        for i in r['was']:
            uses[i] = uses.get(i, 0) + 1
    for exact in (True, False):
        for r in rows:
            if r['key'] in out:
                continue
            fit = [i for i in r['was'] if i in old and i not in out.values() and (_plain(old[i]['title']) == _plain(r['item']['title']) if exact else uses[i] == 1 and len(r['was']) == 1)]
            if fit:
                out[r['key']] = fit[0]
    return out


def _clean(db, plan):
    """The table and the staff list go on changing while a plan waits."""
    old, people = handover._duties(db), handover._people(db)
    for r in plan['rows']:
        r['was'] = [i for i in r['was'] if i in old]
        if r['item'].get('staffId') and r['item']['staffId'] not in people:
            r['item']['staffId'] = ''
        elif not r['item'].get('staffId') and r['unknown']:            # a new teacher who has been put on the list since
            sid, r['unknown'] = _who(people, r['unknown'])
            r['item']['staffId'] = sid
    return old, people


def waits_until(db, s):
    """The day the plan is put in place by itself, or ''. One made after that day, or long forgotten, must not come true a year later."""
    plan = _load(db)
    near = plan and (date.fromisoformat(s['give']) - date.fromisoformat(plan['made'])).days <= PATIENCE
    return s['give'] if near and s['on'] else ''


def view(db):
    plan = _load(db)
    if not plan:
        return {'ready': False, 'now': len(handover._duties(db))}
    old, people = _clean(db, plan)
    sheets = handover._rows(db)
    targets, changed, same = _targets(plan, old, sheets), [], 0
    many = {i for i in old if sum(i in r['was'] for r in plan['rows']) > 1}
    for r in plan['rows']:
        d = old.get(r['was'][0]) if len(r['was']) == 1 else None
        renamed = bool(d) and _plain(d['title']) != _plain(r['item']['title'])
        kind = 'new' if not r['was'] else 'join' if len(r['was']) > 1 else 'cut' if r['was'][0] in many else 'name' if renamed else 'who' if d.get('staffId', '') != r['item'].get('staffId', '') or r['unknown'] else ''
        if not kind:
            same += 1
            continue
        changed.append({'key': r['key'], 'kind': kind, 'title': r['item']['title'], 'team': r['item'].get('team', ''), 'staffId': r['item'].get('staffId', ''), 'holder': handover._name(people, r['item'].get('staffId', '')),
                        'unknown': r['unknown'], 'guess': r['guess'], 'lost': r['lost'], 'was': [{'id': i, 'title': old[i]['title'], 'holder': handover._name(people, old[i].get('staffId', ''))} for i in r['was']]})
    used = {i for r in plan['rows'] for i in r['was']}
    gone = [{'id': d['id'], 'title': d['title'], 'holder': handover._name(people, d.get('staffId', ''))} for d in old.values() if d['id'] not in used and d['id'] in plan['knew']]
    # Only sheets somebody has to look at: from a duty that is cut up, that goes away, or placed by the administrator.
    asks = [{'id': s['id'], 'title': s['title'], 'from': old[s['duty_id']]['title'], 'writer': handover._name(people, s['keeper'], s['writer_name']), 'to': targets[s['id']],
             'sure': s['id'] in plan['sheets'] or any(r['key'] == targets[s['id']] and _plain(r['item']['title']) == _plain(s['title']) for r in plan['rows'])}
            for s in sheets if s['id'] in targets and (s['duty_id'] in many or s['duty_id'] not in used or s['id'] in plan['sheets'])]
    return {'ready': True, 'auto': waits_until(db, handover.settings(db)), 'now': len(old), 'next': len(plan['rows']), 'same': same, 'changed': changed, 'gone': gone, 'sheets': asks,
            'rows': [{'key': r['key'], 'title': r['item']['title'], 'holder': handover._name(people, r['item'].get('staffId', ''), r['unknown'])} for r in plan['rows']],
            'old': [{'id': d['id'], 'title': d['title']} for d in old.values()],
            'people': [{'id': p['id'], 'name': p['name'], 'dept': p.get('dept', '')} for p in sorted(people.values(), key=lambda p: p['name']) if p.get('active') is not False]}


def change(db, data):
    plan = _load(db)
    if not plan:
        raise handover.Conflict('준비한 다음 업무분장이 없습니다. 화면을 다시 열어 주세요.')
    old, people = _clean(db, plan)
    if 'sheet' in data:
        if data['sheet'] not in {s['id'] for s in handover._rows(db)} or data.get('to') not in {'', *(r['key'] for r in plan['rows'])}:
            raise ValueError('장을 보낼 업무를 다시 고르세요.')
        plan['sheets'][data['sheet']] = data['to']
    else:
        row = next((r for r in plan['rows'] if r['key'] == data.get('key')), None)
        if not row:
            raise ValueError('업무를 다시 고르세요.')
        if 'staffId' in data:
            if data['staffId'] and not (isinstance(data['staffId'], str) and handover._active(people, data['staffId'])):
                raise ValueError('재직 중인 교직원을 고르세요.')
            row['item']['staffId'], row['unknown'] = data['staffId'] or '', ''
        if 'was' in data:
            if not isinstance(data['was'], list) or not all(isinstance(i, str) and i in old for i in data['was']):
                raise ValueError('올해 업무를 다시 고르세요.')
            row.update(was=list(dict.fromkeys(data['was'])), guess=False, lost=[])
    _keep(db, plan)
    return {'next': view(db)}


def drop(db):
    db.execute('DELETE FROM settings WHERE key=?', (KEY,))
    return {'next': view(db)}


# ------------------------------------------------------------------ carrying it out
def apply(db, by):
    """The caller holds the transaction. Returns whether there was a plan."""
    plan = _load(db)
    if not plan:
        return False
    old, _ = _clean(db, plan)
    sheets = handover._rows(db)
    targets, ids, day = _targets(plan, old, sheets), _kept_ids(plan['rows'], old), staff.today()
    year = str(day.year + (day.month == 12))               # a table put in place in December is for the year that comes
    for r in plan['rows']:
        rid = ids.setdefault(r['key'], secrets.token_hex(6))
        before = {k: v for k, v in old[rid].items() if k != 'id'} if rid in old else {}
        item = {**r['item'], 'year': year}
        if r['unknown']:
            item['note'] = ' · '.join(filter(None, (item.get('note', ''), f'담당 {r["unknown"]}')))[:200]       # not on the staff list yet: 미정, but not lost
        db.execute('INSERT OR REPLACE INTO staff_records VALUES(?,?,?,?,?,?)', ('duty', rid, json.dumps(item, ensure_ascii=False), None, staff.now(), by))
        if {k: before.get(k) or '' for k in ('title', 'team', 'staffId', 'note')} != {k: item.get(k) or '' for k in ('title', 'team', 'staffId', 'note')}:
            staff.log_change(db, by, 'duty', rid, '다음 업무분장으로 바꾸기', before, item)
    for i in set(old) & set(plan['knew']) - set(ids.values()):      # one added since the file was made is not in it, and stays
        db.execute("DELETE FROM staff_records WHERE kind='duty' AND id=?", (i,))
        staff.log_change(db, by, 'duty', i, '다음 업무분장으로 바꾸기', {k: v for k, v in old[i].items() if k != 'id'}, None)
    for s in sheets:
        if s['id'] in targets:
            to = ids[targets[s['id']]] if targets[s['id']] else ''
            if to != s['duty_id']:
                handover._set(db, s, duty_id=to, told=0)
    drop(db)
    return True


def now(db, ctx, data):
    if not apply(db, 'admin'):
        raise handover.Conflict('준비한 다음 업무분장이 없습니다. 화면을 다시 열어 주세요.')
    return {'told': handover.give(db) if data.get('tell') is True else 0, 'next': view(db)}
