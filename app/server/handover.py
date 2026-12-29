"""인수인계 장: what the next person needs to know about one piece of school work, in six short parts.

A sheet (ho_sheets) hangs on a duty of the 업무분장 (staff_records kind 'duty'), not on a person: when the duty gets another
teacher, the sheet is theirs to read. Work is often cut up and joined anew in February, so a duty may have several sheets
and a sheet can be moved to another duty or split in two. A sheet whose duty is deleted stays, and waits for a new place.

  keeper   in charge of it: who writes it or is asked to, and later whoever has pressed [잘 받았습니다]. The only one who changes it
  holder   the teacher of the duty it hangs on now. While that is not the keeper, they read it and may take it over
  writer   whose words they are. They can still read it after somebody has taken it, until the new keeper changes something
  others   nobody but the administrator, who reads and moves sheets

Once a year, on days the administrator sets ("handover" in settings), turn() tells people through reminders.notify():
  ask    every teacher with a duty: please write. Everybody is asked, so that nobody learns from it who is about to leave
  near   three days before the last day, only those who are not finished
  give   the new holders: this is waiting for you, and the writers: this is who takes it over. Then all days move on by a year
Between these days nothing is told by itself, because the 업무분장 is still being worked out.

Text only, no files: an official letter or a list of students must not collect here. Standard library only, no network.
"""
import json
import re
import secrets
from datetime import date, timedelta
from urllib.parse import parse_qs, urlsplit

KEY = 'handover'
ASK, CLOSE, GIVE = (12, 15), (1, 31), (2, 20)      # the usual days; every school sets its own
NEAR = 3
FRESH_DAYS = 90                                    # written this lately: it is this year's, asking again does not empty it
MAX_SHEETS, MAX_ON_DUTY, MAX_ROWS = 3000, 12, 40
XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
SHEET_ID = re.compile(r'[0-9a-f]{16}')
WHEN = [f'{m}월' for m in (3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2)] + ['매달', '수시']
# part: its columns and how long each may be
ROWS = {'left': (('what', 120), ('until', 30), ('state', 200)), 'year': (('when', 4), ('what', 120), ('tip', 200)),
        'where': (('place', 60), ('path', 300)), 'who': (('name', 60), ('why', 120), ('call', 60))}
TEXTS = {'about': 600, 'tips': 3000}
EMPTY = {'about': '', 'left': [], 'year': [], 'where': [], 'who': [], 'tips': ''}
_CTRL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')
RESIDENT = re.compile(r'(?<!\d)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\s?-?\s?[1-8]\d{6}(?!\d)')
MOBILE = re.compile(r'(?<!\d)01[016789][-. ]?\d{3,4}[-. ]?\d{4}(?!\d)')

tt = staff = swaps = reminders = features = devices = dutynext = None

# Common work of a school, to start from: (words looked for in the duty's name, title, [(when, what)]). Every line is only an offer.
EXAMPLES = [
    (('정보', '전산', '기기', '네트워크', '전자칠판'), '정보화 기기', [('3월', '태블릿·노트북 수량 확인하고 학급에 배부'), ('4월', '정보통신윤리교육 계획 세우기'), ('7월', '방학 전에 고장 난 기기를 모아 수리 맡기기'), ('10월', '내년에 살 기기와 소프트웨어 수요 조사'), ('2월', '기기 수량 확인, 졸업생 계정 정리'), ('수시', '고장 신고 처리')]),
    (('평가', '고사', '시험', '성적'), '정기고사·성적', [('3월', '학업성적관리규정과 평가 계획 확인'), ('4월', '1학기 1차 고사 원안 받기, 감독 배정'), ('6월', '1학기 2차 고사 원안 받기, 감독 배정'), ('7월', '1학기 성적 확인과 마감'), ('9월', '2학기 1차 고사 원안 받기, 감독 배정'), ('11월', '2학기 2차 고사 원안 받기, 감독 배정'), ('12월', '학년 말 성적 확인과 마감')]),
    (('체험', '수학여행', '수련'), '현장체험학습', [('3월', '운영 계획 세우기, 학교운영위원회 심의 준비'), ('4월', '장소 답사, 버스와 식당 계약 요청'), ('5월', '참가 동의와 보험 확인, 안전교육'), ('6월', '정산과 결과 보고')]),
    (('방과후', '돌봄', '늘봄'), '방과후학교', [('2월', '강사 모집과 계약 준비'), ('3월', '수요 조사, 강좌 열기, 수강 신청'), ('매달', '출석부 확인, 강사료 지급 요청'), ('7월', '만족도 조사와 2학기 강좌 준비'), ('12월', '한 해 결과 정리')]),
    (('선도', '생활', '교외'), '생활지도', [('3월', '학생생활규정 확인, 학급에 안내'), ('4월', '교내외 생활지도 계획과 당번 정하기'), ('7월', '여름방학 생활 안내'), ('12월', '겨울방학 생활 안내'), ('수시', '선도위원회 열기')]),
    (('지킴이', '보안관'), '배움터지킴이', [('1월', '모집 공고와 면접 준비'), ('2월', '위촉과 활동 시간 정하기'), ('3월', '근무 장소와 할 일 안내'), ('매달', '활동 일지 확인, 활동비 지급 요청'), ('12월', '한 해 활동 정리')]),
    (('학교폭력', '학폭'), '학교폭력 예방', [('3월', '예방 계획 세우기, 전담기구 구성'), ('4월', '상반기 실태 조사 안내'), ('9월', '하반기 실태 조사 안내'), ('12월', '예방교육 실적 정리'), ('수시', '사안 접수와 보고')]),
    (('안전', '소방', '재난'), '학교 안전', [('3월', '안전교육 계획 세우기'), ('5월', '재난 대피 훈련'), ('9월', '2학기 대피 훈련 준비'), ('12월', '안전교육 실적 정리'), ('매달', '안전 점검')]),
    (('과학', '실험'), '과학실', [('3월', '약품과 기구 확인, 안전 점검'), ('4월', '과학의 달 행사'), ('9월', '2학기 실험 준비물 구입 요청'), ('12월', '폐수·폐약품 처리 요청'), ('매달', '과학실 점검표 적기')]),
    (('도서', '독서'), '도서관', [('3월', '도서 도우미 뽑기, 대출 시작'), ('4월', '도서 구입 희망 조사'), ('9월', '2학기 도서 구입, 독서 행사'), ('12월', '장서 점검과 반납 안내')]),
    (('진로', '진학', '입시'), '진로·진학', [('3월', '진로교육 계획 세우기, 상담 시작'), ('5월', '진로 체험 준비'), ('9월', '원서 접수 일정 안내'), ('12월', '진학 결과 정리')]),
    (('동아리', '창체', '축제', '학생회', '자치'), '동아리·학생 행사', [('3월', '동아리 편성, 학생회 구성'), ('9월', '축제 계획 세우기'), ('12월', '활동 기록 확인과 정리')]),
    (('교육과정', '교무', '학적'), '교육과정·학적', [('2월', '시간표와 업무분장 확인, 새 학년 준비'), ('3월', '학적 확인, 교육과정 운영 계획 올리기'), ('6월', '내년 선택 과목 수요 조사'), ('9월', '전입·전출 확인'), ('11월', '내년 교육과정 편성 회의')]),
    (('예산', '회계', '물품', '구매'), '예산·물품', [('3월', '예산 확인하고 부서에 안내'), ('9월', '추가 경정 수요 확인'), ('11월', '내년 예산 요구서 모으기'), ('12월', '남은 예산 확인'), ('2월', '회계 마감')]),
]


class Conflict(Exception):
    """409"""


class Missing(Exception):
    """404"""


class Refused(Exception):
    """403"""


def bind(timetable_module, staff_module, swaps_module, reminders_module, features_module, devices_module):
    global tt, staff, swaps, reminders, features, devices
    tt, staff, swaps, reminders, features, devices = timetable_module, staff_module, swaps_module, reminders_module, features_module, devices_module


def initialize(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS ho_sheets(id TEXT PRIMARY KEY, duty_id TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
            writer TEXT NOT NULL, writer_name TEXT NOT NULL, keeper TEXT NOT NULL, asked TEXT NOT NULL DEFAULT '', touched INTEGER NOT NULL DEFAULT 0,
            done INTEGER NOT NULL DEFAULT 0, taken TEXT NOT NULL DEFAULT '', told INTEGER NOT NULL DEFAULT 0, saved TEXT NOT NULL DEFAULT '',
            rev INTEGER NOT NULL DEFAULT 1);
        CREATE INDEX IF NOT EXISTS ho_sheets_duty ON ho_sheets(duty_id);''')
    start(db)


def start(db):
    # Written down now, so that a server that is off on that day still knows afterwards that it has to ask.
    # 'missed': it was first switched on in the winter, after the usual day. The administrator is asked about it (nudge()).
    t = staff.today()
    db.execute('INSERT OR IGNORE INTO settings VALUES(?,?)', (KEY, _dump({**_usual(t), **({'missed': True} if _winter(t) else {})})))


def _dump(v):
    return json.dumps(v, ensure_ascii=False, separators=(',', ':'))


# ------------------------------------------------------------------ the days
def _later(iso, years=1):
    d = date.fromisoformat(iso)
    return (d.replace(year=d.year + years) if (d.month, d.day) != (2, 29) else date(d.year + years, 2, 28)).isoformat()


def _usual(t):
    year = t.year + (t > date(t.year, *ASK))
    return {'on': True, 'ask': date(year, *ASK).isoformat(), 'close': date(year + 1, *CLOSE).isoformat(), 'give': date(year + 1, *GIVE).isoformat(), 'sent': []}


def _winter(t):
    return t > date(t.year, *ASK) or t.month < 3


def _workday(d):
    while d.weekday() > 4:
        d += timedelta(days=1)
    return d


def nudge(s, t):
    """Days to offer a school whose first winter would pass in silence, or None. Nothing is sent before the administrator agrees."""
    if not (s.get('missed') and s['on'] and _winter(t) and (date.fromisoformat(s['ask']) - t).days > 200):
        return None
    first = _workday(t + timedelta(days=1))
    year = t.year + (t.month == 12)
    close = max(date(year, *CLOSE), first + timedelta(days=7))
    return {'ask': first.isoformat(), 'close': close.isoformat(), 'give': max(date(year, *GIVE), close + timedelta(days=3)).isoformat()}


def settings(db):
    row = db.execute('SELECT value FROM settings WHERE key=?', (KEY,)).fetchone()
    return json.loads(row['value']) if row else _usual(staff.today())


def _keep(db, s):
    db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (KEY, _dump(s)))


def _roll(s, day):
    """Everything of this round is over: the same days a year on."""
    if s.get('once'):                                      # a first round in January does not make it January for ever
        return {**_usual(date.fromisoformat(day)), 'on': s['on']}
    s = {**s, 'sent': []}
    while s['give'] <= day:
        s.update({k: _later(s[k]) for k in ('ask', 'close', 'give')})
    return s


def _due(s, day):
    if not s['on']:
        return []
    if day >= s['give']:
        return ['give']
    if 'ask' not in s['sent']:
        return ['ask'] if day >= s['ask'] else []
    near = (date.fromisoformat(s['close']) - timedelta(days=NEAR)).isoformat()
    return ['near'] if 'near' not in s['sent'] and near <= day <= s['close'] else []


def turn(db):
    """Asked before every answer (server.py), so it looks at one setting first and nearly always stops there."""
    day = staff.today().isoformat()
    if not _due(settings(db), day) or reminders.local_now().hour < reminders.DAY_HOUR:
        return
    db.execute('BEGIN IMMEDIATE')
    s = settings(db)                                       # another request may have been faster
    quiet = features.load(db)['staff'] == 'off'
    if 'give' in _due(s, day) and not quiet and dutynext.waits_until(db, s):
        dutynext.apply(db, '(자동)')                        # the new 업무분장, if one is waiting, and with it the sheets
    for what in _due(s, day):
        if not quiet:
            {'ask': lambda: ask(db, s), 'near': lambda: remind(db, s), 'give': lambda: give(db)}[what]()
        s = _roll(s, day) if what == 'give' else {**s, 'sent': [*s['sent'], what]}
    _keep(db, s)
    db.commit()


def _day(v, what):
    try:
        if not isinstance(v, str) or len(v) != 10:
            raise ValueError
        return date.fromisoformat(v).isoformat()
    except ValueError:
        raise ValueError(f'{what}: 날짜를 골라 주세요.') from None


def save_days(db, ctx, data):
    old, day = settings(db), staff.today().isoformat()
    if old['give'] <= day:                                 # it was off while the days went by
        old = _roll(old, day)
    if not isinstance(data.get('on'), bool):
        raise ValueError('설정 형식이 올바르지 않습니다.')
    if not data['on']:
        _keep(db, {**old, 'on': False})
        return {}
    s = {**old, 'on': True, 'ask': _day(data.get('ask'), '적어 달라고 알릴 날'), 'close': _day(data.get('close'), '마감'), 'give': _day(data.get('give'), '새 담당에게 알릴 날')}
    asked = 'ask' in old['sent']
    if asked and s['ask'] != old['ask']:
        raise ValueError('적어 달라는 알림은 이미 보냈습니다. 아직 적지 않은 분께는 [다시 알리기]를 쓰세요.')
    if not asked and s['ask'] < day or s['give'] <= day or s['close'] < day and s['close'] != old['close']:
        raise ValueError('앞으로의 날짜로 정해 주세요.')
    if not s['ask'] <= s['close'] <= s['give'] or s['ask'] == s['give'] or s['give'] >= _later(s['ask']):
        raise ValueError('적어 달라고 알릴 날, 마감, 새 담당에게 알릴 날의 차례로, 1년 안에서 정해 주세요.')
    s.pop('missed', None)
    s.pop('once', None)
    if (old.get('missed') or old.get('once')) and s['ask'] < _usual(staff.today())['ask']:
        s['once'] = True
    if s['close'] != old['close']:
        s['sent'] = [x for x in s['sent'] if x != 'near']
    _keep(db, s)
    return {}


# ------------------------------------------------------------------ people, duties and sheets
def _people(db):
    return {p['id']: p for p in staff.staff_public(db)}


def _duties(db):
    return {d['id']: d for d in staff.records(db, 'duty')}


def _active(people, sid):
    return bool(sid) and sid in people and people[sid].get('active') is not False


def _rows(db, where='', *args):
    return [dict(r) for r in db.execute(f'SELECT * FROM ho_sheets {where} ORDER BY title, id', args)]


def _name(people, sid, kept=''):
    return people[sid]['name'] if sid in people else kept


def _md(iso):
    d = date.fromisoformat(iso)
    return f'{d.month}월 {d.day}일({"월화수목금토일"[d.weekday()]})'


def _titles(titles, most=6):
    titles = list(dict.fromkeys(titles))
    return ', '.join(titles[:most]) + (f' 외 {len(titles) - most}개' if len(titles) > most else '')


def _add(db, duty_id, title, writer, name, body=None, **more):
    if db.execute('SELECT COUNT(*) FROM ho_sheets').fetchone()[0] >= MAX_SHEETS:
        raise ValueError(f'인수인계 장은 {MAX_SHEETS}개까지 둘 수 있습니다. 쓰지 않는 장을 지워 주세요.')
    if duty_id and db.execute('SELECT COUNT(*) FROM ho_sheets WHERE duty_id=?', (duty_id,)).fetchone()[0] >= MAX_ON_DUTY:
        raise ValueError(f'업무 하나에 장은 {MAX_ON_DUTY}개까지 둘 수 있습니다.')
    row = {'id': secrets.token_hex(8), 'duty_id': duty_id, 'title': title, 'body': _dump(body or EMPTY), 'writer': writer, 'writer_name': name, 'keeper': writer, **more}
    db.execute(f'INSERT INTO ho_sheets({",".join(row)}) VALUES({",".join("?" * len(row))})', tuple(row.values()))
    return row['id']


def _set(db, row, **change):
    db.execute(f'UPDATE ho_sheets SET {",".join(k + "=?" for k in change)}, rev=rev+1 WHERE id=?', (*change.values(), row['id']))


def _fresh(row):
    return bool(row['saved']) and row['saved'] >= (staff.today() - timedelta(days=FRESH_DAYS)).isoformat()


# ------------------------------------------------------------------ telling people
def ask(db, s, only=None):
    """Every duty that has a teacher gets a sheet with that teacher as its writer. only: one person, whenever they need it."""
    people, day, wanted = _people(db), staff.today().isoformat(), {}
    for d in _duties(db).values():
        who = d.get('staffId')
        if not _active(people, who) or only and who != only:
            continue
        sheets = _rows(db, 'WHERE duty_id=?', d['id'])
        if not sheets:
            _add(db, d['id'], d['title'], who, people[who]['name'], asked=day)
            wanted.setdefault(who, []).append(d['title'])
        for r in sheets:
            if _fresh(r) and not r['taken']:
                if r['keeper'] == who:
                    _set(db, r, asked=day)
                    if not r['done']:
                        wanted.setdefault(who, []).append(r['title'])
                continue                                   # just written by the one before: still on its way to this teacher
            body = json.loads(r['body'])
            if not _fresh(r):
                body['left'] = []                          # what was open a year ago is not what is open now
            _set(db, r, body=_dump(body), writer=who, writer_name=people[who]['name'], keeper=who, asked=day, touched=0, done=0, taken='', told=0)
            wanted.setdefault(who, []).append(r['title'])
    until = s['close'] if not only and s['close'] >= day else ''
    for who, titles in wanted.items():
        reminders.notify(db, who, 'hoask:', '인수인계 장을 적어 주세요',
                         f'{_titles(titles)}\n{f"{_md(until)}까지 " if until else ""}CampusView 홈의 「할 일」에서 적습니다. 담당이 그대로여도 적어 두면 다음 해에 고쳐 쓰면 됩니다.', until)
    return len(wanted)


def _unfinished(db, people):
    out = {}
    for r in _rows(db, "WHERE asked<>'' AND done=0"):
        if _active(people, r['keeper']):
            out.setdefault(r['keeper'], []).append(r['title'])
    return out


def remind(db, s):
    late = _unfinished(db, _people(db))
    ahead = s['close'] >= staff.today().isoformat()
    for who, titles in late.items():
        reminders.notify(db, who, 'hoask:', '인수인계 장을 마저 적어 주세요', f'{_titles(titles)}\n' + (f'{_md(s["close"])}까지입니다. ' if ahead else '') + 'CampusView 홈의 「할 일」에서 적습니다.',
                         s['close'] if ahead else '')
    return len(late)


def waiting(db, people, duties):
    """Sheets kept by one teacher whose duty has another one now: [(sheet, duty)]."""
    out = []
    for r in _rows(db):
        d = duties.get(r['duty_id'])
        if d and _active(people, d.get('staffId')) and d['staffId'] != r['keeper']:
            out.append((r, d))
    return out


def give(db):
    people, duties, new, old = _people(db), _duties(db), {}, {}
    for r, d in waiting(db, people, duties):
        writer = _name(people, r['keeper'], r['writer_name'])
        new.setdefault(d['staffId'], []).append(f'{r["title"]} ({writer} 선생님' + (')' if r['touched'] else ', 아직 적지 않음)'))
        old.setdefault(r['keeper'], []).append(f'{r["title"]} → {people[d["staffId"]]["name"]} 선생님' + ('' if r['touched'] else ' (아직 적지 않음)'))
        db.execute('UPDATE ho_sheets SET told=1 WHERE id=?', (r['id'],))
    for r in _rows(db, "WHERE touched=1"):
        if r['duty_id'] not in duties:
            old.setdefault(r['keeper'], []).append(f'{r["title"]} → 받을 업무가 아직 정해지지 않았습니다')
    for who, lines in new.items():
        reminders.notify(db, who, 'hogive:', '새로 맡은 업무의 인수인계 장을 받으세요', '\n'.join(lines[:6]) + '\nCampusView 홈의 「할 일」에서 엽니다.')
    for who, lines in old.items():
        if _active(people, who):
            reminders.notify(db, who, 'handover:next', '내가 맡던 업무를 이어받는 분입니다', '\n'.join(lines[:6]) + '\n받는 분이 [잘 받았습니다]를 누를 때까지 장을 고칠 수 있습니다.')
    return len(new)


def passed(db, duty_ids):
    """staff._hand_now has just given these duties to somebody and is about to tell them: one sentence about the sheets, or ''."""
    if features.load(db)['staff'] == 'off':
        return ''
    found = [r for k in duty_ids for r in _rows(db, 'WHERE duty_id=? AND touched=1', k)]
    for r in found:
        db.execute('UPDATE ho_sheets SET told=1 WHERE id=?', (r['id'],))
    return f'\n인수인계 장이 있습니다: {_titles([r["title"] for r in found])}. CampusView 홈의 「할 일」에서 엽니다.' if found else ''


def release(db, sid, kept):
    """staff.release: what a teacher wrote belongs to the school and stays under their name, out of reach of the next one with this code."""
    for column in ('writer', 'keeper'):
        db.execute(f'UPDATE ho_sheets SET {column}=? WHERE {column}=?', (kept, sid))


# ------------------------------------------------------------------ who may do what
def context(handler, db):
    tier, _, me, _ = tt.roles(handler, db)
    me = me or staff.current(handler, db)
    return {'tier': tier, 'admin': tier == 'admin', 'uid': me['id'] if me else '', 'name': json.loads(me['payload'])['name'] if me else '관리자'}


def role(ctx, row, holder):
    """'own' may change it, 'next' is to take it over, 'past' wrote what somebody has taken, 'admin' reads, '' nothing."""
    uid = ctx['uid']
    if uid and uid in (row['keeper'], holder, row['writer']):
        return 'own' if uid == row['keeper'] else 'next' if uid == holder else 'past'
    return 'admin' if ctx['admin'] else ''


def _find(db, ctx, sheet_id):
    row = db.execute('SELECT * FROM ho_sheets WHERE id=?', (sheet_id,)).fetchone() if isinstance(sheet_id, str) and SHEET_ID.fullmatch(sheet_id) else None
    duty = _duties(db).get(row['duty_id']) if row else None
    if not row or not role(ctx, row, (duty or {}).get('staffId', '')):
        raise Missing('인수인계 장이 없거나 볼 수 없는 장입니다.')
    return dict(row), duty


def status(row):
    return 'taken' if row['taken'] and not row['asked'] else 'done' if row['done'] else 'writing' if row['touched'] else 'asked' if row['asked'] else 'none'


def _brief(ctx, row, duty, people):
    holder = (duty or {}).get('staffId', '')
    return {'id': row['id'], 'rev': row['rev'], 'title': row['title'], 'duty': row['duty_id'] if duty else '', 'dutyTitle': duty['title'] if duty else '', 'status': status(row), 'role': role(ctx, row, holder),
            'written': bool(row['touched']) or row['body'] != _dump(EMPTY), 'writer': _name(people, row['writer'], row['writer_name']), 'holder': _name(people, holder), 'told': bool(row['told']),
            'asked': bool(row['asked']), 'keeper': _name(people, row['keeper'], row['writer_name']), 'here': _active(people, row['keeper'])}


def listing(db, ctx):
    people, duties, s, day = _people(db), _duties(db), settings(db), staff.today().isoformat()
    sheets = [x for x in (_brief(ctx, r, duties.get(r['duty_id']), people) for r in _rows(db)) if x['role']]
    out = {'uid': ctx['uid'], 'admin': ctx['admin'], 'sheets': sheets, 'mine': [d['id'] for d in duties.values() if ctx['uid'] and d.get('staffId') == ctx['uid']],
           'close': s['close'] if s['on'] and 'ask' in s['sent'] and s['close'] >= day else ''}
    if ctx['admin']:
        s = _roll(s, day) if s['give'] <= day else s
        have = {x['duty'] for x in sheets}
        out['days'] = {**{k: s[k] for k in ('on', 'ask', 'close', 'give')}, 'asked': 'ask' in s['sent'], 'today': day, 'silent': features.load(db)['reminders'] == 'off',
                       'once': bool(s.get('once')), 'offer': nudge(s, staff.today())}
        out['bare'] = [{'id': d['id'], 'title': d['title'], 'holder': _name(people, d['staffId'])} for d in duties.values() if d['id'] not in have and _active(people, d.get('staffId'))]
        out['late'] = len(_unfinished(db, people))
        out['untold'] = sum(1 for r, _ in waiting(db, people, duties) if not r['told'])
    return out


def view(db, ctx, row, duty):
    people, holder = _people(db), (duty or {}).get('staffId', '')
    out = {**_brief(ctx, row, duty, people), 'body': json.loads(row['body']), 'saved': row['saved'], 'taken': row['taken'], 'when': WHEN,
           'extension': people.get(row['writer'], {}).get('extension', '') if _active(people, row['writer']) else ''}
    if out['role'] in ('own', 'admin'):
        out['targets'] = [{'id': d['id'], 'title': d['title'], 'holder': _name(people, d.get('staffId', ''))} for d in _duties(db).values() if d['id'] != row['duty_id']]
    if out['role'] == 'own':
        t = staff.today().isoformat()
        out['deadlines'] = [{'title': r['title'], 'month': f'{int(r["due_date"][5:7])}월', 'day': f'{int(r["due_date"][5:7])}월 {int(r["due_date"][8:])}일', 'over': r['due_date'] < t or bool(r['closed'])}
                            for r in db.execute('SELECT title, due_date, closed FROM rm_items WHERE owner=? ORDER BY due_date DESC LIMIT 60', (ctx['uid'],))]
        text = f'{row["title"]} {(duty or {}).get("title", "")}'
        out['examples'] = [{'title': title, 'fits': any(w in text for w in words), 'rows': [{'when': a, 'what': b} for a, b in rows]} for words, title, rows in EXAMPLES]
    return out


# ------------------------------------------------------------------ writes
def _text(v, limit, what):
    v = '' if v is None else v
    if not isinstance(v, str):
        raise ValueError('인수인계 장 형식이 올바르지 않습니다. 화면을 새로 열어 주세요.')
    v = _CTRL.sub(' ', v).strip()
    if len(v) > limit:
        raise ValueError(f'{what}: {limit}자 안으로 적어 주세요.')
    return v


PARTS = {'about': '어떤 일인가요', 'left': '지금 남은 일', 'year': '한 해에 하는 일', 'where': '자료가 있는 곳', 'who': '물어볼 곳', 'tips': '꼭 하고 싶은 말'}


def clean(given):
    if not isinstance(given, dict) or set(given) != set(EMPTY):
        raise ValueError('인수인계 장 형식이 올바르지 않습니다. 화면을 새로 열어 주세요.')
    out = {k: _text(given[k], n, PARTS[k]) for k, n in TEXTS.items()}
    for part, columns in ROWS.items():
        rows = given[part]
        if not isinstance(rows, list) or len(rows) > MAX_ROWS or not all(isinstance(r, dict) for r in rows):
            raise ValueError(f'{PARTS[part]}: {MAX_ROWS}줄까지 적을 수 있습니다.')
        rows = [{k: _text(r.get(k), n, PARTS[part]) for k, n in columns} for r in rows]
        if part == 'year' and any(r['when'] not in WHEN for r in rows):
            raise ValueError('한 해에 하는 일: 언제인지 고르세요.')
        out[part] = [r for r in rows if any(v for k, v in r.items() if k != 'when')]
    out['year'].sort(key=lambda r: WHEN.index(r['when']))
    if RESIDENT.search(_dump(out)):
        raise ValueError('주민등록번호로 보이는 숫자가 있어 저장하지 않았습니다. 지우고 다시 저장해 주세요.')
    return out


def _title(v):
    v = _text(v, 80, '장 이름')
    if not v:
        raise ValueError('장 이름을 적어 주세요.')
    return v


def _own(db, ctx, data):
    row, duty = _find(db, ctx, data.get('id'))
    if role(ctx, row, (duty or {}).get('staffId', '')) != 'own':
        raise Refused('이 장은 볼 수만 있습니다.')
    if data.get('rev') != row['rev']:
        raise Conflict('다른 화면에서 이 장을 먼저 고쳤습니다. 닫았다가 다시 열어 확인해 주세요.')
    return row, duty


def _mine(ctx, row):
    """Whoever changes a sheet they have taken over is its writer from now on."""
    return {} if row['writer'] == ctx['uid'] else {'writer': ctx['uid'], 'writer_name': ctx['name'], 'taken': ''}


def add(db, ctx, data):
    duty = _duties(db).get(data.get('duty')) if isinstance(data.get('duty'), str) else None
    if not ctx['uid'] or not duty or duty.get('staffId') != ctx['uid']:
        raise Refused('내가 맡은 업무에만 장을 더할 수 있습니다.')
    return {'id': _add(db, duty['id'], _title(data.get('title') or duty['title']), ctx['uid'], ctx['name'])}


def save(db, ctx, data):
    row, _ = _own(db, ctx, data)
    body, more = clean(data.get('body')), {}
    if not isinstance(data.get('done', False), bool):
        raise ValueError('인수인계 장 형식이 올바르지 않습니다.')
    if data.get('done'):
        if body == EMPTY:
            raise ValueError('한 줄이라도 적은 뒤 [다 적었습니다]를 눌러 주세요.')
        more['done'] = 1
    if 'title' in data:
        more['title'] = _title(data['title'])
    _set(db, row, body=_dump(body), touched=int(body != EMPTY), saved=staff.today().isoformat(), **{**({'done': 0} if body == EMPTY else {}), **more}, **_mine(ctx, row))
    if data.get('done') and not db.execute("SELECT 1 FROM ho_sheets WHERE keeper=? AND asked<>'' AND done=0", (ctx['uid'],)).fetchone():
        db.execute("DELETE FROM rm_news WHERE staff_id=? AND tag='hoask:'", (ctx['uid'],))
    return {'id': row['id'], 'phone': bool(MOBILE.search(_dump(body)))}


def take(db, ctx, data):
    row, duty = _find(db, ctx, data.get('id'))
    if role(ctx, row, (duty or {}).get('staffId', '')) != 'next':
        raise Conflict('지금은 받을 수 있는 장이 아닙니다. 화면을 다시 열어 주세요.')
    _set(db, row, taken=staff.today().isoformat(), keeper=ctx['uid'], asked='', told=0)
    people = _people(db)
    if _active(people, row['keeper']):
        reminders.notify(db, row['keeper'], f'handover:{row["id"]}', '인수인계 장을 잘 받았다고 합니다', f'{row["title"]}: {ctx["name"]} 선생님')
    if not any(d['staffId'] == ctx['uid'] for _, d in waiting(db, people, _duties(db))):
        db.execute("DELETE FROM rm_news WHERE staff_id=? AND tag='hogive:'", (ctx['uid'],))
    return {'id': row['id']}


def _place(db, ctx, row, target):
    """Where a sheet may go: a duty of the 업무분장. The writer knows best where a part of their work went, the administrator decides."""
    duty = _duties(db).get(target) if isinstance(target, str) else None
    if not duty:
        raise ValueError('옮길 업무를 고르세요.')
    if db.execute('SELECT COUNT(*) FROM ho_sheets WHERE duty_id=? AND id<>?', (duty['id'], row['id'])).fetchone()[0] >= MAX_ON_DUTY:
        raise ValueError(f'업무 하나에 장은 {MAX_ON_DUTY}개까지 둘 수 있습니다.')
    return duty['id']


def _movable(db, ctx, data):
    row, duty = _find(db, ctx, data.get('id'))
    if role(ctx, row, (duty or {}).get('staffId', '')) != 'own' and not ctx['admin']:
        raise Refused('장을 적은 분과 관리자만 옮길 수 있습니다.')
    if data.get('rev') != row['rev']:
        raise Conflict('그사이 이 장이 바뀌었습니다. 닫았다가 다시 열어 확인해 주세요.')
    return row


def move(db, ctx, data):
    row = _movable(db, ctx, data)
    _set(db, row, duty_id=_place(db, ctx, row, data.get('to')), told=0)
    return {'id': row['id']}


def split(db, ctx, data):
    """Some lines go to a new sheet. The two free texts stand in both: nobody can tell by rule which sentence belongs where."""
    row = _movable(db, ctx, data)
    body, picked = json.loads(row['body']), data.get('rows')
    if not isinstance(picked, dict) or any(k not in ROWS or not isinstance(v, list) or any(isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < len(body[k]) for i in v) for k, v in picked.items()):
        raise ValueError('나눌 줄을 다시 골라 주세요.')
    if not any(picked.values()):
        raise ValueError('새 장으로 보낼 줄을 하나 이상 고르세요.')
    to = _place(db, ctx, {'id': ''}, data['to']) if data.get('to') else row['duty_id']
    part = {**body, **{k: [r for i, r in enumerate(body[k]) if i in picked.get(k, [])] for k in ROWS}}
    rest = {**body, **{k: [r for i, r in enumerate(body[k]) if i not in picked.get(k, [])] for k in ROWS}}
    new = _add(db, to, _title(data.get('title')), row['writer'], row['writer_name'], part, **{k: row[k] for k in ('keeper', 'asked', 'touched', 'done', 'taken', 'saved')})
    _set(db, row, body=_dump(rest))
    return {'id': new}


def delete(db, ctx, data):
    row = _movable(db, ctx, data)
    db.execute('DELETE FROM ho_sheets WHERE id=?', (row['id'],))
    staff.log_change(db, 'admin' if ctx['admin'] else ctx['uid'], 'duty', row['duty_id'] or '-', '인수인계 장 삭제', {'업무': row['title']}, {})
    return {}


def request(db, ctx, data):
    people = _people(db)
    if not isinstance(data.get('staffId'), str) or not _active(people, data['staffId']):
        raise ValueError('재직 중인 교직원을 고르세요.')
    if not any(d.get('staffId') == data['staffId'] for d in _duties(db).values()):
        raise ValueError('업무분장에 맡은 업무가 없는 분입니다.')
    return {'told': ask(db, settings(db), data['staffId'])}


ACTIONS = {'add': add, 'save': save, 'take': take, 'move': move, 'split': split, 'delete': delete}
ADMIN = {'days': save_days, 'request': request, 'remind': lambda db, ctx, data: {'told': remind(db, settings(db))}, 'tell': lambda db, ctx, data: {'told': give(db)},
         'next-upload': lambda db, ctx, data: dutynext.upload(db, data), 'next-set': lambda db, ctx, data: dutynext.change(db, data), 'next-drop': lambda db, ctx, data: dutynext.drop(db),
         'next-apply': lambda db, ctx, data: dutynext.now(db, ctx, data)}


def mutate(handler, db, path, data):
    ctx = context(handler, db)
    if ctx['tier'] == 'public':
        return handler.fail(401, '교직원 로그인이 필요합니다.')
    if not swaps._csrf(handler, db, swaps.context(handler, db)):
        return handler.fail(403, '요청 인증을 확인할 수 없습니다. 다시 로그인하세요.')
    if features.load(db)['staff'] == 'off':
        return handler.fail(404, '우리 학교는 학교 생활 안내를 쓰지 않습니다.')
    action = path.removeprefix('/api/handover/')
    if action in ADMIN and not ctx['admin']:
        return handler.fail(403, '관리자만 할 수 있습니다.')
    if action not in ACTIONS and action not in ADMIN:
        return handler.fail(404, '페이지를 찾을 수 없습니다.')
    try:
        db.execute('BEGIN IMMEDIATE')
        out = {**(ADMIN.get(action) or ACTIONS[action])(db, ctx, data)}
        if out.get('id'):
            out['sheet'] = view(db, ctx, *_find(db, ctx, out['id'])) if _seen(db, ctx, out['id']) else None
        out['list'] = listing(db, ctx)
        db.commit()
        return handler.reply(200, out)
    except (Conflict, Missing, Refused, ValueError) as e:
        db.rollback()
        return handler.fail(409 if isinstance(e, Conflict) else 404 if isinstance(e, Missing) else 403 if isinstance(e, Refused) else 400, str(e))


def _seen(db, ctx, sheet_id):
    try:
        return bool(_find(db, ctx, sheet_id))
    except Missing:
        return False


# ------------------------------------------------------------------ reads
def get(handler, db, path):
    ctx = context(handler, db)
    if ctx['tier'] == 'public':
        return handler.fail(401, '교직원 로그인을 하면 내 인수인계 장을 볼 수 있습니다.')
    if features.load(db)['staff'] == 'off':
        return handler.fail(404, '우리 학교는 학교 생활 안내를 쓰지 않습니다.')
    if path == '/api/handover/list':
        return handler.reply(200, listing(db, ctx))
    if path in ('/api/handover/next', '/api/handover/next.xlsx'):
        if not ctx['admin']:
            return handler.fail(403, '관리자만 볼 수 있습니다.')
        return handler.reply(200, dutynext.view(db)) if path.endswith('next') else devices.send_file(handler, dutynext.form(db), '다음_업무분장.xlsx', XLSX)
    try:
        row, duty = _find(db, ctx, parse_qs(urlsplit(handler.path).query).get('id', [''])[0])
    except Missing as e:
        return handler.fail(404, str(e))
    if path == '/api/handover/sheet':
        return handler.reply(200, view(db, ctx, row, duty))
    if path == '/api/handover/export.xlsx':
        return devices.send_file(handler, export_xlsx(db, row), f'인수인계_{row["title"]}.xlsx', XLSX)
    return handler.fail(404, '페이지를 찾을 수 없습니다.')


HEADS = {'left': ('할 일', '언제까지', '어디까지 했나'), 'year': ('언제', '할 일', '알아 둘 것'), 'where': ('어디', '자세한 자리', ''), 'who': ('누구', '무슨 일로', '연락')}


def export_xlsx(db, row):
    body, school, widths = json.loads(row['body']), tt._school_name(db), [26, 44, 44]
    rows = [[(f'{school + " " if school else ""}{row["title"]} 인수인계', 4)], [(f'적은 분 {row["writer_name"]}' + (f' · {row["saved"]}' if row['saved'] else ''), 7)]]
    for n, (part, name) in enumerate(PARTS.items(), 1):
        rows += [[], [(f'{n}. {name}', 4)]]
        if part in TEXTS:
            rows += [[(line, 7)] for line in (body[part] or '(적지 않음)').split('\n')]
        else:
            rows.append([(x, 1) for x in HEADS[part] if x])
            rows += [[(r[k], 2) for k, _ in ROWS[part]] for r in body[part]] or [[('(적지 않음)', 7)]]
    heights = {k: tt._row_height(r, widths, 20) for k, r in enumerate(rows) if len(r) > 1}
    return tt.write_xlsx([{'name': '인수인계', 'rows': rows, 'widths': widths, 'heights': heights, 'page': {'fit': True, 'portrait': True}}])
