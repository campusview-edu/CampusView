"""교직원 명렬 (부서별 · 이름순 · 연령순): screen data and A4 landscape xlsx.

Sorting and page layout are done here once, so the screen, the printout and the Excel file show
the same people in the same places. The result holds only names, departments, positions and
subjects. Birth dates are read for the 연령순 ordering and never leave this module.

Which department comes first, which positions are pinned on top and how staff groups (직군)
are made up differ per school, so they are settings data; DEFAULTS only gives a starting point.

Signed-in staff and administrators only: 연령순 shows who is older than whom.
Standard library only. Wired into server.py through bind(), get(), mutate().
"""
import json
from datetime import date
from urllib.parse import urlsplit, parse_qs

KEY = 'rosterSettings'
KINDS = {'dept': '부서별', 'name': '이름순', 'age': '연령순'}
LINES = 25                      # data lines per block; two blocks per A4 landscape page
NO_DEPT = '부서 미지정'
DEPT_TOP = ('교장', '교감')     # 부서별: 모든 부서보다 위, 이 순서 (사용자 결정: 설정이 아닙니다)
HEAD_LINE = '부장'              # 부서별: 순서 번호가 없으면 직위에 이 낱말이 있는 사람이 먼저
DEFAULTS = {'deptOrder': [], 'pinned': ['교장', '교감', '행정실장'], 'fallback': '교원',
            'groups': [{'name': '교원', 'depts': [], 'positions': []},
                       {'name': '행정직', 'depts': ['행정실'], 'positions': []}]}
XLSX_MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'

staff = tt = None


def bind(staff_module, timetable_module):
    global staff, tt
    staff, tt = staff_module, timetable_module


class Unavailable(Exception):
    """연령순 needs the birth dates and the key cannot open them."""


# ------------------------------------------------------------------ settings
def _names(value, label, limit, length=40):
    if not isinstance(value, list) or len(value) > limit:
        raise ValueError(f'{label}은(는) {limit}개까지 적을 수 있습니다.')
    out = []
    for item in value:
        if not isinstance(item, str):
            raise ValueError(f'{label} 형식이 올바르지 않습니다.')
        name = staff._text(item, length)
        if not name:
            continue
        if name in out:
            raise ValueError(f'{label}에 「{name}」이(가) 두 번 있습니다.')
        out.append(name)
    return out


def clean_settings(data):
    if not isinstance(data, dict) or set(data) != set(DEFAULTS):
        raise ValueError('명렬 설정 형식이 올바르지 않습니다.')
    groups = data['groups']
    if not isinstance(groups, list) or not 1 <= len(groups) <= 10:
        raise ValueError('직군은 1~10개를 둘 수 있습니다.')
    out, taken = [], {'depts': set(), 'positions': set()}
    for g in groups:
        if not isinstance(g, dict) or set(g) != {'name', 'depts', 'positions'} or not isinstance(g['name'], str):
            raise ValueError('직군 형식이 올바르지 않습니다.')
        name = staff._text(g['name'], 20)
        if not name or name in [x['name'] for x in out]:
            raise ValueError('직군 이름이 비었거나 겹칩니다.')
        row = {'name': name, 'depts': _names(g['depts'], f'{name} 직군의 부서', 100),
               'positions': _names(g['positions'], f'{name} 직군의 직위', 100)}
        for key, label in (('depts', '부서'), ('positions', '직위')):
            both = taken[key].intersection(row[key])
            if both:
                raise ValueError(f'{label} 「{sorted(both)[0]}」이(가) 두 직군에 들어 있습니다.')
            taken[key].update(row[key])
        out.append(row)
    fallback = data['fallback']
    if fallback not in [g['name'] for g in out]:
        raise ValueError('어디에도 속하지 않는 사람이 들어갈 직군을 고르세요.')
    return {'deptOrder': _names(data['deptOrder'], '부서 순서', 100), 'pinned': _names(data['pinned'], '맨 위 직위', 20),
            'fallback': fallback, 'groups': out}


def settings(db):
    row = db.execute('SELECT value FROM settings WHERE key=?', (KEY,)).fetchone()
    if row:
        try:
            return clean_settings(json.loads(row['value']))
        except (ValueError, TypeError):
            pass
    return json.loads(json.dumps(DEFAULTS))


# ------------------------------------------------------------------ people and order
def people(db, box=None, birth=False):
    """Active staff. With birth=True each also gets 'birth' (kept inside this module)."""
    out = []
    for r in db.execute('SELECT id, payload, secret FROM staff'):
        p = json.loads(r['payload'])
        if p.get('active') is False:
            continue
        item = {'id': r['id'], 'name': p.get('name', ''), 'dept': p.get('dept', ''), 'position': p.get('position', ''),
                'subject': p.get('subject', ''), 'order': p.get('rosterOrder')}
        if birth:
            secret = staff._secret(box, r['secret']) or {}
            if secret.get('unavailable'):
                raise Unavailable()
            item['birth'] = secret.get('birthDate', '')
        out.append(item)
    return out


def _by_name(p):
    return p['name'], p['dept'], p['id']


def _by_age(p):
    return (not p['birth'], p['birth']) + _by_name(p)


def _in_dept(p):
    numbered = p['order'] is not None
    return (not numbered, p['order'] if numbered else 0, HEAD_LINE not in p['position']) + _by_name(p)


def dept_sections(members, s):
    def section(label, count, here):
        return {'type': 'dept', 'label': label, 'count': count,
                'rows': [{'name': p['name']} for p in sorted(here, key=_in_dept)]}
    top, groups = [], {}
    for title in DEPT_TOP:              # 직위가 똑같은 사람만. count 없음 = 직위 칸
        here = [p for p in members if p['position'] == title]
        if here:
            top.append(section(title, None, here))
    for p in members:
        if p['position'] not in DEPT_TOP:
            groups.setdefault(p['dept'], []).append(p)
    rank = {d: i for i, d in enumerate(s['deptOrder'])}
    order = sorted(groups, key=lambda d: (not d, d not in rank, rank.get(d, 0), d))
    return top + [section(d or NO_DEPT, len(groups[d]), groups[d]) for d in order]


def group_of(p, s):
    for key, field in (('positions', 'position'), ('depts', 'dept')):      # 직위 지정이 부서 지정보다 먼저
        for g in s['groups']:
            if p[field] and p[field] in g[key]:
                return g['name']
    return s['fallback']


def listed_sections(members, s, key):
    def line(p, no):
        return {'type': 'row', 'no': no, 'name': p['name'], 'subject': p['subject'] or p['position']}
    top = {title: i for i, title in enumerate(s['pinned'])}
    pinned = sorted((p for p in members if p['position'] in top), key=lambda p: (top[p['position']],) + key(p))
    out = [{'type': 'pinned', 'rows': [line(p, p['position']) for p in pinned]}] if pinned else []
    rest = {}
    for p in sorted((p for p in members if p['position'] not in top), key=key):
        rest.setdefault(group_of(p, s), []).append(p)
    for g in s['groups']:
        here = rest.get(g['name'])
        if here:
            out.append({'type': 'group', 'label': g['name'], 'count': len(here),
                        'rows': [line(p, str(n)) for n, p in enumerate(here, 1)]})
    return out


# ------------------------------------------------------------------ layout
def flow(sections, cap):
    """Cut the sections into blocks of at most `cap` lines. A part cut off keeps its label."""
    blocks, block, used = [], [], 0

    def close():
        nonlocal block, used
        blocks.append(block)
        block, used = [], 0

    for sec in sections:
        rows, done = sec['rows'], 0
        while done < len(rows):
            head = 1 if sec['type'] == 'group' else 0
            if used + head >= cap:          # no room for a row (a group heading never stands alone)
                close()
            take = rows[done:done + cap - used - head]
            if sec['type'] == 'dept':
                block.append({'type': 'dept', 'label': sec['label'], 'count': sec['count'], 'rows': take})
            else:
                if head:
                    block.append({'type': 'group', 'label': sec['label'], 'count': sec['count'], 'cont': done > 0})
                block.extend(take)
            used += head + len(take)
            done += len(take)
    if block:
        close()
    return blocks


def paginate(sections):
    """Pages of two blocks. The last page is evened out so that both sides are used."""
    blocks = flow(sections, LINES)
    if not blocks:
        return []
    keep = (len(blocks) - 1) // 2 * 2       # blocks of the full pages before the last one
    # What is left for the last page, as sections again.
    before = sum(len(i['rows']) if i['type'] == 'dept' else 1 for b in blocks[:keep] for i in b if i['type'] in ('dept', 'row'))
    rest, skip = [], before
    for sec in sections:
        if skip >= len(sec['rows']):
            skip -= len(sec['rows'])
            continue
        rest.append({**sec, 'rows': sec['rows'][skip:], 'cont': skip > 0})
        skip = 0
    lines = sum(len(sec['rows']) + (sec['type'] == 'group') for sec in rest)
    for cap in range(max(2, (lines + 1) // 2), LINES + 1):
        last = flow(rest, cap)
        if len(last) <= 2:
            break
    if rest and rest[0]['type'] == 'group' and rest[0]['cont']:
        last[0][0]['cont'] = True
    blocks = blocks[:keep] + last
    return [{'blocks': [blocks[i], blocks[i + 1] if i + 1 < len(blocks) else []]} for i in range(0, len(blocks), 2)]


def build(db, box, kind):
    """(roster, number of people without a birth date)."""
    s = settings(db)
    if kind == 'age':
        if not box:
            raise Unavailable()
        members = people(db, box, birth=True)
    else:
        members = people(db)
    if kind == 'dept':
        sections = dept_sections(members, s)
    else:
        sections = listed_sections(members, s, _by_age if kind == 'age' else _by_name)
    roster = {'kind': kind, 'title': f'교직원 명렬 ({KINDS[kind]})', 'school': tt._school_name(db),
              'date': date.today().isoformat(), 'total': len(members), 'pages': paginate(sections)}
    return roster, sum(1 for p in members if not p['birth']) if kind == 'age' else 0


# ------------------------------------------------------------------ excel
# style ids of timetable.write_xlsx: 1 heading, 4 title, 6 boxed cell that shrinks long text
def _heading(label, count, cont=False):
    return f'{label} ({count}명)' + (' 계속' if cont else '')


def export_xlsx(roster):
    dept = roster['kind'] == 'dept'
    heads = ['부서', '성명', '확인'] if dept else ['연번', '성명', '과목/직책', '비고']
    widths = [20, 22, 20] if dept else [10, 17, 22, 13]
    size = len(heads)
    total = size * 2 + 1                                    # one narrow column between the blocks
    rows, heights, merges, breaks = [], {}, [], []
    title = ' '.join(x for x in (roster['school'], roster['title']) if x)
    for n, page in enumerate(roster['pages'] or [{'blocks': [[], []]}], 1):
        if rows:
            breaks.append(len(rows))
        top = len(rows)
        of = f' · {n}/{len(roster["pages"])}쪽' if len(roster['pages']) > 1 else ''
        heights[top], heights[top + 1] = 24, 20
        rows.append([(f'{title} · {roster["date"]} 기준 · 총 {roster["total"]}명{of}', 4)])
        merges.append(f'A{top + 1}:{tt._col(total - 1)}{top + 1}')
        rows.append([(h, 1) for h in heads] + [''] + [(h, 1) for h in heads])
        sides = []
        for side, block in enumerate(page['blocks']):
            first, lines = side * (size + 1), []
            for item in block:
                r = top + 2 + len(lines) + 1                # 1-based sheet row of this item
                if item['type'] == 'dept':
                    label = item['label'] if item['count'] is None else f'{item["label"]}({item["count"]}명)'
                    lines += [[(label if i == 0 else '', 6), (p['name'], 6), ('', 6)] for i, p in enumerate(item['rows'])]
                    if len(item['rows']) > 1:
                        merges.append(f'{tt._col(first)}{r}:{tt._col(first)}{r + len(item["rows"]) - 1}')
                elif item['type'] == 'group':
                    lines.append([(_heading(item['label'], item['count'], item['cont']), 1)] + [('', 1)] * (size - 1))
                    merges.append(f'{tt._col(first)}{r}:{tt._col(first + size - 1)}{r}')
                else:
                    lines.append([(item['no'], 6), (item['name'], 6), (item['subject'], 6), ('', 6)])
            sides.append(lines)
        for i in range(max(len(x) for x in sides)):
            heights[len(rows)] = 17       # Excel fits less on a page than the paper size suggests; keep slack
            left, right = (x[i] if i < len(x) else [''] * size for x in sides)
            rows.append(left + [''] + right)
    return tt.write_xlsx([{'name': KINDS[roster['kind']], 'rows': rows, 'widths': widths + [3] + widths,
                           'heights': heights, 'merges': merges, 'page': {'breaks': breaks}}])


# ------------------------------------------------------------------ routes
def _view(db):
    """What the settings form needs: the saved values and the names in use."""
    members = people(db)
    return {'settings': settings(db), 'departments': sorted({p['dept'] for p in members if p['dept']}),
            'positions': sorted({p['position'] for p in members if p['position']})}


def get(handler, db, path):
    tier, who, _ = staff.viewer_tier(handler, db)
    if path == '/api/roster/settings':
        if not handler.require_admin(db):
            return
        return handler.reply(200, _view(db))
    if path not in ('/api/roster/view', '/api/roster/export.xlsx'):
        return handler.fail(404, '요청한 기능이 없습니다.')
    if tier == 'public':
        return handler.fail(401, '교직원 로그인 후 볼 수 있습니다.')
    kind = parse_qs(urlsplit(handler.path).query).get('kind', [''])[0]
    if kind not in KINDS:
        return handler.fail(400, '명렬 종류를 고르세요.')
    try:
        roster, no_birth = build(db, handler.store.staff_vault, kind)
    except Unavailable:
        return handler.fail(503, '암호화 키를 열 수 없어 연령순 명렬을 만들 수 없습니다. 부서별·이름순은 사용할 수 있습니다. 관리자에게 알려 주세요.')
    if path == '/api/roster/view':
        if kind == 'age':
            staff.log_access(db, handler, who, '열람', '명렬(연령순)')
            db.commit()
        if kind == 'age' and tier == 'admin':
            roster['noBirthDate'] = no_birth
        return handler.reply(200, roster)
    body = export_xlsx(roster)
    staff.log_access(db, handler, who, '내려받기', f'명렬 엑셀({KINDS[kind]})')
    db.commit()
    return handler.devices.send_file(handler, body, f'교직원명렬_{KINDS[kind]}.xlsx', XLSX_MIME)


def mutate(handler, db, path, data):
    if path != '/api/roster/settings':
        return handler.fail(404, '요청한 기능이 없습니다.')
    session = handler.require_admin(db, mutation=True)
    if not session:
        return
    try:
        new = clean_settings(data.get('settings'))
    except ValueError as e:
        return handler.fail(400, str(e))
    staff.log_change(db, 'admin:' + session['username'], 'setting', 'roster', '명렬 설정', settings(db), new)
    db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (KEY, json.dumps(new, ensure_ascii=False)))
    db.commit()
    return handler.reply(200, _view(db))
