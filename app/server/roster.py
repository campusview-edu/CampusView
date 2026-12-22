"""교직원 명렬 (부서별 · 이름순 · 연령순 · 연수용 · 비상연락망): screen data and xlsx.

Sorting and page layout are done here once, so the screen, the printout and the Excel file show
the same people in the same places. The result holds only names, departments, positions and
subjects, except 비상연락망, which also carries mobile numbers (and nothing else private).
Birth dates are read for the 연령순 ordering and never leave this module.
연수용 is the 부서별 layout with a signature column; its heading is typed each time and not stored.

Which department comes first, which positions are pinned on top and how staff groups (직군)
are made up differ per school, so they are settings data; DEFAULTS only gives a starting point.

Signed-in staff and administrators only: 연령순 shows who is older than whom, 비상연락망 has mobile numbers.
Standard library only. Wired into server.py through bind(), get(), mutate().
"""
import json
from datetime import date
from urllib.parse import urlsplit, parse_qs

KEY = 'rosterSettings'
KINDS = {'dept': '부서별', 'name': '이름순', 'age': '연령순', 'train': '연수용', 'contacts': '비상연락망'}
LOCKED = {'age': '암호화 키를 열 수 없어 연령순 명렬을 만들 수 없습니다. 부서별·이름순은 사용할 수 있습니다. 관리자에게 알려 주세요.',
          'contacts': '암호화 키를 열 수 없어 휴대전화가 들어가는 비상연락망을 만들 수 없습니다. 관리자에게 알려 주세요.'}
WEEKDAYS = '월화수목금토일'
BOXES = 4                       # 비상연락망: department boxes side by side on A4 portrait
CONTACT_LINES = 44              # lines on one portrait page
BOX_ROWS = 30                   # a larger department continues in another box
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
    """연령순 and 비상연락망 need protected values and the key cannot open them."""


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
def people(db, box=None, birth=False, mobile=False):
    """Active staff. With birth=True each also gets 'birth' (kept inside this module), with mobile=True 'mobile'."""
    out = []
    for r in db.execute('SELECT id, payload, secret FROM staff'):
        p = json.loads(r['payload'])
        if p.get('active') is False:
            continue
        item = {'id': r['id'], 'name': p.get('name', ''), 'dept': p.get('dept', ''), 'position': p.get('position', ''),
                'subject': p.get('subject', ''), 'order': p.get('rosterOrder')}
        if birth or mobile:
            secret = staff._secret(box, r['secret']) or {}
            if secret.get('unavailable'):
                raise Unavailable()
            if birth:
                item['birth'] = secret.get('birthDate', '')
            if mobile:
                item['mobile'] = secret.get('mobile', '')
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
                'rows': [{'name': p['name'], **({'mobile': p['mobile']} if 'mobile' in p else {})}
                         for p in sorted(here, key=_in_dept)]}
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


# ------------------------------------------------------------------ 비상연락망
def _units(text):
    return sum(2 if ord(c) > 0x2e7f else 1 for c in text)


def name_lines(name):
    """Lines a name takes in a 비상연락망 box: short ones stay on one line, long ones wrap (never cut)."""
    units = _units(name)
    return 1 if units <= 12 else -(-units // 8)


def label_lines(label):
    return max(1, -(-_units(label + ' 계속') // 22)) if _units(label) > 20 else 1


def box_lines(box):
    return label_lines(box['label']) + sum(name_lines(p['name']) for p in box['rows'])


def contact_pages(boxes, head):
    """Department boxes in rows of BOXES. `head` = lines the first page already uses above them."""
    pages, rows, used = [], [], head
    for i in range(0, len(boxes), BOXES):
        row = boxes[i:i + BOXES]
        need = 1 + max(box_lines(b) for b in row)           # and the space above
        if used + need > CONTACT_LINES and used > 2:
            pages.append({'rows': rows})
            rows, used = [], 2                              # the page title
        rows.append(row)
        used += need
    pages.append({'rows': rows})
    return pages


def build_contacts(db, box):
    if not box:
        raise Unavailable()
    members = people(db, box, mobile=True)
    top, boxes = [], []
    for sec in dept_sections(members, settings(db)):
        if sec['count'] is None:                            # 교장 · 교감
            top.append({'label': sec['label'], 'rows': sec['rows']})
            continue
        for start in range(0, len(sec['rows']), BOX_ROWS):
            boxes.append({'label': sec['label'], 'cont': start > 0, 'rows': sec['rows'][start:start + BOX_ROWS]})
    school = staff.school(db)
    contact = [[label, school[key]] for key, label in (('address', '주소'), ('phone', '전화'), ('fax', '팩스')) if school.get(key)]
    head = 2 + (len(contact) + 1 if contact else 0) + sum(box_lines(t) + 1 for t in top)
    return {'kind': 'contacts', 'title': '비상연락망', 'school': tt._school_name(db), 'date': date.today().isoformat(),
            'total': len(members), 'contact': contact, 'top': top, 'pages': contact_pages(boxes, head)}


# ------------------------------------------------------------------ 연수용 heading (typed each time, never stored)
def train_heading(name, day):
    """('<이름> 연수', 'YYYY. MM. DD.(요일)' or the same with blanks to fill in)."""
    name = staff._text(name, 60)
    if not name.endswith('연수'):
        name = f'{name} 연수'.strip()
    if not day:
        return name, f'{date.today().year}.    .    .(   )'
    if not staff.DATE.fullmatch(day):
        raise ValueError('날짜는 YYYY-MM-DD 형식으로 고르세요.')
    try:
        d = date.fromisoformat(day)
    except ValueError:
        raise ValueError('날짜가 올바르지 않습니다.') from None
    return name, f'{d.year}. {d.month:02d}. {d.day:02d}.({WEEKDAYS[d.weekday()]})'


def build(db, box, kind):
    """(roster, number of people without a birth date)."""
    if kind == 'contacts':
        return build_contacts(db, box), 0
    s = settings(db)
    if kind == 'age':
        if not box:
            raise Unavailable()
        members = people(db, box, birth=True)
    else:
        members = people(db)
    if kind in ('dept', 'train'):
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


def export_xlsx(roster, heading=None):
    train = roster['kind'] == 'train'
    dept = train or roster['kind'] == 'dept'
    heads = ['부서', '성명', '서명' if train else '확인'] if dept else ['연번', '성명', '과목/직책', '비고']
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
        lines_above = [(heading[0], 4), (heading[1], 0)] if train else [(f'{title} · {roster["date"]} 기준 · 총 {roster["total"]}명{of}', 4)]
        for i, line in enumerate(lines_above):
            heights[len(rows)] = 24 if i == 0 else 18
            merges.append(f'A{len(rows) + 1}:{tt._col(total - 1)}{len(rows) + 1}')
            rows.append([line])
        heights[len(rows)] = 20
        rows.append([(h, 1) for h in heads] + [''] + [(h, 1) for h in heads])
        base, sides = len(rows), []
        for side, block in enumerate(page['blocks']):
            first, lines = side * (size + 1), []
            for item in block:
                r = base + len(lines) + 1                   # 1-based sheet row of this item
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
            heights[len(rows)] = 16 if train else 17    # Excel fits less on a page than the paper size suggests; keep slack
            left, right = (x[i] if i < len(x) else [''] * size for x in sides)
            rows.append(left + [''] + right)
    return tt.write_xlsx([{'name': KINDS[roster['kind']], 'rows': rows, 'widths': widths + [3] + widths,
                           'heights': heights, 'merges': merges, 'page': {'breaks': breaks}}])


def export_contacts(roster):
    """A4 portrait. The writer has no one-sided borders, so the two connectors are a 「│」 between the boxes."""
    widths = [9, 14, 1.5] * (BOXES - 1) + [9, 14]
    last = tt._col(len(widths) - 1)
    rows, heights, merges, breaks = [], {}, [], []

    def add(cells=(), height=15, spans=()):
        heights[len(rows)] = height
        line = [''] * len(widths)
        for col, text, style, end in cells:
            line[col] = (text, style)
            if end > col:
                for extra in range(col + 1, end + 1):
                    line[extra] = ('', style)
                merges.append(f'{tt._col(col)}{len(rows) + 1}:{tt._col(end)}{len(rows) + 1}')
        rows.append(line)

    title = ' '.join(x for x in (roster['school'], roster['title']) if x)
    for n, page in enumerate(roster['pages'], 1):
        if rows:
            breaks.append(len(rows))
        of = f' · {n}/{len(roster["pages"])}쪽' if len(roster['pages']) > 1 else ''
        merges.append(f'A{len(rows) + 1}:{last}{len(rows) + 1}')
        add([(0, f'{title} · {roster["date"]} 기준{of}', 4, 0)], 24)
        if n == 1:
            for label, value in roster['contact']:          # top left
                add([(0, f'{label}  {value}', 6, 4)])
            if roster['contact']:
                add(height=8)
            for i, box in enumerate(roster['top']):         # D..H sits in the middle of the page
                if i:
                    add([(5, '│', 0, 5)])
                add([(3, box['label'], 1, 7)])
                for p in box['rows']:
                    long = name_lines(p['name']) > 1
                    add([(3, p['name'], 2 if long else 6, 4), (5, p['mobile'], 6, 7)], 14 * name_lines(p['name']) + 1)
            if roster['top'] and page['rows']:
                add([(5, '│', 0, 5)])
        for row in page['rows']:
            add([(k * 3, box['label'] + (' 계속' if box['cont'] else ''), 1, k * 3 + 1) for k, box in enumerate(row)],
                14 * max(label_lines(box['label']) for box in row) + 1)
            for i in range(max(len(box['rows']) for box in row)):
                cells, tall = [], 1
                for k, box in enumerate(row):
                    if i < len(box['rows']):
                        p = box['rows'][i]
                        n = name_lines(p['name'])
                        tall = max(tall, n)
                        cells += [(k * 3, p['name'], 2 if n > 1 else 6, k * 3), (k * 3 + 1, p['mobile'], 6, k * 3 + 1)]
                add(cells, 14 * tall + 1)
            add(height=8)
    return tt.write_xlsx([{'name': KINDS['contacts'], 'rows': rows, 'widths': widths, 'heights': heights, 'merges': merges,
                           'page': {'breaks': breaks, 'portrait': True, 'fit': True}}])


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
        if parse_qs(urlsplit(handler.path).query).get('kind') == ['contacts']:
            staff.log_access(db, handler, '', '거부', '비상연락망')
            db.commit()
        return handler.fail(401, '교직원 로그인 후 볼 수 있습니다.')
    query = parse_qs(urlsplit(handler.path).query)
    kind = query.get('kind', [''])[0]
    if kind not in KINDS:
        return handler.fail(400, '명렬 종류를 고르세요.')
    try:
        roster, no_birth = build(db, handler.store.staff_vault, kind)
    except Unavailable:
        return handler.fail(503, LOCKED[kind])
    if path == '/api/roster/view':
        if kind in ('age', 'contacts'):
            staff.log_access(db, handler, who, '열람', f'명렬({KINDS[kind]})')
            db.commit()
        if kind == 'age' and tier == 'admin':
            roster['noBirthDate'] = no_birth
        return handler.reply(200, roster)
    if kind == 'contacts':
        body = export_contacts(roster)
    elif kind == 'train':
        try:
            heading = train_heading(query.get('name', [''])[0], query.get('date', [''])[0])
        except ValueError as e:
            return handler.fail(400, str(e))
        body = export_xlsx(roster, heading)
    else:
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
