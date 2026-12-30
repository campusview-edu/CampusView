"""Printer / IT-device inventory: storage, network discovery and one-click connect scripts.

Standard library only. Wired into server.py through initialize(), get() and mutate().
"""
import concurrent.futures
import http.client
import ipaddress
import json
import re
import secrets
import socket
import struct
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

def _load_limits():
    """층 상한은 limits.py 한 곳에서만 정한다(server.py가 먼저 올려 둔 것을 재사용, 같은 파일일 때만)."""
    import importlib.util
    import sys
    path = Path(__file__).resolve().with_name('limits.py')
    mod = sys.modules.get('campus_limits')
    if mod is not None:
        try:
            if Path(mod.__file__).resolve() == path:
                return mod
        except (AttributeError, TypeError, OSError):
            pass
    spec = importlib.util.spec_from_file_location('campus_limits', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    sys.modules['campus_limits'] = mod
    return mod


limits = _load_limits()

# Ports are module-level so tests can point them at a simulator.
RAW_PORT, IPP_PORT, LPD_PORT, SNMP_PORT = 9100, 631, 515, 161
SCAN_LIMIT = 1024          # most hosts one scan may touch (a /22)
CONNECT_TIMEOUT = 0.35
SNMP_TIMEOUT = 0.8

FIELDS = {  # name: max length
    'name': 60, 'model': 120, 'maker': 60, 'ip': 45, 'mac': 17, 'serial': 60,
    'b': 80, 'room': 60, 'roomId': 100, 'driver': 120, 'driverInf': 260, 'note': 300, 'status': 20,
}
STATUSES = ('사용', '점검 필요', '고장', '보관', '폐기 예정')
SAFE_NAME = re.compile(r'[^0-9A-Za-z가-힣ㄱ-ㅎㅏ-ㅣ _\-.()\[\]#+]')
SAFE_PATH = re.compile(r'[^0-9A-Za-z가-힣 _\-.()\\:$]')


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def initialize(db):
    for table in ('printers', 'assets'):
        db.execute(f'''CREATE TABLE IF NOT EXISTS {table}(
            id TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at TEXT NOT NULL, updated_by TEXT NOT NULL)''')
    db.execute('''CREATE TABLE IF NOT EXISTS asset_history(
        seq INTEGER PRIMARY KEY AUTOINCREMENT, asset_id TEXT NOT NULL, at TEXT NOT NULL, by TEXT NOT NULL,
        action TEXT NOT NULL, changes TEXT NOT NULL)''')
    db.execute('CREATE INDEX IF NOT EXISTS asset_history_asset ON asset_history(asset_id, seq)')
    db.execute('''CREATE TABLE IF NOT EXISTS seats(
        room TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at TEXT NOT NULL, updated_by TEXT NOT NULL)''')
    db.execute('''CREATE TABLE IF NOT EXISTS furniture(
        room TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at TEXT NOT NULL, updated_by TEXT NOT NULL)''')


def _num(v, lo, hi, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not lo <= v <= hi:
        raise ValueError(f'{what} 값이 올바르지 않습니다.')
    return round(float(v), 2)


def clean_place(data, out):
    """Floor and optional map point (site coordinates, same space as the CCTV markers)."""
    f = data.get('f')
    if f in ('', None):
        out['f'] = None
    elif limits.floor_ok(f):   # 지하 -1~-5, 1~20층, 옥상 99, 실외 0 (limits.py)
        out['f'] = f
    else:
        raise ValueError('층 값이 올바르지 않습니다.')
    x, y = data.get('x'), data.get('y')
    if x is None and y is None:
        out['x'] = out['y'] = None
    else:
        out['x'], out['y'] = _num(x, -200, 400, '지도 X'), _num(y, -200, 400, '지도 Y')
        if out['f'] is None:
            raise ValueError('지도 위치를 저장하려면 층도 필요합니다.')


# ---------------------------------------------------------------- validation
def clean(data):
    """Return a normalised printer dict or raise ValueError with a Korean message."""
    if not isinstance(data, dict):
        raise ValueError('프린터 정보 형식이 올바르지 않습니다.')
    out = {}
    for key, limit in FIELDS.items():
        v = data.get(key, '')
        if v is None:
            v = ''
        if not isinstance(v, str) or len(v) > limit:
            raise ValueError(f'{key} 값이 너무 길거나 올바르지 않습니다.')
        out[key] = v.strip()
    out['name'] = SAFE_NAME.sub('_', out['name'])
    if not out['name']:
        raise ValueError('프린터 이름을 입력하세요.')
    try:
        ip = ipaddress.ip_address(out['ip'])
    except ValueError:
        raise ValueError('IP 주소(예: 10.1.2.30)를 정확히 입력하세요.') from None
    if ip.version != 4 or ip.is_unspecified or ip.is_multicast:
        raise ValueError('IPv4 프린터 주소만 등록할 수 있습니다.')
    out['ip'] = str(ip)
    if out['mac'] and not re.fullmatch(r'([0-9a-f]{2}[:-]){5}[0-9a-f]{2}', out['mac'], re.I):
        raise ValueError('MAC 주소 형식이 올바르지 않습니다.')
    out['mac'] = out['mac'].lower().replace('-', ':')
    out['driver'] = SAFE_NAME.sub('', out['driver'])
    if out['driverInf'] and (SAFE_PATH.search(out['driverInf']) or not out['driverInf'].lower().endswith('.inf')):
        raise ValueError('드라이버 INF 경로는 \\\\서버\\공유\\드라이버.inf 형식으로 입력하세요.')
    if out['status'] and out['status'] not in STATUSES:
        raise ValueError('상태 값이 올바르지 않습니다.')
    out['status'] = out['status'] or '사용'
    clean_place(data, out)
    out['ipp'] = data.get('ipp') is True
    return out


def rows(db, table='printers'):
    return [{**json.loads(r['payload']), 'id': r['id'], 'updatedAt': r['updated_at'], 'updatedBy': r['updated_by']}
            for r in db.execute(f'SELECT * FROM {table}')]


# ------------------------------------------------- other IT devices / storage
ASSET_KINDS = ('데스크톱', '노트북', '태블릿·단말기', '모니터', '전자칠판·TV', '프로젝터', '네트워크 장비', '충전 보관함', '기타')
ASSET_FIELDS = {'name': 60, 'kind': 20, 'model': 120, 'serial': 300, 'owner': 60, 'b': 80, 'room': 60,
                'roomId': 100, 'note': 300, 'status': 20, 'mgmtNo': 60, 'acquired': 10, 'ip': 45, 'spec': 120, 'category': 20,
                'host': 60, 'os': 60}      # PC 이름, 윈도우 버전: filled in by the tray program (pcs.py)
ASSET_KEYS = (*ASSET_FIELDS, 'qty', 'f', 'x', 'y')
# Fields only an administrator receives (network/inventory details).
# Who sent a printer from the tray program. Kept through edits and imports; only an administrator receives it.
ORIGIN = ('source', 'sentBy', 'sentStaff', 'sentDevice')
PRIVATE = {'printers': ('ip', 'mac', 'serial', 'driverInf', *ORIGIN), 'assets': ('ip', 'serial', 'host', 'os')}
HISTORY_FIELDS = ('kind', 'name', 'qty', 'status', 'owner', 'mgmtNo', 'acquired', 'model', 'spec', 'serial', 'ip', 'host', 'os',
                  'b', 'f', 'room', 'category', 'note')
_CTRL_TEXT = re.compile(r'[\x00-\x1f\x7f]')


def clean_asset(data):
    if not isinstance(data, dict):
        raise ValueError('기기 정보 형식이 올바르지 않습니다.')
    out = {}
    for key, limit in ASSET_FIELDS.items():
        v = data.get(key, '')
        if v is None:
            v = ''
        if not isinstance(v, str) or len(v) > limit:
            raise ValueError(f'{key} 값이 너무 길거나 올바르지 않습니다.')
        out[key] = _CTRL_TEXT.sub(' ', v).strip()
    if out['kind'] not in ASSET_KINDS:
        raise ValueError('기기 종류를 선택하세요.')
    out['name'] = out['name'] or out['kind']
    if out['acquired'] and not re.fullmatch(r'\d{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?)?', out['acquired']):
        raise ValueError('도입일자는 2023-03-08 또는 2023 형식으로 입력하세요.')
    if out['ip']:
        try:
            ip = ipaddress.ip_address(out['ip'])
        except ValueError:
            raise ValueError(f'IP 주소 \'{out["ip"]}\'이(가) 올바르지 않습니다.') from None
        if ip.version != 4:
            raise ValueError('IPv4 주소만 적을 수 있습니다.')
        out['ip'] = str(ip)
    if out['status'] and out['status'] not in STATUSES:
        raise ValueError('상태 값이 올바르지 않습니다.')
    out['status'] = out['status'] or '사용'
    qty = data.get('qty', 1)
    if isinstance(qty, bool) or not isinstance(qty, int) or not 1 <= qty <= 9999:
        raise ValueError('수량은 1~9999 사이의 정수로 입력하세요.')
    out['qty'] = qty
    clean_place(data, out)
    return out


SEAT_ROOM = re.compile(r'[A-Za-z0-9_\-]{1,80}\|' + limits.floor_regex() + r'\|[^|\x00-\x1f]{1,100}')
SEAT_LIMIT = 200


def clean_seats(seats):
    if not isinstance(seats, list) or len(seats) > SEAT_LIMIT:
        raise ValueError(f'자리는 한 실에 {SEAT_LIMIT}개까지 둘 수 있습니다.')
    out, ids = [], set()
    for s in seats:
        if not isinstance(s, dict):
            raise ValueError('자리 정보 형식이 올바르지 않습니다.')
        sid, name, note = s.get('id'), s.get('name', ''), s.get('note', '')
        if not isinstance(sid, str) or not re.fullmatch(r'[0-9a-z]{1,24}', sid) or sid in ids:
            raise ValueError('자리 번호가 올바르지 않습니다.')
        if not isinstance(name, str) or len(name) > 40 or not isinstance(note, str) or len(note) > 80:
            raise ValueError('자리 이름은 40자, 메모는 80자까지 입력할 수 있습니다.')
        staff_id = s.get('staffId') or ''
        if not isinstance(staff_id, str) or staff_id and not re.fullmatch(r'[A-Za-z0-9_-]{1,20}', staff_id):
            raise ValueError('연결한 교직원 정보가 올바르지 않습니다.')
        ids.add(sid)
        seat = {'id': sid, 'name': _CTRL_TEXT.sub(' ', name).strip(), 'note': _CTRL_TEXT.sub(' ', note).strip(),
                'x': _num(s.get('x'), 0, 100, '자리 X'), 'y': _num(s.get('y'), 0, 100, '자리 Y'),
                'w': _num(s.get('w'), 1, 100, '자리 폭'), 'd': _num(s.get('d'), 1, 100, '자리 깊이')}
        if staff_id:
            seat['staffId'] = staff_id   # link to the staff master (교직원 마스터), shown as a staff card
        out.append(seat)
    return out


# 실 내부 구조도의 가구: app/web/props/icons/top/ 의 그림 이름과 같아야 한다. 값은 (이름, 기본 폭 m, 기본 깊이 m).
FURNITURE = {
    'desk_student': ('학생 책상', .7, .5), 'chair_student': ('학생 의자', .4, .4), 'desk_teacher': ('교사 책상', 1.4, .7), 'chair_office': ('사무용 의자', .6, .6),
    'desk_pc': ('컴퓨터 책상', 1.2, .7), 'table_round': ('원형 탁자', 1.6, 1.6), 'sofa': ('소파', 1.8, .8), 'bed_clinic': ('보건실 침대', 1.0, 2.0),
    'lab_bench': ('실험대', 2.4, 1.0), 'lectern': ('교탁', 1.2, .6), 'blackboard': ('칠판', 3.6, .3), 'locker': ('사물함', 2.4, .5),
    'cabinet': ('문서 캐비닛', .9, .45), 'bookshelf': ('책꽂이', 1.2, .35), 'printer_mfp': ('복합기', .8, .7), 'printer_small': ('소형 프린터', .45, .4),
    'server_rack': ('서버 랙', .6, 1.0), 'network_switch': ('네트워크 함', .5, .2), 'wifi_ap': ('무선 AP', .3, .3), 'cctv': ('CCTV', .2, .2),
    'door_swing': ('문', .9, .9), 'plant': ('화분', .5, .5), 'toilet_stall': ('화장실 칸', 1.0, 1.5), 'sink': ('세면대', .6, .5)}
FURNITURE_LIMIT = 300


def clean_furniture(items):
    if not isinstance(items, list) or len(items) > FURNITURE_LIMIT:
        raise ValueError(f'가구는 한 실에 {FURNITURE_LIMIT}개까지 둘 수 있습니다.')
    out, ids = [], set()
    for f in items:
        if not isinstance(f, dict):
            raise ValueError('가구 정보 형식이 올바르지 않습니다.')
        fid, kind, rot = f.get('id'), f.get('kind'), f.get('rot', 0)
        if not isinstance(fid, str) or not re.fullmatch(r'[0-9a-z]{1,24}', fid) or fid in ids:
            raise ValueError('가구 번호가 올바르지 않습니다.')
        if kind not in FURNITURE:
            raise ValueError('가구 종류가 올바르지 않습니다.')
        if isinstance(rot, bool) or rot not in (0, 90, 180, 270):
            raise ValueError('가구 방향은 0·90·180·270도만 쓸 수 있습니다.')
        ids.add(fid)
        out.append({'id': fid, 'kind': kind, 'x': _num(f.get('x'), 0, 100, '가구 X'), 'y': _num(f.get('y'), 0, 100, '가구 Y'),
                    'w': _num(f.get('w'), .5, 100, '가구 폭'), 'd': _num(f.get('d'), .5, 100, '가구 깊이'), 'rot': int(rot)})
    return out


def furniture_rooms(db, cameras=True):
    rooms = {r['room']: json.loads(r['payload']) for r in db.execute('SELECT * FROM furniture')}
    if cameras:
        return rooms
    return {room: [i for i in items if i.get('kind') != 'cctv'] for room, items in rooms.items()}


def _blank(v):
    return v is None or v == ''


def log_change(db, aid, user, action, old, new):
    """Append one history entry: {field: [before, after]} for the fields that changed."""
    old, new = old or {}, new or {}
    changes = {k: [old.get(k), new.get(k)] for k in HISTORY_FIELDS
               if not (_blank(old.get(k)) and _blank(new.get(k))) and old.get(k) != new.get(k)}
    if old and new and (old.get('x'), old.get('y')) != (new.get('x'), new.get('y')):
        changes['map'] = ['', '지도 위치 변경' if new.get('x') is not None else '지도 위치 지움']
    if action == '수정' and not changes:
        return
    db.execute('INSERT INTO asset_history(asset_id, at, by, action, changes) VALUES(?,?,?,?,?)',
               (aid, now(), user, action, json.dumps(changes, ensure_ascii=False)))


def asset_history(db, aid):
    return [{'at': r['at'], 'by': r['by'], 'action': r['action'], 'changes': json.loads(r['changes'])}
            for r in db.execute('SELECT * FROM asset_history WHERE asset_id=? ORDER BY seq DESC LIMIT 200', (aid,))]


def public(items, table, admin):
    if admin:
        return items
    return [{k: v for k, v in item.items() if k not in PRIVATE[table]} for item in items]


def seat_rooms(db):
    return {r['room']: json.loads(r['payload']) for r in db.execute('SELECT * FROM seats')}


def find(db, pid):
    r = db.execute('SELECT * FROM printers WHERE id=?', (pid,)).fetchone()
    return {**json.loads(r['payload']), 'id': r['id']} if r else None


# ------------------------------------------- printers sent by the tray program
# No administrator approves these and other teachers run [연결하기] on them, so little is taken: name, private IPv4,
# driver name. Never a driver INF path, and nothing already in the list is changed.
TRAY_USER = '알림 프로그램'            # updatedBy is public: the teacher's name goes into the private sentBy instead
SENT_LIMIT = 20                       # one request
SENDER_LIMIT = 30                     # printers one computer, or one teacher, may have in the list
PRINTER_LIMIT = 2000                  # no tray adds beyond this
SCHOOL_NETS = tuple(ipaddress.ip_network(n) for n in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'))
_ANY_CTRL = re.compile(r'[\x00-\x1f\x7f-\x9f\u2028\u2029]')


def _found(raw):
    if not isinstance(raw, dict):
        raise ValueError('프린터 정보 형식이 올바르지 않습니다.')
    # No MAC: behind Proxy ARP every printer of another subnet shows the gateway's, so it cannot tell two apart.
    got = {k: raw.get(k, '') for k in ('name', 'ip', 'driver')}
    if any(not isinstance(v, str) or len(v) > FIELDS[k] or _ANY_CTRL.search(v) for k, v in got.items()):
        raise ValueError('프린터 정보가 너무 길거나 쓸 수 없는 글자가 있습니다.')
    try:
        ip = ipaddress.IPv4Address(got['ip'])
    except ValueError:
        ip = None
    # .0 and .255 are the network and broadcast address of the usual /24 (the server does not know the PC's mask).
    if ip is None or not any(ip in net for net in SCHOOL_NETS) or ip.packed[3] in (0, 255):
        raise ValueError('학교 내부망(사설 IP) 프린터만 등록할 수 있습니다.')
    return {**got, 'ipp': raw.get('ipp') is True}


def add_found(db, found, place, sender, staff_id, device_id):
    """Add the printers that are not in the list yet. The caller holds BEGIN IMMEDIATE, so two PCs cannot add one twice."""
    have = rows(db)
    ips = {r.get('ip') for r in have}
    names = {str(r.get('name', '')).casefold() for r in have}
    sent = sum(1 for r in have if r.get('source') == 'tray' and (r.get('sentDevice') == device_id or r.get('sentStaff') == staff_id))
    added = known = 0
    skipped = []
    for raw in found:
        try:
            item = clean({**_found(raw), **place})
        except ValueError as e:
            skipped.append(str(e))
            continue
        if item['ip'] in ips:
            known += 1
            continue
        if sent >= SENDER_LIMIT or len(have) + added >= PRINTER_LIMIT:
            skipped.append('알림 프로그램으로 등록할 수 있는 프린터 수를 넘었습니다.')
            continue
        # [연결하기] takes a queue of the same name for this printer, so a second one of a name gets a number.
        name, n = item['name'], 2
        while item['name'].casefold() in names:
            tail = f' ({n})'
            item['name'], n = name[:FIELDS['name'] - len(tail)] + tail, n + 1
        save(db, TRAY_USER, {**item, 'source': 'tray', 'sentBy': sender, 'sentStaff': staff_id, 'sentDevice': device_id})
        ips.add(item['ip'])
        names.add(item['name'].casefold())
        added += 1
        sent += 1
    return {'added': added, 'known': known, 'skipped': skipped}


def _origin(old):
    return {k: old[k] for k in ORIGIN if k in old} if old else {}


# ------------------------------------------------------------------- SNMP
def _ber_len(n):
    if n < 0x80:
        return bytes([n])
    b = n.to_bytes((n.bit_length() + 7) // 8, 'big')
    return bytes([0x80 | len(b)]) + b


def _tlv(tag, value):
    return bytes([tag]) + _ber_len(len(value)) + value


def _int(v):
    return _tlv(0x02, v.to_bytes(max(1, (v.bit_length() + 8) // 8), 'big', signed=True))


def _oid(dotted):
    parts = [int(p) for p in dotted.split('.')]
    body = bytes([40 * parts[0] + parts[1]])
    for p in parts[2:]:
        chunk = [p & 0x7F]
        p >>= 7
        while p:
            chunk.append(0x80 | (p & 0x7F))
            p >>= 7
        body += bytes(reversed(chunk))
    return _tlv(0x06, body)


def snmp_request(oids, community='public', version=1, request_id=1):
    """SNMP GET packet. version 0 = v1, 1 = v2c."""
    binds = b''.join(_tlv(0x30, _oid(o) + b'\x05\x00') for o in oids)
    pdu = _tlv(0xA0, _int(request_id) + _int(0) + _int(0) + _tlv(0x30, binds))
    return _tlv(0x30, _int(version) + _tlv(0x04, community.encode()) + pdu)


def _read(buf, i):
    tag = buf[i]
    n = buf[i + 1]
    i += 2
    if n & 0x80:
        k = n & 0x7F
        n = int.from_bytes(buf[i:i + k], 'big')
        i += k
    return tag, buf[i:i + n], i + n


def _decode_oid(b):
    parts = [b[0] // 40, b[0] % 40]
    v = 0
    for x in b[1:]:
        v = (v << 7) | (x & 0x7F)
        if not x & 0x80:
            parts.append(v)
            v = 0
    return '.'.join(map(str, parts))


def snmp_parse(packet):
    """Return {oid: value} from a GetResponse; skips missing objects."""
    _, msg, _ = _read(packet, 0)
    i = 0
    for _ in range(2):              # version, community
        _, _, i = _read(msg, i)
    tag, pdu, _ = _read(msg, i)
    if tag != 0xA2:
        return {}
    i = 0
    _, _, i = _read(pdu, i)         # request id
    _, err, i = _read(pdu, i)
    if int.from_bytes(err, 'big'):
        return {}
    _, _, i = _read(pdu, i)         # error index
    _, binds, _ = _read(pdu, i)
    out, j = {}, 0
    while j < len(binds):
        _, bind, j = _read(binds, j)
        _, oid, k = _read(bind, 0)
        vtag, val, _ = _read(bind, k)
        if vtag == 0x04:
            text = val.decode('utf-8', 'replace') if not (len(val) == 6 and not val.isascii()) else ':'.join(f'{x:02x}' for x in val)
            out[_decode_oid(oid)] = text.strip('\x00 ').strip()
        elif vtag in (0x02, 0x41, 0x42, 0x43):
            out[_decode_oid(oid)] = int.from_bytes(val, 'big', signed=vtag == 0x02)
    return out


OIDS = {
    'sysDescr': '1.3.6.1.2.1.1.1.0',
    'sysName': '1.3.6.1.2.1.1.5.0',
    'sysLocation': '1.3.6.1.2.1.1.6.0',
    'model': '1.3.6.1.2.1.25.3.2.1.3.1',          # hrDeviceDescr
    'serial': '1.3.6.1.2.1.43.5.1.1.17.1',        # prtGeneralSerialNumber
    'tonerMax': '1.3.6.1.2.1.43.11.1.1.8.1.1',
    'tonerLevel': '1.3.6.1.2.1.43.11.1.1.9.1.1',
}


def snmp_get(ip, community='public'):
    names = list(OIDS)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(SNMP_TIMEOUT)
        try:
            s.sendto(snmp_request([OIDS[n] for n in names], community, 1, secrets.randbelow(2**30)), (ip, SNMP_PORT))
            values = snmp_parse(s.recvfrom(65535)[0])
        except (OSError, IndexError, ValueError):
            return {}
    by_oid = {v: k for k, v in OIDS.items()}
    return {by_oid[o]: v for o, v in values.items() if o in by_oid}


# -------------------------------------------------------------------- IPP
def _ipp_attr(tag, name, value):
    n, v = name.encode(), value.encode()
    return bytes([tag]) + struct.pack('>H', len(n)) + n + struct.pack('>H', len(v)) + v


def ipp_model(ip):
    """printer-make-and-model through IPP Get-Printer-Attributes, or '' if IPP is unavailable."""
    body = (b'\x02\x00\x00\x0b' + struct.pack('>I', 1) + b'\x01'
            + _ipp_attr(0x47, 'attributes-charset', 'utf-8')
            + _ipp_attr(0x48, 'attributes-natural-language', 'en')
            + _ipp_attr(0x45, 'printer-uri', f'ipp://{ip}:{IPP_PORT}/ipp/print')
            + _ipp_attr(0x44, 'requested-attributes', 'printer-make-and-model') + b'\x03')
    try:
        conn = http.client.HTTPConnection(ip, IPP_PORT, timeout=2)
        conn.request('POST', '/ipp/print', body, {'Content-Type': 'application/ipp'})
        data = conn.getresponse().read(65536)
        conn.close()
    except (OSError, http.client.HTTPException):
        return None
    key = b'printer-make-and-model'
    at = data.find(key)
    if at < 0:
        return '' if data[:2] in (b'\x02\x00', b'\x01\x01', b'\x02\x01') else None
    i = at + len(key)
    n = struct.unpack('>H', data[i:i + 2])[0]
    return data[i + 2:i + 2 + n].decode('utf-8', 'replace').strip()


# ------------------------------------------------------------------- scan
def local_networks():
    """Best guess of the server's own /24 networks (no packets leave the PC)."""
    ips = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(('10.255.255.255', 1))
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    try:
        ips.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    nets = {str(ipaddress.ip_network(ip + '/24', strict=False)) for ip in ips
            if ipaddress.ip_address(ip).is_private and not ipaddress.ip_address(ip).is_loopback and not ip.startswith('169.254.')}
    return sorted(nets)


def parse_targets(text):
    """'10.1.2.0/24', '10.1.2.10-10.1.2.80' or one IP, comma separated. Private IPv4 only."""
    hosts = []
    for part in re.split(r'[,\s]+', (text or '').strip()):
        if not part:
            continue
        if '-' in part:
            a, b = (ipaddress.IPv4Address(x.strip()) for x in part.split('-', 1))
            if int(b) < int(a):
                raise ValueError('범위의 끝 주소가 시작 주소보다 작습니다.')
            if int(b) - int(a) >= SCAN_LIMIT:
                raise ValueError(f'한 번에 {SCAN_LIMIT}개 주소까지 찾을 수 있습니다.')
            hosts += [ipaddress.IPv4Address(n) for n in range(int(a), int(b) + 1)]
        else:
            net = ipaddress.IPv4Network(part, strict=False)
            if net.num_addresses > SCAN_LIMIT:
                raise ValueError(f'한 번에 {SCAN_LIMIT}개 주소까지 찾을 수 있습니다(/22 이하).')
            hosts += list(net.hosts()) or [net.network_address]
        if len(hosts) > SCAN_LIMIT:
            raise ValueError(f'한 번에 {SCAN_LIMIT}개 주소까지 찾을 수 있습니다.')
    if not hosts:
        raise ValueError('찾을 주소 범위를 입력하세요.')
    if any(not h.is_private for h in hosts):
        raise ValueError('학교 내부망(사설 IP) 주소만 찾을 수 있습니다.')
    return [str(h) for h in dict.fromkeys(hosts)]


def _open(ip, port):
    try:
        with socket.create_connection((ip, port), timeout=CONNECT_TIMEOUT):
            return True
    except OSError:
        return False


def arp_table():
    try:
        # Only the ASCII IP/MAC columns matter; the rest is in the console code page (e.g. cp949).
        out = subprocess.run(['arp', '-a'], capture_output=True, timeout=5,
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout.decode('ascii', 'replace')
    except (OSError, subprocess.SubprocessError):
        return {}
    return {m[0]: m[1].lower().replace('-', ':') for m in re.findall(r'(\d+\.\d+\.\d+\.\d+)\s+(([0-9a-f]{2}[-:]){5}[0-9a-f]{2})', out, re.I)}


def probe(ip, community='public'):
    ports = [p for p in (RAW_PORT, IPP_PORT, LPD_PORT) if _open(ip, p)]
    snmp = snmp_get(ip, community)
    is_printer = bool(ports) or 'serial' in snmp or 'tonerMax' in snmp
    if not is_printer:
        return None
    ipp = IPP_PORT in ports and ipp_model(ip)
    model = snmp.get('model') or (ipp if isinstance(ipp, str) else '') or snmp.get('sysDescr', '')
    toner = None
    if isinstance(snmp.get('tonerMax'), int) and snmp['tonerMax'] > 0 and isinstance(snmp.get('tonerLevel'), int) and snmp['tonerLevel'] >= 0:
        toner = round(100 * snmp['tonerLevel'] / snmp['tonerMax'])
    return {
        'ip': ip, 'ports': ports, 'model': model[:120], 'maker': (model.split() or [''])[0][:60],
        'name': (snmp.get('sysName') or '')[:60], 'serial': str(snmp.get('serial') or '')[:60],
        'sysLocation': str(snmp.get('sysLocation') or '')[:60], 'snmp': bool(snmp),
        'ipp': ipp is not None and ipp is not False, 'toner': toner,
    }


def scan(targets, community='public'):
    hosts = parse_targets(targets)
    with concurrent.futures.ThreadPoolExecutor(max_workers=64) as pool:
        found = [r for r in pool.map(lambda h: probe(h, community), hosts) if r]
    macs = arp_table()
    for r in found:
        r['mac'] = macs.get(r['ip'], '')
    return {'scanned': len(hosts), 'found': found}


# ------------------------------------------------------- connect script
CONNECT_PS1 = r'''
$ErrorActionPreference = 'Stop'
$Name = '__NAME__'; $IP = '__IP__'; $Driver = '__DRIVER__'; $Inf = '__INF__'; $Ipp = __IPP__
$id = [Security.Principal.WindowsIdentity]::GetCurrent()
if (-not ([Security.Principal.WindowsPrincipal]$id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
  Write-Host '관리자 권한 확인 창에서 [예]를 눌러 주세요.'
  try { Start-Process -FilePath $env:ComSpec -ArgumentList '/c', ('"' + $env:CV_SELF + '"') -Verb RunAs } catch { Write-Host '권한 요청이 취소되었습니다.' }
  exit
}
Write-Host ''
Write-Host "  프린터 연결: $Name ($IP)" -ForegroundColor Cyan
Write-Host ''
function Done($msg) { Write-Host "  $msg" -ForegroundColor Green; Write-Host ''; Read-Host '  Enter 키를 누르면 창이 닫힙니다' | Out-Null; exit 0 }
function Fail($msg) { Write-Host "  $msg" -ForegroundColor Red; Write-Host ''; Read-Host '  Enter 키를 누르면 창이 닫힙니다' | Out-Null; exit 1 }
try {
  if (Get-Printer | Where-Object { $_.Name -eq $Name }) { Done '이미 이 PC에 연결되어 있습니다.' }
  if (-not (Test-Connection -ComputerName $IP -Count 1 -Quiet)) { Write-Host '  (응답 확인이 안 되지만 연결을 계속 시도합니다)' -ForegroundColor Yellow }
  if ($Driver -and -not (Get-PrinterDriver | Where-Object { $_.Name -eq $Driver }) -and $Inf) {
    Write-Host '  드라이버 설치 중...'
    if (-not (Test-Path -LiteralPath $Inf)) { Write-Host "  드라이버 파일에 접근할 수 없습니다: $Inf" -ForegroundColor Yellow }
    else { pnputil.exe /add-driver "$Inf" /install | Out-Null; try { Add-PrinterDriver -Name $Driver } catch { Write-Host "  드라이버 등록 실패: $($_.Exception.Message)" -ForegroundColor Yellow } }
  }
  if ($Driver -and (Get-PrinterDriver | Where-Object { $_.Name -eq $Driver })) {
    $port = "CampusView_$IP"
    if (-not (Get-PrinterPort -Name $port -ErrorAction SilentlyContinue)) { Add-PrinterPort -Name $port -PrinterHostAddress $IP }
    Add-Printer -Name $Name -DriverName $Driver -PortName $port
    Done "연결했습니다. (드라이버: $Driver)"
  }
  if ($Ipp) {
    try { Add-Printer -Name $Name -IppURL "http://${IP}:631/ipp/print"; Done '연결했습니다. (Windows 기본 IPP 드라이버)' }
    catch { Write-Host "  IPP 연결 실패: $($_.Exception.Message)" -ForegroundColor Yellow }
  }
  $msg = '이 PC에 맞는 드라이버가 없어 자동 연결하지 못했습니다.'
  if ($Driver) { $msg += " 필요한 드라이버: $Driver" }
  Fail ($msg + ' 정보화 담당자에게 드라이버 설치를 요청하세요.')
} catch { Fail ('연결 중 오류: ' + $_.Exception.Message) }
'''

CMD_HEAD = ('@echo off\r\nchcp 65001 >nul\r\nset "CV_SELF=%~f0"\r\n'
            'powershell -NoProfile -ExecutionPolicy Bypass -Command "$t=[IO.File]::ReadAllText($env:CV_SELF,[Text.Encoding]::UTF8);'
            ' iex ($t.Substring($t.IndexOf(\'#\'+\'PS1#\')+5))"\r\nexit /b\r\n#PS1#\r\n')


def _ps(v):
    return v.replace("'", "''").replace('‘', '').replace('’', '').replace('‚', '').replace('‛', '').replace('\r', '').replace('\n', '')


def connect_script(p):
    values = {'NAME': _ps(p['name']), 'IP': _ps(str(ipaddress.IPv4Address(p['ip']))), 'DRIVER': _ps(p.get('driver', '')),
              'INF': _ps(p.get('driverInf', '')), 'IPP': '$true' if p.get('ipp') or not p.get('driver') else '$false'}
    # In one pass: a name that spells another placeholder stays as written.
    body = re.sub(r'__(NAME|IP|DRIVER|INF|IPP)__', lambda m: values[m[1]], CONNECT_PS1)
    return (CMD_HEAD + body.replace('\n', '\r\n')).encode('utf-8')


COLLECT_PS1 = r'''
$list = foreach ($p in Get-Printer) {
  $port = Get-PrinterPort -Name $p.PortName -ErrorAction SilentlyContinue
  $ip = if ($port -and $port.PrinterHostAddress) { $port.PrinterHostAddress } elseif ($p.PortName -match '(\d{1,3}(\.\d{1,3}){3})') { $Matches[1] } else { $null }
  if ($ip) { [ordered]@{ name = $p.Name; ip = $ip; driver = $p.DriverName; location = $p.Location; pc = $env:COMPUTERNAME } }
}
$json = ConvertTo-Json -InputObject @($list) -Compress
Set-Clipboard -Value $json
Write-Host ''
Write-Host "  이 PC의 네트워크 프린터 $(@($list).Count)대 정보를 복사했습니다." -ForegroundColor Green
Write-Host '  현황판 [프린터] 화면의 [붙여넣어 가져오기]에 Ctrl+V 하세요.'
Write-Host ''
Read-Host '  Enter 키를 누르면 창이 닫힙니다' | Out-Null
'''


def collect_script():
    return (CMD_HEAD + COLLECT_PS1.replace('\n', '\r\n')).encode('utf-8')


# ------------------------------------------------------------------ xlsx
# Minimal Office Open XML writer/reader (standard library only). Cells are written as inline
# strings, so nothing in an exported sheet is ever evaluated as a formula.
XLSX_MAX_BYTES = 5 * 1024 * 1024
XLSX_MAX_UNZIPPED = 40 * 1024 * 1024
XLSX_MAX_ROWS = 2000
_CTRL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f]')


def _x(v):
    return _CTRL.sub('', str(v)).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def _col(i):
    s = ''
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def write_xlsx(sheets):
    """sheets: [{'name', 'rows': [[str]], 'widths': [int], 'lists': {col_index: [options]}, 'header': bool}]"""
    import io, zipfile
    ns = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    rel = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   + ''.join(f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(len(sheets)))
                   + '</Types>')
        z.writestr('_rels/.rels', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr('xl/workbook.xml', f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="{ns}" xmlns:r="{rel}"><sheets>'
                   + ''.join(f'<sheet name="{_x(s["name"])}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, s in enumerate(sheets)) + '</sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + ''.join(f'<Relationship Id="rId{i + 1}" Type="{rel}/worksheet" Target="worksheets/sheet{i + 1}.xml"/>' for i in range(len(sheets)))
                   + f'<Relationship Id="rId{len(sheets) + 1}" Type="{rel}/styles" Target="styles.xml"/></Relationships>')
        z.writestr('xl/styles.xml', f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="{ns}">'
                   '<fonts count="2"><font><sz val="11"/><name val="맑은 고딕"/></font><font><b/><sz val="11"/><name val="맑은 고딕"/></font></fonts>'
                   '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
                   '<fill><patternFill patternType="solid"><fgColor rgb="FFDCE6F2"/></patternFill></fill></fills>'
                   '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
                   '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
                   '<xf numFmtId="49" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyNumberFormat="1"/>'
                   '<xf numFmtId="49" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs></styleSheet>')
        for i, s in enumerate(sheets):
            header = s.get('header', True)
            cols = ''.join(f'<col min="{c + 1}" max="{c + 1}" width="{w}" customWidth="1" style="2"/>' for c, w in enumerate(s.get('widths', [])))
            data = ''
            for r, row in enumerate(s['rows']):
                style = ' s="1"' if header and r == 0 else ''
                data += f'<row r="{r + 1}">' + ''.join(
                    f'<c r="{_col(c)}{r + 1}" t="inlineStr"{style}><is><t xml:space="preserve">{_x(v)}</t></is></c>'
                    for c, v in enumerate(row) if v not in ('', None)) + '</row>'
            dv = ''
            lists = {c: opts for c, opts in (s.get('lists') or {}).items() if opts}
            if lists:
                items = []
                for c, opts in lists.items():
                    formula = ','.join(o.replace(',', ' ').replace('"', '') for o in opts)[:250]
                    items.append(f'<dataValidation type="list" allowBlank="1" showErrorMessage="0" sqref="{_col(c)}2:{_col(c)}{XLSX_MAX_ROWS}"><formula1>"{_x(formula)}"</formula1></dataValidation>')
                dv = f'<dataValidations count="{len(items)}">' + ''.join(items) + '</dataValidations>'
            pane = '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>' if header else ''
            z.writestr(f'xl/worksheets/sheet{i + 1}.xml', f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="{ns}">'
                       + pane + (f'<cols>{cols}</cols>' if cols else '') + f'<sheetData>{data}</sheetData>' + dv + '</worksheet>')
    return buf.getvalue()


def read_xlsx(blob):
    """Rows of the first worksheet as lists of strings."""
    import io, zipfile
    import xml.etree.ElementTree as ET
    if len(blob) > XLSX_MAX_BYTES:
        raise ValueError('엑셀 파일은 5MB 이하만 올릴 수 있습니다.')
    try:
        z = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        raise ValueError('xlsx 형식의 엑셀 파일이 아닙니다. 엑셀에서 「Excel 통합 문서(*.xlsx)」로 저장해 올려 주세요.') from None
    if sum(i.file_size for i in z.infolist()) > XLSX_MAX_UNZIPPED:
        raise ValueError('엑셀 파일 내용이 너무 큽니다.')
    ns = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main',
          'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
          'p': 'http://schemas.openxmlformats.org/package/2006/relationships'}

    def xml(name):
        data = z.read(name)
        if b'<!DOCTYPE' in data or b'<!ENTITY' in data:
            raise ValueError('지원하지 않는 엑셀 파일입니다.')
        return ET.fromstring(data)
    try:
        wb = xml('xl/workbook.xml')
        first = wb.find('m:sheets/m:sheet', ns)
        rid = first.get('{%s}id' % ns['r'])
        target = next(x.get('Target') for x in xml('xl/_rels/workbook.xml.rels').findall('p:Relationship', ns) if x.get('Id') == rid)
        target = target.lstrip('/')
        sheet_path = target if target.startswith('xl/') else 'xl/' + target
        shared = []
        if 'xl/sharedStrings.xml' in z.namelist():
            shared = [''.join(t.text or '' for t in si.iter('{%s}t' % ns['m'])) for si in xml('xl/sharedStrings.xml').findall('m:si', ns)]
        out = []
        for row in xml(sheet_path).iter('{%s}row' % ns['m']):
            if len(out) >= XLSX_MAX_ROWS + 1:
                raise ValueError(f'한 번에 {XLSX_MAX_ROWS}줄까지 올릴 수 있습니다.')
            cells = {}
            for c in row.findall('m:c', ns):
                ref = re.match(r'([A-Z]+)', c.get('r', '')).group(1)
                idx = 0
                for ch in ref:
                    idx = idx * 26 + ord(ch) - 64
                t, v = c.get('t'), c.find('m:v', ns)
                if t == 's':
                    val = shared[int(v.text)] if v is not None else ''
                elif t == 'inlineStr':
                    val = ''.join(x.text or '' for x in c.iter('{%s}t' % ns['m']))
                elif t == 'b':
                    val = 'TRUE' if v is not None and v.text == '1' else 'FALSE'
                else:
                    val = v.text if v is not None and v.text else ''
                    if re.fullmatch(r'-?\d+\.0+', val):
                        val = val.split('.')[0]
                if idx <= 40:
                    cells[idx - 1] = val.strip()
            out.append([cells.get(i, '') for i in range(max(cells) + 1)] if cells else [])
        return out
    except (KeyError, StopIteration, AttributeError, ET.ParseError, ValueError, IndexError) as e:
        if isinstance(e, ValueError) and str(e) and not str(e).startswith('invalid'):
            raise
        raise ValueError('엑셀 파일을 읽을 수 없습니다. 내려받은 양식으로 다시 시도하세요.') from None


def send_file(handler, body, filename, mime='application/octet-stream'):
    ascii_name = re.sub(r'[^A-Za-z0-9._-]', '_', filename)
    handler.send_response(200)
    handler.headers_common()
    handler.send_header('Content-Type', mime)
    handler.send_header('Content-Disposition', f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}")
    handler.send_header('Content-Length', str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


# -------------------------------------------------------------- routes
def get(handler, db, path):
    admin = bool(handler.session(db))
    if path == '/api/devices/printers':
        return handler.reply(200, {'printers': public(rows(db), 'printers', admin), 'statuses': STATUSES})
    if path == '/api/devices/assets':
        return handler.reply(200, {'assets': public(rows(db, 'assets'), 'assets', admin), 'kinds': ASSET_KINDS, 'statuses': STATUSES})
    m = re.fullmatch(r'/api/devices/assets/([0-9a-f]{16})/history', path)
    if m:
        if not handler.require_admin(db):
            return
        return handler.reply(200, {'history': asset_history(db, m[1])})
    if path == '/api/devices/seats':
        return handler.reply(200, {'rooms': seat_rooms(db)})
    if path == '/api/devices/furniture':
        sees = handler.sees_cameras(db)       # a camera drawn on a room plan is a camera position too
        return handler.reply(200, {'rooms': furniture_rooms(db, sees), 'camerasHidden': not sees, 'kinds': {k: {'name': v[0], 'w': v[1], 'd': v[2]} for k, v in FURNITURE.items()}})
    if path == '/api/devices/collect.cmd':
        return send_file(handler, collect_script(), '프린터정보수집.cmd')
    m = re.fullmatch(r'/api/devices/printers/([0-9a-f]{16})/connect\.cmd', path)
    if m:
        p = find(db, m[1])
        if not p:
            return handler.fail(404, '프린터가 없습니다.')
        return send_file(handler, connect_script(p), f'프린터연결_{p["name"]}.cmd')
    if path == '/api/devices/networks':
        if not handler.require_admin(db):
            return
        return handler.reply(200, {'networks': local_networks()})
    return handler.fail(404, '요청한 기능이 없습니다.')


def save(db, user, item, pid=None, table='printers'):
    pid = pid or secrets.token_hex(8)
    db.execute(f'INSERT OR REPLACE INTO {table} VALUES(?,?,?,?)', (pid, json.dumps(item, ensure_ascii=False), now(), user))
    return pid


def mutate(handler, db, path, data, session):
    user = session['username']
    try:
        if path == '/api/devices/printers':
            pid = data.get('id')
            if pid is not None and (not isinstance(pid, str) or not re.fullmatch(r'[0-9a-f]{16}', pid) or not find(db, pid)):
                return handler.fail(404, '수정할 프린터가 없습니다.')
            item = clean(data)
            db.execute('BEGIN IMMEDIATE')          # the tray adds under the same lock: check and save as one
            old = find(db, pid) if pid else None
            if pid and not old:                    # deleted meanwhile: saving would bring it back
                db.rollback()
                return handler.fail(404, '수정할 프린터가 없습니다.')
            if any(r['ip'] == item['ip'] and r['id'] != pid for r in rows(db)):
                db.rollback()
                return handler.fail(409, f'{item["ip"]}은(는) 이미 등록된 주소입니다.')
            pid = save(db, user, {**item, **_origin(old)}, pid)
            db.commit()
            return handler.reply(200, {'id': pid, 'printers': rows(db)})
        if path == '/api/devices/assets':
            aid = data.get('id')
            if aid is not None and (not isinstance(aid, str) or not re.fullmatch(r'[0-9a-f]{16}', aid)
                                    or not db.execute('SELECT 1 FROM assets WHERE id=?', (aid,)).fetchone()):
                return handler.fail(404, '수정할 기기가 없습니다.')
            if db.execute('SELECT COUNT(*) FROM assets').fetchone()[0] >= 5000 and aid is None:
                return handler.fail(400, '기기 기록은 5000개까지 저장할 수 있습니다.')
            old = next((r for r in rows(db, 'assets') if r['id'] == aid), None) if aid else None
            item = clean_asset(data)
            # 지도의 「새로 등록」은 unique를 보냅니다: 같은 관리번호가 이미 있으면 두 번째 기록을 만들지 않습니다.
            if aid is None and data.get('unique') is True and item['mgmtNo']:
                flat = lambda v: ''.join(str(v).split()).casefold()
                db.execute('BEGIN IMMEDIATE')
                if any(flat(r.get('mgmtNo', '')) == flat(item['mgmtNo']) for r in rows(db, 'assets')):
                    db.rollback()
                    return handler.fail(409, '같은 관리번호의 기기가 이미 대장에 있습니다. 목록에서 골라 놓으세요.')
            aid = save(db, user, item, aid, 'assets')
            log_change(db, aid, user, '수정' if old else '등록', old, item)
            db.commit()
            return handler.reply(200, {'id': aid, 'assets': rows(db, 'assets')})
        if path == '/api/devices/assets/import':
            items = data.get('items')
            if not isinstance(items, list) or not 0 < len(items) <= XLSX_MAX_ROWS:
                return handler.fail(400, '가져올 기기 목록이 비어 있거나 너무 많습니다.')
            known = {r['id']: r for r in rows(db, 'assets')}
            by_mgmt = {}
            for r in known.values():
                if r.get('mgmtNo'):
                    by_mgmt.setdefault(r['mgmtNo'], []).append(r)
            if len(known) + sum(1 for r in items if not (isinstance(r, dict) and r.get('id') in known)) > 5000:
                return handler.fail(400, '기기 기록은 5000개까지 저장할 수 있습니다.')
            added = updated = 0
            skipped = []
            for raw in items:
                if not isinstance(raw, dict):
                    skipped.append('?: 형식 오류')
                    continue
                old = known.get(raw.get('id'))
                same = by_mgmt.get(raw.get('mgmtNo')) if not old and isinstance(raw.get('mgmtNo'), str) else None
                if same and len(same) == 1:  # ledger rows are matched by their 관리번호
                    old = same[0]
                try:
                    if old:  # spreadsheet wins; blank cells keep the current value
                        given = {k: v for k, v in raw.items() if v not in ('', None) and k in ASSET_KEYS}
                        merged = {**{k: v for k, v in old.items() if k in ASSET_KEYS}, **given}
                        moved = any(k in given and given[k] != old.get(k) for k in ('b', 'f', 'room'))
                        if moved and 'x' not in given:  # the old map point belongs to the old place
                            merged.update(x=None, y=None, roomId='')
                        item = clean_asset(merged)
                        save(db, user, item, old['id'], 'assets')
                        log_change(db, old['id'], user, '수정', old, item)
                        known[old['id']] = {**item, 'id': old['id']}
                        updated += 1
                    else:
                        item = clean_asset({k: v for k, v in raw.items() if k != 'id'})
                        aid = save(db, user, item, None, 'assets')
                        log_change(db, aid, user, '등록', None, item)
                        known[aid] = {**item, 'id': aid}
                        if item.get('mgmtNo'):
                            by_mgmt.setdefault(item['mgmtNo'], []).append(known[aid])
                        added += 1
                except ValueError as e:
                    skipped.append(f'{raw.get("name") or raw.get("kind") or "?"}: {e}')
            db.commit()
            return handler.reply(200, {'added': added, 'updated': updated, 'skipped': skipped[:20], 'assets': rows(db, 'assets')})
        if path == '/api/devices/assets/delete':
            aid = str(data.get('id', ''))
            old = next((r for r in rows(db, 'assets') if r['id'] == aid), None)
            if old:
                log_change(db, aid, user, '삭제', old, None)
            db.execute('DELETE FROM assets WHERE id=?', (aid,))
            db.commit()
            return handler.reply(200, {'assets': rows(db, 'assets')})
        if path == '/api/devices/seats':
            room = data.get('room')
            if not isinstance(room, str) or not SEAT_ROOM.fullmatch(room):
                return handler.fail(400, '실 정보가 올바르지 않습니다.')
            seats = clean_seats(data.get('seats'))
            if seats:
                if db.execute('SELECT COUNT(*) FROM seats WHERE room<>?', (room,)).fetchone()[0] >= 1000:
                    return handler.fail(400, '자리 배치는 1000개 실까지 저장할 수 있습니다.')
                db.execute('INSERT OR REPLACE INTO seats VALUES(?,?,?,?)',
                           (room, json.dumps(seats, ensure_ascii=False), now(), user))
            else:
                db.execute('DELETE FROM seats WHERE room=?', (room,))
            db.commit()
            return handler.reply(200, {'rooms': seat_rooms(db)})
        if path == '/api/devices/furniture':
            room = data.get('room')
            if not isinstance(room, str) or not SEAT_ROOM.fullmatch(room):
                return handler.fail(400, '실 정보가 올바르지 않습니다.')
            items = clean_furniture(data.get('items'))
            # The room is replaced as a whole. A camera that is not in the list was removed only if this screen had been
            # given the cameras ('full'); a plan loaded before the sign-in never had them.
            sees = handler.sees_cameras(db)
            db.execute('BEGIN IMMEDIATE')
            if not sees or data.get('cameras') != 'full':
                sent = {i['id'] for i in items}
                items += [i for i in furniture_rooms(db).get(room, []) if i.get('kind') == 'cctv' and i['id'] not in sent]
                if len(items) > FURNITURE_LIMIT:
                    db.rollback()
                    return handler.fail(400, f'가구는 한 실에 {FURNITURE_LIMIT}개까지 둘 수 있습니다.')
            if items:
                if db.execute('SELECT COUNT(*) FROM furniture WHERE room<>?', (room,)).fetchone()[0] >= 1000:
                    db.rollback()
                    return handler.fail(400, '가구 배치는 1000개 실까지 저장할 수 있습니다.')
                db.execute('INSERT OR REPLACE INTO furniture VALUES(?,?,?,?)', (room, json.dumps(items, ensure_ascii=False), now(), user))
            else:
                db.execute('DELETE FROM furniture WHERE room=?', (room,))
            db.commit()
            return handler.reply(200, {'rooms': furniture_rooms(db, sees), 'camerasHidden': not sees})
        if path == '/api/devices/printers/delete':
            db.execute('DELETE FROM printers WHERE id=?', (str(data.get('id', '')),))
            db.commit()
            return handler.reply(200, {'printers': rows(db)})
        if path == '/api/devices/printers/import':
            items = data.get('items')
            if not isinstance(items, list) or not 0 < len(items) <= XLSX_MAX_ROWS:
                return handler.fail(400, '가져올 프린터 목록이 비어 있거나 너무 많습니다.')
            db.execute('BEGIN IMMEDIATE')          # as above
            known = {r['ip']: r for r in rows(db)}
            overwrite = data.get('mode') == 'overwrite'
            added = updated = 0
            skipped = []
            for raw in items:
                try:
                    item = clean({k: raw.get(k) for k in (*FIELDS, 'f', 'x', 'y', 'ipp') if k in raw} if isinstance(raw, dict) else raw)
                except ValueError as e:
                    skipped.append(f'{raw.get("name", "?") if isinstance(raw, dict) else "?"}: {e}')
                    continue
                old = known.get(item['ip'])
                if old and overwrite:  # admin's spreadsheet wins; blank cells keep the current value
                    given = {k for k, v in raw.items() if v not in ('', None)}
                    merged = {**{k: v for k, v in old.items() if k in item}, **{k: v for k, v in item.items() if k in given}}
                    merged['ipp'] = old.get('ipp') or item['ipp']
                    if merged.get('f') != old.get('f'):  # moved to another floor: the old map point no longer applies
                        merged.update(x=None, y=None, roomId='')
                elif old:  # scan / PC collection: keep admin-entered fields, fill blanks only
                    merged = {**item, **{k: v for k, v in old.items() if k in item and v not in ('', None)}}
                    merged['ipp'] = old.get('ipp') or item['ipp']
                if old:
                    save(db, user, {**clean(merged), **_origin(old)}, old['id'])
                    updated += 1
                else:
                    known[item['ip']] = {**item, 'id': save(db, user, item)}
                    added += 1
            db.commit()
            return handler.reply(200, {'added': added, 'updated': updated, 'skipped': skipped[:20], 'printers': rows(db)})
        if path == '/api/devices/xlsx/template':
            sheets = data.get('sheets')
            ok = isinstance(sheets, list) and 0 < len(sheets) <= 3 and all(
                isinstance(s, dict) and isinstance(s.get('name'), str) and 0 < len(s['name']) <= 31
                and isinstance(s.get('rows'), list) and len(s['rows']) <= XLSX_MAX_ROWS + 50
                and all(isinstance(r, list) and len(r) <= 40 and all(isinstance(v, (str, int)) and len(str(v)) <= 1000 for v in r) for r in s['rows'])
                and all(isinstance(w, int) and 1 <= w <= 255 for w in s.get('widths', []))
                and isinstance(s.get('lists', {}), dict) for s in sheets)
            if not ok:
                return handler.fail(400, '엑셀 양식 요청이 올바르지 않습니다.')
            for s in sheets:
                s['lists'] = {int(k): [str(o)[:60] for o in v][:60] for k, v in s.get('lists', {}).items()
                              if str(k).isdigit() and isinstance(v, list)}
            return send_file(handler, write_xlsx(sheets), '프린터_목록.xlsx',
                             'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        if path == '/api/devices/xlsx/parse':
            import base64, binascii
            try:
                blob = base64.b64decode(str(data.get('file', '')), validate=True)
            except (binascii.Error, ValueError):
                return handler.fail(400, '파일을 읽을 수 없습니다.')
            return handler.reply(200, {'rows': read_xlsx(blob)})
        if path == '/api/devices/scan':
            community = data.get('community') or 'public'
            if not isinstance(community, str) or not re.fullmatch(r'[\x21-\x7e]{1,32}', community):
                return handler.fail(400, 'SNMP 커뮤니티 값이 올바르지 않습니다.')
            return handler.reply(200, scan(data.get('targets', ''), community))
    except ValueError as e:
        db.rollback()
        return handler.fail(400, str(e))
    return handler.fail(404, '요청한 기능이 없습니다.')
