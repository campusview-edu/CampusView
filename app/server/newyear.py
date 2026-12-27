"""새 학년 안내: what a school hands out in February, for the people it concerns.

Three things, all kept as ordinary records of staff.py (so saving, deleting and the change log are the ones already there):
  첫 주 체크리스트 (kind 'onboarding')  for everyone, or only for 새로 온 분 / 담임 / 부장교사; with a day when it has one
  올해 연수 (kind 'course')             what this school year asks for and until when. The school writes it from its own notices:
                                        names and hours of 의무연수 change every year, so none are written in code
  학교 생활 안내의 빈 자리 (SLOTS)       subjects most schools write down, shown as missing until somebody writes them

A tick is the teacher's own word, kept in staff_onboarding_done. A course may point at a 연수 이수증 collection; then a
certificate handed in there counts without a tick. Who is 새로 온 분 is also the teacher's own word ('@new'): nobody has
to enter it for them.

The school year turns on 1 February here, because that is when the next one is prepared. Ticks for 담임, 부장교사 and
anything with a day count for one school year only; the rest ('프린터 연결') stays ticked.
Standard library only.
"""
import json
from datetime import date

staff = grants = None

WHO = ('new', 'homeroom', 'head')         # '' is everyone
NEW = '@new'
SKIP = 'staffGuideSkip'
SOON_ITEM, SOON_COURSE = 7, 30            # days ahead that 홈 begins to count them

# (id, who, title, detail, target). Nothing here states a fact about a school.
PRESETS = [
    ('ny01', '', '올해 연수 확인', '올해 받을 연수와 기한을 봅니다. 마친 것은 이수증을 내거나 표시합니다.', 'courses'),
    ('ny02', '', '교과 평가계획과 진도 계획', '수업이 있는 선생님은 교과협의회에서 정해 담당 부서에 냅니다.', 'guides:학교 규정'),
    ('ny11', 'new', '인사 서류 내기', '교무실과 행정실에 낼 서류, 급여 계좌, 출입증을 확인합니다.', ''),
    ('ny12', 'new', '업무 시스템 소속 확인', 'NEIS와 K-에듀파인의 소속과 권한이 우리 학교로 바뀌었는지 봅니다.', ''),
    ('ny13', 'new', '주차와 급식', '차량 등록과 급식 신청 방법을 확인합니다.', 'guides'),
    ('ny14', 'new', '학교 규정 읽기', '출결, 평가, 생활 규정이 전에 있던 학교와 다를 수 있습니다.', 'guides:학교 규정'),
    ('ny21', 'homeroom', '교실과 학급 명단 확인', '학생 명단은 NEIS에서 봅니다. 책상과 의자 수, 고장 난 것이 있는지 봅니다.', 'rooms'),
    ('ny22', 'homeroom', '자리 배치와 청소 분담', '첫날 쓸 자리 배치표와 청소 구역을 정합니다.', ''),
    ('ny23', 'homeroom', '첫날 안내문과 임시 시간표', '등교 시각, 준비물, 첫 주 시간표를 적습니다.', 'calendar'),
    ('ny24', 'homeroom', '가정통신문과 조사서', '걷을 것과 나눠 주기만 할 것을 나누고, 걷을 날을 정합니다.', ''),
    ('ny25', 'homeroom', '출결 처리 방법 확인', '지각, 조퇴, 결석 때 받을 서류와 마감을 봅니다.', 'guides:학교 규정'),
    ('ny31', 'head', '부서 업무분장 확인', '빠진 업무나 담당이 빈 업무가 없는지 봅니다.', 'duties'),
    ('ny32', 'head', '부서 한 해 계획과 예산', '학사일정과 겹치지 않는지 보고 부서원과 나눕니다.', 'calendar'),
    ('ny33', 'head', '새로 온 부서원 맞이', '맡을 업무와 인수인계 장을 함께 봅니다.', 'duties'),
]
# (id, category, title, words that show it is already written, hint)
SLOTS = [
    ('grading', '학교 규정', '학업성적관리규정', ('성적관리', '학업성적'), '평가 방법, 결시와 재시험, 이의 신청을 적습니다.'),
    ('life', '학교 규정', '학생생활규정', ('생활규정', '학생생활'), '생활 지도 기준과 절차를 적습니다.'),
    ('attend', '학교 규정', '출결 처리', ('출결', '출석', '결석'), '지각, 조퇴, 결석 때 받을 서류와 마감을 적습니다.'),
    ('emergency', '학교 규정', '응급 환자와 재난 때 할 일', ('응급', '재난', '대피'), '먼저 연락할 곳과 모일 곳을 적습니다.'),
    ('visitor', '학교 규정', '민원과 학부모 상담', ('민원', '학부모상담'), '누가 먼저 받고 어디로 넘기는지 적습니다.'),
    ('approval', '결재라인', '위임전결규정', ('전결',), '어떤 문서를 어디까지 결재받는지 적습니다.'),
    ('leave', '결재라인', '복무 신청', ('복무', '연가', '출장'), '연가, 출장, 병가를 올리는 순서를 적습니다.'),
    ('daily', '기타', '주차와 급식', ('주차', '급식'), '차량 등록과 급식 신청 방법을 적습니다.'),
]


def bind(staff_module, grants_module):
    global staff, grants
    staff, grants = staff_module, grants_module


def year_of(day):
    return day.year if day.month >= 2 else day.year - 1


def _day(text):
    return date.fromisoformat(text) if text else None


def day_of(kind, item):
    return _day(item.get('due') if kind == 'course' else item.get('date'))


def counts(kind, item, done_at):
    """Whether a tick made at done_at is still good for this item."""
    day = day_of(kind, item)
    if not day and item.get('who') not in ('homeroom', 'head'):
        return True
    return date.fromisoformat(staff.local_day(done_at)) >= date(year_of(day or staff.today()), 1, 1)


def current(kind, item):
    """An item of an earlier school year waits for its new day; only the administrator still sees it."""
    day = day_of(kind, item)
    return not day or year_of(day) >= year_of(staff.today())


def concerns(item, person, fresh):
    who = item.get('who')
    return (not who or who == 'new' and fresh or who == 'homeroom' and bool(person.get('homeroom'))
            or who == 'head' and grants.HEAD in (person.get('position') or ''))


def items(db):
    return [(kind, i) for kind in ('onboarding', 'course') for i in staff.records(db, kind)]


def proofs(db, courses):
    """{course id: {staff ids}} from certificates. Where the collection lists this very course, only a certificate for it counts."""
    out = {}
    for c in courses:
        if not c.get('collection'):
            continue
        key = staff.training.course_key(c['title'])
        same = db.execute('SELECT id FROM tr_courses WHERE collection_id=? AND key=?', (c['collection'], key)).fetchone()
        rows = db.execute('SELECT DISTINCT f.staff_id, f.uploaded_at FROM tr_files f JOIN tr_file_courses x ON x.file_id=f.id WHERE x.course_id=?', (same['id'],)) if same \
            else db.execute('SELECT DISTINCT staff_id, uploaded_at FROM tr_files WHERE collection_id=?', (c['collection'],))
        out[c['id']] = {r['staff_id'] for r in rows if counts('course', c, r['uploaded_at'])}
    return out


def state(db, uid, person):
    """What the signed-in teacher has done, and how much is due soon."""
    marks = {r['item_id']: r['done_at'] for r in db.execute('SELECT item_id, done_at FROM staff_onboarding_done WHERE staff_id=?', (uid,))}
    now, every = staff.today(), items(db)
    fresh = NEW in marks and date.fromisoformat(staff.local_day(marks[NEW])) >= date(year_of(now), 1, 1)
    done = [i['id'] for kind, i in every if i['id'] in marks and counts(kind, i, marks[i['id']])]
    proof = [cid for cid, people in proofs(db, [i for kind, i in every if kind == 'course']).items() if uid in people]
    soon = 0
    for kind, i in every:
        day = day_of(kind, i)
        soon += bool(day and current(kind, i) and concerns(i, person, fresh) and i['id'] not in done and i['id'] not in proof
                     and (day - now).days <= (SOON_COURSE if kind == 'course' else SOON_ITEM))
    return {'done': done, 'proof': proof, 'fresh': fresh, 'soon': soon}


def mark(db, uid, item, done):
    """False when there is no such item."""
    if item != NEW and not db.execute("SELECT 1 FROM staff_records WHERE kind IN ('onboarding','course') AND id=?", (item,)).fetchone():
        return False
    db.execute('DELETE FROM staff_onboarding_done WHERE staff_id=? AND item_id=?', (uid, item))
    if done:
        db.execute('INSERT INTO staff_onboarding_done VALUES(?,?,?)', (uid, item, staff.now()))
    return True


def add_presets(db, by):
    """The usual items that are not there yet, neither under their id nor under the same title."""
    have = {i['id'] for i in staff.records(db, 'onboarding')} | {i['title'] for i in staff.records(db, 'onboarding')}
    new = [p for p in PRESETS if p[0] not in have and p[2] not in have][:max(0, staff.LIMITS['onboarding'] - len(staff.records(db, 'onboarding')))]
    for order, (rid, who, title, detail, target) in enumerate(new, 20):
        pub, _ = staff.clean_record('onboarding', {'title': title, 'detail': detail, 'target': target, 'who': who, 'order': order}, db)
        db.execute('INSERT INTO staff_records VALUES(?,?,?,?,?,?)', ('onboarding', rid, staff._dump(pub), None, staff.now(), by))
    return len(new)


def _skipped(db):
    row = db.execute('SELECT value FROM settings WHERE key=?', (SKIP,)).fetchone()
    return json.loads(row['value']) if row else []


def gaps(db):
    text = [(g['title'] + ' ' + g.get('tags', '')).replace(' ', '') for g in staff.records(db, 'guide')]
    skip = _skipped(db)
    return [{'id': i, 'category': c, 'title': t, 'hint': hint, 'skip': i in skip} for i, c, t, words, hint in SLOTS
            if not any(w in x for w in words for x in text)]


def set_skip(db, ids):
    if not isinstance(ids, list) or any(x not in [s[0] for s in SLOTS] for x in ids):
        raise ValueError('안내 항목을 다시 골라 주세요.')
    db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (SKIP, json.dumps(sorted(set(ids)))))


def board(db):
    """For the administrator: who still has each course of this school year to do."""
    courses = [c for c in staff.records(db, 'course') if current('course', c)]
    marks, proof = {}, proofs(db, courses)
    for r in db.execute('SELECT staff_id, item_id, done_at FROM staff_onboarding_done'):
        marks[(r['staff_id'], r['item_id'])] = r['done_at']
    people = [p for p in staff.staff_public(db) if p.get('active') is not False]
    start = date(year_of(staff.today()), 1, 1)
    fresh = {p['id'] for p in people if (p['id'], NEW) in marks and date.fromisoformat(staff.local_day(marks[(p['id'], NEW)])) >= start}
    out = []
    for c in courses:
        mine = [p for p in people if concerns(c, p, p['id'] in fresh)]
        left = [p for p in mine if p['id'] not in proof.get(c['id'], ()) and
                not ((p['id'], c['id']) in marks and counts('course', c, marks[(p['id'], c['id'])]))]
        out.append({'id': c['id'], 'total': len(mine), 'left': [{'id': p['id'], 'name': p['name'], 'dept': p.get('dept', '')} for p in left]})
    return out


def collections(db):
    return [{'id': r['id'], 'title': r['title']} for r in db.execute(
        'SELECT id, title FROM tr_collections WHERE id NOT IN (SELECT collection_id FROM tr_deleted) ORDER BY created_at DESC')]
