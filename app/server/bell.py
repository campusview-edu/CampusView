"""수업 전 알림: a teacher who asks for it is told a few minutes before each of their own lessons.

Nothing is stored but the wish itself. The notice exists only from some minutes before the lesson until it starts, so the
tray program, which reads its notices every minute and closes what is gone, shows it and takes it away by itself: no new
version of the tray is needed. The lesson comes from the timetable in use with the approved swaps and covers of today, and
which days have lessons is what 시수 점검 says (방학·공휴일·휴업일, 시험, 수업 요일을 바꾼 날). Off until the teacher turns it on.

my_weeks() is the same reading for a program that shows the teacher's own timetable (업무데스크 오르빗): this week and the
next, never a lesson or a name of anybody else, because that program can put what it knows into a question to an AI.
Standard library only, no network.
"""
import hashlib
from datetime import date, datetime, timedelta

CHOICES = (0, 3, 5, 10)
tt = swaps = hours = features = None


def bind(timetable_module, swaps_module, hours_module, features_module):
    global tt, swaps, hours, features
    tt, swaps, hours, features = timetable_module, swaps_module, hours_module, features_module


def initialize(db):
    db.execute("CREATE TABLE IF NOT EXISTS rm_bell(staff_id TEXT PRIMARY KEY, minutes INTEGER NOT NULL, acked TEXT NOT NULL DEFAULT '')")


def _row(db, uid):
    return db.execute('SELECT minutes, acked FROM rm_bell WHERE staff_id=?', (uid,)).fetchone()


def state(db, uid):
    """What the settings show, or None when the school does not use the timetable here."""
    if features.load(db)['timetable'] == 'off':
        return None
    row = _row(db, uid)
    return {'minutes': row['minutes'] if row else 0, 'choices': CHOICES, 'ready': any(tt.settings(db)['times']) and bool(tt.version(db, status='current'))}


def choose(db, uid, minutes):
    if isinstance(minutes, bool) or minutes not in CHOICES:
        raise ValueError('수업 몇 분 전에 알릴지 다시 고르세요.')
    db.execute('INSERT INTO rm_bell(staff_id, minutes) VALUES(?,?) ON CONFLICT(staff_id) DO UPDATE SET minutes=excluded.minutes', (uid, minutes))


def held(db, first, last):
    """({date: every lesson really held that day}, the plan): calendar first, then the swaps of the day. None on a day without any."""
    plan, out = swaps.build_plan(db)[0], {}
    grades = {x['grade'] for xs in plan.by_day.values() for x in xs}
    days = hours.calendar(db, {**hours.settings(db), 'from': first.isoformat(), 'to': last.isoformat()}, grades, tt.settings(db)['days'])[0]
    for iso, row in days.items():
        own, found = date.fromisoformat(iso).weekday(), []
        for grade, (kind, weekday) in row.items():
            if kind == 'lesson':     # 「월요일 수업을 하는 화요일」 follows that weekday; swaps are written for the date's own weekday
                found += [x for x in (plan.day(iso) if weekday == own else plan.by_day.get(weekday, [])) if x['grade'] == grade]
        out[iso] = found if any(kind == 'lesson' for kind, _ in row.values()) else None
    return out, plan


def lessons(db, day):
    return held(db, day, day)[0][day.isoformat()] or []


def _cells(found, uid):
    """The teacher's own lessons, one cell per period: a lesson with several classes is one cell."""
    out = {}
    for x in found:
        if x['teacher'] and swaps.key_of(x) == uid:
            c = out.setdefault(x['period'], {'period': x['period'], 'classes': [], 'subjects': [], 'block': x['block'], 'changed': False})
            c['classes'] += [x['cls']] if x['cls'] and x['cls'] not in c['classes'] else []
            c['subjects'] += [x['subject']] if x['subject'] and x['subject'] not in c['subjects'] else []
            c['changed'] |= bool(x.get('changed'))
    return [out[p] for p in sorted(out)]


def my_weeks(db, uid, today):
    """{ready: False}, or the teacher's weekly timetable and what is really held in this week and the next (on a Sunday, from tomorrow)."""
    if features.load(db)['timetable'] == 'off' or not tt.version(db, status='current'):
        return {'ready': False}
    s = tt.settings(db)
    monday = today + timedelta(days=1) if today.weekday() == 6 else today - timedelta(days=today.weekday())
    days, plan = held(db, monday, monday + timedelta(days=13))
    week = plan.week_of(monday.isoformat())
    return {'ready': True, 'days': s['days'], 'times': s['times'], 'length': s['length'],
            'week': [_cells(week.get(d, []), uid) for d in range(s['days'])],
            'dates': [{'date': iso, 'off': found is None, 'lessons': _cells(found or [], uid)}
                      for iso, found in days.items() if date.fromisoformat(iso).weekday() < s['days']]}


def alerts(db, uid, now):
    """At most one notice: the teacher's lesson that starts within the minutes they chose."""
    row = _row(db, uid)
    if not row or not row['minutes'] or features.load(db)['timetable'] == 'off':
        return []
    s = tt.settings(db)
    for period, at in enumerate(s['times'], 1):
        start = datetime(now.year, now.month, now.day, int(at[:2]), int(at[3:])) if at else None
        if not start or not start - timedelta(minutes=row['minutes']) <= now < start:
            continue
        mine = [x for x in lessons(db, now.date()) if x['period'] == period and x['teacher'] and swaps.key_of(x) == uid]
        if not mine:
            continue
        room_list, room_of = tt.rooms_for(db, s)
        rooms = {r['id']: r['name'] for r in room_list}
        classes = list(dict.fromkeys(x['cls'] for x in mine if x['cls']))
        subjects = list(dict.fromkeys(x['subject'] for x in mine if x['subject']))
        places = list(dict.fromkeys(filter(None, (rooms.get(room_of(x), '') for x in mine))))
        note = [f'장소: {", ".join(places[:3])}'] if places else []
        if any(x.get('changed') for x in mine):
            note.append('교체·보강으로 바뀐 수업입니다.')
        title = ' '.join(filter(None, (f'{period}교시', ', '.join(classes[:4]) + (f' 외 {len(classes) - 4}반' if len(classes) > 4 else ''), ', '.join(subjects[:2]))))
        # The same words give the same key: a swap approved in these minutes is told again even after [확인].
        key = hashlib.sha256('|'.join((uid, now.date().isoformat(), title, *note)).encode()).hexdigest()[:20]
        if key != row['acked']:
            return [{'key': key, 'id': key, 'news': True, 'title': title[:80], 'note': '\n'.join(note), 'dateText': f'{at} 시작', 'when': '곧 수업',
                     'owner': 'CampusView', 'own': False, 'over': False, 'acked': False}]
    return []


def ack(db, uid, keys, now):
    for a in alerts(db, uid, now):
        if a['key'] in keys:
            db.execute('UPDATE rm_bell SET acked=? WHERE staff_id=?', (a['key'], uid))
