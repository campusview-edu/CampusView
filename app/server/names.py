"""교내망 전용 서버 이름: 관리자가 등록한 이름의 Host·Origin만 IP·localhost에 더해 받습니다.

이름은 정확히 같아야 합니다(와일드카드·끝부분 일치 없음). 한글 이름은 브라우저가 보내는 모양(punycode)으로
바꿔 저장·비교하고 화면에는 한글로 보여 줍니다. 이름을 IP로 연결하는 일(교내 DNS·hosts)은 학교 네트워크의 몫이고,
여기서는 그 이름으로 들어온 요청을 받아 줄지만 정합니다. 인터넷에 공개하는 기능이 아닙니다."""
import ipaddress
import json
import re
import unicodedata

KEY = 'serverNames'
LIMIT = 5
# 영문 소문자·숫자·붙임표·완성형 한글만. 모양이 비슷한 글자나 브라우저마다 다르게 바꾸는 글자를 아예 받지 않습니다.
LABEL = re.compile('[a-z0-9\uac00-\ud7a3-]+')
# 이름으로 들어오는 요청은 교내(사설·이 컴퓨터·링크로컬) 주소의 컴퓨터만 받습니다.
INSIDE = tuple(ipaddress.ip_network(n) for n in (
    '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '127.0.0.0/8', '169.254.0.0/16', '::1/128', 'fc00::/7', 'fe80::/10'))


def inside(address):
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    ip = getattr(ip, 'ipv4_mapped', None) or ip
    return any(ip in net for net in INSIDE)


def _browser_refuses(text):
    """붙임표로 시작·끝나거나 3~4번째 글자가 '--'인 이름은 브라우저가 받지 않습니다(xn-- 표기만 예외)."""
    return text.startswith('-') or text.endswith('-') or text[2:4] == '--'


def _ascii_label(label):
    """(ascii label, None) or (None, why)."""
    if not LABEL.fullmatch(label):
        return None, '이름에는 한글, 영문, 숫자, 붙임표(-)와 점(.)만 쓸 수 있습니다. 주소 앞의 http://, 뒤의 /·포트 번호, 빈칸은 빼 주세요.'
    why = '점 사이의 이름은 붙임표(-)로 시작하거나 끝날 수 없고, 3~4번째 글자에 「--」를 쓸 수 없습니다.'
    if label.startswith('-') or label.endswith('-') or (not label.startswith('xn--') and _browser_refuses(label)):
        return None, why
    if label.startswith('xn--'):
        try:
            text = label[4:].encode('ascii').decode('punycode')
            same = 'xn--' + text.encode('punycode').decode('ascii') == label
        except UnicodeError:
            text, same = '', False
        if not same or text.isascii() or not LABEL.fullmatch(text) or unicodedata.normalize('NFC', text) != text \
                or _browser_refuses(text):      # 화면에 보이는 한글 모양도 다시 등록할 수 있어야 합니다
            return None, 'xn--로 시작하는 이름이 올바르지 않습니다. 한글 이름을 그대로 적어 주세요.'
    elif not label.isascii():
        label = 'xn--' + label.encode('punycode').decode('ascii')
    if len(label) > 63:
        return None, '점 사이의 이름 하나가 너무 깁니다.'
    return label, None


def normalize(value):
    """관리자가 적은 이름 → (저장·비교용 ascii 이름, None) 또는 (None, 안내 문구)."""
    if not isinstance(value, str) or not value.strip():
        return None, '서버 이름을 적어 주세요.'
    if len(value) > 253:
        return None, '이름이 너무 깁니다.'
    name = unicodedata.normalize('NFC', value.strip()).lower()
    name = name[:-1] if name.endswith('.') else name
    labels = []
    for part in name.split('.'):
        label, why = _ascii_label(part)
        if why:
            return None, why
        labels.append(label)
    # 브라우저는 마지막 조각이 숫자(또는 0x…)인 주소를 IP로 읽습니다.
    if re.fullmatch(r'[0-9]+|0x[0-9a-f]*', labels[-1]):
        return None, 'IP 주소는 등록하지 않아도 접속됩니다. 이름을 적어 주세요.'
    if labels[-1] == 'localhost' or labels[0] == 'localhost':
        return None, 'localhost는 이 컴퓨터를 가리키는 이름이라 등록할 수 없습니다.'
    result = '.'.join(labels)
    if len(result) > 253:
        return None, '이름이 너무 깁니다.'
    return result, None


def display(name):
    """저장된 ascii 이름을 한글이 보이게."""
    return '.'.join(p[4:].encode('ascii').decode('punycode') if p.startswith('xn--') else p for p in name.split('.'))


def load(db):
    row = db.execute('SELECT value FROM settings WHERE key=?', (KEY,)).fetchone()
    saved = json.loads(row['value']) if row else []
    return [n for n in saved if isinstance(n, str)] if isinstance(saved, list) else []


def info(handler, db):
    return {'names': [{'name': n, 'label': display(n)} for n in load(db)], 'limit': LIMIT,
            'port': handler.server.server_port, 'https': handler.server.tls,
            'lan': not ipaddress.ip_address(handler.server.server_address[0]).is_loopback}


def mutate(handler, db, data):
    """관리자·CSRF 검사는 server.py가 마친 뒤에 부릅니다."""
    if set(data) not in ({'add'}, {'remove'}):
        return handler.fail(400, '설정 형식이 올바르지 않습니다.')
    name, why = normalize(data.get('add', data.get('remove')))
    if why:
        return handler.fail(400, why)
    db.execute('BEGIN IMMEDIATE')
    saved = load(db)
    if 'remove' in data:
        saved = [n for n in saved if n != name]
    elif name not in saved:
        if len(saved) >= LIMIT:
            return handler.fail(400, f'서버 이름은 {LIMIT}개까지 등록할 수 있습니다. 쓰지 않는 이름을 먼저 지우세요.')
        saved.append(name)
    db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (KEY, json.dumps(saved)))
    db.commit()
    return handler.reply(200, info(handler, db))
