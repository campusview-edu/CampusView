"""Campus View: offline-capable, same-origin server using Python standard library."""
from contextlib import contextmanager
import argparse
import base64
import binascii
import functools
import gzip
import hashlib
import hmac
import http.client
import ipaddress
import json
import math
import mimetypes
import os
import re
import secrets
import socket
import sqlite3
import ssl
import sys
import threading
import time
from datetime import datetime, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit, parse_qs

ROOT = Path(__file__).resolve().parent.parent
import importlib.util
_limits_spec = importlib.util.spec_from_file_location('campus_limits', ROOT / 'server/limits.py')
limits = importlib.util.module_from_spec(_limits_spec)
_limits_spec.loader.exec_module(limits)
sys.modules['campus_limits'] = limits
_plan_spec = importlib.util.spec_from_file_location('campus_plans', ROOT / 'server/plans.py')
plans = importlib.util.module_from_spec(_plan_spec)
_plan_spec.loader.exec_module(plans)
_device_spec = importlib.util.spec_from_file_location('campus_devices', ROOT / 'server/devices.py')
devices = importlib.util.module_from_spec(_device_spec)
_device_spec.loader.exec_module(devices)
_update_spec = importlib.util.spec_from_file_location('campus_updates', ROOT / 'server/updates.py')
updates = importlib.util.module_from_spec(_update_spec)
_update_spec.loader.exec_module(updates)
_installer_spec = importlib.util.spec_from_file_location('campus_update_install', ROOT / 'server/update_install.py')
update_install = importlib.util.module_from_spec(_installer_spec)
_installer_spec.loader.exec_module(update_install)
_staff_spec = importlib.util.spec_from_file_location('campus_staff', ROOT / 'server/staff.py')
staff = importlib.util.module_from_spec(_staff_spec)
_staff_spec.loader.exec_module(staff)
_features_spec = importlib.util.spec_from_file_location('campus_features', ROOT / 'server/features.py')
features = importlib.util.module_from_spec(_features_spec)
_features_spec.loader.exec_module(features)
_timetable_spec = importlib.util.spec_from_file_location('campus_timetable', ROOT / 'server/timetable.py')
timetable = importlib.util.module_from_spec(_timetable_spec)
_timetable_spec.loader.exec_module(timetable)
timetable.bind(staff)
_swaps_spec = importlib.util.spec_from_file_location('campus_swaps', ROOT / 'server/swaps.py')
swaps = importlib.util.module_from_spec(_swaps_spec)
_swaps_spec.loader.exec_module(swaps)
swaps.bind(timetable, staff)
_alerts_spec = importlib.util.spec_from_file_location('campus_alerts', ROOT / 'server/alerts.py')
alerts = importlib.util.module_from_spec(_alerts_spec)
_alerts_spec.loader.exec_module(alerts)
alerts.bind(timetable, staff)
def _module(name):
    spec = importlib.util.spec_from_file_location('campus_' + name, ROOT / f'server/{name}.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
server_names = _module('names')
reminders = _module('reminders')
reminders.bind(staff)
swaps.features = features
swaps.reminders = timetable.reminders = reminders      # timetable changes are told through the teachers' notices
hours = _module('hours')
hours.bind(timetable, staff, swaps)
bell = _module('bell')
bell.bind(timetable, swaps, hours, features)
reminders.bell = bell          # a teacher's notices also hold the lesson about to start
schoolfeed = _module('schoolfeed')
schoolfeed.bind(alerts, staff, timetable, bell, features)
reminders.schoolfeed = alerts.schoolfeed = schoolfeed
bookings = _module('bookings')
bookings.bind(timetable, staff, swaps, reminders, features)
bookings.hours = swaps.hours = hours
timetable.swaps = swaps
swaps.bookings = timetable.bookings = staff.bookings = bookings          # a changed timetable may land on a booked room
maker = _module('maker')
curriculum = _module('curriculum')
curriculum.bind(timetable, staff, maker)
elective_solve = _module('elective_solve')
elective_check = _module('elective_check')
elective = _module('elective')
elective.bind(timetable, maker, curriculum, elective_solve, elective_check)
maker.bind(timetable, staff, curriculum, elective)
training = _module('training')
training.bind(staff, reminders)
backups = _module('backups')
pcs = _module('pcs')
pcs.bind(staff, devices, reminders, features)
roster = _module('roster')
roster.bind(staff, timetable)
grants = _module('grants')
demo = _module('demo')
setup = _module('setup')
setup.bind(timetable, grants, staff)
grants.bind(staff, timetable, features)
collect = _module('collect')
collect.bind(staff, reminders, training, grants, features, timetable)
faults = _module('faults')
faults.bind(staff, devices, reminders, features, grants, _module('relay'), pcs, timetable)
staff.timetable = timetable        # a new teacher finds the lessons already under their name
staff.grants = features.grants = timetable.grants = grants
homes = _module('homes')
homes.bind(staff)
loans = _module('loans')
loans.bind(staff, devices, reminders, features, faults, swaps)
staff.reminders = reminders
staff.loans = reminders.loans = loans          # whoever reads their notices is told what is due back
proctor = _module('proctor')
proctor.bind(timetable, staff, swaps, reminders, features, devices)
staff.proctor = proctor
duties = _module('duties')
duties.bind(timetable, staff, swaps, bookings, reminders, features, devices, proctor)
minimum = _module('minimum')
minimum.bind(timetable, staff, hours, reminders, features, grants)
presence = _module('presence')
presence.bind(staff, timetable)
swaps.presence = proctor.presence = presence
handover = _module('handover')
handover.bind(timetable, staff, swaps, reminders, features, devices)
handover.dutynext = _module('dutynext')
handover.dutynext.bind(staff, handover, devices)
staff.handover = handover
staff.newyear = _module('newyear')
staff.newyear.bind(staff, grants)
staff.training = training
staff.duties = reminders.duties = duties       # whoever reads their notices is told of tomorrow's duty
reset = _module('reset')
reset.bind(staff, handover, faults, maker, backups, devices, setup, update_install, plans)
SCHEMA = 'campusview-v3'
# 예전(v2) 백업·저장본을 알아보기 위한 식별자 값이다. 학교 이름(지명)과 무관하며, 값을 바꾸면 옛 백업을 못 읽는다.
LEGACY_SCHEMA = 'geoje-jungang-v2'
# 층 번호(1.2.8~): 지하 -1~-5, 지상 1~20, 옥상 99, 실외 0 (상한은 limits.py 한 곳). 지하층 수는 건물마다 bf로 정한다.
# 예전 v2 자료는 지하가 B·D동 한 층뿐이고 옥상이 5였다. upgrade_state가 v3로 바꾼다.
ROOF = limits.ROOF
FLOORS = limits.FLOORS

# 건물·통로 id는 학교가 정하는 설정 데이터다. 형식만 검사하고, 어떤 id가 있어야 하는지는 정하지 않는다.
PART_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}')
# 건물·통로 id로 쓸 수 없는 예약어('all'은 화면 필터용). CCTV 위치(b)로 건물·통로 외에 허용하는 값은 CAMERA_EXTRA_PLACES뿐이다(app.js partIdSet과 같다).
RESERVED_IDS = frozenset(('outside', 'unknown', 'all'))
CAMERA_EXTRA_PLACES = frozenset(('outside', 'unknown'))
INTERIOR_KEY = re.compile(r'(' + PART_ID.pattern + r'):' + limits.floor_regex(outdoor=False))
CONN_INTERIOR_KEY = re.compile(r'conn-(0|[1-9][0-9]{0,5}):' + limits.floor_regex(outdoor=False, roof=False, basement=False))
# 구조가 없거나 비어 있는 시드를 위한 최소 기본: 건물 1개, 통로 0개.
MINIMAL_STRUCTURE = {'buildings': [{'id': 'main', 'name': '본관', 'x': 30, 'y': 40, 'w': 40, 'd': 10, 'fs': [1]}], 'connections': []}
# v2 옛 자료 전용: 그때는 지하가 B·D동 한 층뿐이었다. 일반 구조 검증과는 무관하다.
LEGACY_V2_BASEMENT_IDS = ('B', 'D')


def part_id_ok(v):
    return isinstance(v, str) and bool(PART_ID.fullmatch(v)) and v not in RESERVED_IDS and not re.fullmatch(r'conn-[0-9]+', v)


def interior_key_ok(key, building_ids, conn_count):
    """interiors 키: '<건물 id>:<층>' 또는 'conn-<통로 번호>:<층>'. 건물·통로는 구조에 있어야 한다."""
    if not isinstance(key, str):
        return False
    m = CONN_INTERIOR_KEY.fullmatch(key)
    if m:
        return int(m[1]) < conn_count
    m = INTERIOR_KEY.fullmatch(key)
    return bool(m) and m[1] in building_ids


def upgrade_state(data):
    """v2 자료(옥상=5, 지하는 B·D동만)를 v3로 바꾼 사본을 돌려준다. v2가 아니면 그대로 돌려준다.

    옛 자료 전용 변환이다. 건물 id 'B'·'D'는 v2 시절 자료에만 쓰는 값이며 v3 검증은 id를 가리지 않는다."""
    if not isinstance(data, dict) or data.get('schema') != LEGACY_SCHEMA:
        return data
    out = json.loads(json.dumps(data))
    out['schema'] = SCHEMA
    for c in out.get('cameras') if isinstance(out.get('cameras'), list) else []:
        if isinstance(c, dict) and type(c.get('f')) is int and c['f'] == 5:
            c['f'] = ROOF
    structure = out.get('structure')
    if isinstance(structure, dict) and isinstance(structure.get('buildings'), list):
        for b in structure['buildings']:
            if isinstance(b, dict) and b.get('id') in LEGACY_V2_BASEMENT_IDS and 'bf' not in b:
                b['bf'] = 1
    if isinstance(out.get('interiors'), dict):
        out['interiors'] = {(k[:-2] + ':' + str(ROOF) if isinstance(k, str) and k.endswith(':5') else k): v
                            for k, v in out['interiors'].items()}
    return out

MAX_BODY = 48 * 1024 * 1024
MAX_OUTSIDE = 64 * 1024        # 로그인하지 않은 쪽이 보내는 것(로그인·연결 번호)은 몇백 바이트다
TRIAL_UPLOAD_SLOTS = 2       # 체험 학교가 한꺼번에 올릴 수 있는 수. 실제 학교의 자리(training.UPLOAD_SLOTS)와 따로 셉니다
HEADER_WAIT = 20                # 연결만 해 두고 요청을 보내지 않는 쪽을 끊기까지(초)
SESSION_SECONDS = 8 * 3600
HASH_ROUNDS = 600_000
COOKIE = 'campus_session'
VIEW_COOKIE = 'campus_view'   # shared viewing password session (read-only, never admin)
OPEN_PATHS = {'/api/session', '/api/plans/branding', '/api/plans/logo', '/api/version'}
SCHOOL_FILES = {'school.js', 'data.js', 'school-plan.png', 'school-logo.png'}      # 학교마다 다른 화면 자료
SAMPLE_FILES = {'staff.xlsx': '예시_교직원명렬.xlsx', 'timetable.xlsx': '예시_시간표.xlsx', 'assets.xlsx': '예시_정보화기기_관리대장.xlsx',
                'hours.xlsx': '예시_시수표.xlsx', 'curriculum.xlsx': '예시_교육과정_편제표.xlsx'}
# 아침에 모두가 한꺼번에 열면 요청이 파이썬 실행권을 두고 다투느라 계산보다 기다림이 훨씬 길어집니다(20명이 열 때 55초).
# 그래서 조회는 한 번에 TURNS개씩만 계산하고, 답을 보내기 전에 차례를 넘깁니다. 밖에 연결하거나 큰 묶음을 만드는 조회는 줄을 서지 않습니다.
TURNS, TURN_WAIT = 2, 10
OWN_PACE = re.compile(r'/api/(?:update|server-names|server-backup|devices/networks|collect/.*\.zip)')
LOCKED_FILES = {'/data.js', '/school-plan.png'}
GUEST_COOKIE = 'campusview_guest'   # 「로그인 없이 보기」를 고른 브라우저(로그인 창을 건너뜀)
TYPES = {'classroom', 'stairs', 'corridor', 'restroom', 'office', 'other', 'door'}

def now():
    return datetime.now(timezone.utc).isoformat()

def number(v):
    return type(v) in (int, float) and math.isfinite(v)

def text(v, maximum, nonempty=False):
    return isinstance(v, str) and len(v) <= maximum and (not nonempty or bool(v.strip()))

def geometry(b, tolerance=0):
    return isinstance(b, dict) and all(number(b.get(k)) for k in ('x', 'y', 'w', 'd')) and b['x'] >= 0 and b['y'] >= 0 and b['w'] >= 1 and b['d'] >= 1 and b['x'] + b['w'] <= 100 + tolerance and b['y'] + b['d'] <= 100 + tolerance

def validate_site(structure):
    site = structure.get('site', {'x': 0, 'y': 0, 'w': 100, 'd': 100})
    if not isinstance(site, dict) or not all(number(site.get(k)) for k in ('x', 'y', 'w', 'd')):
        return False
    x, y, w, d = (site[k] for k in ('x', 'y', 'w', 'd'))
    if not (-100 <= x <= 0 and -100 <= y <= 0 and 100 <= w <= 300 and 100 <= d <= 300 and 100 <= x+w <= 200 and 100 <= y+d <= 200):
        return False
    facilities = structure.get('facilities', [{'id':'hill','name':'녹지','type':'green','x':10,'y':65,'w':34,'d':30}])
    if not isinstance(facilities, list) or len(facilities) > 200:
        return False
    # 높은 땅·비탈길, 두 층 높이 실, 건물 조각의 상한은 화면(app.js)과 같다. 도형 계산이 끝없이 커지지 않게 한다.
    if sum(isinstance(f, dict) and f.get('type') in ('terrace', 'ramp') for f in facilities) > 30:
        return False
    ids = set()
    for f in facilities:
        if not isinstance(f, dict) or not text(f.get('id'),99,True) or f['id'] in ids or not text(f.get('name'),60,True) or f.get('type') not in ('field','stands','stairs','schoolpath','walk','road','gate','green','terrace','ramp'):
            return False
        # 높은 땅(단)·비탈길은 높이(m)가, 비탈길은 올라가는 방향도 있어야 한다.
        if f['type'] in ('terrace', 'ramp') and not (number(f.get('h')) and 0 < f['h'] <= 36) or f['type'] == 'ramp' and f.get('dir') not in ('n', 's', 'e', 'w'):
            return False
        ids.add(f['id'])
        if not all(number(f.get(k)) for k in ('x','y','w','d')) or f['w'] < 1 or f['d'] < 1 or f['x'] < x or f['y'] < y or f['x']+f['w'] > x+w or f['y']+f['d'] > y+d:
            return False
    return True

def valid_photo(photo):
    if photo is None or photo == '':
        return True
    if not isinstance(photo, str) or len(photo) > 160000 or not photo.startswith('data:image/jpeg;base64,'):
        return False
    try:
        raw = base64.b64decode(photo.split(',', 1)[1], validate=True)
        return raw.startswith(b'\xff\xd8\xff') and raw.endswith(b'\xff\xd9')
    except (ValueError, binascii.Error):
        return False

def validate_structure(structure):
    """건물·통로 구조 검증. 건물은 1개 이상(limits.MAX_BUILDINGS까지), id는 겹치지 않고, 통로는 0개 이상이다.
    통로의 from·to를 적었다면 둘 다 구조에 있는 서로 다른 건물이어야 한다. 몇 동인지, 어떤 id인지는 가리지 않는다.
    통과하면 (건물 id 집합, {건물 id: 지하층 수}, 통로 id 집합)을, 아니면 None을 돌려준다."""
    if not isinstance(structure, dict) or not validate_site(structure):
        return None
    site = structure.get('site', {'x': 0, 'y': 0, 'w': 100, 'd': 100})
    buildings, connections = structure.get('buildings'), structure.get('connections')
    if not isinstance(buildings, list) or not 1 <= len(buildings) <= limits.MAX_BUILDINGS:
        return None
    if not isinstance(connections, list) or len(connections) > limits.MAX_CONNECTIONS:
        return None
    if any(not isinstance(b, dict) or not part_id_ok(b.get('id')) for b in buildings):
        return None
    building_ids = {b['id'] for b in buildings}
    if len(building_ids) != len(buildings):
        return None
    if sum(len(b['pieces']) for b in buildings if isinstance(b.get('pieces'), list)) > 400:
        return None
    conn_ids = set()
    for key, arr in (('buildings', buildings), ('connections', connections)):
        for b in arr:
            if not isinstance(b, dict) or not all(number(b.get(k)) for k in ('x', 'y', 'w', 'd')) or b['w'] < 1 or b['d'] < 1 \
                    or b['x'] < site['x'] or b['y'] < site['y'] or b['x'] + b['w'] > site['x'] + site['w'] or b['y'] + b['d'] > site['y'] + site['d']:
                return None
            if 'name' in b and not text(b['name'], 60, True):
                return None
            if 'deleted' in b and type(b['deleted']) is not bool:
                return None
            fs = b.get('fs')
            if not isinstance(fs, list) or not 1 <= len(fs) <= limits.MAX_FLOOR or any(type(f) is not int or not 1 <= f <= limits.MAX_FLOOR for f in fs) or fs != list(range(fs[0], fs[0] + len(fs))):
                return None
            if 'bf' in b and (key != 'buildings' or type(b['bf']) is not int or not 0 <= b['bf'] <= limits.MAX_BASEMENT):
                return None
            # 1층 바닥 높이(z, m)와 트인 주차장(park)은 건물의 선택 항목이다.
            if 'z' in b and (key != 'buildings' or not number(b['z']) or not 0 <= b['z'] <= 36) or 'park' in b and (key != 'buildings' or type(b['park']) is not bool):
                return None
            # 건물 조각(pieces)은 건물 사각형 안의 %이고 서로 겹치지 않아야 한다(건물만).
            if 'pieces' in b:
                ps = b['pieces']
                if (key != 'buildings' or not isinstance(ps, list) or not 0 < len(ps) <= 64
                        or not all(isinstance(p, dict) and all(number(p.get(k)) for k in ('x', 'y', 'w', 'd'))
                                   and p['x'] >= 0 and p['y'] >= 0 and p['w'] * b['w'] / 100 >= .499 and p['d'] * b['d'] / 100 >= .499 and p['x'] + p['w'] <= 100.001 and p['y'] + p['d'] <= 100.001 for p in ps)
                        or any(min(p['x'] + p['w'], q['x'] + q['w']) - max(p['x'], q['x']) >= .001 and min(p['y'] + p['d'], q['y'] + q['d']) - max(p['y'], q['y']) >= .001
                               for i, p in enumerate(ps) for q in ps[i + 1:])):
                    return None
            if key == 'connections':
                if not part_id_ok(b.get('id')) or b['id'] in building_ids:
                    return None
                if ('from' in b) != ('to' in b):
                    return None
                if 'from' in b and (not isinstance(b['from'], str) or not isinstance(b['to'], str) or b['from'] not in building_ids or b['to'] not in building_ids or b['from'] == b['to']):
                    return None
                conn_ids.add(b['id'])
    return building_ids, {b['id']: b.get('bf', 0) for b in buildings}, conn_ids


def validate_state(data):
    if not isinstance(data, dict) or data.get('schema') != SCHEMA:
        return False
    cameras, structure, interiors = (data.get(k) for k in ('cameras', 'structure', 'interiors'))
    checked = validate_structure(structure)
    if checked is None:
        return False
    building_ids, basements, conn_ids = checked
    part_ids = building_ids | conn_ids | CAMERA_EXTRA_PLACES
    if not isinstance(cameras, list) or len(cameras) > 2000:
        return False
    if sum(len(c.get('photo', '')) for c in cameras if isinstance(c, dict) and isinstance(c.get('photo', ''), str)) > 24 * 1024 * 1024:
        return False
    ids, numbers = set(), set()
    for c in cameras:
        if not isinstance(c, dict) or not text(c.get('id'), 99, True) or type(c.get('number')) is not int or c['number'] < 1 or c['id'] in ids or c['number'] in numbers:
            return False
        if 'photo' in c and (c['photo'] is None or not valid_photo(c['photo'])):
            return False
        ids.add(c['id']); numbers.add(c['number'])
        if not text(c.get('name'), 140, True) or not isinstance(c.get('b'), str) or c['b'] not in part_ids:
            return False
        if 'installationType' in c and c['installationType'] not in ('installed', 'planned'):
            return False
        if 'mount' in c and c['mount'] not in ('ceiling', 'wall', 'corner', 'pole'):   # 붙인 곳: 천장·벽·구석·기둥(실외)
            return False
        f = c.get('f')
        if f is not None and not limits.floor_ok(f):
            return False
        if not all(k in c and (c[k] is None or number(c[k]) and -100 <= c[k] <= 200) for k in ('x', 'y')):
            return False
        a = c.get('angle')
        if 'angle' not in c or a is not None and (not number(a) or not 0 <= a < 360):
            return False
        for k, low, high in [('fov', 10, 170), ('range', 1, 25)]:
            if k in c and (not number(c[k]) or not low <= c[k] <= high):
                return False
        if c.get('positionStatus') not in ('추정', '미배치', '사용자 확인') or c.get('status') not in ('미확인', '정상', '점검 필요', '미작동'):
            return False
        if not text(c.get('monitor'), 40) or not text(c.get('note'), 1000) or not text(c.get('checkedAt'), 10):
            return False
        if c['checkedAt'] and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', c['checkedAt']):
            return False
        ch = c.get('channel')
        if 'channel' not in c or ch is not None and (type(ch) is not int or not 1 <= ch <= 999):
            return False
        if c['positionStatus'] == '미배치':
            if c['x'] is not None or c['y'] is not None:
                return False
        elif c['x'] is None or c['y'] is None or f is None or c['b'] == 'unknown':
            return False
    if not isinstance(interiors, dict) or len(interiors) > limits.MAX_INTERIOR_KEYS:
        return False
    for key, rooms in interiors.items():
        if not interior_key_ok(key, building_ids, len(structure['connections'])) or not isinstance(rooms, list) or len(rooms) > 100:
            return False
        if sum(isinstance(r, dict) and bool(r.get('tall')) for r in rooms) > 8:
            return False
        room_ids = set()
        for r in rooms:
            if not geometry(r, .001) or not text(r.get('id'), 99, True) or r['id'] in room_ids or not text(r.get('name'), 60, True) or r.get('type') not in TYPES:
                return False
            # 두 층 높이(tall)·스탠드(stand)는 선택 항목이고 출입문에는 없다.
            if 'tall' in r and type(r['tall']) is not bool or 'stand' in r and r['stand'] not in ('n', 's', 'e', 'w') or r['type'] == 'door' and (r.get('tall') or 'stand' in r):
                return False
            # 뚫린 면(open)도 선택 항목이다: {면(n·s·w·e): 'posts'(기둥만) 또는 'rail'(난간)}. 막힌 면은 적지 않고, 출입문에는 없다.
            if 'open' in r:
                o = r['open']
                if r['type'] == 'door' or not isinstance(o, dict) or not o or any(k not in ('n', 's', 'w', 'e') or v not in ('posts', 'rail') for k, v in o.items()):
                    return False
            if 'wall' in r:
                wall, span, offset = r['wall'], r.get('span'), r.get('offset')
                if r['type'] != 'door' or wall not in ('n', 's', 'e', 'w') or not number(span) or not number(offset) or not 1 <= span <= 100 or not span/2 <= offset <= 100-span/2:
                    return False
                expected = (offset-span/2, 0 if wall == 'n' else 99, span, 1) if wall in ('n', 's') else (0 if wall == 'w' else 99, offset-span/2, 1, span)
                if any(abs(r[k]-v) > .001 for k, v in zip(('x','y','w','d'), expected)):
                    return False
            elif 'span' in r or 'offset' in r:
                return False
            room_ids.add(r['id'])
    # 지도에 놓인 지하 CCTV는 그 건물에 그 지하층이 있어야 한다(미배치 기록은 층만 기억해 둔다).
    if any(type(c.get('f')) is int and c['f'] < 0 and c['positionStatus'] != '미배치' and basements.get(c['b'], 0) < -c['f'] for c in cameras): return False
    return True

def load_seed(folder=None):
    """학교 시드(server/seed.json)를 읽어 v3로 올린 사본을 돌려준다. 시드가 없거나 구조가 비어 있으면 최소 기본(건물 1개, 통로 0개)."""
    path = (folder or ROOT / 'server') / 'seed.json'
    try:
        seed = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}
    except OSError:
        seed = {}   # 읽을 수 없으면 시드가 없는 것과 같이 최소 기본으로 시작한다
    except ValueError:
        raise RuntimeError('Invalid bundled seed')
    seed = upgrade_state(seed) if isinstance(seed, dict) else {}
    structure = seed.get('structure')
    if not isinstance(structure, dict) or not structure.get('buildings'):
        seed = {**seed, 'structure': json.loads(json.dumps(MINIMAL_STRUCTURE))}
    return {'schema': SCHEMA, 'cameras': [], 'interiors': {}, **seed}


def seed_problem(seed):
    """시드가 거부된 이유 중 사람이 고칠 수 있는 것: CCTV가 구조에 없는 건물·통로 id를 가리키는 경우."""
    checked = validate_structure(seed.get('structure'))
    if checked is None:
        return ' (구조가 올바르지 않습니다)'
    known = checked[0] | checked[2] | CAMERA_EXTRA_PLACES
    bad = [c for c in seed.get('cameras') if isinstance(c, dict) and not (isinstance(c.get('b'), str) and c['b'] in known)] if isinstance(seed.get('cameras'), list) else []
    if bad:
        return ': CCTV #%s(%s)가 구조에 없는 건물·통로 id %r를 가리킵니다' % (bad[0].get('number'), bad[0].get('name'), bad[0].get('b'))
    return ''


_default_cache = {}


def default_structure(folder=None):
    """기본 구조 = 학교 시드의 structure. 화면의 「최초 구조로 복원」과 새 건물 색 기준이 된다. 시드가 쓸 수 없으면 최소 기본.
    시드 파일이 바뀔 때만 다시 읽는다."""
    folder = folder or ROOT / 'server'
    try:
        stamp = (folder / 'seed.json').stat().st_mtime_ns
    except OSError:
        stamp = None
    kept = _default_cache.get(folder)
    if kept is None or kept[0] != stamp:
        try:
            structure = load_seed(folder)['structure']
            if validate_structure(structure) is None:
                raise RuntimeError('unusable structure')
        except (RuntimeError, OSError):
            structure = json.loads(json.dumps(MINIMAL_STRUCTURE))
        kept = _default_cache[folder] = (stamp, structure)
    return json.loads(json.dumps(kept[1]))


def sample_package():
    """이 설치본의 학교 자료가 가상 학교이고, 체험용 자료가 따로 들어 있는지. 그렇다면 실제 사용은 빈 학교로 시작한다."""
    try:
        return (ROOT / 'demo/seed.json').read_bytes() == (ROOT / 'server/seed.json').read_bytes()
    except OSError:
        return False


# 빈 학교의 화면 자료: 가상 학교의 교실 이름·교표·안내도가 실제 학교 화면에 보이지 않게 한다.
# 화면 파일(50개, 약 1MB)은 내용으로 만든 표식을 주소에 붙여 내보냅니다. 그 주소는 브라우저가 간직해 두고 다시 묻지 않습니다.
# 업데이트로 내용이 바뀌면 표식과 주소가 함께 바뀌므로 옛 화면이 남지 않습니다. 학교마다 다른 파일(SCHOOL_FILES)은 해당하지 않습니다.
VERSIONED = re.compile(r'((?<=["/])([a-z0-9-]+\.(?:js|css))\?v=\d+)(?=")')
_marks = {}


def file_mark(name):
    file = ROOT / 'dist' / name
    try:
        stat = file.stat()
        seen = _marks.get(name)
        if not seen or seen[0] != (stat.st_mtime_ns, stat.st_size):
            seen = _marks[name] = ((stat.st_mtime_ns, stat.st_size), hashlib.sha256(file.read_bytes()).hexdigest()[:12])
        return seen[1]
    except OSError:
        return ''


@functools.lru_cache(maxsize=64)
def packed_file(body):
    return gzip.compress(body, 6, mtime=0)


BLANK_FILES = {
    '/school.js': ('text/javascript; charset=utf-8', b'window.CAMPUS_SCHOOL={"blank":true};\n'),
    '/data.js': ('text/javascript; charset=utf-8', b'window.CAMPUS_SEED = [];\n'),
    '/school-plan.png': ('image/svg+xml', '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 420" width="900" height="420"><rect width="900" height="420" fill="#f5f7f9"/><text x="450" y="205" text-anchor="middle" font-family="Malgun Gothic,sans-serif" font-size="24" fill="#445564">아직 올린 학교 도면이 없습니다</text><text x="450" y="240" text-anchor="middle" font-family="Malgun Gothic,sans-serif" font-size="16" fill="#445564">관리자가 도면을 올리면 여기에 보입니다</text></svg>'.encode()),
    '/school-logo.png': ('image/svg+xml', b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" width="48" height="48"><path d="M24 6l20 10v4H4v-4zM8 22h32v18H8z" fill="#2563eb"/><path d="M14 27h5v5h-5zM29 27h5v5h-5zM21 30h6v10h-6z" fill="#fff"/></svg>'),
}


def canonical(data):
    result = json.loads(json.dumps({k: data[k] for k in ('schema', 'cameras', 'structure', 'interiors')}))
    return result

def password_hash(password, salt):
    return hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), HASH_ROUNDS).hex()

def credentials_valid(username, password):
    return isinstance(username, str) and re.fullmatch(r'[A-Za-z0-9_.-]{3,40}', username) and isinstance(password, str) and 12 <= len(password) <= 128

reset.use(root=ROOT, schema=SCHEMA, empty_structure=MINIMAL_STRUCTURE, now=now, password_hash=password_hash)


class InLine(sqlite3.Connection):
    """Writers wait for each other here, in turn. SQLite itself only looks again now and then (up to every 0.1 s), so when
    a whole staff room saves at once most of the time would pass with nobody writing."""
    line, mine = None, False

    def execute(self, sql, *args):
        if sql == 'BEGIN IMMEDIATE' and self.line and not self.mine:
            self.mine = self.line.acquire(timeout=10)        # after that, SQLite's own waiting decides
            try:
                return super().execute(sql, *args)
            except BaseException:
                self.next()
                raise
        return super().execute(sql, *args)

    def next(self):
        if self.mine:
            self.mine = False
            self.line.release()

    def commit(self):
        super().commit()
        self.next()

    def rollback(self):
        super().rollback()
        self.next()

    def close(self):
        try:
            super().close()
        finally:
            self.next()


class Store:
    def __init__(self, path, package=None):
        """package: 체험 학교의 자료 폴더. 없으면 이 설치본의 학교(server/seed.json 등)를 쓴다."""
        self.path = Path(path)
        self.package = package
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.limit_lock, self.line = threading.Lock(), threading.Lock()
        self.gate = reset.Gate()
        self.attempts = {}
        with self.connect() as db:
            db.executescript('''
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS admins(username TEXT PRIMARY KEY, salt TEXT NOT NULL, hash TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, username TEXT NOT NULL, csrf TEXT NOT NULL, expires REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS state(id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, updated_at TEXT NOT NULL, updated_by TEXT NOT NULL, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS history(revision INTEGER PRIMARY KEY, updated_at TEXT NOT NULL, updated_by TEXT NOT NULL, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS viewer_sessions(token_hash TEXT PRIMARY KEY, expires REAL NOT NULL);
            ''')
            plans.initialize(db)
            devices.initialize(db)
            # Sensitive staff fields are encrypted with a key kept beside the database file
            # (runtime/campus.key), never inside it, so a copied database alone stays unreadable.
            seeds = package or ROOT / 'server'
            self.blank = package is None and self.starts_blank(db)
            self.staff_vault, self.staff_vault_problem = staff.initialize(db, self.path.with_name('campus.key'), seeds / 'staff-seed.json', self.blank)
            timetable.initialize(db, None if self.blank else seeds / 'timetable-seed.json')
            swaps.initialize(db)
            bookings.initialize(db)
            faults.initialize(db)
            loans.initialize(db)
            homes.initialize(db)
            bell.initialize(db)
            proctor.initialize(db)
            duties.initialize(db)
            alerts.initialize(db)
            reminders.initialize(db)
            pcs.initialize(db)
            maker.initialize(db)
            training.initialize(db)
            collect.initialize(db)
            handover.initialize(db)
            reset.initialize(db)
            seed = {'schema': SCHEMA, 'cameras': [], 'interiors': {}, 'structure': json.loads(json.dumps(MINIMAL_STRUCTURE))} if self.blank else load_seed(seeds)
            if not validate_state(seed):
                raise RuntimeError('Invalid bundled seed' + seed_problem(seed))
            if package is None and not self.blank and not db.execute('SELECT 1 FROM state WHERE id=1').fetchone():
                plans.import_seed_assets(db, ROOT)
            db.execute('INSERT OR IGNORE INTO state VALUES(1,1,?,?,?)', (now(), '초기 자료', json.dumps(seed, ensure_ascii=False)))
        self.migrate_floors()
        with self.connect() as db:
            reset.purge(db, self.path)         # attached files a reset could not delete at the time
        try:
            self.path.chmod(0o600)
        except OSError:
            pass

    @staticmethod
    def starts_blank(db):
        """가상 학교가 들어 있는 설치본으로 새로 시작한 서버인지. 예전부터 쓰던 자료는 그대로 둔다."""
        row = db.execute("SELECT value FROM settings WHERE key='schoolBase'").fetchone()
        if row:
            return row['value'] == 'blank'
        blank = sample_package() and not db.execute('SELECT 1 FROM state WHERE id=1').fetchone()
        db.execute("INSERT INTO settings VALUES('schoolBase',?)", ('blank' if blank else 'package',))
        return blank

    def default_structure(self):
        return json.loads(json.dumps(MINIMAL_STRUCTURE)) if self.blank else default_structure(self.package)

    def migrate_floors(self):
        """1.2.8: 예전 층 자료(옥상 5, 지하는 B·D동 한 층)를 새 층 번호로 한 번만 바꾼다.

        구조도·CCTV(state), 정보화기기·프린터의 층, 실 배치도의 자리·가구 열쇠를 함께 바꾸고,
        바꾸기 전 DB를 runtime/campus-before-1.2.8.db 로 복사해 둔다. 저장 이력(history)은
        그대로 두며, 내려받아 불러오면 화면이 같은 방식으로 바꾼다."""
        with self.connect() as db:
            if db.execute("SELECT 1 FROM settings WHERE key='floorModel' AND value='v3'").fetchone():
                return
            row = db.execute('SELECT payload FROM state WHERE id=1').fetchone()
            payload = json.loads(row['payload']) if row else None
            old_state = isinstance(payload, dict) and payload.get('schema') == LEGACY_SCHEMA
            old_rooms = db.execute("SELECT COUNT(*) FROM seats WHERE room LIKE '%|5|%'").fetchone()[0] + \
                db.execute("SELECT COUNT(*) FROM furniture WHERE room LIKE '%|5|%'").fetchone()[0]
            old_devices = any(json.loads(r['payload']).get('f') == 5 for t in ('printers', 'assets')
                              for r in db.execute(f'SELECT payload FROM {t}'))
        if old_state or old_rooms or old_devices:
            backup = self.path.with_name(self.path.stem + '-before-1.2.8' + self.path.suffix)
            if not backup.exists():
                src, dst = sqlite3.connect(self.path, timeout=10), sqlite3.connect(backup)
                try:
                    src.backup(dst)
                finally:
                    dst.close(); src.close()
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if old_state:
                new = upgrade_state(payload)
                if not validate_state(new):
                    print('[CampusView] 층 자료를 새 방식으로 바꾼 결과를 확인하지 못했습니다. 바꾼 자료를 저장하되 백업 파일을 남겨 둡니다.')
                db.execute('UPDATE state SET payload=? WHERE id=1', (json.dumps(new, ensure_ascii=False),))
            for table in ('printers', 'assets'):
                for r in db.execute(f'SELECT id, payload FROM {table}').fetchall():
                    item = json.loads(r['payload'])
                    if item.get('f') == 5 and type(item['f']) is int:
                        item['f'] = ROOF
                        db.execute(f'UPDATE {table} SET payload=? WHERE id=?', (json.dumps(item, ensure_ascii=False), r['id']))
            for table in ('seats', 'furniture'):
                for r in db.execute(f'SELECT * FROM {table}').fetchall():
                    b, sep, rest = r['room'].partition('|')
                    f, sep2, room = rest.partition('|')
                    if sep and sep2 and f == '5':
                        key = f'{b}|{ROOF}|{room}'
                        db.execute(f'DELETE FROM {table} WHERE room=?', (r['room'],))
                        db.execute(f'INSERT OR REPLACE INTO {table} VALUES(?,?,?,?)', (key, r['payload'], r['updated_at'], r['updated_by']))
            db.execute("INSERT OR REPLACE INTO settings VALUES('floorModel','v3')")
            db.commit()

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10, factory=InLine)
        db.line, db.row_factory = self.line, sqlite3.Row
        if self.package:        # 체험 학교는 쓰고 버리는 자료라 기록마다 디스크 확정을 기다리지 않습니다. 실제 학교는 기다립니다
            db.execute('PRAGMA synchronous=OFF')
        try:
            with db:
                yield db
        finally:
            db.close()

    def issue_session(self, db, username):
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        db.execute('DELETE FROM sessions WHERE expires <= ?', (time.time(),))
        db.execute('INSERT INTO sessions VALUES(?,?,?,?)', (hashlib.sha256(token.encode()).hexdigest(), username, csrf, time.time() + SESSION_SECONDS))
        return token, csrf

    def allowed_attempt(self, ip):
        with self.limit_lock:
            current = time.time()
            self.attempts = {k: [v for v in vs if v > current - 900] for k, vs in self.attempts.items() if any(v > current - 900 for v in vs)}
            values = self.attempts.setdefault(ip, [])
            if len(values) >= 10:
                return False
            values.append(current)
            return True

    def forgive(self, ip):
        """A right password does not count, so a shared PC (or a whole staff room behind one router) is not locked out."""
        with self.limit_lock:
            if self.attempts.get(ip):
                self.attempts[ip].pop()

class Handler(BaseHTTPRequestHandler):
    server_version = 'CampusView'
    devices = devices   # shared xlsx helpers for staff.py
    timeout = HEADER_WAIT

    def parse_request(self):
        """Only the headers are hurried: an answer may take a slow phone longer than that to receive."""
        try:
            return super().parse_request()
        finally:
            self.connection.settimeout(None)

    def log_message(self, fmt, *args):
        # Never log credentials, cookies, or request bodies.
        pass

    trial = None        # 체험 중인 브라우저의 사본(demo.py). 웹 요청을 받을 때마다 enter_trial이 정한다.

    @property
    def store(self):
        return self.trial['store'] if self.trial else self.server.store

    def enter_trial(self, path):
        """체험 쿠키가 있으면 이 요청을 그 브라우저의 가상 학교로 돌린다. 사본이 이미 없으면 실제 학교를 보여 주지 않고 끝났다고 알린다.
        False면 답을 이미 보낸 것이다. 알림 프로그램(/api/agent/)은 체험과 무관하다."""
        token = '' if path.startswith(('/api/agent/', '/api/trial/')) else demo.Trials.token(self.headers)
        if not token:
            return True
        self.trial = self.server.trials.find(token)
        if self.trial:
            if demo.BLOCKED.fullmatch(path):
                self.fail(403, demo.NOT_HERE)
                return False
            return True
        if path.startswith('/api/') and path not in OPEN_PATHS:
            self.fail(410, demo.ENDED)
            return False
        if path in ('/', '/index.html'):
            self.send_static('welcome.html', self.trial_cookies(''))
            return False
        return True

    def trial_cookies(self, token):
        age, end = (demo.IDLE if token else 0), '; Secure' if self.server.tls else ''
        return [f'{demo.COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}{end}',
                f'{demo.MARK}={"trial" if token else ""}; Path=/; SameSite=Strict; Max-Age={age}{end}']

    def cookie_name(self, name):
        """체험의 로그인은 다른 이름으로 둔다. 체험을 끝내면 원래 로그인이 그대로 남아 있다."""
        return name + '_trial' if self.trial else name

    def headers_common(self, cache='no-store'):
        self.send_header('Cache-Control', cache)
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Referrer-Policy', 'same-origin')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")

    def reply(self, status, data=None, cookie=None):
        body = b'' if data is None else json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.headers_common()
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        if b'"csrfToken"' not in body:           # 비밀 값과 남이 넣은 글을 함께 압축하면 길이로 짐작할 수 있습니다
            body = self.packed(body, lambda b: gzip.compress(b, 1, mtime=0))
        self.send_header('Content-Length', str(len(body)))
        for value in [cookie] if isinstance(cookie, str) else cookie or []:
            self.send_header('Set-Cookie', value)
        self.end_headers()
        self.wfile.write(body)

    def packed(self, body, how):
        """Large text goes out compressed to a browser that takes it: a whole staff room opens the program over one Wi-Fi.
        Call between send_response and end_headers."""
        takes = {name.strip(): rest.replace(' ', '') for name, _, rest in (part.partition(';') for part in self.headers.get('Accept-Encoding', '').lower().split(','))}
        if len(body) < 8192 or 'gzip' not in takes or re.fullmatch(r'q=0(\.0*)?', takes['gzip']):
            return body
        self.send_header('Content-Encoding', 'gzip')
        self.send_header('Vary', 'Accept-Encoding')
        return how(body)

    def fail(self, status, message):
        self.reply(status, {'error': message})

    def session_cookie(self, token, age=SESSION_SECONDS):
        return f'{self.cookie_name(COOKIE)}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}' + ('; Secure' if self.server.tls else '')

    def host(self):
        values = self.headers.get_all('Host') or []
        # 두 번 온 Host와 '@'·'?'·'#'는 앞단과 다르게 읽힐 수 있어 받지 않습니다(빈 '?'·'#'는 urlsplit이 지워 버립니다).
        if len(values) != 1 or any(c in values[0] for c in '@?#'):
            return None
        host = values[0]
        try:
            parsed = urlsplit('//' + host)
            if parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
                return None
            hostname = parsed.hostname
            if not hostname:
                return None
            if hostname != 'localhost':
                try:
                    ipaddress.ip_address(hostname)
                except ValueError:
                    # IP가 아니면 관리자가 등록한 서버 이름과 정확히 같고, 교내 주소의 컴퓨터일 때만 받습니다.
                    hostname = hostname[:-1] if hostname.endswith('.') else hostname
                    if not self.registered_name(hostname):
                        return None
            port = (443 if self.server.tls else 80) if parsed.port is None else parsed.port
            if port != self.server.server_port:
                return None
            return hostname
        except (ValueError, TypeError):
            return None

    def registered_name(self, hostname):
        if not server_names.inside(self.client_address[0]):
            return False
        with self.store.connect() as db:
            return hostname in server_names.load(db)

    def local_setup(self):
        return self.host() in ('localhost', '127.0.0.1', '::1') and ipaddress.ip_address(self.client_address[0]).is_loopback

    def mutation_origin(self):
        origin = ('https' if self.server.tls else 'http') + '://' + self.headers.get('Host', '')
        return self.host() is not None and self.headers.get('Origin') == origin and self.headers.get('Content-Type', '').split(';')[0].strip() == 'application/json'

    def incoming(self, length, idle, deadline):
        """The body in pieces; gives up when nothing comes for `idle` seconds or it is not all here by `deadline`."""
        while length > 0:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError
            self.connection.settimeout(min(idle, left))
            chunk = self.rfile.read1(min(length, 65536))
            if not chunk:
                return
            length -= len(chunk)
            yield chunk

    def read_body(self, limit=MAX_BODY, timeout=10, deadline=None):
        length = int(self.headers.get('Content-Length', '0'))
        if not 0 < length <= limit:
            raise ValueError('크기가 올바르지 않습니다.')
        self.connection.settimeout(timeout)
        raw = self.rfile.read(length) if deadline is None else b''.join(self.incoming(length, timeout, time.monotonic() + deadline))
        try:
            body = json.loads(raw, parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Invalid number')))
        except RecursionError:
            raise ValueError('너무 여러 겹입니다.') from None
        if not isinstance(body, dict):
            raise ValueError('JSON 객체가 필요합니다.')
        return body

    def session(self, db):
        try:
            cookie = SimpleCookie(self.headers.get('Cookie', ''))
            name = self.cookie_name(COOKIE)
            token = cookie[name].value if name in cookie else ''
        except Exception:
            token = ''
        return db.execute('SELECT * FROM sessions WHERE token_hash=? AND expires>?', (hashlib.sha256(token.encode()).hexdigest(), time.time())).fetchone()

    def server_address(self):
        return self.server.server_address[0]

    def server_port(self):
        return self.server.server_port

    def view_lock(self, db):
        row = db.execute("SELECT value FROM settings WHERE key='viewLock'").fetchone()
        lock = json.loads(row['value']) if row else None
        return lock if lock and lock.get('enabled') else None

    def viewer(self, db):
        try:
            cookie = SimpleCookie(self.headers.get('Cookie', ''))
            token = cookie[VIEW_COOKIE].value if VIEW_COOKIE in cookie else ''
        except Exception:
            token = ''
        return bool(token) and db.execute('SELECT 1 FROM viewer_sessions WHERE token_hash=? AND expires>?',
                                          (hashlib.sha256(token.encode()).hexdigest(), time.time())).fetchone() is not None

    def login_screen(self, db):
        """학교 설정: 첫 화면에 로그인 창을 띄울지. 기본은 띄움."""
        row = db.execute("SELECT value FROM settings WHERE key='loginScreen'").fetchone()
        return json.loads(row['value']).get('show', True) if row else True

    def chose_guest(self):
        try:
            return SimpleCookie(self.headers.get('Cookie', '')).get(GUEST_COOKIE) is not None
        except Exception:
            return False

    def needs_login_window(self, db):
        """잠금이 꺼져 있어도 로그인 창부터 보여 줄 때: 학교 설정이 켜져 있고, 아직 아무 방법으로도 들어오지 않은 브라우저."""
        return not self.trial and self.login_screen(db) and not self.session(db) and staff.current(self, db) is None \
            and not self.viewer(db) and not self.chose_guest()

    def can_view(self, db):
        return bool(self.trial) or not self.view_lock(db) or bool(self.session(db)) or self.viewer(db) or staff.current(self, db) is not None

    def view_cookie(self, token, age=SESSION_SECONDS):
        return f'{VIEW_COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}' + ('; Secure' if self.server.tls else '')

    def send_static(self, name, cookies=()):
        file = (self.trial['store'].package if self.trial and name in SCHOOL_FILES else ROOT / 'dist') / name
        body, cache = file.read_bytes(), 'no-store'
        if file.suffix == '.html':
            body = VERSIONED.sub(lambda m: f'{m[1]}.{file_mark(m[2])}', body.decode())
            if name == 'index.html':        # sync.js sends it back with everything it saves
                body = body.replace('<head>', f'<head><meta name="campus-epoch" content="{self.screen_epoch()}">', 1)
            body = body.encode()
        elif file.suffix in ('.js', '.css') and name not in SCHOOL_FILES:
            asked = parse_qs(urlsplit(self.path).query).get('v', [''])[0].partition('.')[2]
            if asked and asked == hashlib.sha256(body).hexdigest()[:12]:
                cache = 'private, max-age=31536000, immutable'
        elif file.suffix == '.woff2':      # the address in the style sheets carries the version of the font
            cache = 'public, max-age=31536000, immutable'
        self.send_response(200); self.headers_common(cache)
        self.send_header('Content-Type', 'font/woff2' if file.suffix == '.woff2' else (mimetypes.guess_type(file.name)[0] or 'application/octet-stream') + ('; charset=utf-8' if file.suffix in ('.html', '.js', '.css') else ''))
        for value in cookies:
            self.send_header('Set-Cookie', value)
        if file.suffix in ('.js', '.css', '.svg', '.html'):
            body = self.packed(body, packed_file)
        self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)

    def send_bytes(self, body, kind):
        self.send_response(200); self.headers_common()
        self.send_header('Content-Type', kind); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)

    def backup_folder(self):
        return backups.folder_for(self.store.path, ROOT)

    @staticmethod
    def back_up_now(db_path, folder):
        try:
            backups.make(db_path, folder)
        except backups.BackupError:
            pass            # written to status.json, which the screen reads

    def wakes_sender(self):
        """Whether what this request changes may start the round that sends to the outside (faults.py)."""
        return not self.trial

    def install_update(self, db, session, data):
        """The administrator's password once more; nothing else in the request is used (update_install.py)."""
        if not self.store.allowed_attempt(self.client_address[0]):
            return self.fail(429, '비밀번호 시도가 많습니다. 15분 뒤 다시 시도하세요.')
        password = data.get('password')
        user = db.execute('SELECT * FROM admins WHERE username=?', (session['username'],)).fetchone()
        if set(data) != {'password'} or not isinstance(password, str) or len(password) > 128:
            return self.fail(400, '비밀번호 형식이 올바르지 않습니다.')
        if not user or not hmac.compare_digest(password_hash(password, user['salt']), user['hash']):
            return self.fail(403, '비밀번호가 일치하지 않습니다.')
        self.store.forgive(self.client_address[0])
        updater = self.server.updater
        reason = updater.why_not()
        if reason:
            return self.fail(409, reason)
        try:
            return self.reply(202, {'id': updater.start()})
        except update_install.Busy:
            return self.fail(409, '업데이트가 이미 진행 중입니다.')
        except OSError:
            return self.fail(500, '업데이트 작업 폴더에 쓰지 못했습니다. 지금 버전이 그대로 돌아갑니다.')

    def sees_cameras(self, db):
        tier, _, me = staff.viewer_tier(self, db)
        return features.may_see_cameras(db, tier, me)

    def require_admin(self, db, mutation=False):
        session = self.session(db)
        if not session:
            self.fail(401, '관리자 로그인이 필요합니다.')
            return None
        if mutation and not hmac.compare_digest(self.headers.get('X-CSRF-Token', ''), session['csrf']):
            self.fail(403, '요청 인증을 확인할 수 없습니다. 다시 로그인하세요.')
            return None
        return session

    # ------------------------------------------------------------ 체험 학교(demo.py)
    def first_visit(self):
        """아직 관리자가 없는 서버: 로그인 창 대신 프로그램 소개와 체험·시작 단추를 보여 준다."""
        with self.server.store.connect() as db:
            return self.server.trials.available() and not db.execute('SELECT 1 FROM admins').fetchone()

    def trial_get(self, path):
        if path != '/api/trial/state':
            return self.fail(404, '요청한 기능이 없습니다.')
        copy = self.server.trials.find(demo.Trials.token(self.headers))
        with self.server.store.connect() as db:
            needs_setup = not db.execute('SELECT 1 FROM admins').fetchone()
            out = {'available': self.server.trials.available() and (demo.shown(db) or needs_setup), 'on': bool(copy), 'roles': demo.ROLES, 'shown': demo.shown(db),
                   'needsSetup': needs_setup, 'canSetup': needs_setup and self.local_setup()}
        if copy:
            out['role'] = copy['role']
        return self.reply(200, out)

    def trial_post(self, path):
        try:
            data = self.read_body(4096)
        except (ValueError, OSError):
            return self.fail(400, '요청 형식이 올바르지 않습니다.')
        trials, token = self.server.trials, demo.Trials.token(self.headers)
        if path == '/api/trial/leave':
            trials.leave(token)
            self.trial = {}         # 아래 쿠키 이름은 체험용이다
            gone = [f'{n}_trial=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0' for n in (COOKIE, staff.COOKIE)]
            return self.reply(200, {'ok': True}, self.trial_cookies('') + gone)
        if path == '/api/trial/shown':
            with self.server.store.connect() as db:
                if not self.require_admin(db, mutation=True):
                    return
                if not isinstance(data.get('shown'), bool):
                    return self.fail(400, '설정 형식이 올바르지 않습니다.')
                demo.set_shown(db, data['shown']); db.commit()
            return self.reply(200, {'shown': data['shown']})
        role = data.get('role')
        if path != '/api/trial/enter' or role not in demo.ROLES:
            return self.fail(404, '요청한 기능이 없습니다.')
        copy = None if data.get('fresh') is True else trials.find(token)
        if not copy:
            with self.server.store.connect() as db:
                if not trials.available() or not demo.shown(db) and db.execute('SELECT 1 FROM admins').fetchone():
                    return self.fail(403, '이 서버에서는 체험 학교를 열지 않습니다.')
            if not trials.may_start(self.client_address[0]):
                return self.fail(429, '체험을 여러 번 새로 시작했습니다. 15분 뒤 다시 시작해 주세요.')
            trials.leave(token)
            token, copy = trials.start()
        self.trial, copy['role'] = copy, role
        with copy['store'].connect() as db:
            admin, teacher = self.session_cookie('', 0), staff.cookie(self, '', 0)
            if role == 'admin':
                admin = self.session_cookie(copy['store'].issue_session(db, demo.ADMIN)[0])
            elif role != 'guest':
                teacher = staff.cookie(self, staff.issue_session(db, copy['people'][role])[0])
            db.commit()
        return self.reply(200, {'role': role}, self.trial_cookies(token) + [admin, teacher])

    turn = False        # 차례를 쥐고 있는지. 요청마다 Handler가 새로 생긴다

    def give_turn(self):
        if self.turn:
            self.turn = False
            self.server.turns.release()

    def end_headers(self):
        self.give_turn()        # the answer is ready: a slow phone must not keep the others waiting while it is sent
        super().end_headers()

    def do_GET(self):
        if not OWN_PACE.fullmatch(urlsplit(self.path).path):
            self.turn = self.server.turns.acquire(timeout=TURN_WAIT)       # after that long, go ahead without one
        try:
            return self.answer()
        finally:
            self.give_turn()

    def answer(self):
        if self.host() is None:
            return self.fail(403, '서버의 IP 주소, localhost 또는 관리자가 등록한 서버 이름으로 접속하세요.')
        path = urlsplit(self.path).path
        if path.startswith('/api/trial/'):
            return self.trial_get(path)
        if not self.enter_trial(path):
            return
        if path.startswith('/api/'):
            with self.store.connect() as db:
                staff.turn(db)
                timetable.turn(db)
                minimum.turn(db)
                handover.turn(db)
                if path.startswith('/api/agent/training/'):
                    return training.agent_get(self, db, path)
                if path == '/api/agent/pc':
                    return pcs.agent_get(self, db)
                if path.startswith('/api/agent/swaps/'):
                    return swaps.agent_get(self, db, path)
                if path.startswith('/api/agent/'):
                    return reminders.agent_get(self, db, path)      # the tray program: its own token, not a cookie
                if path not in OPEN_PATHS and not self.can_view(db):
                    return self.fail(401, '조회 비밀번호를 입력해야 볼 수 있습니다.')
                if path.startswith('/api/plans'):
                    return plans.get(self, db, path)
                if path == '/api/devices/pcs':
                    return pcs.admin_get(self, db)
                if path.startswith('/api/devices/'):
                    return devices.get(self, db, path)
                if path.startswith('/api/staff/'):
                    return staff.get(self, db, path)
                if path.startswith('/api/roster/'):
                    return roster.get(self, db, path)
                if path == '/api/features':
                    return features.get(self, db)
                if path == '/api/grants':
                    return grants.get(self, db)
                if path.startswith('/api/timetable/'):
                    return timetable.get(self, db, path)
                if path.startswith('/api/swaps/'):
                    return swaps.get(self, db, path)
                if path.startswith('/api/alerts/'):
                    return alerts.get(self, db, path)
                if path.startswith('/api/reminders/'):
                    return reminders.get(self, db, path)
                if path.startswith('/api/bookings/'):
                    return bookings.get(self, db, path)
                if path.startswith('/api/faults/'):
                    return faults.get(self, db, path)
                if path == '/api/home':
                    return homes.get(self, db)
                if path.startswith('/api/loans/'):
                    return loans.get(self, db, path)
                if path.startswith('/api/proctor/'):
                    return proctor.get(self, db, path)
                if path.startswith('/api/duties/'):
                    return duties.get(self, db, path)
                if path.startswith('/api/handover/'):
                    return handover.get(self, db, path)
                if path.startswith('/api/hours/'):
                    return hours.get(self, db, path)
                if path.startswith('/api/minimum/'):
                    return minimum.get(self, db, path)
                if path.startswith('/api/maker/'):
                    return maker.get(self, db, path)
                if path.startswith('/api/training/'):
                    return training.get(self, db, path)
                if path.startswith('/api/collect/'):
                    return collect.get(self, db, path)
                if path == '/api/version':
                    version = updates.installed_version(ROOT)
                    tray = (ROOT / 'dist/CampusTray.exe').exists()
                    return self.reply(200, {'name': 'CampusView', 'version': version, 'tray': tray, 'trayVersion': version if tray else None})
                if path == '/api/setup-steps':
                    if not self.require_admin(db):
                        return
                    return self.reply(200, setup.view(self, db))
                if path == '/api/reset':
                    if not self.require_admin(db):
                        return
                    return reset.view(self, db)
                if path == '/api/server-backup':
                    if not self.require_admin(db):
                        return
                    return self.reply(200, backups.status(self.backup_folder()))
                if path == '/api/server-names':
                    if not self.require_admin(db):
                        return
                    return self.reply(200, server_names.info(self, db))
                if path == '/api/update':
                    if not self.require_admin(db):
                        return
                    force = parse_qs(urlsplit(self.path).query).get('force') == ['1']
                    reason = self.server.updater.why_not()
                    return self.reply(200, {**updates.status(self.store, ROOT, force), 'install': {'possible': reason is None, 'reason': reason}})
                if path == '/api/update-progress':
                    if not self.require_admin(db):
                        return
                    return self.reply(200, {'progress': self.server.updater.progress()})
                if path == '/api/session':
                    collect.sweep(self, db)          # every screen starts here, so what is due for deletion goes even with 자료 취합 off
                    session = self.session(db)
                    needs_setup = db.execute('SELECT COUNT(*) FROM admins').fetchone()[0] == 0
                    return self.reply(200, {'authenticated': bool(session), 'username': session['username'] if session else None, 'csrfToken': session['csrf'] if session else None, 'needsSetup': needs_setup, 'canSetup': needs_setup and self.local_setup(),
                                            'viewLocked': bool(self.view_lock(db)), 'floorLimits': limits.public(), 'viewer': not session and self.viewer(db),
                                            'loginScreen': self.login_screen(db)})
                if path == '/api/state':
                    row = db.execute('SELECT * FROM state WHERE id=1').fetchone()
                    query, hidden = parse_qs(urlsplit(self.path).query), not self.sees_cameras(db)
                    # The window says whether it holds the cameras: after a login or logout the same revision is sent again.
                    if query.get('since') == [str(row['revision'])] and (query.get('cameras') == ['hidden']) == hidden:
                        return self.reply(204)
                    payload = json.loads(row['payload'])
                    if hidden:
                        payload['cameras'] = []
                    emptied = db.execute("SELECT 1 FROM settings WHERE key='mapResetRevision'").fetchone() is not None      # reset.py
                    # After a reset the shipped map is not the one to go back to (「최초 구조로 복원」).
                    default = json.loads(json.dumps(MINIMAL_STRUCTURE)) if emptied else self.store.default_structure()
                    return self.reply(200, {**payload, 'emptied': emptied, 'camerasHidden': hidden, 'revision': row['revision'], 'updatedAt': row['updated_at'], 'updatedBy': row['updated_by'],
                                            'defaultStructure': default})
                if path == '/api/backups' or re.fullmatch(r'/api/backups/\d+', path):
                    if not self.require_admin(db):
                        return
                    if path == '/api/backups':
                        return self.reply(200, {'backups': [dict(r) for r in db.execute('SELECT revision,updated_at,updated_by FROM history ORDER BY revision DESC')]})
                    row = db.execute('SELECT * FROM history WHERE revision=?', (int(path.rsplit('/', 1)[1]),)).fetchone()
                    return self.reply(200, json.loads(row['payload'])) if row else self.fail(404, '백업이 없습니다.')
            return self.fail(404, '요청한 기능이 없습니다.')
        if path.startswith('/samples/'):       # 가상 학교로 채운 예시 파일(관리자 단계마다 하나)
            name = unquote(path[9:])
            if name in SAMPLE_FILES and (ROOT / 'demo/files' / name).is_file():
                return devices.send_file(self, (ROOT / 'demo/files' / name).read_bytes(), SAMPLE_FILES[name], 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            return self.fail(404, '파일이 없습니다.')
        if path == '/fonts/SUIT-Variable.woff2':
            return self.send_static(path[1:])
        m = re.fullmatch(r'/props/((?:icons/(?:top|device)|textures)/[a-z0-9_]{1,40}\.svg)', path)
        if m:
            return self.send_static('props/' + m[1]) if (ROOT / 'dist/props' / m[1]).is_file() else self.fail(404, '파일이 없습니다.')
        allowed = {'/': 'index.html', '/index.html': 'index.html', '/app.js': 'app.js', '/form.js': 'form.js', '/sync.js': 'sync.js', '/trial.js': 'trial.js', '/site-editor.js': 'site-editor.js', '/plans.js': 'plans.js', '/place.js': 'place.js', '/ai-school.js': 'ai-school.js', '/guide.js': 'guide.js', '/grants.js': 'grants.js', '/duties.js': 'duties.js', '/handover.js': 'handover.js', '/newyear.js': 'newyear.js', '/school.js': 'school.js', '/school-ui.js': 'school-ui.js', '/devices-printer.js': 'devices-printer.js', '/devices-map.js': 'devices-map.js', '/access.js': 'access.js', '/staff.js': 'staff.js', '/home.js': 'home.js', '/timetable.js': 'timetable.js', '/swaps.js': 'swaps.js', '/alerts.js': 'alerts.js', '/reminders.js': 'reminders.js', '/tray.js': 'tray.js', '/traychoice.js': 'traychoice.js', '/hours.js': 'hours.js', '/minimum.js': 'minimum.js', '/curriculum.js': 'curriculum.js', '/elective.js': 'elective.js', '/rooms.js': 'rooms.js', '/bookings.js': 'bookings.js', '/faults.js': 'faults.js', '/collect.js': 'collect.js', '/homeset.js': 'homeset.js', '/loans.js': 'loans.js', '/proctor.js': 'proctor.js', '/maker.js': 'maker.js', '/setup.js': 'setup.js', '/map3d.js': 'map3d.js', '/ui.js': 'ui.js', '/ui.css': 'ui.css', '/CampusTray.exe': 'CampusTray.exe', '/lock.html': 'lock.html', '/lock.js': 'lock.js', '/welcome.html': 'welcome.html', '/welcome.js': 'welcome.js', '/style.css': 'style.css', '/data.js': 'data.js', '/favicon.svg': 'favicon.svg', '/school-plan.png': 'school-plan.png', '/school-logo.png': 'school-logo.png'}
        if path not in allowed or (path == '/CampusTray.exe' and not (ROOT / 'dist/CampusTray.exe').exists()):
            return self.fail(404, '파일이 없습니다.')
        if path in ('/', '/index.html') or path in LOCKED_FILES:
            with self.store.connect() as db:
                allowed_view = self.can_view(db)
                login_window = allowed_view and path in ('/', '/index.html') and self.needs_login_window(db)
            if not allowed_view:
                if path in LOCKED_FILES:
                    return self.fail(401, '조회 비밀번호를 입력해야 볼 수 있습니다.')
                return self.send_static('lock.html')
            if login_window:
                return self.send_static('welcome.html' if self.first_visit() else 'lock.html')
            if path == '/data.js':        # the starting data is camera positions too
                with self.store.connect() as db:
                    if not self.sees_cameras(db):
                        return self.send_bytes(b'window.CAMPUS_SEED = [];\n', 'text/javascript; charset=utf-8')
        if self.store.blank and path in BLANK_FILES:
            return self.send_bytes(BLANK_FILES[path][1], BLANK_FILES[path][0])
        return self.send_static(allowed[path])

    def do_POST(self):
        self.mutate()

    def do_PUT(self):
        self.mutate()

    def refuse_upload(self):
        """Too large: read the rest away first, or the sender sees a broken connection instead of the reason."""
        for _ in self.incoming(int(self.headers['Content-Length']), 10, time.monotonic() + training.UPLOAD_DEADLINE):
            pass
        return self.fail(413, f'파일은 {training.MAX_PDF // 1024 // 1024}MB까지 올릴 수 있습니다.')

    def refuse_unread(self, status, message):
        """Answer before taking in any of the body. Then throw away what still arrives, for a few seconds at most,
        so that an honest sender reads the reason instead of seeing a broken connection."""
        self.fail(status, message)
        try:
            length = min(int(self.headers.get('Content-Length', '0')), training.UPLOAD_BODY)
            for _ in self.incoming(length, 1, time.monotonic() + 5):
                pass
        except (ValueError, OSError):
            pass

    def screen_epoch(self):
        """Changes at every school reset: a screen opened before it holds things that are gone and may not save them."""
        with self.store.connect() as db:
            row = db.execute("SELECT value FROM settings WHERE key='screenEpoch'").fetchone()
        return json.loads(row['value']) if row else ''

    def stale(self):
        return self.reply(409, {'error': reset.STALE, 'reload': True})

    def mutate(self):
        if not self.mutation_origin():
            return self.fail(403, '같은 서버의 관리자 화면에서 요청하세요.')
        path = urlsplit(self.path).path
        if path.startswith('/api/trial/'):
            return self.trial_post(path)
        if not self.enter_trial(path):
            return
        self.arrived = self.store.gate.generation        # before anyone is checked (reset.Gate)
        if not re.fullmatch(r'[0-9]{0,12}', self.headers.get('Content-Length') or ''):
            return self.fail(400, '요청 형식 또는 크기가 올바르지 않습니다.')
        if self.trial and int(self.headers.get('Content-Length') or 0) > 4096 and self.server.trials.full(self.trial):
            return self.refuse_unread(507, '체험 학교에 넣을 수 있는 양을 다 썼습니다. 위쪽 [처음으로 되돌리기]를 눌러 주세요.')
        gate = next((m for m in (training, collect, elective) if path in m.UPLOAD_PATHS), None)
        if not gate:
            if int(self.headers.get('Content-Length') or 0) > MAX_OUTSIDE and not self.known_sender(path):
                return self.refuse_unread(401, '로그인한 뒤에 보낼 수 있습니다. 화면을 새로 열어 로그인해 주세요.')
            return self.accept(path, False)
        # The large limit and the long wait are only for a signed-in sender, known from the headers alone.
        with self.store.connect() as db:
            refusal = gate.upload_refusal(self, db, path)
        if refusal:
            return self.refuse_unread(*refusal)
        slots = self.server.trial_upload_slots if self.trial else self.server.upload_slots   # 체험이 몰려도 학교 자리는 그대로
        if not slots.acquire(timeout=training.UPLOAD_WAIT):
            return self.refuse_unread(503, '지금 올리는 사람이 많습니다. 잠시 뒤 다시 올려 주세요.')
        try:
            return self.accept(path, True)
        finally:
            slots.release()

    def known_sender(self, path):
        """Signed in, from the headers alone: anyone else has nothing large to send."""
        with self.store.connect() as db:
            if path.startswith('/api/agent/'):
                return reminders._agent(self, db) is not None
            return bool(self.session(db)) or staff.current(self, db) is not None

    def accept(self, path, upload):
        try:
            if upload and training.UPLOAD_BODY < int(self.headers.get('Content-Length', '0')) <= MAX_BODY:
                return self.refuse_upload()
            data = self.read_body(training.UPLOAD_BODY, training.UPLOAD_TIMEOUT, training.UPLOAD_DEADLINE) if upload else self.read_body(demo.MAX_BODY if self.trial else MAX_BODY)
        except (ValueError, OSError):
            return self.fail(400, '요청 형식 또는 크기가 올바르지 않습니다.')
        # Every write of the web and the tray passes here, so a school reset is held off in this one place (reset.py).
        if path in reset.UNGATED:
            return self.dispatch(path, data)
        try:
            with self.store.gate.request(self.arrived):
                if not path.startswith('/api/agent/') and path not in reset.NO_EPOCH and self.headers.get('X-Campus-Epoch', '') != self.screen_epoch():
                    return self.stale()
                return self.dispatch(path, data)
        except reset.Stale:
            return self.stale()

    def dispatch(self, path, data):
        with self.store.connect() as db:
            staff.turn(db)
            timetable.turn(db)
            minimum.turn(db)
            handover.turn(db)
        if path in ('/api/login', '/api/setup') and self.command == 'POST':
            username, password = data.get('username'), data.get('password')
            if not self.store.allowed_attempt(self.client_address[0]):
                return self.fail(429, '로그인 시도가 많습니다. 15분 뒤 다시 시도하세요.')
            if not isinstance(username, str) or not isinstance(password, str) or len(username) > 40 or len(password) > 128:
                return self.fail(400, '아이디 또는 비밀번호 형식이 올바르지 않습니다.')
            with self.store.connect() as db:
                if path == '/api/setup':
                    if not self.local_setup():
                        return self.fail(403, '최초 관리자 등록은 서버 컴퓨터의 localhost에서만 가능합니다.')
                    if not credentials_valid(username, password):
                        return self.fail(400, '아이디는 영문·숫자·._- 3~40자, 비밀번호는 12~128자로 입력하세요.')
                    db.execute('BEGIN IMMEDIATE')
                    if db.execute('SELECT COUNT(*) FROM admins').fetchone()[0]:
                        return self.fail(409, '관리자 계정이 이미 등록되어 있습니다.')
                    salt = secrets.token_hex(16)
                    db.execute('INSERT INTO admins VALUES(?,?,?)', (username, salt, password_hash(password, salt)))
                else:
                    user = db.execute('SELECT * FROM admins WHERE username=?', (username,)).fetchone()
                    result = password_hash(password, user['salt'] if user else '00' * 16)
                    if not user or not hmac.compare_digest(result, user['hash']):
                        return self.fail(401, '아이디 또는 비밀번호가 일치하지 않습니다.')
                    self.store.forgive(self.client_address[0])
                token, csrf = self.store.issue_session(db, username)
                db.commit()
            return self.reply(200, {'authenticated': True, 'username': username, 'csrfToken': csrf, 'needsSetup': False, 'canSetup': False}, self.session_cookie(token))
        if path == '/api/view-login' and self.command == 'POST':
            if not self.store.allowed_attempt(self.client_address[0]):
                return self.fail(429, '시도가 많습니다. 15분 뒤 다시 시도하세요.')
            password = data.get('password')
            with self.store.connect() as db:
                lock = self.view_lock(db)
                if not lock:
                    return self.reply(200, {'ok': True})
                if not isinstance(password, str) or len(password) > 128 or not hmac.compare_digest(password_hash(password, lock['salt']), lock['hash']):
                    return self.fail(401, '조회 비밀번호가 일치하지 않습니다.')
                self.store.forgive(self.client_address[0])
                token = secrets.token_urlsafe(32)
                db.execute('DELETE FROM viewer_sessions WHERE expires <= ?', (time.time(),))
                db.execute('INSERT INTO viewer_sessions VALUES(?,?)', (hashlib.sha256(token.encode()).hexdigest(), time.time() + SESSION_SECONDS))
                db.commit()
            return self.reply(200, {'ok': True}, self.view_cookie(token))
        if path == '/api/view-logout' and self.command == 'POST':
            try:
                token = SimpleCookie(self.headers.get('Cookie', ''))[VIEW_COOKIE].value
            except Exception:
                token = ''
            with self.store.connect() as db:
                db.execute('DELETE FROM viewer_sessions WHERE token_hash=?', (hashlib.sha256(token.encode()).hexdigest(),)); db.commit()
            return self.reply(200, {'ok': True}, self.view_cookie('', 0))
        if path.startswith('/api/timetable/') and self.command == 'POST':
            # The administrator or a timetable officer (a staff member chosen in 학교 설정) authorises in timetable.py.
            with self.store.connect() as db:
                return timetable.mutate(self, db, path, data)
        if path == '/api/home' and self.command == 'POST':
            # 홈 정리: everyone signed in keeps their own. Authorised in homes.py.
            with self.store.connect() as db:
                return homes.mutate(self, db, data)
        if path.startswith('/api/swaps/') and self.command == 'POST':
            # Teachers ask for date-specific swaps; the timetable officer approves. Authorised in swaps.py.
            with self.store.connect() as db:
                return swaps.mutate(self, db, path, data)
        if path.startswith('/api/alerts/') and self.command == 'POST':
            # 학사일정 알림 (staff, timetable officers) and the NEIS import (administrator). Authorised in alerts.py.
            with self.store.connect() as db:
                return alerts.mutate(self, db, path, data)
        for prefix, module in (('/api/reminders/', reminders), ('/api/bookings/', bookings), ('/api/faults/', faults), ('/api/loans/', loans), ('/api/proctor/', proctor), ('/api/duties/', duties), ('/api/handover/', handover), ('/api/hours/', hours), ('/api/minimum/', minimum), ('/api/maker/', maker), ('/api/training/', training), ('/api/collect/', collect),
                               ('/api/roster/', roster)):
            if path.startswith(prefix) and self.command == 'POST':
                # Deadlines (teachers), 시수 점검 and 시간표 만들기 (timetable officers) authorise themselves.
                with self.store.connect() as db:
                    return module.mutate(self, db, path, data)
        if path.startswith('/api/agent/training/') and self.command == 'POST':
            with self.store.connect() as db:
                return training.agent_post(self, db, path, data)
        if path.startswith('/api/agent/swaps/') and self.command == 'POST':
            with self.store.connect() as db:
                return swaps.agent_post(self, db, path, data)
        if path == '/api/agent/pc' and self.command == 'POST':
            with self.store.connect() as db:
                return pcs.agent_post(self, db, data)
        if path == '/api/agent/printers' and self.command == 'POST':
            with self.store.connect() as db:
                return pcs.agent_printers(self, db, data)
        if path.startswith('/api/agent/') and self.command == 'POST':
            with self.store.connect() as db:
                return reminders.agent_post(self, db, path, data)
        if path.startswith('/api/staff/') and self.command == 'POST':
            # Staff sign-in, onboarding progress and the staff/admin edits authorise themselves in staff.py.
            with self.store.connect() as db:
                return staff.mutate(self, db, path, data)
        with self.store.connect() as db:
            session = self.require_admin(db, mutation=True)
            if not session:
                return
            if path == '/api/server-backup' and self.command == 'POST':
                # Copying many PDFs takes longer than a browser waits: the screen asks for the status until it is done.
                threading.Thread(target=self.back_up_now, args=(self.store.path, self.backup_folder()), daemon=True).start()
                return self.reply(202, {'started': True})
            if path.startswith('/api/reset/') and self.command == 'POST':
                return reset.mutate(self, db, path, data, session)
            if path == '/api/server-names' and self.command == 'POST':
                return server_names.mutate(self, db, data)
            if path == '/api/features' and self.command == 'POST':
                return features.save(self, db, data)
            if path == '/api/grants' and self.command == 'POST':
                return grants.save(self, db, session, data)
            if path == '/api/update-install' and self.command == 'POST':
                return self.install_update(db, session, data)
            if path == '/api/update-settings' and self.command == 'POST':
                if not isinstance(data.get('enabled'), bool):
                    return self.fail(400, '설정 형식이 올바르지 않습니다.')
                updates.set_enabled(self.store, data['enabled'])
                return self.reply(200, {'enabled': data['enabled']})
            if path == '/api/setup-steps' and self.command == 'POST':
                return setup.save(self, db, data)
            if path == '/api/login-screen' and self.command == 'POST':
                if not isinstance(data.get('show'), bool) or set(data) != {'show'}:
                    return self.fail(400, '설정 형식이 올바르지 않습니다.')
                db.execute("INSERT OR REPLACE INTO settings VALUES('loginScreen',?)", (json.dumps({'show': data['show']}),))
                db.commit()
                return self.reply(200, {'loginScreen': data['show']})
            if path == '/api/view-lock' and self.command == 'POST':
                enabled, password = data.get('enabled'), data.get('password')
                if not isinstance(enabled, bool) or password is not None and not isinstance(password, str):
                    return self.fail(400, '설정 형식이 올바르지 않습니다.')
                row = db.execute("SELECT value FROM settings WHERE key='viewLock'").fetchone()
                lock = json.loads(row['value']) if row else {}
                if password:
                    if not 8 <= len(password) <= 128:
                        return self.fail(400, '조회 비밀번호는 8~128자로 정하세요.')
                    salt = secrets.token_hex(16)
                    lock = {'salt': salt, 'hash': password_hash(password, salt)}
                if enabled and not lock.get('hash'):
                    return self.fail(400, '조회 비밀번호를 먼저 입력하세요.')
                lock['enabled'] = enabled
                db.execute("INSERT OR REPLACE INTO settings VALUES('viewLock',?)", (json.dumps(lock),))
                if password or not enabled:
                    db.execute('DELETE FROM viewer_sessions')  # new password: everyone signs in again
                db.commit()
                return self.reply(200, {'viewLocked': enabled})
            if path.startswith('/api/plans'):
                return plans.mutate(self, db, path, data, validate_state)
            if path.startswith('/api/devices/pcs/'):
                return pcs.admin_post(self, db, path, data, session['username'])
            if path.startswith('/api/devices/'):
                return devices.mutate(self, db, path, data, session)
            if path == '/api/logout' and self.command == 'POST':
                db.execute('DELETE FROM sessions WHERE token_hash=?', (session['token_hash'],))
                db.commit()
                return self.reply(200, {'ok': True}, self.session_cookie('', 0))
            if path == '/api/password' and self.command == 'POST':
                old, new = data.get('currentPassword'), data.get('newPassword')
                if not isinstance(old, str) or len(old) > 128 or not credentials_valid(session['username'], new):
                    return self.fail(400, '새 비밀번호는 12~128자로 입력하세요.')
                if not self.store.allowed_attempt(self.client_address[0]):
                    return self.fail(429, '시도가 많습니다. 15분 뒤 다시 시도하세요.')
                user = db.execute('SELECT * FROM admins WHERE username=?', (session['username'],)).fetchone()
                if not hmac.compare_digest(password_hash(old, user['salt']), user['hash']):
                    return self.fail(401, '현재 비밀번호가 일치하지 않습니다.')
                salt = secrets.token_hex(16)
                db.execute('UPDATE admins SET salt=?,hash=? WHERE username=?', (salt, password_hash(new, salt), user['username']))
                db.execute('DELETE FROM sessions WHERE username=?', (user['username'],))
                token, csrf = self.store.issue_session(db, user['username']); db.commit()
                return self.reply(200, {'authenticated': True, 'username': user['username'], 'csrfToken': csrf}, self.session_cookie(token))
            if path == '/api/state' and self.command == 'PUT':
                data = upgrade_state(data)   # 1.2.7 이전 화면이 열려 있던 창에서 저장해도 v3로 받는다
                try:
                    valid = validate_state(data)
                except (TypeError, ValueError, KeyError):
                    valid = False
                if not valid:
                    return self.fail(400, '구조도 데이터 형식이 올바르지 않습니다.')
                db.execute('BEGIN IMMEDIATE')
                row = db.execute('SELECT * FROM state WHERE id=1').fetchone()
                if self.headers.get('If-Match') != str(row['revision']):
                    return self.reply(409, {'error': '다른 창에서 데이터가 변경되었습니다. 편집본을 백업하고 최신 자료를 불러오세요.', 'revision': row['revision']})
                # A window that never received the cameras must not save an empty list over them. Windows opened before
                # this version do not say; they are refused when every stored camera would disappear.
                held, stored = self.headers.get('X-Campus-Cameras'), {c['id'] for c in json.loads(row['payload'])['cameras']}
                if held == 'hidden' or held is None and stored and not stored & {c['id'] for c in data['cameras']}:
                    return self.fail(412, '이 창은 CCTV 자료를 받지 않은 상태입니다. 저장하면 CCTV가 모두 지워지므로 막았습니다. 화면을 새로고침한 뒤 다시 편집해 주세요.')
                db.execute('INSERT INTO history VALUES(?,?,?,?)', (row['revision'], row['updated_at'], row['updated_by'], row['payload']))
                db.execute('DELETE FROM history WHERE revision NOT IN (SELECT revision FROM history ORDER BY revision DESC LIMIT 20)')
                updated, revision = now(), row['revision'] + 1
                payload = canonical(data)
                db.execute('UPDATE state SET revision=?,updated_at=?,updated_by=?,payload=? WHERE id=1', (revision, updated, session['username'], json.dumps(payload, ensure_ascii=False)))
                db.commit()
                return self.reply(200, {**payload, 'revision': revision, 'updatedAt': updated, 'updatedBy': session['username']})
        return self.fail(404, '요청한 기능이 없습니다.')

class Server(ThreadingHTTPServer):
    # Windows의 SO_REUSEADDR는 이미 다른 프로그램이 쓰는 포트에도 붙게 해, 예전 현황판이 계속 답하는 일이 생깁니다.
    # Windows에서는 포트를 혼자 쓰게(SO_EXCLUSIVEADDRUSE) 묶고, 이미 쓰는 중이면 시작하지 않습니다.
    allow_reuse_address = os.name != 'nt'
    request_queue_size = 128        # 기본값 5로는 여럿이 함께 열 때 넘친 연결이 몇 초씩 쉬었다가 다시 옵니다

    def __init__(self, *args, **kwargs):
        self.turns = threading.BoundedSemaphore(TURNS)
        super().__init__(*args, **kwargs)

    def server_bind(self):
        if os.name == 'nt' and hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def running_elsewhere(port, timeout=1.5):
    """Return what already answers on this port: {'version': ...} for a CampusView, {} for something else, None if free."""
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=timeout):
            pass
    except OSError:
        return None
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=timeout)
    try:
        conn.request('GET', '/api/version')
        res = conn.getresponse()
        body = json.loads(res.read(4096)) if res.status == 200 else {}
        return {'version': body.get('version')} if isinstance(body, dict) and body.get('name') == 'CampusView' else {}
    except (OSError, ValueError, http.client.HTTPException):
        return {}
    finally:
        conn.close()


def set_console_title(text):
    if os.name == 'nt':
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleTitleW(text)
        except Exception:  # a title is only a convenience
            pass


class Inside(Handler):
    """One request answered without a network: prepares the trial school through the same checks as the screens."""
    def __init__(self, store, who, method, path, data):
        self.made, self.path, self.command, self.client_address = store, path, method, ('127.0.0.1', 0)
        self.headers, self.answer = {}, None
        with store.connect() as db:
            token, csrf = store.issue_session(db, demo.ADMIN) if who == 'admin' else staff.issue_session(db, who)
            db.commit()
            self.headers = {'Cookie': f'{COOKIE if who == "admin" else staff.COOKIE}={token}', 'X-CSRF-Token': csrf}
            try:
                getattr(self, 'ask_' + method.lower())(db, urlsplit(path).path, data)
            finally:
                db.execute('DELETE FROM sessions'); db.execute('DELETE FROM staff_sessions'); db.commit()

    store = property(lambda self: self.made)

    def wakes_sender(self):     # a trial school being prepared; self.trial stays unset, it would change the cookie names
        return False

    def reply(self, status, data=None, cookie=None):
        if status != 200:
            raise RuntimeError(f'trial school: {self.path}: {status} {data}')
        self.answer = data

    def ask_get(self, db, path, data):
        (bookings if path.startswith('/api/bookings/') else proctor if path.startswith('/api/proctor/') else duties if path.startswith('/api/duties/') else handover if path.startswith('/api/handover/') else minimum if path.startswith('/api/minimum/') else swaps).get(self, db, path)

    def ask_post(self, db, path, data):
        for prefix, module in (('/api/reminders/', reminders), ('/api/training/', training), ('/api/collect/', collect), ('/api/swaps/', swaps), ('/api/bookings/', bookings), ('/api/faults/', faults), ('/api/loans/', loans), ('/api/proctor/', proctor), ('/api/duties/', duties), ('/api/handover/', handover), ('/api/minimum/', minimum), ('/api/staff/', staff)):
            if path.startswith(prefix):
                return module.mutate(self, db, path, data)
        session = self.require_admin(db, mutation=True)
        if path == '/api/features':
            return features.save(self, db, data)
        return grants.save(self, db, session, data) if path == '/api/grants' else devices.mutate(self, db, path, data, session)


def ask_inside(store, who, path, data):
    return Inside(store, who, 'GET' if data is None else 'POST', path, data).answer


def make_server(host, port, db_path):
    server = Server((host, port), Handler)
    server.store = Store(db_path)
    server.trials = demo.Trials(Path(db_path).parent / 'demo', ROOT / 'demo', lambda path: Store(path, ROOT / 'demo'), ask_inside)
    server.upload_slots = threading.BoundedSemaphore(training.UPLOAD_SLOTS)
    server.trial_upload_slots = threading.BoundedSemaphore(TRIAL_UPLOAD_SLOTS)
    server.tls = False
    server.daemon_threads = True
    def back_up_before_update():
        folder = backups.folder_for(db_path, ROOT)
        return (folder / backups.make(Path(db_path), folder)['name']).resolve()     # the screen may show it
    server.updater = update_install.Updater(ROOT, db_path, back_up_before_update, server.shutdown)
    return server

def main():
    parser = argparse.ArgumentParser(description='Campus View local shared server')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8766)
    parser.add_argument('--db', type=Path, default=ROOT / 'runtime/campus.sqlite3')
    parser.add_argument('--cert', type=Path); parser.add_argument('--key', type=Path)
    args = parser.parse_args()
    if bool(args.cert) != bool(args.key):
        parser.error('--cert and --key must be used together')
    version = updates.installed_version(ROOT) or 'dev'
    other = running_elsewhere(args.port) if args.port else None
    if other is not None:
        what = f"CampusView {other['version'] or '(unknown version)'}" if 'version' in other else 'another program'
        print(f'Port {args.port} is already used by {what}. This CampusView {version} was not started.', flush=True)
        print('Turn the other CampusView off (icon next to the clock, or close its window; else end python.exe in Task Manager) and start again.', flush=True)
        raise SystemExit(2)
    try:
        server = make_server(args.host, args.port, args.db)
    except OSError as err:
        print(f'Could not open port {args.port}: {err}. Close the program using it and start again.', flush=True)
        raise SystemExit(2)
    set_console_title(f'CampusView {version} - http://localhost:{server.server_port}/')
    if args.cert:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(args.cert, args.key)
        # The handshake waits in each sender's own thread: in the one that accepts, a single silent sender would stop the whole server.
        server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False); server.tls = True
    print(f'CampusView {version}: {"https" if server.tls else "http"}://localhost:{server.server_port} (bind={args.host})', flush=True)
    print('First administrator: open the administrator menu on this server via localhost.', flush=True)
    threading.Thread(target=backups.run_daily, args=(server.store.path, backups.folder_for(server.store.path, ROOT)), daemon=True).start()
    threading.Thread(target=server.trials.warm, args=(server.store,), daemon=True).start()
    threading.Thread(target=faults.run, args=(server.store,), daemon=True).start()
    update_install.hand_over_to_launcher(ROOT, args.db, args.host, server.server_port, args.cert, server.shutdown)
    update_install.started(args.db, updates.installed_version(ROOT))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    if server.updater.restarting:
        raise SystemExit(update_install.RESTART_EXIT)

if __name__ == '__main__':
    main()
