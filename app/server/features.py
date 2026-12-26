"""Which parts of CampusView a school uses ("사용할 기능").

Every school installs the same package, so the administrator turns features on or off for their own
school. The setting decides what the screens show (menus, home tiles, search, map layers): turning a
feature off never deletes its data. CCTV is the exception that is also an access control: the server
leaves the cameras out of what it sends to anyone may_see_cameras() refuses.
"""
import json

KEY = 'features'
# feature -> allowed values. The first value is the default.
CHOICES = {
    'seats': ('on', 'off'),          # 실 배치도·선생님 자리
    'staff': ('on', 'off'),          # 학교 생활 안내
    'printers': ('on', 'off'),       # 프린터
    'assets': ('on', 'off'),         # 정보화기기·보관
    'cctv': ('staff', 'all', 'picked', 'admin', 'off'),  # CCTV: 로그인한 교직원만 / 누구나 / 권한을 받은 사람만(grants.py) / 관리자만 / 사용 안 함
    'timetable': ('on', 'off'),      # 시간표
    'reminders': ('on', 'off'),      # 기한 알림
    'booking': ('on', 'off'),        # 특별실 예약
    'faults': ('on', 'off'),         # 기기 고장 접수
    'loans': ('on', 'off'),          # 기기 대여
    'proctor': ('on', 'off'),        # 시험 감독 배정
    'duties': ('on', 'off'),         # 당번표
    'collect': ('on', 'off'),        # 자료 취합
    'minimum': ('off', 'on'),        # 최소 성취수준 보장지도: 고등학교에서만 쓰므로 켜야 나온다
}


def defaults():
    return {k: v[0] for k, v in CHOICES.items()}


def load(db):
    row = db.execute('SELECT value FROM settings WHERE key=?', (KEY,)).fetchone()
    saved = {}
    if row:
        try:
            saved = json.loads(row['value'])
        except ValueError:
            saved = {}
    out = defaults()
    if isinstance(saved, dict):
        out.update({k: v for k, v in saved.items() if k in CHOICES and v in CHOICES[k]})
    return out


grants = None                       # set by server.py


def may_see_cameras(db, tier, me=None):
    """tier: 'admin' | 'staff' | 'public', me: the signed-in teacher's row. An administrator always gets them: saving sends the whole map back."""
    choice = load(db)['cctv']
    return tier == 'admin' or choice == 'all' or (choice == 'staff' and tier == 'staff') \
        or (choice == 'picked' and grants.allowed(db, 'cctv', me))


def validate(data):
    """Return the cleaned settings, or None if anything is unknown or out of range."""
    if not isinstance(data, dict) or not data or any(k not in CHOICES for k in data):
        return None
    if any(not isinstance(v, str) or v not in CHOICES[k] for k, v in data.items()):
        return None
    return data


def get(handler, db):
    return handler.reply(200, {'features': load(db), 'choices': {k: list(v) for k, v in CHOICES.items()}, 'seesCameras': handler.sees_cameras(db)})


def save(handler, db, data):
    clean = validate(data.get('features'))
    if clean is None:
        return handler.fail(400, '사용할 기능 설정 형식이 올바르지 않습니다.')
    merged = {**load(db), **clean}
    db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (KEY, json.dumps(merged)))
    db.commit()
    return handler.reply(200, {'features': merged})
