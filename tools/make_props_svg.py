"""학교 지도용 그림을 SVG로 씁니다(직접 그린 도형, 배경 투명).
실행: python -X utf8 make_svg.py   → app/web/props/{icons/top, icons/device, textures}/*.svg 와 svg/preview.html
이름은 Gemini용 프롬프트 목록(desk_student.png 등)과 같습니다. 무늬는 상하좌우가 이음매 없이 이어집니다.
"""
import math
import random
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / 'app' / 'web' / 'props'
LINE = '#4b5563'
WOOD, WOOD2, GRAY, GRAY2, WHITE = '#f6cfa5', '#ebbd8f', '#cfd5dc', '#aab3bf', '#f8fafc'
BLUE, GREEN, MINT, NAVY = '#bfdcf5', '#bfe3c8', '#c4e6e3', '#1e3a5f'


def r(x, y, w, h, rx=0, f='none', x_=''):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{f}"{x_}/>'


def c(cx, cy, rad, f='none', x_=''):
    return f'<circle cx="{cx}" cy="{cy}" r="{rad}" fill="{f}"{x_}/>'


def e(cx, cy, rx, ry, f='none', x_=''):
    return f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="{f}"{x_}/>'


def p(d, f='none', x_=''):
    return f'<path d="{d}" fill="{f}"{x_}/>'


def rot(body, a, cx=50, cy=50):
    return f'<g transform="rotate({a} {cx} {cy})">{body}</g>'


def arc(cx, cy, rad, a0, a1):
    x0, y0 = cx + rad * math.cos(math.radians(a0)), cy + rad * math.sin(math.radians(a0))
    x1, y1 = cx + rad * math.cos(math.radians(a1)), cy + rad * math.sin(math.radians(a1))
    return f'M{x0:.1f} {y0:.1f}A{rad} {rad} 0 0 1 {x1:.1f} {y1:.1f}'


def icon(title, body, stroke=LINE, width=1.8):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" role="img" aria-label="{title}">'
            f'<g stroke="{stroke}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round">{body}</g></svg>')


# ------------------------------------------------------------------ 위에서 본 아이콘
def top():
    books = ''.join(r(14 + i * 6.4, 40, 5.6, 20, 1, col) for i, col in enumerate(
        ['#e8a0a0', '#9ec5e8', '#f2d388', '#a8d5ba', '#c5aee0', '#f0b48a', '#9ec5e8', '#e8a0a0', '#f2d388', '#a8d5ba', '#c5aee0', '#f0b48a']))
    leaves = ''.join(rot(e(50, 26, 7, 19, '#a8d5ba'), a) for a in range(0, 360, 45))
    return {
        'lectern': ('교탁', r(14, 26, 72, 50, 6, WOOD) + r(20, 32, 60, 13, 3, WOOD2) + r(26, 52, 26, 16, 2, WHITE)
                    + '<path d="M32 57h14M32 62h14"/>' + p('M70 55V44') + c(70, 60, 5, GRAY)),
        'blackboard': ('칠판', r(5, 38, 90, 24, 3, '#d9b48a') + r(9, 42, 82, 12, 2, '#8fbf9f') + r(22, 56, 56, 3, 1.5, WHITE)),
        'locker': ('사물함', r(8, 28, 84, 44, 3, '#b9c7dc') + ''.join(p(f'M{x} 28V72') for x in (24.8, 41.6, 58.4, 75.2))
                   + ''.join(r(x + 5, 62, 6, 4, 1.5, WHITE) for x in (8, 24.8, 41.6, 58.4, 75.2))),
        'cabinet': ('문서 캐비닛', r(26, 22, 48, 56, 3, GRAY) + r(31, 28, 38, 20, 2, '#dfe4ea') + r(31, 52, 38, 20, 2, '#dfe4ea')
                    + r(43, 36, 14, 4, 2, GRAY2) + r(43, 60, 14, 4, 2, GRAY2)),
        'bookshelf': ('책꽂이', r(10, 32, 80, 36, 3, WOOD) + books + r(10, 62, 80, 6, 2, WOOD2)),
        'printer_mfp': ('복합기', r(14, 22, 72, 56, 6, '#dfe4ea') + r(20, 28, 60, 30, 3, WHITE) + p('M20 40H80', x_=' stroke-dasharray="3 3"')
                        + r(20, 63, 30, 9, 2, '#2b5fa8') + r(23, 65.500, 14, 4, 1, '#bfdcf5') + c(42, 67.500, 1.600, WHITE) + r(60, 63, 20, 9, 2, WHITE)),
        'printer_small': ('소형 프린터', r(26, 40, 48, 36, 6, '#dfe4ea') + r(36, 20, 28, 26, 2, WHITE) + p('M41 28h18M41 34h18')
                          + r(32, 62, 36, 8, 2, '#aab3bf') + c(66, 50, 2.600, '#7ac79a')),
        'server_rack': ('서버 랙', r(27, 12, 46, 76, 4, '#3b4252') + ''.join(
            r(32, 17 + i * 14.5, 36, 11, 2, '#4c566a') + c(37, 22.5 + i * 14.5, 1.800, '#7ac79a', ' stroke="none"') + p(f'M43 {22.5 + i * 14.5}H63', x_=' stroke="#8b93a1" stroke-width="1.200"')
            for i in range(5))),
        'network_switch': ('네트워크 함', r(18, 22, 64, 56, 4, '#cfd5dc') + r(23, 27, 54, 46, 2, '#e6eaef')
                           + ''.join(r(28 + i * 9, 42, 6, 8, 1, '#4c566a') for i in range(5)) + c(30, 60, 2, '#7ac79a', ' stroke="none"') + c(38, 60, 2, '#f2d388', ' stroke="none"')
                           + r(60, 58, 12, 8, 1.500, '#cfd5dc')),
        'wifi_ap': ('무선 AP', c(50, 50, 33, WHITE) + c(50, 50, 21, '#eef2f6') + c(50, 50, 5, '#7ac79a') + p('M26 50a24 24 0 0 1 4-13', x_=' stroke="#cfd5dc"')),
        'cctv': ('CCTV', r(14, 44, 14, 12, 2, GRAY) + r(26, 38, 50, 24, 12, WHITE) + p('M38 38V62') + c(76, 50, 9, '#2f3541') + c(76, 50, 4, '#5b7aa6', ' stroke="none"')
                 + c(66, 50, 1.800, '#e8a0a0', ' stroke="none"')),
        'door_swing': ('여닫이 문', r(0, 64, 17, 12, 1.500, GRAY2) + r(67, 64, 33, 12, 1.500, GRAY2) + r(14, 22, 6, 48, 2, WOOD)
                       + p('M17 22A48 48 0 0 1 65 70', x_=' stroke-dasharray="3 3" stroke-width="1.400"') + c(17, 70, 3, WHITE)),
        'plant': ('화분 식물', leaves + c(50, 50, 17, '#d9a679') + c(50, 50, 11, '#7a5a3a', ' stroke="none"')),
        'toilet_stall': ('화장실 칸', p('M16 14H84V84H16Z', x_=' stroke-width="2.600"') + r(36, 18, 28, 12, 3, WHITE) + e(50, 46, 12, 15, WHITE)
                         + e(50, 46, 7, 10, '#c9e3f5') + r(16, 82, 38, 4, 1, WOOD) + p('M54 84A38 38 0 0 1 16 46', x_=' stroke-dasharray="3 3" stroke-width="1.400"')),
        'lab_bench': ('과학실 실험대', r(8, 22, 84, 56, 4, '#e3dccb') + r(12, 26, 76, 48, 2, '#d3cbb7') + r(36, 36, 28, 28, 8, '#c9e3f5') + c(50, 54, 3, GRAY2) + r(46, 28, 8, 5, 2, GRAY2)
                      + p('M50 33V40') + ''.join(c(x, y, 3.2, '#e8a0a0') for x, y in ((20, 34), (80, 34), (20, 66), (80, 66))) + c(27, 50, 4.500, '#bfdcf5') + c(73, 50, 4.500, '#bfe3c8')),
        'desk_student': ('학생 책상', rot(p('M24 24Q50 14 76 24', x_=' stroke-width="8"'), 0) + r(30, 14, 40, 26, 8, MINT) + p('M26 20Q50 8 74 20', x_=' stroke="#9fcfca" stroke-width="5"')
                         + r(12, 34, 76, 56, 5, WOOD) + ''.join(r(x, y, 6, 6, 3, GRAY2) for x, y in ((14, 30), (80, 30), (14, 88), (80, 88)))),
        'chair_student': ('학생 의자', p('M24 24Q50 12 76 24', x_=' stroke="#9fcfca" stroke-width="9"') + p('M24 24Q50 12 76 24', x_=' stroke="#4b5563" stroke-width="11" opacity=".0"')
                          + r(26, 32, 48, 46, 9, MINT) + p('M32 30V38M68 30V38') + r(30, 62, 40, 12, 5, '#a9d6d2', ' stroke="none"')),
        'desk_teacher': ('교사 책상', r(8, 12, 84, 54, 4, WOOD) + r(62, 66, 30, 24, 3, '#e9b98a') + c(77, 74, 2.5, WHITE) + p('M26 20H56L52 36H30Z', '#c9ced6')
                         + p('M31 23H53L50 33H32Z', '#a9d3f5', ' stroke="none"') + r(26, 42, 28, 10, 2, '#e6dcf5') + p('M30 46H50', x_=' stroke="#b4a3d6" stroke-width="2" stroke-dasharray="2.600 1.200"')
                         + r(68, 20, 16, 24, 1.500, WHITE, ' transform="rotate(6 76 32)"')),
        'chair_office': ('사무용 의자', ''.join(rot(p('M50 50V84', x_=' stroke="#8b93a1" stroke-width="5"') + c(50, 88, 5, '#8b93a1'), a) for a in range(0, 360, 72))
                         + e(50, 50, 23, 22, '#445276') + p('M30 28Q50 20 70 28', x_=' stroke="#445276" stroke-width="9"')),
        'desk_pc': ('컴퓨터 책상', r(8, 20, 84, 62, 5, WHITE) + p('M26 24H74L68 44H32Z', '#bfdcf5') + p('M31 27H69L65 41H35Z', '#a9d3f5', ' stroke="none"') + r(42, 44, 16, 5, 1, '#bfdcf5')
                       + r(34, 58, 30, 11, 2, '#e6dcf5') + p('M38 63H60', x_=' stroke="#b4a3d6" stroke-width="2" stroke-dasharray="2.600 1.200"') + r(72, 58, 8, 12, 4, '#b7e4c0')),
        'table_round': ('원형 탁자', ''.join(rot(r(40, 4, 20, 18, 6, MINT) + p('M38 6Q50 2 62 6', x_=' stroke="#9fcfca" stroke-width="3.500"'), a) for a in (0, 120, 240)) + c(50, 50, 27, WOOD)),
        'sofa': ('2인용 소파', r(8, 18, 84, 16, 8, '#aab3bf') + r(8, 26, 84, 52, 10, GRAY) + r(8, 26, 13, 52, 7, '#b8c0cb') + r(79, 26, 13, 52, 7, '#b8c0cb')
                 + r(24, 34, 24, 40, 6, '#dfe4ea') + r(52, 34, 24, 40, 6, '#dfe4ea')),
        'bed_clinic': ('보건실 침대', r(26, 6, 48, 88, 5, MINT) + r(30, 10, 40, 80, 3, WHITE) + r(36, 14, 28, 15, 6, '#eef2f6') + r(30, 44, 40, 46, 3, '#d4eeea') + p('M30 52H70', x_=' stroke-width="1.400"')),
        'sink': ('세면대', r(16, 26, 68, 48, 5, WHITE) + r(28, 34, 44, 32, 12, '#c9e3f5') + c(50, 54, 3, GRAY2) + r(46, 28, 8, 4, 2, GRAY2) + p('M50 32V40')),
    }


# ------------------------------------------------------------------ 장비 배지
def device():
    W = '#ffffff'

    def badge(body):
        return r(4, 4, 92, 92, 22, NAVY, ' stroke="none"') + f'<g stroke="{W}" stroke-width="6" fill="none">{body}</g>'
    return {k: (t, badge(b)) for k, (t, b) in {
        'dev_printer': ('프린터', r(24, 42, 52, 26, 5) + r(34, 24, 32, 18, 2) + r(34, 58, 32, 18, 2) + p('M64 50h4', x_=' stroke-width="5"')),
        'dev_server': ('서버', ''.join(r(24, 22 + i * 19, 52, 15, 4) + c(33, 29.500 + i * 19, 1.500, W, ' stroke="none"') for i in range(3))),
        'dev_switch': ('네트워크 스위치', r(16, 38, 68, 26, 5) + ''.join(p(f'M{30 + i * 10} 46v10') for i in range(5))),
        'dev_ap': ('Wi-Fi', c(50, 68, 4, W, ' stroke="none"') + p(arc(50, 68, 15, -135, -45)) + p(arc(50, 68, 28, -135, -45)) + p(arc(50, 68, 41, -135, -45))),
        'dev_cctv': ('감시 카메라', r(18, 34, 44, 24, 8) + c(70, 46, 7) + p('M30 58v14M20 72h22')),
        'dev_pc': ('데스크톱 모니터', r(18, 22, 64, 42, 5) + p('M50 64v12M34 78h32')),
    }.items()}



# ------------------------------------------------------------------ 무늬(100x100, 이음매 없이 이어짐)
def tex(title, body, size=100):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 100 100" role="img" aria-label="{title}">{body}</svg>')


def textures():
    out = {}
    R = random.Random(7)
    # 교실 바닥: 베이지 비닐 타일 2x2, 줄눈, 잔점
    dots = ''.join(c(R.uniform(3, 97), R.uniform(3, 97), R.uniform(.4, .9), '#d9c9a4', ' opacity=".55"') for _ in range(70))
    out['floor_class_tile'] = ('교실 바닥', r(0, 0, 100, 100, 0, '#e2cfa6') + r(0, 0, 50, 50, 0, '#f3e8d2') + r(50, 50, 50, 50, 0, '#f3e8d2') + dots
                               + '<g stroke="#a88c5a" stroke-width="3">' + p('M0 0H100M0 50H100M0 100H100M0 0V100M50 0V100M100 0V100') + '</g>')
    # 복도 바닥: 연회색 테라조
    chips = ''
    for _ in range(150):
        col = R.choice(['#c4c9d0', '#f4f5f7', '#b8bec6', '#e6d9c6', '#d3d8de', '#9aa3ad'])
        chips += e(R.uniform(3, 97), R.uniform(3, 97), R.uniform(.7, 2.2), R.uniform(.5, 1.6), col, ' opacity=".85" stroke="none"')
    out['floor_corridor_tile'] = ('복도 바닥', r(0, 0, 100, 100, 0, '#d3d8de') + chips + '<g stroke="#8f99a5" stroke-width="2.4">' + p('M0 0H100M0 100H100M0 0V100M100 0V100') + '</g>')
    # 교무실 바닥: 연한 나무 널
    planks = ''
    for i in range(5):
        y = i * 20
        shift = 0 if i % 2 == 0 else 25
        planks += r(0, y, 100, 20, 0, ['#e6c79a', '#d9b583', '#efd6ae', '#dcba8a', '#e6c79a'][i])
        for j in range(R.randint(2, 3)):
            gy = y + R.uniform(4, 16)
            planks += p(f'M{R.uniform(0, 40):.1f} {gy:.1f}h{R.uniform(20, 50):.1f}', x_=' stroke="#d4b98e" stroke-width=".7" opacity=".8"')
        planks += p(f'M{shift} {y}v20M{shift + 50} {y}v20', x_=' stroke="#9c7b4c" stroke-width="1.6"')
    out['floor_office_tile'] = ('교무실 바닥', planks + p('M0 0H100M0 20H100M0 40H100M0 60H100M0 80H100M0 100H100', x_=' stroke="#9c7b4c" stroke-width="2"'))
    # 벽 페인트: 아주 약한 질감
    spots = ''.join(c(R.uniform(2, 98), R.uniform(2, 98), R.uniform(.5, 2.4), R.choice(['#ddd3bd', '#fbf8f1']), ' opacity=".7"') for _ in range(90))
    out['wall_paint_tile'] = ('벽 페인트', r(0, 0, 100, 100, 0, '#efe8d8') + spots)

    bars = lambda xs, y, cols: ''.join(r(x, y, w, 3.200, 1.600, col) for (x, w), col in zip(xs, cols))
    # 업무 프로그램 화면
    cards = ''.join(r(32 + (i % 2) * 33, 28 + (i // 2) * 33, 30, 28, 3, WHITE, ' stroke="#d4e3f3" stroke-width=".8"') + r(35 + (i % 2) * 33, 32 + (i // 2) * 33, 14, 3, 1.500, '#2b5fa8')
                    + r(35 + (i % 2) * 33, 40 + (i // 2) * 33, 24, 2.400, 1.200, '#c9d6e6') + r(35 + (i % 2) * 33, 46 + (i // 2) * 33, 18, 2.400, 1.200, '#c9d6e6') for i in range(4))
    out['screen_portal'] = ('업무 프로그램 화면', r(0, 0, 100, 100, 0, '#e8f1fb') + r(0, 0, 24, 100, 0, '#2b5fa8') + ''.join(r(5, 14 + i * 11, 14, 3, 1.500, '#ffffff', ' opacity=".85"') for i in range(6))
                              + r(24, 0, 76, 16, 0, WHITE) + r(30, 6, 28, 4, 2, '#c9d6e6') + c(92, 8, 3.500, '#2b5fa8') + cards)
    # 코드 화면
    code = ''
    cols = ['#7aa2f7', '#bb9af7', '#9ece6a', '#e0af68', '#f7768e', '#7dcfff']
    for i in range(12):
        x = 8 + (R.choice([0, 0, 6, 12]))
        x2 = x
        code += r(4, 7 + i * 7.3, 3, 3, 1, '#3b4261')
        for _ in range(R.randint(2, 4)):
            w = R.choice([8, 12, 16, 22])
            if x2 + w > 94:
                break
            code += r(x2 + 4, 7 + i * 7.3, w, 3, 1.500, R.choice(cols))
            x2 += w + 3
    out['screen_code'] = ('코드 화면', r(0, 0, 100, 100, 0, '#1f2430') + code)
    # 수학 칠판
    smudge = ''.join(e(R.uniform(10, 90), R.uniform(10, 90), R.uniform(8, 18), R.uniform(3, 7), '#ffffff', f' opacity=".07" transform="rotate({R.randint(-30, 30)} 50 50)"') for _ in range(6))
    chalk = '<g fill="none" stroke="#f4f4ef" stroke-width="1.100" stroke-linecap="round" opacity=".9">' + p('M12 70H88M20 82V20') + p('M20 56C30 24 40 24 50 56S70 88 82 56', x_=' stroke="#f7e08a"') \
        + p('M60 18L82 18L60 36Z') + c(74, 74, 8) + p('M30 16l8 6M26 90h28', x_=' stroke-width=".8"') + '</g>'
    out['blackboard_math'] = ('수학 칠판', r(0, 0, 100, 100, 0, '#3f6b55') + smudge + chalk)
    # 코르크 게시판
    cork = ''.join(c(R.uniform(1, 99), R.uniform(1, 99), R.uniform(.5, 1.6), R.choice(['#b3834d', '#d8ad78', '#a47440']), ' opacity=".7"') for _ in range(160))
    notes = ''
    for (x, y, w, h, a, col) in [(10, 12, 34, 40, -4, '#fff3b0'), (52, 10, 36, 28, 3, '#bfe3f5'), (50, 46, 38, 40, -2, '#ffd1d1'), (12, 60, 30, 30, 4, '#cdecc6')]:
        notes += (f'<g transform="rotate({a} {x + w / 2} {y + h / 2})">' + r(x, y, w, h, 1, col, ' stroke="#8b7355" stroke-width=".6"')
                  + ''.join(r(x + 4, y + 9 + k * 6, w - 8 - (k % 2) * 7, 1.800, .9, '#8b93a1', ' opacity=".7"') for k in range((h - 12) // 6)) + c(x + w / 2, y + 3.500, 2.200, '#d94f4f', ' stroke="#8f2f2f" stroke-width=".5"') + '</g>')
    out['corkboard'] = ('코르크 게시판', r(0, 0, 100, 100, 0, '#c99a62') + cork + notes)
    # 책꽂이 한 칸
    spines, x = '', 3
    while x < 94:
        w, h = R.randint(5, 9), R.randint(58, 80)
        col = R.choice(['#e8a0a0', '#9ec5e8', '#f2d388', '#a8d5ba', '#c5aee0', '#f0b48a', '#8fb3c9', '#d98f8f'])
        spines += r(x, 86 - h, w, h, 1.200, col, ' stroke="#8b7a68" stroke-width=".6"') + r(x + 1, 86 - h + 8, w - 2, 2, 1, WHITE, ' opacity=".6"') + r(x + 1, 86 - 12, w - 2, 2, 1, WHITE, ' opacity=".6"')
        x += w + 1
    out['books_shelf'] = ('책꽂이', r(0, 0, 100, 100, 0, '#f1e3cf') + spines + r(0, 86, 100, 14, 0, '#c99a62') + p('M0 86H100', x_=' stroke="#a97c48" stroke-width="1.200"'))
    # 복합기 조작판
    keys = ''.join(c(58 + (i % 3) * 13, 56 + (i // 3) * 13, 4.500, '#f3f5f8', ' stroke="#9aa3ad" stroke-width=".8"') for i in range(9))
    tiles = ''.join(r(11 + (i % 3) * 14, 18 + (i // 3) * 12, 11, 9, 2, col) for i, col in enumerate(['#7aa2f7', '#9ece6a', '#e0af68', '#bb9af7', '#7dcfff', '#f7768e']))
    out['copier_panel'] = ('복합기 조작판', r(0, 0, 100, 100, 0, '#cfd5dc') + r(6, 8, 52, 46, 4, '#20304a') + tiles + r(8, 60, 42, 6, 3, '#2b5fa8', ' opacity=".6"')
                           + keys + c(18, 82, 8, '#58b97b', ' stroke="#2f7d4f" stroke-width="1"') + c(36, 82, 8, '#e06a6a', ' stroke="#9b3a3a" stroke-width="1"'))
    # 서버 앞면
    vent = ''.join(r(8, 10 + i * 4.200, 62, 2, 1, '#171b24') for i in range(10))
    bays = ''.join(r(76, 10 + i * 20, 18, 16, 2, '#232a36', ' stroke="#4c566a" stroke-width=".8"') + c(80, 14 + i * 20, 1.500, '#7ac79a') for i in range(4))
    out['server_front'] = ('서버 앞면', r(0, 0, 100, 100, 0, '#2f3541') + vent + bays + ''.join(c(12 + i * 7, 68, 2, col) for i, col in enumerate(['#7ac79a', '#7ac79a', '#f2d388', '#7ac79a', '#7ac79a'])) \
                           + ''.join(r(8, 78 + i * 7, 62, 3, 1.500, '#232a36') for i in range(3)))
    return out


def main():
    items = []
    for folder, group, wrap in (('icons/top', top(), lambda t, b: icon(t, b)), ('icons/device', device(), lambda t, b: icon(t, b, stroke='#ffffff', width=0)),
                                ('textures', textures(), lambda t, b: tex(t, b))):
        (OUT / folder).mkdir(parents=True, exist_ok=True)
        for name, (title, body) in group.items():
            svg = icon(title, body, stroke='none', width=0) if folder == 'icons/device' else wrap(title, body)
            (OUT / folder / f'{name}.svg').write_text(svg, encoding='utf-8')
            items.append((folder, name, title, len(svg)))
    page = ['<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>직접 그린 SVG</title>',
            '<style>body{font:14px/1.5 "Malgun Gothic",sans-serif;margin:20px;color:#1f2937}h2{font-size:16px;margin:22px 0 8px}.g{display:grid;grid-template-columns:repeat(auto-fill,minmax(112px,1fr));gap:10px}',
            'figure{margin:0;padding:8px;border-radius:8px;background:#e7efe6;text-align:center}figure img{width:96px;height:96px}figcaption{font-size:12px}',
            '.t{width:100%;height:96px;background-size:48px 48px;border-radius:4px;border:1px solid #ccd}.d{background:#dde5f0}</style><h1>직접 그린 SVG 그림</h1>']
    for folder, label in (('icons/top', '위에서 본 아이콘'), ('icons/device', '장비 배지'), ('textures', '무늬(48px로 반복해 이음매 확인)')):
        page.append(f'<h2>{label}</h2><div class="g">')
        for f, n, t, size in items:
            if f != folder:
                continue
            body = f'<img src="{f}/{n}.svg" alt="">' if f != 'textures' else f'<div class="t" style="background-image:url({f}/{n}.svg)"></div>'
            page.append(f'<figure{" class=d" if f == "icons/device" else ""}>{body}<figcaption>{n}<br>{t} · {size}B</figcaption></figure>')
        page.append('</div>')
    (OUT / 'preview.html').write_text(''.join(page), encoding='utf-8')
    print(len(items), 'files', sum(i[3] for i in items), 'bytes')


if __name__ == '__main__':
    main()
