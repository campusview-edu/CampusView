"""선생님 PC 등록: the tray program sends what this computer is, the teacher adds only 관리번호 and 위치.

Collected, and nothing else: computer name, maker and model, BIOS serial number, Windows version, and the address the
request came from. No installed programs, no usage. Nothing is sent until the teacher presses [등록] in the tray, because
a teacher's own laptop may run it too; a registered PC then refreshes the same five things once a day.

If the ledger (정보화기기) has exactly one record with that 관리번호, its latest facts are brought up to date. Anything
doubtful (no such number, several, a record that is no computer, a serial in that record that this PC does not report)
waits for the administrator, who accepts it as a new or existing record, or drops it.

The same window also adds the working network printers of this PC that the school list does not have yet
(agent_printers(); the rules are in devices.add_found). No administrator approves those.

Standard library only. Wired into server.py through bind(), initialize(), agent_get(), agent_post(), agent_printers(),
admin_get(), admin_post().
"""
import ipaddress
import json
import re

staff = devices = reminders = features = None
LIMITS = {'name': 40, 'maker': 60, 'model': 60, 'serial': 60, 'os': 60}
# What makers leave in the serial field when they did not fill it in: not an identity.
NO_SERIAL = re.compile(r'(to be filled.*|default string|system serial number|none|n/?a|not (specified|available|applicable)|invalid|unknown|[0.\-_ x]*|123456789?0?)', re.I)
_CTRL = re.compile(r'[\x00-\x1f\x7f]')
DEVICE = re.compile(r'[0-9a-f]{16}')
MAX_WAITING = 500
PC_KINDS = ('데스크톱', '노트북')     # the only ledger records a computer's own report may change
NOT_USED = '이 학교는 정보화기기 기능을 쓰지 않아 PC를 등록할 수 없습니다.'


def bind(staff_module, devices_module, reminders_module, features_module):
    global staff, devices, reminders, features
    staff, devices, reminders, features = staff_module, devices_module, reminders_module, features_module


def initialize(db):
    # state: 'wait' (for the administrator) | 'linked' (to an asset) | 'dropped' (by the administrator)
    db.execute('''CREATE TABLE IF NOT EXISTS pc_devices(device_id TEXT PRIMARY KEY, staff_id TEXT NOT NULL, info TEXT NOT NULL, mgmt_no TEXT NOT NULL,
                  place TEXT NOT NULL, state TEXT NOT NULL, reason TEXT NOT NULL, asset_id TEXT NOT NULL, at TEXT NOT NULL)''')


def clean_info(data, ip):
    if not isinstance(data, dict):
        raise ValueError('PC 정보 형식이 올바르지 않습니다.')
    out = {}
    for key, limit in LIMITS.items():
        v = data.get(key, '')
        if not isinstance(v, str):
            raise ValueError('PC 정보 형식이 올바르지 않습니다.')
        out[key] = re.sub(r'\s+', ' ', _CTRL.sub(' ', v)).strip()[:limit]
    if not out['name']:
        raise ValueError('PC 이름을 읽지 못했습니다.')
    if NO_SERIAL.fullmatch(out['serial']):
        out['serial'] = ''
    try:
        address = ipaddress.ip_address(ip)
        out['ip'] = str(address) if address.version == 4 and not address.is_loopback else ''
    except ValueError:
        out['ip'] = ''
    return out


def buildings(db):
    """Where a PC can be, for the tray's two lists: buildings with their floors, and room names already on the map."""
    state = json.loads(db.execute('SELECT payload FROM state WHERE id=1').fetchone()['payload'])
    out = []
    for b in state['structure']['buildings']:
        if b.get('deleted'):
            continue
        floors = [-n for n in range(int(b.get('bf') or 0), 0, -1)] + sorted(f for f in b['fs'] if f > 0)
        rooms = {str(f): [r['name'] for r in (state.get('interiors') or {}).get(f'{b["id"]}:{f}', []) if r.get('type') != 'door' and r.get('name')] for f in floors}
        out.append({'id': b['id'], 'name': b['name'], 'floors': floors, 'rooms': {k: v for k, v in rooms.items() if v}})
    return out


def clean_place(db, data):
    data = data if isinstance(data, dict) else {}
    b, f, room = data.get('b', ''), data.get('f'), data.get('room', '')
    if not isinstance(b, str) or not isinstance(room, str) or len(room) > 60 or isinstance(f, bool) or not isinstance(f, (int, type(None))):
        raise ValueError('위치 값이 올바르지 않습니다.')
    room = _CTRL.sub(' ', room).strip()
    known = {x['id']: x['floors'] for x in buildings(db)}
    if b and b not in known:
        raise ValueError('고른 건물이 학교 지도에 없습니다. 창을 새로 열어 다시 골라 주세요.')
    if f is not None and (not b or f not in known[b]):
        raise ValueError('고른 층이 그 건물에 없습니다.')
    if not room and f is None:
        raise ValueError('이 PC가 있는 곳을 적어 주세요.')
    return {'b': b, 'f': f, 'room': room}


def _same(a, b):
    return re.sub(r'\s+', '', a).casefold() == re.sub(r'\s+', '', b).casefold()


def _asset(db, aid):
    return next((r for r in devices.rows(db, 'assets') if r['id'] == aid), None) if aid else None


def _facts(info):
    return {k: v for k, v in {'host': info['name'], 'model': f'{info["maker"]} {info["model"]}'.strip(), 'serial': info['serial'], 'os': info['os'], 'ip': info['ip']}.items() if v}


def _update(db, asset, info, who, place=None, owner='', kind=None):
    """The latest facts go in; what people wrote (name, status, note, 규격 …) stays."""
    old = {k: v for k, v in asset.items() if k in devices.ASSET_KEYS}
    new = {**old, **_facts(info)}
    if kind and old.get('kind') not in PC_KINDS:    # accepted onto a record of something else: it is a computer now
        new['kind'] = kind
    if place:
        if any(place[k] != old.get(k) for k in ('b', 'f', 'room')):
            new.update(place, x=None, y=None, roomId='')         # the old map point belongs to the old place
        new['owner'] = old.get('owner') or owner
    item = devices.clean_asset(new)
    if all(item.get(k) == asset.get(k) for k in item):
        return
    devices.save(db, who, item, asset['id'], 'assets')
    if any(item.get(k) != asset.get(k) for k in item if k != 'ip'):     # an address handed out anew every day is not history
        devices.log_change(db, asset['id'], who, '수정', asset, item)


def _match(db, info, mgmt_no, device_id):
    """(asset or None, why it has to wait)."""
    same = [a for a in devices.rows(db, 'assets') if a.get('mgmtNo') and _same(a['mgmtNo'], mgmt_no)]
    if not same:
        return None, '관리대장에 없는 관리번호입니다.'
    if len(same) > 1:
        return None, f'같은 관리번호가 관리대장에 {len(same)}개 있습니다.'
    asset = same[0]
    if asset.get('kind') not in PC_KINDS:
        return None, '관리대장에는 컴퓨터가 아닌 기기로 적힌 번호입니다.'
    if asset.get('qty', 1) != 1:
        return None, '관리대장에는 여러 대를 묶어 적은 기록입니다.'
    if asset.get('serial') and not info['serial']:
        return None, '관리대장에는 일련번호가 있는데 이 PC에서는 읽지 못했습니다.'
    if asset.get('serial') and not _same(asset['serial'], info['serial']):
        return None, '관리대장에 적힌 일련번호와 다른 PC입니다.'
    other = db.execute("SELECT info FROM pc_devices WHERE asset_id=? AND state='linked' AND device_id<>?", (asset['id'], device_id)).fetchone()
    if other and (json.loads(other['info'])['serial'], json.loads(other['info'])['name']) != (info['serial'], info['name']):
        return None, '다른 PC가 이 관리번호로 이미 등록되어 있습니다.'
    return asset, ''


def _row(db, device, info=None):
    row = db.execute('SELECT * FROM pc_devices WHERE device_id=?', (device['id'],)).fetchone()
    if row or not info or not info['serial']:
        return row
    # The same computer connected again (a new number, or another teacher now): it keeps its record.
    for old in db.execute("SELECT * FROM pc_devices WHERE state='linked'").fetchall():
        was = json.loads(old['info'])
        if (was['serial'], was['name']) == (info['serial'], info['name']) and not db.execute('SELECT 1 FROM rm_devices WHERE id=?', (old['device_id'],)).fetchone():
            db.execute('UPDATE pc_devices SET device_id=?, staff_id=? WHERE device_id=?', (device['id'], device['staff_id'], old['device_id']))
            return db.execute('SELECT * FROM pc_devices WHERE device_id=?', (device['id'],)).fetchone()
    return None


def describe(db, row):
    if not row:
        return {'state': 'none'}
    asset = _asset(db, row['asset_id']) if row['state'] == 'linked' else None
    if row['state'] == 'linked' and not asset:
        return {'state': 'none'}            # the administrator removed the record
    place = {k: asset.get(k) for k in ('b', 'f', 'room')} if asset else json.loads(row['place'])
    return {'state': row['state'], 'mgmtNo': asset['mgmtNo'] if asset else row['mgmt_no'], 'place': place, 'reason': row['reason']}


# ------------------------------------------------------------------ tray
def agent_get(handler, db):
    d = reminders._agent(handler, db)
    if not d:
        return handler.fail(401, reminders.AGENT_OUT)
    if features.load(db)['assets'] == 'off':
        return handler.fail(404, NOT_USED)
    # 'printers' tells the tray to look for them; a server without this key never receives any.
    return handler.reply(200, {'pc': describe(db, _row(db, d)), 'buildings': buildings(db), 'printers': features.load(db)['printers'] == 'on'})


def agent_post(handler, db, data):
    d = reminders._agent(handler, db)
    if not d:
        return handler.fail(401, reminders.AGENT_OUT)
    if features.load(db)['assets'] == 'off':
        return handler.fail(404, NOT_USED)
    try:
        info = clean_info(data.get('info'), handler.client_address[0])
        db.execute('BEGIN IMMEDIATE')
        row, name = _row(db, d, info), json.loads(d['payload'])['name']
        who = f'{name}(알림 프로그램)'
        if 'mgmtNo' not in data:                    # the daily refresh of a registered PC
            asset = _asset(db, row['asset_id']) if row and row['state'] == 'linked' else None
            if row and row['state'] == 'wait' or asset:
                db.execute('UPDATE pc_devices SET info=?, at=? WHERE device_id=?', (json.dumps(info, ensure_ascii=False), devices.now(), d['id']))
            # Not over a record that is no computer, stands for several, or now holds another computer's serial.
            if asset and asset.get('kind') in PC_KINDS and asset.get('qty', 1) == 1 and not (asset.get('serial') and info['serial'] and not _same(asset['serial'], info['serial'])):
                _update(db, asset, info, who)
        else:
            mgmt_no = data['mgmtNo']
            if not isinstance(mgmt_no, str) or not _CTRL.sub(' ', mgmt_no).strip() or len(mgmt_no) > 60:
                raise ValueError('관리번호를 적어 주세요. PC에 붙은 라벨에 있습니다.')
            mgmt_no, place = _CTRL.sub(' ', mgmt_no).strip(), clean_place(db, data.get('place'))
            asset, reason = _match(db, info, mgmt_no, d['id'])
            if not asset and not row and db.execute("SELECT COUNT(*) FROM pc_devices WHERE state='wait'").fetchone()[0] >= MAX_WAITING:
                raise ValueError('관리자가 확인할 등록이 너무 많이 쌓였습니다. 정보화기기 담당 선생님께 알려 주세요.')
            if asset:
                _update(db, asset, info, who, place, name)
            _store(db, d['id'], d['staff_id'], info, mgmt_no, place, 'linked' if asset else 'wait', reason, asset['id'] if asset else '')
        db.commit()
    except ValueError as e:
        db.rollback()
        return handler.fail(400, str(e))
    return handler.reply(200, {'pc': describe(db, _row(db, d))})


def agent_printers(handler, db, data):
    d = reminders._agent(handler, db)
    if not d:
        return handler.fail(401, reminders.AGENT_OUT)
    try:
        found = data.get('printers')
        if not isinstance(found, list) or len(found) > devices.SENT_LIMIT:
            raise ValueError(f'프린터는 한 번에 {devices.SENT_LIMIT}대까지 보낼 수 있습니다.')
        db.execute('BEGIN IMMEDIATE')       # the feature switches and the list are read and written as one
        on = features.load(db)
        if on['printers'] == 'off' or on['assets'] == 'off':    # it is part of [이 PC 등록], which needs 정보화기기
            db.rollback()
            return handler.fail(404, '이 학교는 프린터 기능이나 정보화기기 기능을 쓰지 않습니다.')
        place = data.get('place')
        room = place.get('room') if isinstance(place, dict) else ''
        if isinstance(room, str) and devices._ANY_CTRL.search(room):
            raise ValueError('위치에 쓸 수 없는 글자가 있습니다.')
        out = devices.add_found(db, found, clean_place(db, place), json.loads(d['payload'])['name'], d['staff_id'], d['id'])
        db.commit()
    except ValueError as e:
        db.rollback()
        return handler.fail(400, str(e))
    return handler.reply(200, out)


def _store(db, device_id, staff_id, info, mgmt_no, place, state, reason, asset_id):
    db.execute('INSERT OR REPLACE INTO pc_devices VALUES(?,?,?,?,?,?,?,?,?)',
               (device_id, staff_id, json.dumps(info, ensure_ascii=False), mgmt_no, json.dumps(place, ensure_ascii=False), state, reason, asset_id, devices.now()))


# ------------------------------------------------------------------ administrator
def waiting(db):
    names = {p['id']: p['name'] for p in staff.staff_public(db)}
    return [{'id': r['device_id'], 'by': names.get(r['staff_id'], ''), 'info': json.loads(r['info']), 'mgmtNo': r['mgmt_no'], 'place': json.loads(r['place']),
             'reason': r['reason'], 'at': r['at']} for r in db.execute("SELECT * FROM pc_devices WHERE state='wait' ORDER BY at")]


def admin_get(handler, db):
    if handler.require_admin(db):
        return handler.reply(200, {'waiting': waiting(db)})


def admin_post(handler, db, path, data, user):
    row = db.execute("SELECT * FROM pc_devices WHERE device_id=? AND state='wait'", (str(data.get('id', '')),)).fetchone()
    if not row:
        return handler.fail(404, '이미 처리한 등록입니다. 화면을 새로 열어 주세요.')
    info, place = json.loads(row['info']), json.loads(row['place'])
    try:
        db.execute('BEGIN IMMEDIATE')
        if path.endswith('/drop'):
            db.execute("UPDATE pc_devices SET state='dropped' WHERE device_id=?", (row['device_id'],))
        elif path.endswith('/accept'):
            mgmt_no, kind = data.get('mgmtNo'), data.get('kind')
            if not isinstance(mgmt_no, str) or not mgmt_no.strip() or len(mgmt_no) > 60:
                raise ValueError('관리번호를 적어 주세요.')
            if kind not in ('데스크톱', '노트북'):
                raise ValueError('기기 종류를 골라 주세요.')
            mgmt_no = _CTRL.sub(' ', mgmt_no).strip()
            owner = {p['id']: p['name'] for p in staff.staff_public(db)}.get(row['staff_id'], '')
            same = [a for a in devices.rows(db, 'assets') if a.get('mgmtNo') and _same(a['mgmtNo'], mgmt_no)]
            if len(same) > 1 or same and same[0].get('qty', 1) != 1:
                raise ValueError('같은 관리번호가 여러 개이거나 여러 대를 묶어 적은 기록입니다. 목록에서 먼저 나누어 주세요.')
            if same and data.get('replace') is not True:        # the screen shows the record it would change and asks
                db.rollback()
                return handler.reply(409, {'error': '이 관리번호의 기록이 이미 있습니다.', 'asset': same[0]})
            if same:
                aid = same[0]['id']
                db.execute("DELETE FROM pc_devices WHERE asset_id=? AND state='linked'", (aid,))
                _update(db, same[0], info, user, place, owner, kind)
            else:
                if db.execute('SELECT COUNT(*) FROM assets').fetchone()[0] >= 5000:
                    raise ValueError('기기 기록은 5000개까지 저장할 수 있습니다.')
                item = devices.clean_asset({'kind': kind, 'name': info['name'], 'owner': owner, 'mgmtNo': mgmt_no, **place, **_facts(info)})
                aid = devices.save(db, user, item, None, 'assets')
                devices.log_change(db, aid, user, '등록', None, item)
            _store(db, row['device_id'], row['staff_id'], info, mgmt_no, place, 'linked', '', aid)
        else:
            raise ValueError('요청한 기능이 없습니다.')
        db.commit()
    except ValueError as e:
        db.rollback()
        return handler.fail(400, str(e))
    return handler.reply(200, {'waiting': waiting(db), 'assets': devices.rows(db, 'assets')})
