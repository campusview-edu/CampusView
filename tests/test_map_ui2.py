"""지도 UI 2단계: 두 층 높이 실·스탠드, 땅 높이와 트인 주차장·비탈길, 여러 조각으로 된 건물.

app.js·map3d.js의 실제 코드를 Node.js에서 돌린다(Node.js가 없으면 건너뜀). 서버 검증은 그대로 불러 쓴다.
자료는 모두 가상 샘플이다. 값이 없는 예전 자료는 전과 같아야 한다.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_staff import REPO, load, stage  # noqa: E402

WEB = REPO / 'app' / 'web'

# app.js에서 구조 검증·모양 함수·통로 계산을 그대로 가져와 전역에 올리고, 그 위에서 map3d.js를 읽는다.
PRELUDE = r"""
const fs = require('fs'), vm = require('vm');
const window = {};
const app = fs.readFileSync(process.argv[1], 'utf8').replace(/\r/g, '');
const pick = (a, b) => { const i = app.indexOf(a), j = app.indexOf(b); if (i < 0 || j < 0) throw new Error('missing ' + a); return app.slice(i, j); };
const line = re => { const m = app.match(re); if (!m) throw new Error('missing ' + re); return m[0]; };
vm.runInThisContext([
  "const ROOF=99; let BLDGS=[], CONNS=[], INTERIORS={}, SITE={x:0,y:0,w:100,d:100}, FACILITIES=[];",
  line(/^const floorName=.*$/m), pick('const DEFAULT_LIMITS', 'function floorFromText'),
  line(/^const DEFAULT_SITE=.*$/m), line(/^const FACILITY_TYPES=.*$/m), line(/^const DEFAULT_FACILITIES=.*$/m),
  line(/^function validSite\(.*$/m), line(/^function validFacilities\(.*$/m),
  line(/^const ROOM_TYPES=.*$/m), pick('function attachedDoor', 'function moveAttachedDoor'),
  line(/^const PART_ID_RE=.*$/m), line(/^const partIdOk=.*$/m), line(/^function validInteriorKey\(.*$/m), line(/^function validInteriors\(.*$/m),
  line(/^function validRoom\(.*$/m), line(/^function validPieces\(.*$/m), line(/^function validPart\(.*$/m), line(/^function validStructure\(.*$/m),
  line(/^function structure\(.*$/m), line(/^function setStructure\(.*$/m), line(/^function inferConnEnds.*$/m),
  line(/^function interiorPartId\(.*$/m), line(/^function roomKey\(.*$/m), line(/^const clone=.*$/m),
  pick('// ---------------------------------------------------------------- 건물 모양과 높이', 'function setInteriors'), line(/^function setInteriors\(.*$/m),
  "function roomsFor(b,f){return INTERIORS[roomKey(b,f)]??[]}",
  "const clone0=v=>JSON.parse(JSON.stringify(v)), NAMES={}; const syncBuildingNames=()=>{}; let DEFAULT_STRUCTURE={buildings:[]};",
  "function belongsToBuilding(){return true} function selectedBuilding(){return 'all'}",
].join('\n'));
const load3d = () => { new Function('window', fs.readFileSync(process.argv[2], 'utf8'))(window); return window.Map3D; };
// 위를 보는 삼각형 가운데 (x, z)를 덮는 것의 높이들.
const tops = (a, S, x, z) => {
  const out = [];
  for (let i = 0; i < a.length; i += 3 * S) {
    const t = [0, 1, 2].map(k => a.slice(i + k * S, i + k * S + 6));
    if (!t.every(v => v[4] > .9 && Math.abs(v[1] - t[0][1]) < 1e-6)) continue;
    const e = [0, 1, 2].map(k => { const u = t[k], v = t[(k + 1) % 3]; return (v[0] - u[0]) * (z - u[2]) - (v[2] - u[2]) * (x - u[0]); });
    if (e.every(c => c >= 0) || e.every(c => c <= 0)) out.push(t[0][1]);
  }
  return out;
};
const ys = (a, S) => { let lo = 1e9, hi = -1e9; for (let i = 0; i < a.length; i += S) { lo = Math.min(lo, a[i + 1]); hi = Math.max(hi, a[i + 1]); } return [lo, hi]; };
"""


def run_node(body, *extra, stdin=None):
    res = subprocess.run(['node', '-e', PRELUDE + body, str(WEB / 'app.js'), str(WEB / 'map3d.js'), *extra], input=stdin,
                         capture_output=True, text=True, encoding='utf-8', timeout=60)
    if res.returncode:
        raise AssertionError(res.stderr)
    return json.loads(res.stdout)


VALIDATE = r"""
const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
console.log(JSON.stringify(cases.map(s => validStructure(s.structure) && validInteriors(s.interiors, s.structure))));
"""


def building(i='main', x=20, y=20, w=40, d=12, fs=(1, 2, 3), **extra):
    return {'id': i, 'x': x, 'y': y, 'w': w, 'd': d, 'fs': list(fs), **extra}


def state(buildings, interiors=None, **structure):
    return {'schema': 'campusview-v3', 'cameras': [], 'structure': {'buildings': buildings, 'connections': [], **structure}, 'interiors': interiors or {}}


def room(i='r', name='강당', x=0, y=0, w=100, d=100, type='other', **extra):
    return {'id': i, 'name': name, 'type': type, 'x': x, 'y': y, 'w': w, 'd': d, **extra}


class Validators(unittest.TestCase):
    """화면(validStructure·validInteriors)과 서버(validate_state)가 같은 답을 낸다."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='campusview-map2-'))
        stage(cls.tmp)
        cls.mod = load('campus_server_map2', cls.tmp / 'server/server.py')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def check(self, cases):
        for name, st, expected in cases:
            self.assertEqual(self.mod.validate_state(st), expected, name)
        if shutil.which('node'):
            got = run_node(VALIDATE, stdin=json.dumps([c[1] for c in cases]))
            for (name, _, expected), web in zip(cases, got):
                self.assertEqual(web, expected, name)

    def test_tall_room_and_stand_are_optional_fields(self):
        one = lambda **extra: state([building()], {'main:2': [room(**extra)]})
        self.check([
            ('없음(예전 자료)', one(), True),
            ('두 층 높이', one(tall=True), True),
            ('끔', one(tall=False), True),
            ('스탠드', one(tall=True, stand='w'), True),
            ('잘못된 값', one(tall='yes'), False),
            ('잘못된 방향', one(stand='x'), False),
            ('빈 방향', one(stand=''), False),
            ('출입문에는 없음', state([building()], {'main:1': [{'id': 'd', 'name': '문', 'type': 'door', 'wall': 's', 'offset': 50, 'span': 10, 'x': 45, 'y': 99, 'w': 10, 'd': 1, 'tall': True}]}), False),
        ])


    def test_ground_height_fields_are_optional(self):
        one = lambda facilities=None, **extra: state([building(**extra)], **({} if facilities is None else {'facilities': facilities}))
        land = lambda type_, **extra: [{'id': 'f1', 'name': '단', 'type': type_, 'x': 0, 'y': 0, 'w': 20, 'd': 20, **extra}]
        link = state([building()], connections=[building('link', fs=(1,), z=3.6, **{'from': 'main', 'to': 'main'})])
        self.check([
            ('1층 높이', one(z=3.6), True),
            ('0', one(z=0), True),
            ('트인 주차장', one(z=3.6, bf=1, park=True), True),
            ('음수', one(z=-1), False),
            ('너무 높음', one(z=99), False),
            ('글자', one(z='3'), False),
            ('주차 값', one(park=1), False),
            ('통로에는 없음', link, False),
            ('높은 땅', one(land('terrace', h=3.6)), True),
            ('높이 없는 땅', one(land('terrace')), False),
            ('높이 0', one(land('terrace', h=0)), False),
            ('비탈길', one(land('ramp', h=3.6, dir='n')), True),
            ('방향 없는 비탈길', one(land('ramp', h=3.6)), False),
            ('다른 시설은 그대로', one(land('road')), True),
        ])

    def test_building_pieces_are_optional_and_must_not_overlap(self):
        ps = [{'x': 0, 'y': 0, 'w': 100, 'd': 50}, {'x': 60, 'y': 50, 'w': 40, 'd': 50}]
        one = lambda pieces: state([building(pieces=pieces)])
        self.check([
            ('ㄱ자', one(ps), True),
            ('겹침', one([ps[0], {'x': 0, 'y': 40, 'w': 40, 'd': 60}]), False),
            ('밖으로 나감', one([ps[0], {'x': 80, 'y': 50, 'w': 40, 'd': 50}]), False),
            ('빈 목록', one([]), False),
            ('값 빠짐', one([{'x': 0, 'y': 0, 'w': 100}]), False),
            ('통로에는 없음', state([building()], connections=[building('link', fs=(1,), pieces=ps, **{'from': 'main', 'to': 'main'})]), False),
        ])

    def test_heavy_shapes_have_a_ceiling_on_both_sides(self):
        talls = lambda n: state([building()], {'main:1': [room(f'r{i}', f'실{i}', x=i * 5, w=4, tall=True) for i in range(n)]})
        land = lambda n: state([building()], facilities=[{'id': f't{i}', 'name': '단', 'type': 'terrace', 'x': i, 'y': 0, 'w': 2, 'd': 2, 'h': 3.6} for i in range(n)])
        stripes = lambda k: [{'x': i * 100 / k, 'y': 0, 'w': 50 / k, 'd': 100} for i in range(k)]
        many = lambda total: state([building(f'b{i}', x=1, y=1, w=90, d=12, pieces=stripes(min(50, total - 50 * i))) for i in range((total + 49) // 50)])
        self.check([
            ('두 층 높이 8개', talls(8), True),
            ('두 층 높이 9개', talls(9), False),
            ('높은 땅·비탈 30개', land(30), True),
            ('31개', land(31), False),
            ('조각 합계 400', many(400), True),
            ('조각 합계 401', many(401), False),
        ])

    def test_slivers_are_refused(self):
        one = lambda w, d: state([building(w=40, d=20, pieces=[{'x': 0, 'y': 0, 'w': 50, 'd': 100}, {'x': 50, 'y': 0, 'w': w, 'd': d}])])
        self.check([
            ('0.5m', one(1.25, 2.5), True),
            ('폭 0.0001%', one(.0001, 50), False),
            ('깊이 0.0001%', one(50, .0001), False),
            ('폭 0.4m', one(1, 50), False),
        ])


GROUND = r"""
setStructure({ buildings: [{ id: 'main', x: 40, y: 20, w: 30, d: 14, fs: [1, 2], z: 3.6, bf: 1, park: true }, { id: 'old', x: 10, y: 60, w: 30, d: 14, fs: [1, 2], z: 0 }], connections: [],
  facilities: [{ id: 't', name: '단', type: 'terrace', x: 30, y: 0, w: 60, d: 50, h: 3.6 }, { id: 'r', name: '등굣길', type: 'ramp', x: 50, y: 50, w: 8, d: 20, h: 3.6, dir: 'n' }] });
setInteriors({ 'main:-1': [{ id: 'p', name: '지하주차장', type: 'other', x: 0, y: 0, w: 100, d: 100 }] });
const M = load3d(), S = M.stride, out = {};
out.kept = BLDGS.map(b => [b.z ?? null, b.park ?? null]);
out.heights = [groundAt(5, 5), groundAt(35, 10), groundAt(54, 70), groundAt(54, 60), groundAt(54, 50.01)];
const [main, old] = BLDGS, g = M.partGeo(main, false), o = M.partGeo(old, false);
const part = f => g.floors.find(x => x.f === f);
out.first = ys(part(1).base.a, S)[0];
out.basement = [part(-1).out, part(-1).walls.length, part(1).walls.length, o.floors[0].walls.length];
out.columns = part(-1).full.a.length > 0 && ys(part(-1).full.a, S)[1] > 3;
const ground = M.groundGeo().a;
// 높은 땅 윗면은 3.6m, 건물 자리는 비워 둔다
const at = (x, z) => tops(ground, S, x, z).filter(y => y > 3).length;
out.terrace = [at(33, 10) > 0, at(55, 27), at(5, 5)];
const vertex = (x, y, z) => { for (let i = 0; i < ground.length; i += S) if (Math.abs(ground[i] - x) < .01 && Math.abs(ground[i + 1] - y) < .01 && Math.abs(ground[i + 2] - z) < .01) return true; return false; };
out.ramp = vertex(50, .05, 70) && vertex(50, 3.65, 50);
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 입체 3D 시험을 건너뜁니다.')
class GroundHeight(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run_node(GROUND)

    def test_saving_keeps_the_new_values_and_adds_nothing_to_old_buildings(self):
        self.assertEqual(self.out['kept'], [[3.6, True], [None, None]])

    def test_ground_height_follows_terraces_and_ramps(self):
        self.assertEqual(self.out['heights'][:4], [0, 3.6, 0, 1.8])
        self.assertAlmostEqual(self.out['heights'][4], 3.6, 2)

    def test_a_raised_building_shows_an_open_parking_basement(self):
        self.assertAlmostEqual(self.out['first'], 3.6 - .35, delta=.01)   # 1층 바닥판 아랫면
        out_, basement_walls, first_walls, old_walls = self.out['basement']
        self.assertEqual((out_, basement_walls, first_walls, old_walls), (True, 0, 4, 4))
        self.assertTrue(self.out['columns'])

    def test_the_ground_is_drawn_in_steps_with_a_ramp(self):
        self.assertEqual(self.out['terrace'], [True, 0, 0])
        self.assertTrue(self.out['ramp'])


L_SHAPE = r"""
vm.runInThisContext(pick('const OPPOSITE_SIDE', 'function solidPick'));
vm.runInThisContext([line(/^function reshapeBuilding\([\s\S]*?\n}\n/m), line(/^function cellRects\([\s\S]*?\n}\n/m)].join('\n'));
globalThis.cameras = [];
globalThis.confirm = () => true;
const L = [{ x: 20, y: 20, w: 40, d: 12 }, { x: 44, y: 32, w: 16, d: 20 }];
setStructure({ buildings: [{ id: 'main', x: 20, y: 20, w: 40, d: 12, fs: [1, 2] }, { id: 'hall', x: 76, y: 20, w: 16, d: 30, fs: [1, 2] }], connections: [] });
setInteriors({ 'main:1': [{ id: 'a', name: '1-1반', type: 'classroom', x: 0, y: 0, w: 50, d: 60 }, attachedDoor({ id: 'd', name: '현관', type: 'door', wall: 's', offset: 20, span: 10 })] });
const out = {}, abs = () => { const r = INTERIORS['main:1'][0]; return Object.values(rectIn(BLDGS[0], r)).map(v => Math.round(v * 100) / 100); };
const before = abs();
out.apart = typeof reshapeBuilding(BLDGS[0], [L[0], { x: 62, y: 40, w: 4, d: 4 }]);
out.roomLost = reshapeBuilding(BLDGS[0], [{ x: 40, y: 20, w: 20, d: 12 }]);
out.done = reshapeBuilding(BLDGS[0], L);
const b = BLDGS[0];
out.shape = [b.x, b.y, b.w, b.d, b.pieces.length, footprint(b)];
out.kept = [before, abs()];
const door = INTERIORS['main:1'][1];
out.door = [doorEdge(b, door), Math.round((b.x + b.w * door.offset / 100) * 100) / 100];
out.doorDrawn = Math.round((b.y + b.d * (doorRect(b, door).y + doorRect(b, door).d) / 100) * 100) / 100;
out.valid = validStructure(structure()) && validInteriors(INTERIORS, structure());
out.outside = tallConflict(b, 1, { type: 'other', x: 0, y: 60, w: 20, d: 20 });
out.inside = tallConflict(b, 1, { type: 'other', x: 70, y: 60, w: 20, d: 20 });
// 통로: 오른쪽 건물의 왼쪽 벽과 ㄱ자 아래 날개의 오른쪽 벽
const plan = solidLinkPlan({ id: 'main', side: 'e', x: 60, z: 42 }, { id: 'hall', side: 'w', x: 76, z: 42 });
out.link = plan.rects;
const M = load3d(), S = M.stride, g = M.partGeo(b, false);
const deck = g.floors[1].base.a, y = M.floorY(2);
const has = (x, z) => tops(deck, S, x, z).some(v => v > y - .01 && v < y + .1);
out.floor = [has(25, 25), has(50, 45), has(30, 45)];
out.roof = [tops(g.roof.a, S, 50.1, 45.1).length > 0, tops(g.roof.a, S, 30, 45).length];
out.walls = g.floors[0].walls.length;
out.back = reshapeBuilding(BLDGS[0], cellRects([{ x: 20, y: 20, w: 20, d: 12, i: 0, j: 0, on: true }, { x: 40, y: 20, w: 20, d: 12, i: 1, j: 0, on: true }]));
out.plain = Object.keys(BLDGS[0]).includes('pieces');
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 여러 조각 건물 시험을 건너뜁니다.')
class MultiPiece(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run_node(L_SHAPE)

    def test_painting_keeps_rooms_and_doors_where_they_were(self):
        o = self.out
        self.assertIs(o['done'], True)
        self.assertEqual(o['shape'][:5], [20, 20, 40, 32, 2])
        self.assertEqual(o['shape'][5], [{'x': 20, 'y': 20, 'w': 40, 'd': 12}, {'x': 44, 'y': 32, 'w': 16, 'd': 20}])
        self.assertEqual(o['kept'][0], o['kept'][1])
        self.assertEqual(o['door'], [32, 28])
        self.assertEqual(o['doorDrawn'], 32)   # 문턱은 건물 사각형 가장자리(52)가 아니라 실제 벽에
        self.assertTrue(o['valid'])

    def test_it_refuses_shapes_that_would_lose_rooms(self):
        o = self.out
        self.assertEqual(o['apart'], 'string')
        self.assertIn('1-1반', o['roomLost'])
        self.assertIn('모양 밖', o['outside'])
        self.assertEqual(o['inside'], '')

    def test_floors_roof_and_walls_follow_the_shape(self):
        o = self.out
        self.assertEqual(o['floor'], [True, True, False])
        self.assertEqual(o['roof'], [True, 0])
        self.assertEqual(o['walls'], 6)

    def test_a_link_starts_from_the_wall_that_was_touched(self):
        self.assertEqual(self.out['link'], [{'x': 60, 'y': 40.5, 'w': 16, 'd': 3}])

    def test_painting_back_a_rectangle_removes_the_pieces(self):
        self.assertIs(self.out['back'], True)
        self.assertFalse(self.out['plain'])


# 가짜 WebGL2로 지도를 실제로 열어(open) 실 들여다보기·클릭 판정까지 돌린다. 마지막으로 올린 꼭짓점을 적어 둔다.
SCENE = r"""
let uploaded = null;
const gl = new Proxy({}, { get: (_, k) => /^[A-Z0-9_]+$/.test(k) ? k : (...a) => { if (k === 'bufferData') uploaded = a[1]; return k === 'getShaderParameter' ? true : {}; } });
const el = id => ({ id, checked: true, hidden: false, dataset: {}, style: {}, clientWidth: 800, clientHeight: 600, classList: { add() {}, remove() {}, toggle() {} }, parentElement: { classList: { add() {}, remove() {} } }, addEventListener() {}, querySelector: () => null, getContext: () => id === 'gl3d' ? gl : { clearRect() {}, drawImage() {} } });
const els = {};
Object.assign(globalThis, { document: { getElementById: id => els[id] || (els[id] = el(id)), createElement: el }, ResizeObserver: class { observe() {} }, requestAnimationFrame: () => 1, fetch: () => new Promise(() => {}),
  devicePixelRatio: 1, esc: s => String(s), filtered: () => [], floor: '1' });
"""

RAISED_ROOM = SCENE + r"""
setStructure({ buildings: [{ id: 'main', x: 20, y: 20, w: 30, d: 14, fs: [1, 2], z: 3.6 }], connections: [], facilities: [] });
setInteriors({ 'main:1': [{ id: 'a', name: '1-1반', type: 'classroom', x: 0, y: 0, w: 50, d: 100 }] });
const M = load3d(); M.open(); uploaded = null;
const entered = M.enterRoom('main|1|a');
console.log(JSON.stringify({ entered, y: ys(Array.from(uploaded), M.stride), floor: M.floorY(1) }));
"""

NOTCH_PICK = SCENE + r"""
// ㄱ자(팔 두 개)의 빈 자리에 작은 건물이 있다. ㄱ자 쪽 1층이 더 높아 시선이 그 바닥 높이를 먼저 지난다.
setStructure({ buildings: [
  { id: 'ell', x: 20, y: 20, w: 40, d: 36, fs: [1, 2], z: 3.6, pieces: [{ x: 0, y: 0, w: 100, d: 16.6667 }, { x: 0, y: 16.6667, w: 15, d: 83.3333 }] },
  { id: 'hut', x: 38, y: 36, w: 12, d: 12, fs: [1, 2] }], connections: [], facilities: [] });
setInteriors({ 'hut:1': [{ id: 'h', name: '창고', type: 'other', x: 0, y: 0, w: 100, d: 100 }] });
const M = load3d(); M.open(); M.setCut(true);
const view = { yaw: 0, pitch: 1.5, dist: 80, tx: 44, ty: M.floorY(1), tz: 42 };
console.log(JSON.stringify({ key: M.roomAt(view, 0, 0, 1) }));
"""

SHAPES = r"""
globalThis.floor = 'all';
const M = load3d(), S = M.stride, out = {};
const L = { id: 'ell', x: 20, y: 20, w: 40, d: 32, fs: [1, 2], pieces: [{ x: 0, y: 0, w: 100, d: 37.5 }, { x: 60, y: 37.5, w: 40, d: 62.5 }] };
BLDGS = [L];
// 위 막대(ㄱ자의 가로획) 전체를 쓰는 두 층 높이 실
setInteriors({ 'ell:1': [{ id: 't', name: '강당', type: 'other', x: 0, y: 0, w: 100, d: 37.5, tall: true }], 'ell:2': [] });
const up = M.floorGeo(L, 2, false), y = M.floorY(2);
const slabAt = (x, z) => tops(up, S, x, z).some(v => v > y - .01 && v < y + .02);
out.slab = [slabAt(30, 31.9), slabAt(30, 26)];
// 벽 자리(y=32 안쪽 0.25) 위에는 난간을 세우지 않는다: 난간 윗면은 바닥에서 1m
out.rail = tops(up, S, 30, 32).some(v => Math.abs(v - (y + 1)) < .01) || tops(up, S, 30, 31.75).some(v => Math.abs(v - (y + 1)) < .01);
// 잘라 보기: 남쪽을 보는 벽이 둘(y=32와 y=52)일 때 실에 가까운 벽이 기준
const q = { x: 20, z: 20, w: 40, d: 12 }, south = Math.PI * 0, cut = b => M.roomCut({ b, q, f: 1, high: false }, south, 1).Q;
BLDGS = [L, { id: 'box', x: 20, y: 20, w: 40, d: 12, fs: [1] }];
out.cut = [cut(L), cut(BLDGS[1])];
// 옥상 계단실 머리는 좁은 팔 밖으로 넘치지 않는다
const thin = { id: 'thin', x: 20, y: 20, w: 40, d: 32, fs: [1], pieces: [{ x: 0, y: 0, w: 100, d: 25 }, { x: 0, y: 25, w: 5, d: 75 }] };
BLDGS = [thin];
setInteriors({ 'thin:1': [{ id: 's', name: '계단', type: 'stairs', x: 0, y: 60, w: 5, d: 20 }] });
const roof = M.partGeo(thin, false).roof.a, high = M.floorY(2) + 1.5, xs = [];
for (let i = 0; i < roof.length; i += S) if (roof[i + 1] > high) xs.push(roof[i]);
out.head = [Math.min(...xs), Math.max(...xs)];
// 포장 높이: 둘러싼 사각형 가운데가 빈 자리여도 건물이 선 땅 높이에 깐다
setStructure({ buildings: [{ id: 'ell', x: 20, y: 20, w: 40, d: 36, fs: [1], z: 3.6, pieces: [{ x: 0, y: 0, w: 100, d: 16.6667 }, { x: 0, y: 16.6667, w: 15, d: 83.3333 }] }], connections: [],
  facilities: [{ id: 'a', name: '단', type: 'terrace', x: 10, y: 10, w: 60, d: 18, h: 3.6 }, { id: 'b', name: '단2', type: 'terrace', x: 10, y: 28, w: 18, d: 40, h: 3.6 }] });
setInteriors({});
out.paver = tops(M.groundGeo().a, S, 40, 19).some(v => Math.abs(v - 3.64) < .001);
console.log(JSON.stringify(out));
"""

PAINT = r"""
globalThis.floor = 'all';
let writes = 0, hit = 0;
const rects = [], els = {};
const $ = id => els[id] ||= id === 'shapeGrid' ? { set innerHTML(v) { writes++; rects.length = 0; for (const m of v.matchAll(/<rect [^>]*class="([^"]*)"/g)) rects.push({ cls: m[1], setAttribute(k, x) { if (k === 'class') this.cls = x; }, firstChild: {} }); }, get children() { return rects; }, setAttribute() {} } : { value: '', textContent: '', showModal() {}, close() {} };
Object.assign(globalThis, { $, layoutSession: {}, mode: 2, layoutIndex: 0, NAMES: {}, requireEditor: () => true, toast: () => {}, document: { elementFromPoint: () => ({ dataset: { cell: String(hit) } }) } });
vm.runInThisContext(pick('let shapeEdit=null', "$('shapeGrid').onpointerdown").replace(/^let shapeEdit/, 'var shapeEdit'));
const out = {};
const open = b => { BLDGS = [b]; openShape(); return shapeEdit; };
SITE = { x: -100, y: -100, w: 300, d: 300 };
const big = open({ id: 'big', x: -80, y: -80, w: 260, d: 260, fs: [1] });
out.big = [big.cells.length, big.step];
SITE = { x: 0, y: 0, w: 100, d: 100 };
const s = open({ id: 'small', x: 20, y: 20, w: 16, d: 8, fs: [1] });
writes = 0;
const off = s.cells.map((c, i) => c.on || c.blocked ? -1 : i).filter(i => i >= 0).slice(0, 5);
off.forEach((i, k) => { hit = i; paintShape({}, k === 0); });
out.drag = [writes, off.map(i => shapeEdit.cells[i].on), off.map(i => rects[i].cls)];
// 2D에서 끌어 옮긴 건물처럼 좌표가 둘째 자리보다 잘아도, 칠한 모양은 검증을 통과한다
out.fine = [[10.005, 10.0049], [33.33333, 21.66666]].map(([x, y]) => {
  const shape = shapeOf([{ x, y, w: 20, d: 8 }, { x, y: y + 8, w: 6.0001, d: 7.3333 }]);
  return validStructure({ buildings: [{ id: 'a', fs: [1], ...shape }], connections: [] });
});
console.log(JSON.stringify(out));
"""


LOOK_IN = SCENE + r"""
const M = load3d(), S = M.stride, b = { id: 'box', x: 20, y: 20, w: 30, d: 24, fs: [1, 2] }, out = [];
BLDGS = [b];
setInteriors({ 'box:1': [{ id: 'h', name: '강당', type: 'other', x: 0, y: 0, w: 100, d: 100, tall: true }] });
M.open(); uploaded = null; M.enterRoom('box|1|h');
const a = Array.from(uploaded), q = { x: 20, z: 20, w: 30, d: 24 }, o = { b, q, f: 1, high: true };
// 네 방향에서 볼 때 앞쪽 벽 자리(바깥선에서 0.6 안)의 위쪽이 잘리지 않고 남는 꼭짓점 수
for (const [yaw, near] of [[0, (x, z) => z > 43.4], [Math.PI / 2, x => x > 49.4], [Math.PI, (x, z) => z < 20.6], [-Math.PI / 2, x => x < 20.6]]) {
  const { Q, W } = M.roomCut(o, yaw, 1); let left = 0;
  for (let i = 0; i < a.length; i += S) { const x = a[i], y = a[i + 1], z = a[i + 2]; if (y > M.floorY(1) + 3.2 && near(x, z) && !((Q[0] * x > Q[1] || Q[2] * z > Q[3]) && y > W[0])) left++; }
  out.push(left);
}
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 입체 3D 시험을 건너뜁니다.')
class ReviewBeforeMerge(unittest.TestCase):
    def test_no_wall_strip_floats_in_front_of_a_two_storey_room(self):
        self.assertEqual(run_node(LOOK_IN), [0, 0, 0, 0])

    def test_looking_into_a_room_of_a_raised_building_keeps_its_height(self):
        out = run_node(RAISED_ROOM)
        self.assertTrue(out['entered'])
        self.assertGreater(out['y'][0], out['floor'] + 3.6 - .5)

    def test_the_empty_corner_of_an_ell_does_not_swallow_clicks(self):
        self.assertEqual(run_node(NOTCH_PICK)['key'], 'hut|1|h')

    def test_shape_details_follow_the_pieces_not_the_outer_box(self):
        out = run_node(SHAPES)
        self.assertEqual(out['slab'], [True, False])
        self.assertFalse(out['rail'])
        self.assertEqual(out['cut'][0], out['cut'][1])
        self.assertTrue(20 - .3 <= out['head'][0] and out['head'][1] <= 22 + .3, out['head'])
        self.assertTrue(out['paver'])

    def test_painting_is_bounded_and_keeps_fine_coordinates(self):
        out = run_node(PAINT)
        self.assertLessEqual(out['big'][0], 4000)
        self.assertEqual(out['drag'], [0, [True] * 5, ['on'] * 5])
        self.assertEqual(out['fine'], [True, True])


HALL = r"""
BLDGS = [{ id: 'hall', x: 20, y: 30, w: 30, d: 20, fs: [1, 2, 3], bf: 1 }];
setInteriors({
  'hall:2': [{ id: 'a', name: '강당', type: 'other', x: 0, y: 0, w: 100, d: 100, tall: true, stand: 'n' }],
  'hall:1': [{ id: 'c', name: '급식소', type: 'other', x: 0, y: 0, w: 100, d: 100 }],
});
const M = load3d(), S = M.stride, b = BLDGS[0], out = {};
const floor = f => M.floorGeo(b, f, false);
// 3층: 가운데에는 바닥이 없고, 바깥벽 자리(가장자리)와 스탠드 발코니 높이는 남는다
const near = (list, y) => list.filter(v => v > y - .01 && v < y + .1).length;
out.upperCentre = near(tops(floor(3), S, 35.1, 44.1), M.floorY(3));
out.upperRim = near(tops(floor(3), S, 20.1, 44.1), M.floorY(3));
out.lowerCentre = near(tops(floor(2), S, 35.1, 44.1), M.floorY(2));
out.deck = tops(floor(2), S, 35.1, 31.1).some(v => v > M.floorY(3) - .01 && v < M.floorY(3) + 2);
out.kept = INTERIORS['hall:2'][0];
out.legacy = Object.keys(INTERIORS['hall:1'][0]).sort();
out.conflictUp = tallConflict(b, 3, { type: 'other', x: 10, y: 10, w: 10, d: 10 });
INTERIORS['hall:3'] = [{ id: 'z', name: '방송실', type: 'other', x: 0, y: 0, w: 20, d: 20 }];
out.conflictTall = tallConflict(b, 2, { type: 'other', x: 0, y: 0, w: 100, d: 100, tall: true });
out.fine = tallConflict(b, 2, { type: 'other', x: 30, y: 30, w: 50, d: 50, tall: true });
// 위층이 없으면 한 층 높이로 그린다(바깥벽에 닿지 않는 실의 칸막이 높이)
INTERIORS['hall:2'] = [{ id: 'a', name: '강당', type: 'other', x: 10, y: 10, w: 80, d: 80, tall: true }];
b.fs = [1, 2]; delete INTERIORS['hall:3'];
const single = ys(floor(2), S)[1];
b.fs = [1, 2, 3];
out.heights = [single - M.floorY(2), ys(floor(2), S)[1] - M.floorY(2)];
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 입체 3D 시험을 건너뜁니다.')
class TallRoom(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run_node(HALL)

    def test_no_floor_above_a_two_storey_room(self):
        o = self.out
        self.assertEqual(o['upperCentre'], 0)
        self.assertGreater(o['upperRim'], 0)
        self.assertGreater(o['lowerCentre'], 0)

    def test_the_stand_is_a_balcony_at_the_upper_floor(self):
        self.assertTrue(self.out['deck'])
        self.assertEqual((self.out['kept']['tall'], self.out['kept']['stand']), (True, 'n'))
        self.assertEqual(self.out['legacy'], ['d', 'id', 'name', 'type', 'w', 'x', 'y'])

    def test_the_editor_explains_why_a_room_cannot_go_there(self):
        self.assertIn('바닥이 없어', self.out['conflictUp'])
        self.assertIn('방송실', self.out['conflictTall'])
        self.assertEqual(self.out['fine'], '')

    def test_walls_of_a_tall_room_reach_the_upper_floor_only_when_it_exists(self):
        single, double = self.out['heights']
        self.assertGreater(double - single, 3)


LINK = r"""
const block = pick('const OPPOSITE_SIDE', 'function solidPick');
vm.runInThisContext(block);
BLDGS = [{ id: 'main', x: 10, y: 20, w: 30, d: 14, fs: [1, 2, 3] }, { id: 'hall', x: 50, y: 20, w: 30, d: 20, fs: [1, 2, 3], bf: 1 }];
const p = solidLinkPlan({ id: 'main', side: 'e', x: 40, z: 27 }, { id: 'hall', side: 'w', x: 50, z: 27 });
console.log(JSON.stringify({ floors: p.floors, rects: p.rects }));
"""


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 통로 시험을 건너뜁니다.')
class HallLink(unittest.TestCase):
    def test_a_hall_with_a_two_storey_room_links_on_the_second_and_third_floors(self):
        out = run_node(LINK)
        self.assertEqual(out['floors'], [1, 2, 3])
        self.assertEqual(len(out['rects']), 1)


if __name__ == '__main__':
    unittest.main()
