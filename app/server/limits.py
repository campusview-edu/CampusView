"""층·건물 수 상한: 서버 설정 한 곳. server.py, devices.py, plans.py가 모두 이 값을 쓴다.

바꿀 때는 이 파일만 고친다. 저장 형식(스키마 campusview-v3)은 그대로이며, 상한은 검증 범위일 뿐이다.
"""
MAX_FLOOR = 20        # 지상 최대 층 (1..MAX_FLOOR)
MAX_BASEMENT = 5      # 지하 최대 층수 (표기 -1..-MAX_BASEMENT)
ROOF = 99             # 옥상 예약값
OUTDOOR = 0           # 실외
MAX_BUILDINGS = 100   # 한 학교의 건물 수(1개 이상)
MAX_CONNECTIONS = 300   # 통로 구간 수(같은 통로 id의 구간을 각각 센다)
MAX_INTERIOR_KEYS = 1000   # interiors의 '동:층' 항목 수. 20층+지하5+옥상 = 26항목 x 38동 정도까지

FLOORS = frozenset((*range(-MAX_BASEMENT, 0), OUTDOOR, *range(1, MAX_FLOOR + 1), ROOF))


def floor_ok(f):
    """층 값이 허용 범위인가(bool 제외)."""
    return type(f) is int and f in FLOORS


def floor_regex(outdoor=True, roof=True, basement=True):
    """정규식에 끼워 넣는 층 번호 대안. 상한에서 만든다."""
    parts = [str(n) for n in range(1, MAX_FLOOR + 1)]
    if basement:
        parts += [str(-n) for n in range(1, MAX_BASEMENT + 1)]
    if outdoor:
        parts.append(str(OUTDOOR))
    if roof:
        parts.append(str(ROOF))
    parts.sort(key=len, reverse=True)   # 긴 번호 먼저: match()/search()에서도 '10'이 '1'에 먼저 걸리지 않게
    return '(?:' + '|'.join(parts) + ')'


def public():
    """클라이언트에 알려 줄 상한 값."""
    return {'maxFloor': MAX_FLOOR, 'maxBasement': MAX_BASEMENT, 'roof': ROOF, 'outdoor': OUTDOOR,
            'maxBuildings': MAX_BUILDINGS, 'maxConnections': MAX_CONNECTIONS, 'maxInteriorKeys': MAX_INTERIOR_KEYS}
