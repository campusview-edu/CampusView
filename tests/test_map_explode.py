"""입체 3D 층 벌리기(exploded floor view) 자동 시험.

map3d.js의 실제 코드를 Node.js에서 돌려 층 간격·지하 올림·통로/CCTV/장비/이름표 이동·
시점 자동 맞춤(회전 유지)·구조 편집 중 비활성화·프레임당 재빌드 없음을 확인한다.
"""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_staff import REPO  # noqa: E402

WEB = REPO / 'app' / 'web'

EXPLODE_NODE = r"""
const fs = require('fs');
const window = {};
let bufUploads = 0;
const state = { func: 'LESS', blend: false, alpha: 1, screen: false, vao: null }, draws = [];
const gl = new Proxy({}, { get: (_, k) => /^[A-Z0-9_]+$/.test(k) ? k : (...a) => {
  if (k === 'bindVertexArray') state.vao = a[0];
  else if (k === 'bufferData') { state.vao.data = a[1]; bufUploads++; }
  else if (k === 'depthFunc') state.func = a[0];
  else if (k === 'uniform1f') state.alpha = a[1];
  else if (k === 'bindFramebuffer') state.screen = a[1] === null;
  else if ((k === 'enable' || k === 'disable') && a[0] === 'BLEND') state.blend = k === 'enable';
  else if (k === 'drawArrays' && state.screen) draws.push({ func: state.func, blend: state.blend, alpha: state.alpha, data: Array.from(state.vao.data) });
  return k === 'getShaderParameter' ? true : {};
} });

const makeEl = id => {
  const listeners = {};
  return {
    id, checked: id !== 'cut3d', value: '0', disabled: false, hidden: false, textContent: '', innerHTML: '',
    dataset: {}, children: [], clientWidth: 1000, clientHeight: 700,
    classList: { add() {}, remove() {}, toggle() {} },
    parentElement: { clientWidth: 1000, classList: { add() {}, remove() {} } },
    addEventListener(ev, fn) { (listeners[ev] ||= []).push(fn); },
    fire(ev) { (listeners[ev] || []).forEach(fn => fn({ target: this })); },
    getContext: () => id === 'gl3d' ? gl : { clearRect() {}, drawImage() {} },
  };
};
const els = {};
const B1 = { id: 'main', x: 10, y: 20, w: 30, d: 12, fs: [1, 2, 3], bf: 2 };
const B2 = { id: 'annex', x: 52, y: 20, w: 20, d: 12, fs: [1, 2], bf: 0 };
const CONN = { id: 'c1', from: 'main', to: 'annex', x: 40, y: 24, w: 12, d: 4, fs: [2] };
const ROOMS = {
  'main:-2': [{ id: 'b2', name: '기계실', type: 'other', x: 0, y: 0, w: 100, d: 100 }],
  'main:-1': [{ id: 'b1', name: '시청각실', type: 'classroom', x: 0, y: 0, w: 100, d: 100 }],
  'main:1': [{ id: 'r1', name: '행정실', type: 'office', x: 0, y: 0, w: 50, d: 100 }, { id: 'r2', name: '교무실', type: 'office', x: 50, y: 0, w: 50, d: 100 }],
  'main:2': [{ id: 'r3', name: '2-1반', type: 'classroom', x: 0, y: 0, w: 100, d: 100 }],
  'main:3': [{ id: 'r4', name: '3-1반', type: 'classroom', x: 0, y: 0, w: 100, d: 100 }],
  'annex:1': [{ id: 'a1', name: '과학실', type: 'classroom', x: 0, y: 0, w: 100, d: 100 }],
  'annex:2': [{ id: 'a2', name: '음악실', type: 'classroom', x: 0, y: 0, w: 100, d: 100 }],
};
const CAMS = [
  { id: 'cb1', b: 'main', f: -1, x: 20, y: 25, angle: 90, number: 1, name: '지하1층' },
  { id: 'c2', b: 'main', f: 2, x: 25, y: 26, angle: 0, number: 2, name: '2층' },
  { id: 'croof', b: 'main', f: 99, x: 30, y: 26, angle: 180, number: 3, name: '옥상' },
];
const DEVS = [
  { key: 'd-b1', b: 'main', f: -1, x: 18, y: 24, title: '지하', parts: [{ icon: 'P', n: 1 }] },
  { key: 'd-2', b: 'main', f: 2, x: 22, y: 24, title: '2층', parts: [{ icon: 'P', n: 1 }] },
  { key: 'd-roof', b: 'main', f: 99, x: 28, y: 24, title: '옥상', parts: [{ icon: 'P', n: 1 }] },
];

let tick;
Object.assign(globalThis, {
  ROOF: 99, BLDGS: [B1, B2], CONNS: [CONN], SITE: { x: 0, y: 0, w: 100, d: 100 }, FACILITIES: [], INTERIORS: {},
  NAMES: { main: '본관', annex: '별관' }, floor: 'all', devicePixelRatio: 1,
  draft: null, layoutSession: null, interiorSession: null, siteSession: null,
  ROOM_TYPES: { door: { color: '#338acb' }, classroom: { color: '#FFF0B3' }, office: { color: '#DCEEFF' }, other: { color: '#cccccc' } },
  document: { getElementById: id => els[id] || (els[id] = makeEl(id)), createElement: makeEl },
  ResizeObserver: class { observe() {} },
  requestAnimationFrame: f => { tick = f; return 1; },
  fetch: () => new Promise(() => {}),
  interiorPartId: b => b.id,
  roomsFor: (id, f) => ROOMS[id + ':' + f] || [],
  basementList: b => Array.from({ length: b.bf || 0 }, (_, i) => i - b.bf),
  belongsToBuilding: () => true,
  selectedBuilding: () => 'all',
  esc: s => String(s),
  filtered: () => CAMS.filter(c => floor === 'all' || c.f === Number(floor)),
});
window.CampusDeviceMap = { badgeGroups: () => DEVS };

new Function('window', fs.readFileSync(process.argv[1], 'utf8'))(window);
const M = window.Map3D, S = M.stride;
const out = {};

// 1. 초기 상태(explode = 0)
M.open();
tick(); // fit + 첫 그리기
const ysOf = a => { const y = []; for (let i = 0; i < a.length; i += S) y.push(a[i + 1]); return [Math.min(...y), Math.max(...y)]; };
out.off = {
  explode: M.getExplode(),
  gap: M.explodeGap(),
  floorY: [-2, -1, 1, 2, 3, 4].map(f => M.floorY(f)),
  cams: M.visibleCameras().map(c => c.id),
  devs: M.deviceGroups().map(d => [d.key, d.p[1]]),
  floorTags: M.floorLabels().length,
  roomLabels: M.roomLabels().length,
  height: M.heightOf([B1, B2]),
  focusY: [Math.min(...M.focusPoints().map(p => p[1])), Math.max(...M.focusPoints().map(p => p[1]))],
  view: M.getView(),
};

// 사용자가 시점을 돌린 상태 흉내: setExplode 때 yaw·pitch는 유지되어야 한다.
const viewBefore = M.getView();
// 2. 층 벌리기 2단계 켜기
draws.length = 0;
bufUploads = 0;
M.setExplode(2);
const uploadsAfterSet = bufUploads;
tick(); // fit(true) + 그리기
const uploadsAfterFrame1 = bufUploads;
// 아무 변화 없는 다음 프레임: build()도 그리기(bufferData)도 일어나지 않는다.
tick();
const uploadsAfterIdle = bufUploads;

const mainPart = M.partGeo(B1, false), connPart = M.partGeo(CONN, true);
const b2Floor = mainPart.floors.find(x => x.f === -2);
const f2Main = mainPart.floors.find(x => x.f === 2);
const f2Conn = connPart.floors.find(x => x.f === 2);

out.on2 = {
  explode: M.getExplode(),
  gap: M.explodeGap(),
  floorY: [-2, -1, 1, 2, 3, 4].map(f => Math.round(M.floorY(f) * 1000) / 1000),
  b2MinY: Math.round(ysOf(b2Floor.base.a)[0] * 1000) / 1000,
  connMatchesMain2: Math.abs(ysOf(f2Conn.base.a)[0] - ysOf(f2Main.base.a)[0]) < 1e-6,
  roofMinY: Math.round(ysOf(mainPart.roof.a)[0] * 1000) / 1000,
  f3WallMaxY: Math.round(ysOf(mainPart.floors.find(x => x.f === 3).walls[0].geo.a)[1] * 1000) / 1000,
  cams: M.visibleCameras().map(c => [c.id, Math.round(M.camPoint(c).y * 1000) / 1000, Math.round(M.camPoint(c).ground * 1000) / 1000]),
  devs: M.deviceGroups().map(d => [d.key, Math.round(d.p[1] * 1000) / 1000]),
  floorTags: M.floorLabels().map(l => l.name),
  roomLabelCount: M.roomLabels().length,
  labelsHtml: els.labels3d.innerHTML,
  height: Math.round(M.heightOf([B1, B2]) * 1000) / 1000,
  view: M.getView(),
  sameRotation: M.getView().yaw === viewBefore.yaw && M.getView().pitch === viewBefore.pitch,
  uploads: { afterSet: uploadsAfterSet, afterFrame1: uploadsAfterFrame1, afterIdle: uploadsAfterIdle },
  roofShown: M.roofShown('all', 3, false, true),
  roofShownWithCut: M.roofShown('all', 3, true, true),
};

// 3. 한 층 선택('2') 시에는 층 벌리기 간격이 0이 되어 정상 높이로 표시
floor = '2';
M.sync();
out.singleFloor = {
  explode: M.getExplode(),
  gap: M.explodeGap(),
  floorY2: M.floorY(2),
  valText: els.explode3dVal.textContent,
};
floor = 'all';
M.sync();
out.backToAll = { gap: M.explodeGap(), valText: els.explode3dVal.textContent };

// 4. 구조 편집 시작 -> 층 벌리기 자동 해제 + 슬라이더 비활성화
M.setEditing(() => {}, { select: 'main' });
const triedWhileEdit = M.setExplode(3);
out.editing = {
  explode: M.getExplode(),
  gap: M.explodeGap(),
  disabled: els.explode3d.disabled,
  val: els.explode3d.value,
  triedWhileEdit,
};
M.setEditing(null, null);
out.afterEditing = { disabled: els.explode3d.disabled, explode: M.getExplode() };

// 5. 다시 2단계 -> 0으로 되돌리면 처음과 완전히 같아진다
M.setExplode(2);
tick();
M.setExplode(0);
tick();
out.restored = {
  explode: M.getExplode(),
  gap: M.explodeGap(),
  floorY: [-2, -1, 1, 2, 3, 4].map(f => M.floorY(f)),
  cams: M.visibleCameras().map(c => c.id),
  devs: M.deviceGroups().map(d => [d.key, d.p[1]]),
  floorTags: M.floorLabels().length,
  roomLabels: M.roomLabels().length,
  height: M.heightOf([B1, B2]),
  focusY: [Math.min(...M.focusPoints().map(p => p[1])), Math.max(...M.focusPoints().map(p => p[1]))],
};

console.log(JSON.stringify(out));
"""


class StaticExplodeUI(unittest.TestCase):
    def test_toolbar_has_explode_control_off_by_default(self):
        html = (WEB / 'index.html').read_text(encoding='utf-8')
        self.assertIn('층 벌리기', html)
        self.assertRegex(html, r'id="explode3d"[^>]*min="0"[^>]*value="0"')
        css = (WEB / 'style.css').read_text(encoding='utf-8')
        self.assertIn('.g3d-floor', css)
        self.assertIn('.explode3d', css)


ROOM_NODE = EXPLODE_NODE[:EXPLODE_NODE.index('// 1. 초기 상태')].replace("&& state.screen) draws.push(", "&& false) draws.push(") + r"""
globalThis.selectFloor = v => { floor = v; M.sync(); };
let now = 0; const run = ms => { for (const end = now + ms; now < end;) tick(now += 30); };
const near = (a, b) => Math.abs(a - b) < .02;
M.open(); run(50);
out.outside = M.roomAt(M.getView(), 0, 0, 10 / 7);               // 외관에서는 실이 골라지지 않는다
M.setExplode(2); run(50);
const before = M.getView();
out.entered = M.enterRoom('main|1|r2'); run(1200);
const v = M.getView(), q = { x: 25, z: 20, w: 15, d: 12 };
out.state = { floor, key: M.getRoom(), front: [near(Math.sin(v.yaw), 0) || near(Math.cos(v.yaw), 0), near(v.tx, q.x + q.w / 2), near(v.tz, q.z + q.d / 2)], closer: v.dist < before.dist / 2, card: [els.room3d.hidden, els.room3dName.textContent, els.room3dInfo.textContent] };
out.centre = M.roomAt(v, 0, 0, 10 / 7);
out.cams = M.visibleCameras().length; out.labels = M.roomLabels().length;
M.stepRoom(1); run(1200); out.next = M.getRoom();
M.sync(); run(50); out.kept = M.getRoom();
M.leaveRoom(); run(1200); const back = M.getView();
out.left = [M.getRoom(), els.room3d.hidden, near(back.yaw, before.yaw), near(back.pitch, before.pitch)];
M.enterRoom('main|1|r1'); run(1200); floor = '2'; M.sync(); out.floorChanged = M.getRoom();
M.enterRoom('main|2|r3'); run(1200); M.setEditing(() => {}, { select: 'main' }); out.editing = [M.getRoom(), M.enterRoom('main|2|r3')]; M.setEditing(null, null);
out.missing = M.enterRoom('main|2|none');
M.enterRoom('main|2|r3'); ROOMS['main:2'] = []; M.sync(); out.deleted = M.getRoom();
// 어느 쪽에서 보든 앞쪽만 지우고, 고른 실의 바닥·안쪽은 남긴다.
const o = { b: B1, f: 1, r: ROOMS['main:1'][1], q }; out.cut = [0, Math.PI / 2, Math.PI, -Math.PI / 2].map(y => { const { Q } = M.roomCut(o, y, 1), gone = (x, z) => Q[0] * x > Q[1] || Q[2] * z > Q[3]; return [gone(32.5, 26), gone(32.5 + 9 * Math.sin(y), 26 + 9 * Math.cos(y)), gone(32.5 - 9 * Math.sin(y), 26 - 9 * Math.cos(y))]; });
const board = (x, y) => { window.CampusFurniture = { rooms: { 'main|1|r2': [{ kind: 'blackboard', x, y, w: 10, d: 10 }] } }; return Math.round(M.roomYaw(o, 0) * 100) / 100; };
out.board = [board(45, 0), board(45, 90), board(0, 45), board(90, 45)];
out.kinds = [['classroom', '1학년 1반'], ['classroom', '과학실'], ['office', '과학 교무실'], ['classroom', '음악실'], ['other', '체육관'], ['classroom', '기계실'], ['other', '보건실'], ['other', '가온방'], ['stairs', '도서관 계단'], ['classroom', '과학준비실']].map(([type, name]) => M.roomKind({ type, name }));
out.fits = ['science', 'computer', 'music', 'art', 'library', 'health', 'lounge', 'meeting', 'meal', 'server', 'gym'].map(k => [[4, 4], [9, 8], [30, 20]].every(([w, d]) => { const a = M.kindGeo(k, w, d); if (!a.length || a.some(v => !Number.isFinite(v))) return false; for (let i = 0; i < a.length; i += M.stride) if (a[i] < -.2 || a[i] > w + .2 || a[i + 2] < -.2 || a[i + 2] > d + .2 || a[i + 1] > 2.9) return false; return true; }) || k);
console.log(JSON.stringify(out)); process.exit(0);
"""


PLACE_NODE = ROOM_NODE[:ROOM_NODE.index('let now = 0;')] + r"""
let now = 0; const run = ms => { for (const end = now + ms; now < end;) tick(now += 30); };
M.open(); run(50); const box = { x: 25, z: 20, w: 15, d: 12 }, r2 = v => Math.round(v * 100) / 100;
const spot = (x, z, how) => { const s = M.snapMount(box, { x, z }, how); return [s.mount, r2(s.x), r2(s.z), s.angle]; };
out.auto = [spot(32, 26), spot(32, 20.3), spot(25.2, 26), spot(39.8, 31.9), spot(25.2, 20.2)];
out.forced = [spot(25.2, 20.2, 'ceiling'), spot(32, 26, 'wall'), spot(27, 30, 'corner')];
// 벽 두께보다 좁은 실(바깥벽에 닿음)에서도 붙는 자리는 실 안이다
const thin = { x: 10, z: 10, w: .2, d: 6 };
out.thin = ['auto', 'wall', 'corner', 'ceiling'].flatMap(how => [10.02, 10.18].map(x => M.snapMount(thin, { x, z: 13 }, how, () => true))).every(s => s.x >= 10 && s.x <= 10.2 && s.z >= 10 && s.z <= 16);
// 바로 위에서 내려다보며 층마다 고른다
const top = { ...M.getView(), yaw: 0, pitch: 1.5, tx: 32, ty: 0, tz: 26, dist: 60 }, hit = kind => { const h = M.placeAt(top, 0, 0, 1, kind, 'auto'); return h && [h.f, h.mount ?? null, Math.abs(h.x - 32) < 1.5 && Math.abs(h.z - 26) < 1.5]; };
floor = '1'; M.sync(); out.floor = [hit('cctv'), hit('device')];
floor = 'all'; M.sync(); out.outside = [hit('cctv')?.[0], hit('device')?.[0]];
top.tx = 46; top.tz = 45; out.ground = [M.placeAt(top, 0, 0, 1, 'cctv', 'auto')].map(h => [h.f, h.mount]);
out.heights = ['ceiling', 'wall', 'corner', undefined].map(mount => r2(M.camPoint({ b: 'main', f: 1, x: 32, y: 26, mount }).y));
console.log(JSON.stringify(out)); process.exit(0);
"""


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 끌어서 배치 시험을 건너뜁니다.')
class DragPlacing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        res = subprocess.run(['node', '-e', PLACE_NODE, str(WEB / 'map3d.js')], capture_output=True, text=True, encoding='utf-8', timeout=60)
        if res.returncode:
            raise AssertionError(res.stderr)
        cls.out = json.loads(res.stdout)

    def test_snaps_to_ceiling_wall_and_corner(self):
        self.assertEqual([s[0] for s in self.out['auto']], ['ceiling', 'wall', 'wall', 'corner', 'corner'])
        self.assertEqual([s[3] for s in self.out['auto']], [None, 180, 90, 315, 135])   # 벽에서 실 안쪽을 본다
        for _, x, z, _ in self.out['auto']:
            self.assertTrue(25 < x < 40 and 20 < z < 32)
        self.assertEqual([s[0] for s in self.out['forced']], ['ceiling', 'wall', 'corner'])

    def test_a_room_narrower_than_the_wall_offset_keeps_the_point_inside(self):
        self.assertTrue(self.out['thin'])

    def test_hits_the_visible_floor_only(self):
        self.assertEqual(self.out['floor'], [[1, 'ceiling', True], [1, None, True]])
        self.assertEqual(self.out['outside'], [99, 99])
        self.assertEqual(self.out['ground'], [[0, 'pole']])

    def test_old_records_keep_their_height(self):
        ceiling, wall, corner, old = self.out['heights']
        self.assertTrue(wall < corner < ceiling)
        self.assertTrue(old > 0)


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 실 내부 보기 시험을 건너뜁니다.')
class RoomFrontView(unittest.TestCase):
    """실을 누르면 정면에서 내부를 크게 보고, 닫으면 보던 방향으로 돌아온다."""

    @classmethod
    def setUpClass(cls):
        res = subprocess.run(['node', '-e', ROOM_NODE, str(WEB / 'map3d.js')], capture_output=True, text=True, encoding='utf-8', timeout=60)
        if res.returncode:
            raise AssertionError(res.stderr)
        cls.out = json.loads(res.stdout)

    def test_room_opens_from_the_front(self):
        o = self.out
        self.assertIsNone(o['outside'])
        self.assertTrue(o['entered'])
        self.assertEqual((o['state']['floor'], o['state']['key']), ('1', 'main|1|r2'))
        self.assertEqual(o['state']['front'], [True, True, True])
        self.assertTrue(o['state']['closer'])
        self.assertEqual(o['state']['card'], [False, '교무실', '본관 1층 · 가구: 기본 모습(예시)'])
        self.assertEqual((o['centre'], o['cams'], o['labels']), ('main|1|r2', 0, 0))

    def test_step_stay_and_return(self):
        self.assertEqual((self.out['next'], self.out['kept']), ('main|1|r1', 'main|1|r1'))
        self.assertEqual(self.out['left'], [None, True, True, True])

    def test_closes_when_it_no_longer_applies(self):
        self.assertIsNone(self.out['floorChanged'])
        self.assertEqual(self.out['editing'], [None, False])
        self.assertFalse(self.out['missing'])
        self.assertIsNone(self.out['deleted'])

    def test_only_the_near_side_is_removed(self):
        self.assertEqual(self.out['cut'], [[False, True, False]] * 4)

    def test_default_furniture_follows_the_room_name(self):
        self.assertEqual(self.out['kinds'], ['classroom', 'science', 'office', 'music', 'gym', 'empty', 'health', 'empty', 'empty', 'empty'])
        self.assertEqual(self.out['fits'], [True] * 11)

    def test_front_faces_the_blackboard(self):
        self.assertEqual(self.out['board'], [0, 3.14, 1.57, -1.57])


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 층 벌리기 시험을 건너뜁니다.')
class ExplodedFloorView(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        res = subprocess.run(['node', '-e', EXPLODE_NODE, str(WEB / 'map3d.js')], capture_output=True, text=True, encoding='utf-8', timeout=60)
        if res.returncode:
            raise AssertionError(res.stderr)
        cls.out = json.loads(res.stdout)

    def test_off_by_default_and_restores_exact_rendering_at_zero(self):
        off, restored = self.out['off'], self.out['restored']
        self.assertEqual(off['explode'], 0)
        self.assertEqual(off['gap'], 0)
        self.assertEqual(off['floorTags'], 0)
        self.assertEqual(off['roomLabels'], 0)
        self.assertEqual(off['cams'], ['c2', 'croof'])   # 지하는 숨김
        self.assertEqual(off['floorY'], restored['floorY'])
        self.assertEqual(off['cams'], restored['cams'])
        self.assertEqual(off['devs'], restored['devs'])
        self.assertEqual(off['height'], restored['height'])
        self.assertEqual(off['focusY'], restored['focusY'])
        self.assertEqual(restored['floorTags'], 0)
        self.assertEqual(restored['roomLabels'], 0)

    def test_floors_spread_proportionally_with_basements_above_ground_and_roof_on_top(self):
        on = self.out['on2']
        self.assertEqual(on['gap'], 8)
        # B2, B1, 1F, 2F, 3F, Roof(4)가 일정한 간격(FH + gap = 11.6m)으로 올라간다
        ys = on['floorY']
        for a, b in zip(ys, ys[1:]):
            self.assertAlmostEqual(b - a, 3.6 + 8, places=3)
        self.assertGreaterEqual(on['b2MinY'], 0)                         # 가장 깊은 지하 슬래브가 땅(y=0) 위에 온다
        self.assertTrue(on['connMatchesMain2'])                          # 공중 통로 2층이 본관 2층과 같은 높이
        self.assertAlmostEqual(on['roofMinY'] - on['f3WallMaxY'], 8, places=3)   # 지붕도 맨 위에 간격을 두고 올라감
        self.assertEqual(on['roofShown'], {'slab': True, 'attic': True})
        self.assertEqual(on['roofShownWithCut'], {'slab': True, 'attic': True})

    def test_cameras_devices_and_labels_move_with_their_floors(self):
        on = self.out['on2']
        ys = on['floorY']   # [-2, -1, 1, 2, 3, 4(roof)]
        # CCTV: 지하1층·2층·옥상 모두 보이고 각 층 높이에 맞춰 이동
        cams = {cid: (y, g) for cid, y, g in on['cams']}
        self.assertEqual(set(cams), {'cb1', 'c2', 'croof'})
        self.assertAlmostEqual(cams['cb1'][0], ys[1] + 2.6, places=3)
        self.assertAlmostEqual(cams['c2'][0], ys[3] + 2.6, places=3)
        self.assertAlmostEqual(cams['croof'][0], ys[5] + 1, places=3)
        # 장비 배지: 지하1층·2층·옥상 모두 보이고 각 층 높이에 맞춰 이동
        devs = dict(on['devs'])
        self.assertEqual(set(devs), {'d-b1', 'd-2', 'd-roof'})
        self.assertAlmostEqual(devs['d-b1'], ys[1] + 1.6, places=3)
        self.assertAlmostEqual(devs['d-2'], ys[3] + 1.6, places=3)
        self.assertAlmostEqual(devs['d-roof'], ys[5] + 1, places=3)
        # 층 번호 표시(B2, B1, 1층, 2층, 3층)와 실 이름·건물 이름
        for tag in ('B2', 'B1', '1층', '2층', '3층'):
            self.assertIn(tag, on['floorTags'])
        self.assertGreater(on['roomLabelCount'], 0)
        self.assertIn('g3d-floor', on['labelsHtml'])
        self.assertIn('g3d-name', on['labelsHtml'])

    def test_camera_refits_without_overriding_rotation_and_no_per_frame_rebuild(self):
        off_v, on_v = self.out['off']['view'], self.out['on2']['view']
        self.assertTrue(self.out['on2']['sameRotation'])
        self.assertGreater(on_v['dist'], off_v['dist'])
        self.assertGreater(on_v['ty'], off_v['ty'])
        u = self.out['on2']['uploads']
        self.assertGreater(u['afterSet'], 0)                             # 값 변경 시 한 번만 지오메트리 재빌드
        self.assertEqual(u['afterIdle'], u['afterFrame1'])               # 유휴 프레임에서는 재빌드 없음

    def test_inactive_when_single_floor_selected_and_disabled_during_editing(self):
        self.assertEqual(self.out['singleFloor']['gap'], 0)
        self.assertEqual(self.out['singleFloor']['floorY2'], 3.6)
        self.assertEqual(self.out['backToAll']['gap'], 8)
        ed = self.out['editing']
        self.assertEqual(ed['explode'], 0)
        self.assertEqual(ed['gap'], 0)
        self.assertTrue(ed['disabled'])
        self.assertEqual(ed['val'], '0')
        self.assertEqual(ed['triedWhileEdit'], 0)
        self.assertFalse(self.out['afterEditing']['disabled'])


if __name__ == '__main__':
    unittest.main()
