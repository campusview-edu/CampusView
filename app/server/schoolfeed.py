"""What a connected 업무데스크 오르빗 receives instead of asking NEIS itself: one school, one key, on this server.

  GET /api/agent/school                학교 정보, 학사일정 (staff.py records, as the school corrected them), 급식
  GET /api/agent/school/class?cls=2-4  this week and the next of one class, as really held (bell.held): 과목 only, no teacher

급식 is the one thing CampusView does not keep otherwise. It is fetched from NEIS with the school and the key of alerts.py,
kept under one settings key, and renewed in the background when somebody asks and it has grown old. Nobody waits for NEIS:
the answer always carries what is there now, 'pending' while the first fetch runs, and the error when NEIS refused.
The key itself never leaves the server. Standard library only.
"""
import sys
import threading
import time
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

alerts = staff = tt = bell = features = None

KEY = 'neisFeed'
RENEW, RETRY = 6 * 3600, 1800                    # seconds: a good answer, a failed one
BACK, AHEAD, KEYLESS_AHEAD = 14, 45, 13          # days of 급식; without a key NEIS gives five rows, so one request a day
EVENTS_AHEAD = 400
MEAL = 'mealServiceDietInfo'


def RUN(work):                                   # tests replace this
    threading.Thread(target=work, daemon=True).start()


_busy = set()
_lock = threading.Lock()


def bind(alerts_module, staff_module, timetable_module, bell_module, features_module):
    global alerts, staff, tt, bell, features
    alerts, staff, tt, bell, features = alerts_module, staff_module, timetable_module, bell_module, features_module


def _fetch(school, key, day):
    """({학교 정보}, {date: [급식]}, from, to), straight from NEIS. Raises alerts.NeisError."""
    ids = {'ATPT_OFCDC_SC_CODE': school['office'], 'SD_SCHUL_CODE': school['code']}
    s = alerts._s
    row = next(iter(alerts.neis_rows('schoolInfo', ids, key)), {})
    info = {'kind': s(row.get('SCHUL_KND_SC_NM'), 20), 'tel': s(row.get('ORG_TELNO'), 30), 'homepage': s(row.get('HMPG_ADRES'), 120),
            'address': f'{s(row.get("ORG_RDNMA"), 120)} {s(row.get("ORG_RDNDA"), 80)}'.strip()}
    lo, hi = (day - timedelta(days=BACK), day + timedelta(days=AHEAD)) if key else (day, day + timedelta(days=KEYLESS_AHEAD))
    if key:
        rows = alerts.neis_rows(MEAL, {**ids, 'MLSV_FROM_YMD': f'{lo:%Y%m%d}', 'MLSV_TO_YMD': f'{hi:%Y%m%d}'}, key)
    else:
        rows = [r for n in range((hi - lo).days + 1) for r in alerts.neis_rows(MEAL, {**ids, 'MLSV_YMD': f'{lo + timedelta(days=n):%Y%m%d}'}, key)]
    days = {}
    for r in rows:
        ymd, dishes = s(r.get('MLSV_YMD'), 8), s(r.get('DDISH_NM'), 1500)
        iso = f'{ymd[:4]}-{ymd[4:6]}-{ymd[6:]}'
        if alerts.YMD.fullmatch(ymd) and dishes and lo.isoformat() <= iso <= hi.isoformat():
            days.setdefault(iso, []).append({'kind': s(r.get('MMEAL_SC_NM'), 10), 'dishes': dishes, 'cal': s(r.get('CAL_INFO'), 30)})
    return info, days, lo.isoformat(), hi.isoformat()


def _same(kept, school, key):
    return bool(kept) and kept.get('code') == school['code'] and kept.get('office') == school['office'] and kept.get('keyed') == bool(key)


def renew(store):
    """Ask NEIS once and keep the answer. A failure keeps what was there and says why."""
    with store.connect() as db:
        school, key, kept = alerts._setting(db, alerts.NEIS_SCHOOL), alerts.neis_key(db, store.staff_vault), alerts._setting(db, KEY)
    if not school:
        return
    out = {**(kept if _same(kept, school, key) else {}), 'office': school['office'], 'code': school['code'], 'keyed': bool(key), 'tried': time.time()}
    try:
        info, days, lo, hi = _fetch(school, key, alerts.today())
        out.update(info=info, days=days, **{'from': lo, 'to': hi}, at=alerts.now(), error='')
    except alerts.NeisError as e:
        out['error'] = str(e)
    except Exception as e:                       # a broken answer: wait like after any failure, not ask every minute
        print(f'급식 자료를 갱신하지 못했습니다: {type(e).__name__}', file=sys.stderr)
        out['error'] = 'NEIS 응답을 받다가 끊겼습니다. 잠시 뒤 다시 받습니다.'
    with store.connect() as db:
        if alerts._setting(db, alerts.NEIS_SCHOOL) == school:        # another school may have been chosen meanwhile
            alerts._put(db, KEY, out)
            db.commit()


def _renew_later(store):
    name = str(store.path)
    with _lock:
        if name in _busy:
            return
        _busy.add(name)

    def work():
        try:
            renew(store)
        finally:
            with _lock:
                _busy.discard(name)
    RUN(work)


def _kept(db, store, school):
    key = alerts.neis_key(db, store.staff_vault)
    kept = alerts._setting(db, KEY)
    kept = kept if _same(kept, school, key) else {}
    if not 0 <= time.time() - kept.get('tried', 0) < (RETRY if kept.get('error') else RENEW):
        _renew_later(store)
    return kept


def feed(db, store):
    day = alerts.today()
    lo, hi = alerts.school_year(day)[0], day + timedelta(days=EVENTS_AHEAD)
    events = [{k: e.get(k, '') for k in ('start', 'end', 'title', 'category', 'note')} for e in staff.records(db, 'event')
              if (e.get('end') or e['start']) >= lo.isoformat() and e['start'] <= hi.isoformat()]
    out = {'school': None, 'meals': None, 'from': lo.isoformat(), 'to': hi.isoformat(), 'events': sorted(events, key=lambda e: (e['start'], e['title']))}
    school = alerts._setting(db, alerts.NEIS_SCHOOL)
    if school:
        kept = _kept(db, store, school)
        info = kept.get('info', {})
        out['school'] = {'atpt': school['office'], 'atptName': school.get('officeName', ''), 'code': school['code'], 'name': school['name'],
                         'kind': info.get('kind', ''), 'address': info.get('address') or school.get('address', ''),
                         'tel': info.get('tel', ''), 'homepage': info.get('homepage', '')}
        out['meals'] = {'pending': not kept, 'error': kept.get('error', ''), 'at': kept.get('at', ''), 'from': kept.get('from', ''), 'to': kept.get('to', ''),
                        'days': [{'date': d, 'meals': m} for d, m in sorted(kept.get('days', {}).items())]}
    return out


def class_weeks(db, cls):
    """{ready: False}, or what one class is taught this week and the next."""
    if features.load(db)['timetable'] == 'off' or not tt.version(db, status='current'):
        return {'ready': False}
    day = alerts.today()
    monday = day + timedelta(days=1) if day.weekday() == 6 else day - timedelta(days=day.weekday())
    last, rows = monday + timedelta(days=13), []
    held = bell.held(db, monday, last)[0]
    if cls not in tt.known_classes(db):
        return {'ready': False}
    for iso, found in held.items():
        cells = {}
        for x in found or []:
            if x['cls'] == cls and x['subject'] and x['subject'] not in cells.setdefault(x['period'], []):
                cells[x['period']].append(x['subject'])
        rows += [{'date': iso, 'period': p, 'subject': ' / '.join(names[:6])} for p, names in sorted(cells.items()) if names]
    return {'ready': True, 'from': monday.isoformat(), 'to': last.isoformat(), 'rows': rows}


def agent_get(handler, db, path):
    """The caller has already been checked by reminders.agent_get."""
    if path == '/api/agent/school':
        return handler.reply(200, feed(db, handler.store))
    if path == '/api/agent/school/class':
        return handler.reply(200, class_weeks(db, parse_qs(urlsplit(handler.path).query).get('cls', [''])[0][:10]))
    return handler.fail(404, '요청한 기능이 없습니다.')


def state(db):
    """For the administrator's NEIS box."""
    kept, school = alerts._setting(db, KEY) or {}, alerts._setting(db, alerts.NEIS_SCHOOL) or {}
    return {'at': kept.get('at', ''), 'error': kept.get('error', '')} if kept and kept.get('code') == school.get('code') else None
