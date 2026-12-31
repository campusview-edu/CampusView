"""뚫린 면(필로티·반외부 통로): 실의 면마다 막힘(기본)·기둥만(posts)·난간(rail).

화면·서버 검증이 같은 답을 내는지, 입체 3D에서 열린 구간의 바깥벽·창이 실제로 빠지는지,
뚫린 면에 CCTV가 붙지 않는지를 Node.js에서 app.js·map3d.js의 실제 코드로 확인한다. 자료는 모두 가상 샘플이다.
"""
import shutil
import unittest
from pathlib import Path

from test_map_ui2 import REPO, SCENE, Validators, building, room, run_node, state  # sys.path는 test_map_ui2가 넣는다


class OpenValidation(Validators):
    """test_map_ui2의 서버·화면 동시 검증(check)만 빌려 쓴다."""

    def test_open_is_an_optional_field_checked_the_same_on_both_sides(self):
        one = lambda **extra: state([building()], {'main:1': [room(**extra)]})
        door = {'id': 'd', 'name': '문', 'type': 'door', 'wall': 's', 'offset': 50, 'span': 10, 'x': 45, 'y': 99, 'w': 10, 'd': 1}
        self.check([
            ('없음(예전 자료)', one(), True),
            ('기둥만', one(open={'w': 'posts'}), True),
            ('네 면', one(open={'n': 'rail', 's': 'posts', 'w': 'posts', 'e': 'rail'}), True),
            ('통로 실', one(type='corridor', open={'w': 'rail'}), True),
            ('빈 값', one(open={}), False),
            ('목록', one(open=['w']), False),
            ('글자', one(open='w'), False),
            ('null', one(open=None), False),
            ('모르는 면', one(open={'x': 'posts'}), False),
            ('모르는 종류', one(open={'w': 'glass'}), False),
            ('막힘은 적지 않는다', one(open={'w': ''}), False),
            ('종류가 목록', one(open={'w': ['posts']}), False),
            ('출입문에는 없음', state([building()], {'main:1': [{**door, 'open': {'s': 'posts'}}]}), False),
        ])


# 빌려 온 부모의 시험은 test_map_ui2에서 이미 돕니다.
for name in [n for n in dir(Validators) if n.startswith('test_')]:
    setattr(OpenValidation, name, None)
del Validators


GEOMETRY = r"""
globalThis.floor = 'all';
const M = load3d(), S = M.stride, out = {}, copy = v => JSON.parse(JSON.stringify(v));
const main = { id: 'main', x: 20, y: 20, w: 40, d: 12, fs: [1, 2, 3] };
BLDGS = [main];
// (o)에서 d 방향으로 쏜 선이 0~far 사이에서 만나는 삼각형 수
const hits = (a, o, d, far) => {
  let n = 0;
  const sub = (p, q) => p.map((v, i) => v - q[i]), cross = (p, q) => [p[1] * q[2] - p[2] * q[1], p[2] * q[0] - p[0] * q[2], p[0] * q[1] - p[1] * q[0]], dot = (p, q) => p[0] * q[0] + p[1] * q[1] + p[2] * q[2];
  for (let i = 0; i < a.length; i += 3 * S) {
    const [p, q, r] = [0, 1, 2].map(k => a.slice(i + k * S, i + k * S + 3)), e1 = sub(q, p), e2 = sub(r, p), h = cross(d, e2), det = dot(e1, h);
    if (Math.abs(det) < 1e-9) continue;
    const s = sub(o, p), u = dot(s, h) / det, qv = cross(s, e1), v = dot(d, qv) / det, t = dot(e2, qv) / det;
    if (u >= -1e-9 && v >= -1e-9 && u + v <= 1 + 1e-9 && t > 0 && t < far) n++;
  }
  return n;
};
// 서쪽 바깥에서 동쪽으로: 벽 두께만큼만 봅니다. z를 따라 여러 높이에서 맞는 곳의 비율.
const westCover = (a, z0, z1, y) => { let n = 0, all = 0; for (let z = z0; z <= z1; z += .173) { all++; if (hits(a, [19, y, z], [1, 0, 0], 1.5)) n++; } return n / all; };
const southCover = (a, x0, x1, y) => { let n = 0, all = 0; for (let x = x0; x <= x1; x += .173) { all++; if (hits(a, [x, y, 33], [0, 0, -1], 1.5)) n++; } return n / all; };
const walls = (b, f) => ['n', 's', 'w', 'e'].flatMap(side => M.wallGeo(b, f, side, false));
const part = () => M.partGeo(main, false);
const wallsOf = (p, f) => p.floors.find(x => x.f === f).walls.flatMap(w => w.geo.a);
const rooms = extra => [{ id: 'p', name: '통로', type: 'corridor', x: 0, y: 0, w: 25, d: 100, ...extra }, { id: 'c', name: '1-1', type: 'classroom', x: 25, y: 0, w: 75, d: 100 }];

setInteriors({ 'main:1': rooms({}) });
const shut = part();
setInteriors({ 'main:1': rooms({ open: { w: 'posts', s: 'posts' } }) });
const open = part();
const hs = [.5, 1.8, 2.9];
out.shutWest = hs.map(y => westCover(wallsOf(shut, 1), 20.5, 31.5, y));
out.openWest = hs.map(y => westCover(wallsOf(open, 1), 20.5, 31.5, y));
out.openSouthGap = hs.map(y => southCover(wallsOf(open, 1), 20.5, 29.5, y));
out.openSouthRest = hs.map(y => southCover(wallsOf(open, 1), 31, 58, y));
out.upperSame = JSON.stringify(wallsOf(shut, 2)) === JSON.stringify(wallsOf(open, 2));
out.northSame = JSON.stringify(shut.floors[0].walls.find(w => w.n[1] === -1).geo.a) === JSON.stringify(open.floors[0].walls.find(w => w.n[1] === -1).geo.a);
// 기둥: 실의 서쪽 면(바깥벽 두께 안)에 바닥에서 위층 바닥 밑까지
const floor1 = open.floors[0], posts = [];
for (let i = 0; i < floor1.full.a.length; i += S) { const [x, y, z] = floor1.full.a.slice(i, i + 3); if (x < 20.31) posts.push([y, z]); }
out.postTop = Math.max(...posts.map(p => p[0]));
out.postColumns = new Set(posts.map(p => Math.round(p[1]))).size;
out.postsSeeThrough = westCover(floor1.full.a, 20.5, 31.5, 1.8);
// 난간: 낮은 높이에는 가로대가 있고 그 위는 기둥 말고는 트임
setInteriors({ 'main:1': rooms({ open: { w: 'rail' } }) });
const rail = part().floors[0];
out.railLow = westCover(rail.full.a, 20.5, 31.5, 1.02);
out.railHigh = westCover(rail.full.a, 20.5, 31.5, 1.8);
out.railWall = westCover(wallsOf(part(), 1), 20.5, 31.5, 1.8);

// 두 층 높이 실이 뚫리면 위층 바깥벽도 그 구간이 열린다
setInteriors({ 'main:1': [{ id: 'h', name: '강당', type: 'other', x: 0, y: 0, w: 50, d: 100, tall: true, open: { w: 'posts' } }], 'main:2': [], 'main:3': [] });
const tall = part();
out.tallUpper = [2, 3].map(f => westCover(wallsOf(tall, f), 20.5, 31.5, M.floorY(f) + 1.8));

// 연결통로
CONNS = [{ id: 'link', x: 60, y: 22, w: 16, d: 4, fs: [2] }];
setInteriors({ 'conn-0:2': [{ id: 'k', name: '구름다리', type: 'corridor', x: 0, y: 0, w: 100, d: 100, open: { s: 'rail' } }] });
const link = M.partGeo(CONNS[0], true).floors[0];
out.link = [...Array(1)].map(() => { let n = 0; const a = link.walls.flatMap(w => w.geo.a); for (let x = 61; x < 75; x += .5) if (hits(a, [x, M.floorY(2) + 1.8, 27], [0, 0, -1], 1.5)) n++; return n; })[0];
CONNS = [];

// ㄱ자 건물의 안쪽 면
const L = { id: 'ell', x: 20, y: 20, w: 40, d: 32, fs: [1, 2], pieces: [{ x: 0, y: 0, w: 100, d: 37.5 }, { x: 60, y: 37.5, w: 40, d: 62.5 }] };
BLDGS = [L];
setInteriors({ 'ell:1': [{ id: 'a', name: '통로', type: 'corridor', x: 0, y: 0, w: 40, d: 37.5, open: { s: 'posts' } }] });
const ell = M.partGeo(L, false).floors[0].walls.flatMap(w => w.geo.a);
const sc = (x0, x1) => { let n = 0; for (let x = x0; x < x1; x += .37) if (hits(ell, [x, 1.8, 33], [0, 0, -1], 1.5)) n++; return n; };
out.ell = [sc(21, 35), sc(37, 43) > 0];

// 예전 자료를 읽고 다시 담아도 속성이 남는다
BLDGS = [main];
setInteriors({ 'main:1': rooms({ open: { w: 'posts' } }) });
out.kept = INTERIORS['main:1'][0].open;
out.absent = 'open' in INTERIORS['main:1'][1];

// 벽에 붙이기: 뚫린 면은 벽이 아니다
const box = { x: 0, z: 0, w: 10, d: 8 };
out.snapShut = M.snapMount(box, { x: .1, z: 4 }, 'auto').mount;
out.snapOpen = M.snapMount({ ...box, open: { w: 'posts' } }, { x: .1, z: 4 }, 'auto').mount;
out.snapForced = M.snapMount({ ...box, open: { w: 'posts' } }, { x: .1, z: 4 }, 'wall');
out.snapAll = M.snapMount({ ...box, open: { n: 'rail', s: 'rail', w: 'rail', e: 'rail' } }, { x: .1, z: .1 }, 'corner').mount;
out.snapCorner = M.snapMount({ ...box, open: { w: 'rail', e: 'rail' } }, { x: .1, z: .1 }, 'corner');
console.log(JSON.stringify(out));
"""


# 가짜 WebGL2로 지도를 열고, 서쪽에서 1층 벽을 똑바로 가리켜 CCTV를 놓아 본다.
PLACE = SCENE + r"""
globalThis.floor = 'all';
setStructure({ buildings: [{ id: 'main', x: 40, y: 20, w: 30, d: 14, fs: [1, 2] }], connections: [], facilities: [] });
const M = load3d(), view = y => ({ yaw: -Math.PI / 2, pitch: 0, dist: 20, tx: 40, ty: y, tz: 27 }), out = {};
for (const [key, open] of [['shut', undefined], ['open', { w: 'posts' }]]) {
  setInteriors({ 'main:1': [{ id: 'p', name: '통로', type: 'corridor', x: 0, y: 0, w: 40, d: 100, ...(open ? { open } : {}) }], 'main:2': [] });
  M.open();
  const hit = M.placeAt(view(1.8), 0, 0, 1, 'cctv', 'auto'), upper = M.placeAt(view(5.4), 0, 0, 1, 'cctv', 'auto');
  out[key] = [hit.mount || null, !!hit.blocked, !!hit.gap, upper.mount];
}
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 입체 3D 시험을 건너뜁니다.')
class OpenPlacing(unittest.TestCase):
    def test_an_outside_camera_cannot_be_put_where_the_wall_was_removed(self):
        out = run_node(PLACE)
        self.assertEqual(out['shut'], ['wall', False, False, 'wall'])
        self.assertEqual(out['open'], [None, True, True, None])    # 2층 벽을 눌러도 카메라는 뚫린 1층 높이에 달린다


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 입체 3D 시험을 건너뜁니다.')
class OpenGeometry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run_node(GEOMETRY)

    def test_the_outer_wall_and_windows_open_only_over_the_open_face(self):
        o = self.out
        self.assertTrue(all(v > .95 for v in o['shutWest']), o['shutWest'])
        self.assertEqual(o['openWest'], [0, 0, 0])
        self.assertEqual(o['openSouthGap'], [0, 0, 0])
        self.assertTrue(all(v > .95 for v in o['openSouthRest']), o['openSouthRest'])
        self.assertTrue(o['northSame'])

    def test_the_upper_floor_stays_and_rests_on_posts(self):
        o = self.out
        self.assertTrue(o['upperSame'])
        self.assertAlmostEqual(o['postTop'], 3.6 - .35, places=5)
        self.assertGreaterEqual(o['postColumns'], 4)
        self.assertLess(o['postsSeeThrough'], .3)   # 벽이 아니라 띄엄띄엄 선 기둥

    def test_a_rail_is_low(self):
        o = self.out
        self.assertGreater(o['railLow'], .95)
        self.assertLess(o['railHigh'], .3)
        self.assertEqual(o['railWall'], 0)

    def test_tall_rooms_connectors_and_shaped_buildings(self):
        o = self.out
        self.assertEqual(o['tallUpper'][0], 0)
        self.assertGreater(o['tallUpper'][1], .95)
        self.assertEqual(o['link'], 0)
        self.assertEqual(o['ell'], [0, True])

    def test_loading_keeps_the_field_and_adds_nothing_when_absent(self):
        self.assertEqual(self.out['kept'], {'w': 'posts'})
        self.assertFalse(self.out['absent'])

    def test_cameras_do_not_stick_to_an_open_face(self):
        o = self.out
        self.assertEqual(o['snapShut'], 'wall')
        self.assertEqual(o['snapOpen'], 'ceiling')
        self.assertEqual(o['snapForced']['mount'], 'wall')
        self.assertNotEqual(o['snapForced']['angle'], 90)  # 뚫린 서쪽 면(몸체가 동쪽을 보는 자리)이 아니라 북·남 벽
        self.assertEqual(o['snapAll'], 'ceiling')
        self.assertEqual((o['snapCorner']['mount'], o['snapCorner']['x']), ('wall', .14))

    def test_redrawing_from_an_ai_answer_keeps_the_field_on_rooms_that_are_carried_over(self):
        src = (REPO / 'app/web/plans.js').read_text(encoding='utf-8')
        fn = next(line for line in src.splitlines() if line.startswith('function keepOpenFaces('))
        out = run_node(fn + r"""
const interiors = { 'main:1': [{ id: 'a', name: '통로', type: 'corridor' }, { id: 'b', name: '새 실', type: 'other' }] };
keepOpenFaces(interiors, () => [{ id: 'a', name: '통로', open: { w: 'posts' } }, { id: 'b', name: '옛 실', open: { e: 'rail' } }]);
console.log(JSON.stringify(interiors['main:1'].map(r => r.open || null)));
""")
        self.assertEqual(out, [{'w': 'posts'}, None])


# 리뷰에서 나온 경우들: 실외 CCTV의 실제 렌더 높이, 단면·층 벌리기의 기둥, 앞쪽 지우기, ㄱ자 구간, 주차장, 덤불·지형 재생성.
REVIEW = SCENE + r"""
globalThis.floor = 'all';
const M = load3d(), S = M.stride, out = {}, FH = 3.6;
const verts = a => { const v = []; for (let i = 0; i < a.length; i += S) v.push(a.slice(i, i + 3)); return v; };
const span = (v, k) => v.length ? [Math.min(...v.map(p => p[k])), Math.max(...v.map(p => p[k]))] : null;
const near = v => +v.toFixed(3);
const site = (buildings, interiors) => { setStructure({ buildings, connections: [], facilities: [] }); setInteriors(interiors); };
const hall = (extra = {}) => ({ id: 'p', name: '통로', type: 'corridor', x: 0, y: 0, w: 40, d: 100, ...extra });

// 1) 2층 외벽을 눌러도 실외 CCTV는 1층 높이(3.2m)에 달리므로 1층이 뚫렸으면 막는다
const main = { id: 'main', x: 40, y: 20, w: 30, d: 14, fs: [1, 2] };
site([main], { 'main:1': [hall({ open: { w: 'posts' } })], 'main:2': [] });
M.open();
const view = y => ({ yaw: -Math.PI / 2, pitch: 0, dist: 20, tx: 40, ty: y, tz: 27 });
const up = M.placeAt(view(5.4), 0, 0, 1, 'cctv', 'auto');
out.upper = [up.mount || null, !!up.blocked, !!up.gap];
// 전에 1층 서쪽 바깥벽에 붙인 CCTV
const cam = { id: 'c', number: 1, b: 'main', f: 0, x: 39.7, y: 27, mount: 'wall', angle: 270 };
const picture = () => { const at = M.camPoint(cam), v = verts(M.mountOf(cam)); return { at: [near(at.x), near(at.y)], y: span(v, 1).map(near), x: span(v, 0).map(near) }; };
out.hung = picture();
site([main], { 'main:1': [hall()], 'main:2': [] });
out.onWall = picture();
// 실내: 뚫린 면에 붙였던 CCTV는 천장에 매단다
site([main], { 'main:1': [hall({ open: { w: 'posts' } })], 'main:2': [] });
out.indoor = span(verts(M.mountOf({ ...cam, f: 1, x: 40.14 })), 1).map(near);

// 2) 두 층 높이 실: 단면(low)에도 위층까지 기둥
const tall = { id: 'main', x: 20, y: 20, w: 40, d: 12, fs: [1, 2, 3] };
site([tall], { 'main:1': [{ id: 'h', name: '강당', type: 'other', x: 0, y: 0, w: 50, d: 100, tall: true, open: { w: 'posts' } }], 'main:2': [], 'main:3': [] });
const column = (f, key) => span(verts(M.partGeo(tall, false).floors.find(x => x.f === f)[key].a).filter(p => p[0] < 20.29), 1).map(near);
out.tallLow = [column(1, 'low'), column(2, 'low')];

// 3) 실 들여다보기: 앞쪽이 뚫린 면이면 기둥 두께까지 지운다(카메라는 동쪽)
const cutAt = open => { const b = { id: 'main', x: 20, y: 20, w: 40, d: 12, fs: [1, 2] }, r = { id: 'a', ...(open ? { open: { e: 'posts' } } : {}) }, q = { x: 20, z: 20, w: 10, d: 12 }; const c = M.roomCut({ b, f: 1, r, q, high: false }, Math.PI / 2, 1).Q; return near(c[0] * 30 - c[1]); };
out.cut = [cutAt(false), cutAt(true)];

// 4) ㄱ자: 서쪽 면이 바깥벽(z 20~32)과 안쪽(z 32~38)에 걸친 실
const ell = { id: 'ell', x: 20, y: 20, w: 40, d: 32, fs: [1, 2], pieces: [{ x: 0, y: 0, w: 100, d: 37.5 }, { x: 50, y: 37.5, w: 50, d: 62.5 }] };
site([ell], { 'ell:1': [{ id: 'a', name: '통로', type: 'corridor', x: 0, y: 0, w: 25, d: 37.5, open: { s: 'posts' } }], 'ell:2': [] });
const south = verts(M.partGeo(ell, false).floors[0].full.a);
out.ellSouth = span(south, 2).map(near);
// 가로획 아랫변(z 32)이 서쪽 절반은 바깥벽, 동쪽 절반은 안쪽(세로획과의 경계)
site([ell], { 'ell:1': [{ id: 'a', name: '통로', type: 'corridor', x: 25, y: 0, w: 50, d: 37.5, open: { s: 'posts' } }], 'ell:2': [] });
const half = verts(M.partGeo(ell, false).floors[0].full.a);
const zs = (x0, x1) => [...new Set(half.filter(p => p[0] > x0 && p[0] < x1).map(p => near(p[2])))].sort();
out.ellParts = [zs(29.5, 39), zs(41, 49.5)];

// 6) 트인 주차장(지하1층)의 두 층 높이 실: 아래층과 1층의 기둥 자리가 같다
const park = { id: 'main', x: 20, y: 20, w: 40, d: 12, fs: [1], bf: 1, z: 3.6, park: true };
site([park], { 'main:-1': [{ id: 'h', name: '창고', type: 'other', x: 0, y: 0, w: 50, d: 100, tall: true, open: { w: 'posts' } }], 'main:1': [] });
const pg = M.partGeo(park, false), west = f => span(verts(pg.floors.find(x => x.f === f).full.a).filter(p => p[0] < 20.2 && p[1] > (f < 0 ? 0 : 3.3)), 0).map(near);
out.park = [west(-1), west(1)];

// 7) 높인 1층·드러난 지하층의 뚫린 남쪽 면 앞에는 덤불이 없다
const bushes = (b, f, open) => {
  site([b], { ['main:' + f]: [hall(open ? { open: { s: 'posts' } } : {})] });
  return verts(M.groundGeo(false).a).filter(p => p[0] > 40.5 && p[0] < 51.5 && p[2] > 34.6 && p[2] < 35.7 && p[1] > .1 && p[1] < 1.2).length;
};
const raised = { ...main, z: 3.6 }, sunk = { ...main, z: 3.6, bf: 1 };
out.bushes = [[bushes(raised, 1, false) > 0, bushes(raised, 1, true)], [bushes(sunk, -1, false) > 0, bushes(sunk, -1, true)]];

// 8) 지형은 남쪽 뚫린 자리가 바뀔 때만 다시 만든다(지형이 가장 큰 덩어리)
const sizes = [], upload = gl.bufferData;
const gl2 = new Proxy(gl, { get: (t, k) => k === 'bufferData' ? (...a) => { sizes.push(a[1].length); } : t[k] });
els.gl3d = el('gl3d'); els.gl3d.getContext = () => gl2;
const N = load3d(), rooms = (name, open) => ({ 'main:1': [hall({ name, ...(open ? { open } : {}) })] });
site([main], rooms('통로', { s: 'posts' })); N.open();
const ground = Math.max(...sizes), rebuilt = v => { sizes.length = 0; setInteriors(v); N.sync(); return sizes.some(n => n > ground * .8); };
out.ground = [rebuilt(rooms('새 이름', { s: 'posts' })), rebuilt(rooms('새 이름', { s: 'posts', n: 'rail' })), rebuilt(rooms('새 이름', { n: 'rail' }))];
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 입체 3D 시험을 건너뜁니다.')
class OpenReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run_node(REVIEW)

    def test_an_outside_camera_never_hangs_in_the_open_floor(self):
        o = self.out
        self.assertEqual(o['upper'], [None, True, True])
        # 붙였던 벽이 있으면 3.2m에 받침대, 뚫리면 벽선 안쪽으로 들어가 천장(3.25m)에 닿는다
        self.assertEqual(o['onWall']['at'], [39.7, 3.2])
        self.assertLessEqual(o['onWall']['x'][0], 39.7)
        self.assertGreater(o['hung']['at'][0], 40)
        self.assertGreater(o['hung']['x'][0], 39.6)   # 몸체 앞머리만 벽선을 살짝 넘는다
        self.assertGreaterEqual(o['hung']['y'][1], 3.25)
        self.assertGreater(o['hung']['y'][0], 2.9)
        self.assertGreaterEqual(o['indoor'][1], 3.25)

    def test_two_storey_posts_stay_in_the_cut_and_spread_views(self):
        low1, low2 = self.out['tallLow']
        self.assertEqual(low1[1], 3.25)
        self.assertEqual(low2, [3.25, 6.85])

    def test_the_front_cut_of_a_room_reaches_past_its_posts(self):
        shut, open_ = self.out['cut']
        self.assertAlmostEqual(shut, .09, places=3)
        self.assertGreater(open_, .13)

    def test_a_shaped_building_places_each_part_of_a_face_on_its_own_line(self):
        o = self.out
        self.assertEqual(o['ellSouth'], [31.72, 31.98])     # 전부 바깥벽인 면: 벽 두께 가운데
        outer, inner = o['ellParts']
        self.assertEqual(outer, [31.72, 31.98])
        self.assertEqual(inner, [31.87, 32.13])             # 안쪽 구간: 경계선 위

    def test_parking_posts_line_up_across_the_two_floors(self):
        lower, upper = self.out['park']
        self.assertEqual(lower, upper)

    def test_no_shrubs_before_a_raised_or_exposed_open_face(self):
        self.assertEqual(self.out['bushes'], [[True, 0], [True, 0]])

    def test_the_ground_is_rebuilt_only_when_a_south_passage_changes(self):
        self.assertEqual(self.out['ground'], [False, False, True])

    def test_remounting_reports_where_the_camera_really_went(self):
        place = (REPO / 'app/web/place.js').read_text(encoding='utf-8')
        self.assertIn('say(next.mount === S.how ?', place)


# 1.2.15 검토: 아주 얇은 실, ㄱ자 건물의 조각 이음매, 트인 주차장.
SEAMS = SCENE + r"""
globalThis.floor = 'all';
const M = load3d(), S = M.stride, out = {};
const near = v => +v.toFixed(3);
const site = (buildings, interiors) => { setStructure({ buildings, connections: [], facilities: [] }); setInteriors(interiors); };
const open = { n: 'posts', s: 'rail', w: 'posts', e: 'rail' };

// 1) 조각 건물에서 한 변이 5cm 이하인 실(서버가 받는 값, 여기서는 4cm). 건물 모서리·바깥선·안쪽, 두 층 높이까지.
const thin = { id: 'main', x: 20, y: 20, w: 4, d: 4, fs: [1, 2], pieces: [{ x: 0, y: 0, w: 100, d: 40 }, { x: 0, y: 40, w: 60, d: 60 }] };
out.thrown = [];
for (const [w, d] of [[50, 1], [1, 50], [1, 1]]) for (const x of [0, 30, 60 - w, 100 - w]) for (const y of [0, 20, 40 - d, 40, 100 - d]) {
  site([thin], { 'main:1': [{ id: 'a', name: '틈', type: 'other', x, y, w, d, open, tall: true }], 'main:2': [] });
  try { M.partGeo(thin, false); M.floorGeo(thin, 1, false); } catch (e) { out.thrown.push([x, y, w, d, e.message]); }
}
site([thin], { 'main:1': [{ id: 'a', name: '틈', type: 'other', x: 0, y: 0, w: 50, d: 1, open: { n: 'posts' } }], 'main:2': [] });
out.thinPosts = M.partGeo(thin, false).floors[0].full.a.length > 0;

// 2) ㄱ자: 동쪽 바깥벽(x 60)은 두 조각에 걸쳐 하나이고, z 32의 이음매는 벽이 아니다. 같은 바깥벽을 가진 직사각형과 같아야 한다.
const ell = { id: 'main', x: 20, y: 20, w: 40, d: 32, fs: [1, 2], pieces: [{ x: 0, y: 0, w: 100, d: 37.5 }, { x: 60, y: 37.5, w: 40, d: 62.5 }] };
const box = { id: 'main', x: 20, y: 20, w: 40, d: 32, fs: [1, 2] };
const cam = (z, mount) => ({ id: 'c', number: 1, b: 'main', f: 0, x: 60.3, y: z, mount, angle: 90 });
const shot = (b, c, extra) => { site([b], { 'main:1': extra || [], 'main:2': [] }); const at = M.camPoint(c); return { at: [near(at.x), near(at.z), at.hang === undefined ? null : near(at.hang)], g: M.mountOf(c).map(near) }; };
const east = [{ id: 'e', name: '통로', type: 'corridor', x: 80, y: 0, w: 20, d: 100, open: { e: 'posts' } }];
const cases = { corner: [32.2, 'corner'], phantom: [31.7, 'corner'], wall: [32.2, 'wall'] };
out.seam = {}; out.seamOpen = {};
for (const [k, [z, mount]] of Object.entries(cases)) {
  out.seam[k] = JSON.stringify(shot(ell, cam(z, mount))) === JSON.stringify(shot(box, cam(z, mount)));
  out.seamOpen[k] = shot(ell, cam(z, mount), east).at;
}

// 3) 트인 주차장(지하1층, 1층 높이 3.6m): 땅에서 3.2m의 실외 CCTV 자리에 벽이 없다. 기둥은 x 40.3, z 20.3·27·33.7.
const park = { id: 'main', x: 40, y: 20, w: 30, d: 14, fs: [1, 2], bf: 1, z: 3.6, park: true };
const west = z => ({ id: 'c', number: 1, b: 'main', f: 0, x: 39.7, y: z, mount: 'wall', angle: 270 });
const hung = (b, z, rooms) => { site([b], { 'main:-1': rooms || [], 'main:1': [], 'main:2': [] }); const at = M.camPoint(west(z)); return [near(at.x), at.hang === undefined ? null : near(at.hang)]; };
const plant = extra => [{ id: 'm', name: '기계실', type: 'other', x: 0, y: 0, w: 25, d: 100, ...extra }];
out.park = {
  gap: hung(park, 23), column: hung(park, 27), corner: hung(park, 33.7),
  noPark: hung({ ...park, park: false }, 23), buried: hung({ ...park, z: 0 }, 23),
  lowRoom: hung(park, 23, plant()), tallRoom: hung(park, 23, plant({ tall: true })), highFloor: hung({ ...park, z: 5 }, 23, plant()),
  openRoom: hung({ ...park, z: 5 }, 23, plant({ open: { w: 'posts' } })),
  parkingRoom: hung({ ...park, z: 5 }, 23, plant({ name: '주차장' })),
};
// 눌러서 놓기: 주차장 높이를 눌러도, 위층 벽을 눌러도 카메라가 갈 자리가 비었으면 막는다. 기둥 자리는 전처럼 붙는다.
const place = (z, y) => { const hit = M.placeAt({ yaw: -Math.PI / 2, pitch: 0, dist: 20, tx: 40, ty: y, tz: z }, 0, 0, 1, 'cctv', 'auto'); return [hit.mount || null, !!hit.blocked, !!hit.gap]; };
site([park], { 'main:-1': [], 'main:1': [], 'main:2': [] });
M.open();
out.clicks = [place(23, 1.8), place(23, 5.4), place(27, 1.8), place(27, 5.4)];
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 입체 3D 시험을 건너뜁니다.')
class OpenSeams(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run_node(SEAMS)

    def test_a_room_thinner_than_five_centimetres_does_not_stop_the_map(self):
        self.assertEqual(self.out['thrown'], [])
        self.assertTrue(self.out['thinPosts'])

    def test_the_seam_between_pieces_is_not_a_wall_for_an_outside_camera(self):
        self.assertEqual(self.out['seam'], {'corner': True, 'phantom': True, 'wall': True})
        # 뚫린 동쪽 면이면 한 번만 안으로 들인다
        self.assertEqual({k: v[0] for k, v in self.out['seamOpen'].items()}, {'corner': 59.85, 'phantom': 59.85, 'wall': 59.85})

    def test_an_open_parking_floor_has_no_wall_except_its_columns_and_rooms(self):
        p = self.out['park']
        hung, mounted = [40.15, 3.25], [39.7, None]
        self.assertEqual(p['gap'], hung)
        for name in ('column', 'corner', 'noPark', 'buried', 'tallRoom', 'highFloor'):
            self.assertEqual(p[name], mounted, name)
        self.assertEqual(p['lowRoom'], hung)                      # 칸막이(2.9m)보다 카메라(3.2m)가 높다
        self.assertEqual(p['openRoom'][0], 40.15)
        self.assertEqual(p['parkingRoom'][0], 40.15)

    def test_clicking_cannot_hang_a_camera_in_the_parking_floor(self):
        gap, upper, column, above = self.out['clicks']
        self.assertEqual(gap, [None, True, True])
        self.assertEqual(upper, [None, True, True])
        self.assertEqual(column, ['wall', False, False])
        self.assertEqual(above, ['wall', False, False])


if __name__ == '__main__':
    unittest.main()
