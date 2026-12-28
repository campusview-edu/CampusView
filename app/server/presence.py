"""근무 조건: when somebody who is not at the school all week is here for more than their own lessons.

A teacher who also works at another school (순회교사) or comes for a few hours (시간강사) must not be offered a cover lesson or an
exam room on a day they are away; some of them do stay for a whole day once a week. For each person and weekday:

  not written     here all day (everybody starts like this)
  [first, last]   here from this period to that one
  []              only for their own lessons, or not at all

Only the timetable officer and the administrator see and change it. swaps.py puts these people last and proctor.py leaves
them out. Standard library only, no network.
"""
import json
from datetime import date

KEY = 'presence'
staff = tt = None


def bind(staff_module, timetable_module):
    global staff, tt
    staff, tt = staff_module, timetable_module


def load(db):
    row = db.execute('SELECT value FROM settings WHERE key=?', (KEY,)).fetchone()
    try:
        return json.loads(row['value']) if row else {}
    except ValueError:
        return {}


def here(rules, who, iso, first, last=None):
    """Is this person at the school from the first to the last of these periods?"""
    day = rules.get(who, {}).get(str(date.fromisoformat(iso).weekday()))
    return day is None or (bool(day) and day[0] <= first and (last or first) <= day[1])


def listing(db):
    rules, days = load(db), tt.settings(db)['days']
    people = [p for p in staff.staff_public(db) if p.get('active') is not False]
    parts = lambda p: ' '.join(str(p.get(k) or '') for k in ('position', 'dept', 'subject'))
    out = [{'id': p['id'], 'name': p['name'], 'about': ' · '.join(dict.fromkeys(v for v in (p.get('subject'), p.get('position')) if v)),
            'likely': any(w in parts(p) for w in ('강사', '순회', '겸임', '시간제')), 'days': rules.get(p['id'], {})} for p in people]
    return {'days': days, 'periods': tt.MAX_PERIODS, 'people': sorted(out, key=lambda p: (not p['days'], not p['likely'], p['name'], p['id']))}


def save(db, data):
    """data: {staff id: {weekday: [] | [first, last]}} of everyone with a rule."""
    if not isinstance(data, dict) or len(data) > 500:
        raise ValueError('근무 조건 형식이 올바르지 않습니다.')
    known, out = {p['id']: p['name'] for p in staff.staff_public(db)}, {}
    for who, days in data.items():
        if who not in known or not isinstance(days, dict):
            raise ValueError('교직원 명렬에 없는 분이 있습니다. 화면을 새로 고친 뒤 다시 저장하세요.')
        for d, span in days.items():
            if d not in ('0', '1', '2', '3', '4', '5') or not isinstance(span, list) or len(span) not in (0, 2) \
                    or any(isinstance(p, bool) or not isinstance(p, int) or not 1 <= p <= tt.MAX_PERIODS for p in span) or (span and span[0] > span[1]):
                raise ValueError(f'{known[who]} 선생님의 요일별 교시를 다시 확인하세요.')
        if days:
            out[who] = days
    db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (KEY, json.dumps(out, ensure_ascii=False)))
    return out
