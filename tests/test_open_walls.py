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
        self.assertEqual(out['open'], [None, True, True, 'wall'])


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


if __name__ == '__main__':
    unittest.main()
