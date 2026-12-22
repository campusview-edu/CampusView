"""입체 3D(map3d.js)의 가구·무늬와 지도 장비 배지. 가구 모양은 Node.js가 있으면 실제로 만들어 확인한다(없으면 건너뜀)."""
import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_staff import REPO, load  # noqa: E402

WEB = REPO / 'app' / 'web'
MAP3D = (WEB / 'map3d.js').read_text(encoding='utf-8')
DEVMAP = (WEB / 'devices-map.js').read_text(encoding='utf-8')


def models():
    block = MAP3D[MAP3D.index('const MODELS = {'):MAP3D.index('const LAYERS =')]
    return set(re.findall(r'^ {4}(\w+): \[', block, flags=re.M))


class Static(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dev = load('devices_map3d', REPO / 'app/server/devices.py')

    def test_every_furniture_kind_has_a_3d_model(self):
        self.assertEqual(models(), set(self.dev.FURNITURE))

    def test_every_texture_is_a_drawing_in_props(self):
        names = re.findall(r"'(\w+)'", re.search(r'const TEXTURES = \[(.*?)\];', MAP3D).group(1))
        self.assertGreaterEqual(len(names), 4)
        for name in names:
            self.assertTrue((WEB / 'props/textures' / f'{name}.svg').is_file(), name)
        for name in re.findall(r"(?:s|n|top): '(\w+)'", MAP3D):
            if name != 'i':
                self.assertIn(name, names)
        floors = re.search(r'const FLOOR_TEX = \{(.*?)\};', MAP3D).group(1)
        for name in ('floor_class_tile', 'floor_office_tile', 'floor_corridor_tile'):
            self.assertIn(f"'{name}'", floors, msg=name)
        self.assertIn('side: LAYER.wall_paint_tile', MAP3D)

    def test_device_badges_exist_and_are_used_on_the_map(self):
        badges = set(re.findall(r'(dev_\w+):', re.search(r'const BADGE_TITLE = \{(.*?)\};', DEVMAP).group(1)))
        self.assertEqual(badges, {p.stem for p in (WEB / 'props/icons/device').glob('*.svg')})
        self.assertIn('/props/icons/device/', DEVMAP)
        self.assertIn('badgeGroups', DEVMAP)
        self.assertIn('CampusDeviceMap?.badgeGroups', MAP3D)

    def test_3d_reads_saved_furniture_and_redraws_when_it_changes(self):
        self.assertIn('window.CampusFurniture = { rooms: furnRooms', DEVMAP)
        self.assertIn('window.Map3D?.sync()', DEVMAP)
        self.assertIn('window.CampusFurniture?.rooms', MAP3D)
        # 화면 보안 규칙(img-src 'self' data:)을 지키는 data: 주소로만 그림을 읽는다.
        self.assertIn("'data:image/svg+xml;charset=utf-8,'", MAP3D)
        self.assertNotIn('createObjectURL', MAP3D)

    def test_cache_busting_versions_were_raised(self):
        index = (WEB / 'index.html').read_text(encoding='utf-8')
        self.assertRegex(index, r'map3d\.js\?v=([2-9]|\d\d)')
        self.assertRegex(index, r'devices-map\.js\?v=([4-9]|\d\d)')


NODE = r"""
const fs = require('fs');
const window = {};
new Function('window', fs.readFileSync(process.argv[1], 'utf8'))(window);
const M = window.Map3D, kinds = JSON.parse(process.argv[2]), out = {};
const stats = a => {
  const s = { n: a.length / M.stride, finite: a.every(Number.isFinite), lo: [1e9, 1e9, 1e9], hi: [-1e9, -1e9, -1e9], layers: [], unit: true };
  for (let i = 0; i < a.length; i += M.stride) {
    for (let k = 0; k < 3; k++) { s.lo[k] = Math.min(s.lo[k], a[i + k]); s.hi[k] = Math.max(s.hi[k], a[i + k]); }
    const len = Math.hypot(a[i + 3], a[i + 4], a[i + 5]);   // 공 모양 꼭대기의 납작한 삼각형은 법선이 0
    if (len > 1e-6 && Math.abs(len - 1) > 1e-3) s.unit = false;
    if (!s.layers.includes(a[i + 11])) s.layers.push(a[i + 11]);
  }
  return s;
};
for (const k of kinds) out[k] = stats(M.furnitureGeo(k, 1.2, .6));
const room = { x: 10, z: 20, w: 8, d: 6 }, item = { kind: 'desk_teacher', x: 25, y: 50, w: 15, d: 10, rot: 0 };
out.placed0 = stats(M.placeFurniture(item, room));
out.placed90 = stats(M.placeFurniture({ ...item, rot: 90 }, room));
out.layerCount = M.textureLayers.length;
console.log(JSON.stringify(out));
"""


TALL_NODE = r"""
const fs = require('fs');
const window = {};
Object.assign(globalThis, { interiorPartId: b => b.id, ROOM_TYPES: { classroom: { color: '#aabbcc' }, other: { color: '#cccccc' } },
  roomsFor: () => [{ id: 'r1', type: 'classroom', x: 0, y: 0, w: 50, d: 50 }, { id: 'r2', type: 'other', x: 50, y: 0, w: 50, d: 50 }] });
new Function('window', fs.readFileSync(process.argv[1], 'utf8'))(window);
const M = window.Map3D, FH = 3.6, site = { x: 0, y: 0, w: 100, d: 100 };
const range = (a, b) => Array.from({ length: b - a + 1 }, (_, i) => a + i);
const tower = { id: 'T', x: 30, y: 40, w: 40, d: 14, fs: range(1, 20), bf: 5 }, low = { id: 'L', x: 30, y: 40, w: 40, d: 14, fs: range(1, 10), bf: 3 };
const out = { H20: M.heightOf([tower]), H10: M.heightOf([low]), floors: {} };
for (const f of [...range(-5, -1), ...range(1, 20)]) {
  const g = M.floorGeo(tower, f, false), w = M.wallGeo(tower, f, 's', false), ys = [];
  for (const a of [g, w]) for (let i = 0; i < a.length; i += M.stride) { ys.push(a[i + 1]); if (![0, 1, 2].every(k => Number.isFinite(a[i + k]))) out.bad = f; }
  out.floors[f] = [Math.min(...ys), Math.max(...ys), M.floorY(f)];
}
const SUN = (v => { const l = Math.hypot(...v); return v.map(x => x / l); })([-.42, .78, .55]);
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const sub = (a, b) => a.map((x, i) => x - b[i]);
// 그림자: 건물 꼭대기·지하 바닥 모서리가 해 방향 깊이 [0, span]과 가로 반경 R 안에 들어오는가
const shadow = (H) => {
  const sh = M.shadowFor(site, H), ce = [50, 0, 50], res = { depth: [1e9, -1e9], lateral: 0, sh };
  for (const x of [30, 70]) for (const z of [40, 54]) for (const y of [-5 * FH, H]) {
    const d = sub([x, y, z], ce), s = dot(d, SUN), perp = Math.hypot(...d.map((v, i) => v - s * SUN[i]));
    const depth = sh.dist - s; res.depth = [Math.min(res.depth[0], depth), Math.max(res.depth[1], depth)]; res.lateral = Math.max(res.lateral, perp);
  }
  return res;
};
out.shadow20 = shadow(out.H20); out.shadow10 = shadow(out.H10); out.shadowFlat = M.shadowFor(site, 0);
// 시점: 건물 맨 위(옥상)와 맨 아래(지하5)가 세로 화각(tan .35) 안에 있는가
const eyeView = (H, asp) => {
  const v = { yaw: -.5, pitch: .55, ...M.viewFor(site, H, asp), tx: 50, tz: 50 }, c = Math.cos(v.pitch);
  const eye = [v.tx + v.dist * c * Math.sin(v.yaw), v.ty + v.dist * Math.sin(v.pitch), v.tz + v.dist * c * Math.cos(v.yaw)], tgt = [v.tx, v.ty, v.tz];
  const fw = sub(tgt, eye), fl = Math.hypot(...fw), f = fw.map(x => x / fl);
  const r0 = [f[2], 0, -f[0]], rl = Math.hypot(...r0), r = r0.map(x => x / rl), u = [r[1] * f[2] - r[2] * f[1], r[2] * f[0] - r[0] * f[2], r[0] * f[1] - r[1] * f[0]];
  const tan = [];
  for (const y of [-5 * FH, H]) { const d = sub([50, y, 50], eye); tan.push(Math.abs(dot(d, u) / dot(d, f))); }
  return { v, maxTan: Math.max(...tan), limit: Math.tan(.35), maxDist: M.maxDist() };
};
// 실제 투영: 탑 8개 모서리(지상 꼭대기·지하 바닥)의 화면 세로 위치(-1 아래 ~ 1 위)와 가로 위치
const ndcOf = (v, asp, pts) => {
  const c = Math.cos(v.pitch), eye = [v.tx + v.dist * c * Math.sin(v.yaw), v.ty + v.dist * Math.sin(v.pitch), v.tz + v.dist * c * Math.cos(v.yaw)];
  const fw = sub([v.tx, v.ty, v.tz], eye), fl = Math.hypot(...fw), f = fw.map(x => x / fl);
  const r0 = [f[2], 0, -f[0]], rl = Math.hypot(...r0), r = r0.map(x => x / rl), u = [r[1] * f[2] - r[2] * f[1], r[2] * f[0] - r[0] * f[2], r[0] * f[1] - r[1] * f[0]];
  const t = Math.tan(.35); let ymin = 9, ymax = -9, xmax = 0;
  for (const p of pts) { const d = sub(p, eye), z = dot(d, f), y = -dot(d, u) / z / t, x = dot(d, r) / z / t / asp; ymin = Math.min(ymin, y); ymax = Math.max(ymax, y); xmax = Math.max(xmax, Math.abs(x)); }
  return { ymin, ymax, xmax };
};
const corners = (b, H, below) => { const o = []; for (const x of [b.x, b.x + b.w]) for (const z of [b.y, b.y + b.d]) for (const y of [-below, H]) o.push([x, y, z]); return o; };
const fitOf = (b, H, below, asp, top) => { const v = { yaw: -.5, pitch: .55, ...M.viewFor(site, H, asp, top, below, Math.max(...corners(b, H, below).map(p => Math.hypot(p[0] - 50, p[2] - 50)))), tx: 50, tz: 50 }; return { v, ...ndcOf(v, asp, corners(b, H, below)) }; };
out.fit = {};
for (const [asp, top] of [[1.6, 0], [1.6, .08], [1.6, .15], [2.4, .08], [1.0, .2], [.7, .12]]) out.fit[asp + '/' + top] = { ...fitOf(tower, out.H20, 5 * FH, asp, top), top };
out.fitLow = { ...fitOf(low, out.H10, 3 * FH, 1.6, .08), old: M.viewFor(site, out.H10, 1.6) };
out.fitLowSame = M.viewFor(site, out.H10, 1.6, .08, 3 * FH, 30);
out.maxDist = M.maxDist();
out.clip = [M.clipFor(160, 40), M.clipFor(M.maxDist(), out.H20), M.clipFor(1800, out.H20)];
out.view20 = eyeView(out.H20, 1.6); out.view10 = eyeView(out.H10, 1.6); out.viewFlat = M.viewFor(site, out.H10, 1.6);
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 20층 입체 3D 시험을 건너뜁니다.')
class TallBuilding(unittest.TestCase):
    """서버 상한(지상 20층·지하 5층)까지 지은 건물도 입체 3D가 깨지지 않는다."""

    @classmethod
    def setUpClass(cls):
        env = 'globalThis.BLDGS=[];globalThis.CONNS=[];globalThis.SITE={x:0,y:0,w:100,d:100};'
        res = subprocess.run(['node', '-e', env + TALL_NODE, str(WEB / 'map3d.js')], capture_output=True, text=True, encoding='utf-8', timeout=60)
        if res.returncode:
            raise AssertionError(res.stderr)
        cls.out = json.loads(res.stdout)

    def test_height_follows_the_floor_count(self):
        self.assertAlmostEqual(self.out['H20'], 21 * 3.6, places=6)   # 20층 + 옥상 난간 = 75.6m
        self.assertAlmostEqual(self.out['H10'], 11 * 3.6, places=6)

    def test_every_floor_from_basement_5_to_floor_20_builds_finite_geometry_at_its_own_height(self):
        self.assertNotIn('bad', self.out)
        self.assertEqual(len(self.out['floors']), 25)
        for f, (lo, hi, y) in self.out['floors'].items():
            self.assertGreaterEqual(lo, y - .5, f)
            self.assertLessEqual(hi, y + 3.6, f)
        self.assertAlmostEqual(self.out['floors']['-5'][2], -18, places=6)
        self.assertAlmostEqual(self.out['floors']['20'][2], 19 * 3.6, places=6)

    def test_shadow_map_covers_a_20_floor_tower_and_keeps_the_old_range_for_low_buildings(self):
        for key in ('shadow20', 'shadow10'):
            s = self.out[key]
            self.assertGreater(s['depth'][0], 0, key)
            self.assertLess(s['depth'][1], s['sh']['span'], key)
            self.assertLess(s['lateral'], s['sh']['R'], key)
        flat = self.out['shadowFlat']
        self.assertEqual((flat['dist'], flat['span']), (150, 320))

    def test_camera_fits_the_tower_and_zoom_out_reaches_it(self):
        v20, v10 = self.out['view20'], self.out['view10']
        self.assertLess(v20['maxTan'], v20['limit'])
        self.assertLess(v10['maxTan'], v10['limit'])
        self.assertGreaterEqual(v20['v']['dist'], self.out['H20'] * 2.4)
        self.assertGreater(v20['v']['ty'], 0)
        self.assertEqual(self.out['viewFlat']['ty'], 0)               # 10층 이하는 예전 시점 그대로
        self.assertAlmostEqual(self.out['viewFlat']['dist'], 160, places=6)

    def test_default_view_keeps_the_whole_tower_below_the_toolbar_overlay(self):
        # 도구줄이 가린 위쪽 top 비율을 뺀 가시 영역 [-1, 1-2·top] 안에 꼭대기·바닥·좌우가 모두 들어온다.
        for key, r in self.out['fit'].items():
            self.assertLess(r['ymax'], 1 - 2 * r['top'], key)
            self.assertGreater(r['ymin'], -1, key)
            self.assertLess(r['xmax'], 1, key)
            self.assertLessEqual(r['v']['dist'], self.out['maxDist'] if 'maxDist' in self.out else 1800, key)

    def test_low_building_view_is_unchanged_even_with_the_toolbar_overlay(self):
        self.assertEqual(self.out['fitLowSame'], self.out['fitLow']['old'])
        self.assertEqual(self.out['fitLow']['old'], {'dist': 160, 'ty': 0})

    def test_far_plane_follows_zoom_out_and_site_size(self):
        near, far, widest = self.out['clip']
        self.assertEqual((near['n'], near['f']), (5, 2000))          # 가까이는 예전 값
        self.assertGreater(far['f'], 2000 - 1)
        self.assertGreater(widest['f'], 1800 + 2 * 141)               # 최대 확대 거리 + 부지 대각선
        self.assertLess(widest['f'] / widest['n'], 400)              # 깊이 정밀도: 앞뒤 비율이 예전(400) 이하


class Floors(unittest.TestCase):
    """app.js의 층 값 검사·확대 하한 보정(10층 이하는 0.5 그대로)."""

    @classmethod
    def setUpClass(cls):
        node = shutil.which('node')
        if not node:
            raise unittest.SkipTest('Node.js가 없습니다.')
        src = (WEB / 'app.js').read_text(encoding='utf-8')
        cls.src = src
        js = r'''
const src = require('fs').readFileSync(process.argv[1], 'utf8');
const pick = re => src.match(re)[0];
const code = pick(/const isFloorValue=[^\r\n]*/) + ';' + pick(/function minZoom\(\)\{[^\r\n]*\}/);
const mk = (top, below) => new Function('validFloor', 'BLDGS', 'CONNS', 'maxBasement', code + ';return {isFloorValue,minZoom}')(f => Number.isInteger(f) && (f === 0 || f === 99 || f >= -5 && f <= 20), [{ fs: Array.from({ length: top }, (_, i) => i + 1) }], [], () => below);
const out = { valid: {}, zoom: {} };
for (const v of ['0', '5', '-5', '20', '99', '-1', 5, -3, '01', '-0', '00', '-01', '1.5', '', ' 1', '100', '21', '-6']) out.valid[String(v)] = mk(4, 0).isFloorValue(v);
for (const [t, b] of [[4, 0], [10, 0], [10, 2], [10, 5], [9, 5], [11, 5], [20, 5], [20, 0]]) out.zoom[t + '/' + b] = mk(t, b).minZoom();
console.log(JSON.stringify(out));
'''
        res = subprocess.run([node, '-e', js, str(WEB / 'app.js')], capture_output=True, text=True, encoding='utf-8', timeout=60)
        if res.returncode:
            raise AssertionError(res.stderr)
        cls.out = json.loads(res.stdout)

    def test_floor_value_rejects_leading_zero_and_negative_zero(self):
        v = self.out['valid']
        for ok in ('0', '5', '-5', '20', '99', '-1'):
            self.assertTrue(v[ok], ok)
        for bad in ('01', '-0', '00', '-01', '1.5', '', ' 1', '100', '21', '-6'):
            self.assertFalse(v[bad], bad)

    def test_min_zoom_is_exactly_half_up_to_10_floors_with_basements(self):
        z = self.out['zoom']
        for k in ('4/0', '10/0', '10/2', '10/5', '9/5'):
            self.assertEqual(z[k], .5, k)
        self.assertLess(z['11/5'], .5)
        self.assertLess(z['20/5'], z['20/0'])
        self.assertAlmostEqual(z['20/5'], .5 * 10 / 22.5, places=9)

    def test_roof_pick_projects_back_at_each_buildings_own_roof_height(self):
        dm = (WEB / 'devices-map.js').read_text(encoding='utf-8')
        pick = dm[dm.index('function pickAt'):dm.index('// ----', dm.index('function pickAt'))]
        self.assertIn('f === ROOF', pick)
        self.assertIn("z(p.id, f, 2)", pick)          # 건물 ID를 넣은 옥상 높이

    def test_fit_default_view_keeps_headroom_only_for_towers(self):
        self.assertRegex(self.src, r'headroom=[^;]*>10\?70:0')


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 가구 모양 실행 시험을 건너뜁니다.')
class Shapes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kinds = sorted(load('devices_map3d_shapes', REPO / 'app/server/devices.py').FURNITURE)
        res = subprocess.run(['node', '-e', NODE, str(WEB / 'map3d.js'), json.dumps(cls.kinds)], capture_output=True, text=True, encoding='utf-8', timeout=60)
        if res.returncode:
            raise AssertionError(res.stderr)
        cls.out = json.loads(res.stdout)

    def test_every_kind_builds_a_sane_shape(self):
        n = self.out['layerCount']
        for k in self.kinds:
            s = self.out[k]
            self.assertTrue(s['finite'] and s['unit'] and s['n'] > 0, k)
            self.assertGreaterEqual(s['lo'][1], 0, k)
            self.assertLess(s['hi'][1], 3.2, k)          # 천장 아래
            self.assertLess(max(s['hi'][0], -s['lo'][0]), .6 + .25, k)
            self.assertLess(max(s['hi'][2], -s['lo'][2]), .3 + .25, k)
            for layer in s['layers']:
                self.assertTrue(layer == -1 or 0 <= layer < n or 100 <= layer < 100 + n, (k, layer))
        self.assertTrue(any(layer >= 0 for layer in self.out['desk_student']['layers']))   # 윗면에 위에서 본 그림
        self.assertTrue(any(layer >= 100 for layer in self.out['door_swing']['layers']))   # 바닥에 붙인 그림

    def test_placed_furniture_sits_where_the_room_plan_puts_it_and_turns(self):
        a, b = self.out['placed0'], self.out['placed90']
        # 실 서쪽 25%~40%, 북쪽 50%~60% → x 12~13.2, z 23~23.6 (가구 안쪽 그림 여백만큼 조금 작음)
        self.assertGreaterEqual(a['lo'][0], 12 - 1e-6)
        self.assertLessEqual(a['hi'][0], 13.2 + 1e-6)
        self.assertGreaterEqual(a['lo'][2], 23 - 1e-6)
        self.assertLessEqual(a['hi'][2], 23.6 + 1e-6)
        cx, cz = 12.6, 23.3
        for k, c in ((0, cx), (2, cz)):
            self.assertAlmostEqual((b['lo'][k] + b['hi'][k]) / 2 - c, ((a['lo'][2 - k] + a['hi'][2 - k]) / 2 - (cz if k == 0 else cx)) * (-1 if k == 0 else 1), places=3)
        self.assertAlmostEqual(b['hi'][0] - b['lo'][0], a['hi'][2] - a['lo'][2], places=3)
        self.assertAlmostEqual(b['hi'][2] - b['lo'][2], a['hi'][0] - a['lo'][0], places=3)


if __name__ == '__main__':
    unittest.main()
