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
        self.assertIn('window.CampusFurniture = { rooms: preview || furnRooms', DEVMAP)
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
Object.assign(globalThis, { ROOF: 99, interiorPartId: b => b.id, ROOM_TYPES: { classroom: { color: '#aabbcc' }, other: { color: '#cccccc' } },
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


VIEW_NODE = r"""
const fs = require('fs');
const window = {};
const app = fs.readFileSync(process.argv[2], 'utf8');
const attachedDoor = new Function(app.match(/^function attachedDoor\(r\)\{[\s\S]*?^\}/m)[0] + ';return attachedDoor;')();
const ROOMS = {
  'A:1': [{ id: 'c', type: 'classroom', x: 0, y: 0, w: 50, d: 67 }, { id: 'd', type: 'door', wall: 's', offset: 50, span: 10 }, { id: 'e', type: 'door', wall: 'w', offset: 50, span: 20 }],
  'A:99': [{ id: 'p', type: 'stairs', x: 0, y: 0, w: 20, d: 50 }, { id: 'q', type: 'other', x: 80, y: 0, w: 20, d: 50 }],
};
const range = (a, b) => Array.from({ length: b - a + 1 }, (_, i) => a + i);
const A = { id: 'A', x: 10, y: 20, w: 40, d: 12, fs: range(1, 20), bf: 5 };
Object.assign(globalThis, { ROOF: 99, attachedDoor, interiorPartId: b => b.id, roomsFor: (id, f) => ROOMS[id + ':' + f] || [],
  ROOM_TYPES: { door: { color: '#338acb' }, classroom: { color: '#FFF0B3' }, stairs: { color: '#D8CCFF' }, other: { color: '#cccccc' } },
  basementList: b => range(-b.bf, -1), belongsToBuilding: () => true, selectedBuilding: () => 'all', BLDGS: [A], CONNS: [] });
new Function('window', fs.readFileSync(process.argv[1], 'utf8'))(window);
const M = window.Map3D, S = M.stride, out = {};
const points = a => range(0, a.length / S - 1).map(i => ({ p: a.slice(i * S, i * S + 3), n: a.slice(i * S + 3, i * S + 6) }));
const sides = M.outline(A);
out.outline = sides.map(s => ({ side: s.side, n: s.n, len: Math.hypot(s.b[0] - s.a[0], s.b[1] - s.a[1]) }));
out.open = {};
for (const f of [1, 2, -1]) for (const s of sides) out.open[f + s.side] = M.openings(A, f, s);
// 벽이 실제로 뚫렸는지: 바깥면(z = 32)의 삼각형이 창·문 한가운데를 덮지 않는다.
const covered = (a, x, y) => { const p = points(a); for (let i = 0; i < p.length; i += 3) { const t = p.slice(i, i + 3); if (!t.every(v => Math.abs(v.p[2] - 32) < 1e-6 && v.n[2] > .9)) continue; const e = [0, 1, 2].map(k => { const u = t[k].p, v = t[(k + 1) % 3].p; return (v[0] - u[0]) * (y - u[1]) - (v[1] - u[1]) * (x - u[0]); }); if (e.every(c => c >= 0) || e.every(c => c <= 0)) return true; } return false; };
const south = M.wallGeo(A, 1, 's', false), w = out.open['1s'].find(o => !o.door), door = out.open['1s'].find(o => o.door);
out.holes = { window: covered(south, 10 + (w.u0 + w.u1) / 2 + .5, (w.y0 + w.y1) / 2), door: covered(south, 10 + (door.u0 + door.u1) / 2 + .5, 1.2), pier: covered(south, 10 + w.u0 / 2, 1.8), sill: covered(south, 10 + (w.u0 + w.u1) / 2 + .5, .5) };
// 비스듬한 선분도 같은 함수로 벽이 된다(곡선을 선분으로 근사하는 경우). 모든 점이 선분에서 안쪽 0.3m, 바깥 0.08m 안.
const slant = { side: 'x', a: [0, 0], b: [8, 6], n: [-.6, .8] };
out.slant = points(M.wallGeo(A, 2, slant, false)).reduce((r, { p }) => { const u = p[0] * .8 + p[2] * .6, v = p[0] * -.6 + p[2] * .8; return [Math.min(r[0], u), Math.max(r[1], u), Math.min(r[2], v), Math.max(r[3], v)]; }, [1e9, -1e9, 1e9, -1e9]);
const g = M.partGeo(A, false), roofY = 20 * 3.6 + .21;
const inRoom = (a, x0, x1, lo, hi) => points(a).some(({ p }) => p[0] >= x0 && p[0] <= x1 && p[1] >= lo - 1e-6 && p[1] <= hi + 1e-6);
out.attic = { floors: g.floors.length, rooms: [[10, 18], [42, 50]].map(([x0, x1]) => [inRoom(g.attic.base.a, x0, x1, roofY, roofY + .1), inRoom(g.attic.full.a, x0, x1, roofY + 2.6, roofY + 2.8), inRoom(g.attic.low.a, x0, x1, roofY + 1, roofY + 1.2)]) };
const top = a => Math.max(...points(a).map(v => v.p[1])), one = g.floors.find(f => f.f === 1);
out.partition = { full: top(one.full.a), low: top(one.low.a) };
out.hidden = sides.map(s => [s.side, M.wallHidden(s.n, -.5, true), M.wallHidden(s.n, -.5, false)]);
out.follow = [M.followFloor('all'), M.followFloor('3')];
M.setCut(false); out.follow.push(M.followFloor('3'), M.followFloor('all'), M.followFloor('-2'), M.followFloor('99'), M.followFloor('0'), M.followFloor('20'));
out.roof = { all: M.roofShown('all', 20, false), allCut: M.roofShown('all', 20, true), roofCut: M.roofShown('99', 20, true), floor3: M.roofShown('3', 20, false), top: M.roofShown('20', 20, true) };
window.CampusDeviceMap = { badgeGroups: () => [1, 4, 5, 12, 20, 99].map(f => ({ key: String(f), b: 'A', f, x: 20, y: 25 })) };
out.badges = {};
for (const f of ['all', '3', '5', '12', '20', '99']) { globalThis.floor = f; out.badges[f] = M.deviceGroups().map(x => x.f); }
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 외관·단면 시험을 건너뜁니다.')
class ExteriorAndSection(unittest.TestCase):
    """외관 기본, 한 층은 단면, 벽 선분과 실제 개구부, 옥상 실, 고층 장비 배지."""

    @classmethod
    def setUpClass(cls):
        res = subprocess.run(['node', '-e', VIEW_NODE, str(WEB / 'map3d.js'), str(WEB / 'app.js')], capture_output=True, text=True, encoding='utf-8', timeout=60)
        if res.returncode:
            raise AssertionError(res.stderr)
        cls.out = json.loads(res.stdout)

    def test_section_is_off_by_default_and_follows_the_chosen_floor(self):
        # 전체=외관, 한 층=단면, 직접 끈 것은 같은 층에서 유지, 지하는 단면, 옥상·실외는 외관
        self.assertEqual(self.out['follow'], [False, True, False, False, True, False, False, True])
        self.assertNotRegex((WEB / 'index.html').read_text(encoding='utf-8'), r'id="cut3d"[^>]*checked')

    def test_outline_is_four_segments_with_outward_normals(self):
        o = {s['side']: s for s in self.out['outline']}
        self.assertEqual({k: v['n'] for k, v in o.items()}, {'n': [0, -1], 's': [0, 1], 'e': [1, 0], 'w': [-1, 0]})
        self.assertEqual({k: v['len'] for k, v in o.items()}, {'n': 40, 's': 40, 'e': 12, 'w': 12})

    def test_only_camera_side_walls_are_hidden_in_section(self):
        self.assertEqual({s: (cut, whole) for s, cut, whole in self.out['hidden']},
                         {'s': (True, False), 'w': (True, False), 'n': (False, False), 'e': (False, False)})

    def test_doors_come_from_room_data_and_replace_windows(self):
        o = self.out['open']
        door = [x for x in o['1s'] if x.get('door')]
        self.assertEqual(len(door), 1)
        self.assertAlmostEqual(door[0]['u0'], 18, places=6)                 # 남쪽 40m의 가운데 10%
        self.assertAlmostEqual(door[0]['u1'], 22, places=6)
        self.assertEqual(len([x for x in o['1w'] if x.get('door')]), 1)
        self.assertFalse(any(x.get('door') for k in ('1n', '1e', '2s') for x in o[k]))
        for wall in o.values():
            for a, b in zip(wall, wall[1:]):
                self.assertLessEqual(a['u1'], b['u0'])                       # 개구부끼리 겹치지 않음
        self.assertGreater(len(o['2s']), len([x for x in o['1s'] if not x.get('door')]))
        self.assertEqual(o['-1s'], [])                                       # 지하에는 창이 없음

    def test_windows_and_doors_are_real_openings_in_the_wall(self):
        self.assertEqual(self.out['holes'], {'window': False, 'door': False, 'pier': True, 'sill': True})

    def test_wall_builder_accepts_a_segment_at_any_angle(self):
        u0, u1, v0, v1 = self.out['slant']
        self.assertAlmostEqual(u0, 0, places=6)
        self.assertAlmostEqual(u1, 10, places=6)
        self.assertGreaterEqual(v0, -.3 - 1e-6)
        self.assertLessEqual(v1, .08 + 1e-6)

    def test_partitions_are_lowered_for_section(self):
        self.assertAlmostEqual(self.out['partition']['full'], 2.9, delta=.3)
        self.assertAlmostEqual(self.out['partition']['low'], 1.1, places=6)

    def test_roof_rooms_are_built(self):
        self.assertEqual(self.out['attic'], {'floors': 25, 'rooms': [[True] * 3, [True] * 3]})
        r = self.out['roof']
        self.assertEqual(r['all'], {'slab': True, 'attic': True})
        self.assertEqual(r['roofCut'], {'slab': True, 'attic': True})
        self.assertEqual(r['allCut'], {'slab': False, 'attic': False})
        self.assertEqual(r['floor3'], {'slab': False, 'attic': False})
        self.assertEqual(r['top'], {'slab': False, 'attic': False})

    def test_device_badges_above_the_chosen_floor_are_hidden_up_to_floor_20(self):
        self.assertEqual(self.out['badges'], {'all': [1, 4, 5, 12, 20, 99], '3': [1], '5': [1, 4, 5], '12': [1, 4, 5, 12],
                                              '20': [1, 4, 5, 12, 20], '99': [1, 4, 5, 12, 20, 99]})


CAMERA_NODE = r"""
const fs = require('fs');
// 그리기 호출을 적어 두는 가짜 WebGL2: 상수는 이름 문자열, 함수는 상태만 흉내 낸다.
const state = { func: 'LESS', blend: false, alpha: 1, screen: false, vao: null }, draws = [];
const gl = new Proxy({}, { get: (_, k) => /^[A-Z0-9_]+$/.test(k) ? k : (...a) => {
  if (k === 'bindVertexArray') state.vao = a[0]; else if (k === 'bufferData') state.vao.data = a[1];
  else if (k === 'depthFunc') state.func = a[0]; else if (k === 'uniform1f') state.alpha = a[1];
  else if (k === 'bindFramebuffer') state.screen = a[1] === null;
  else if ((k === 'enable' || k === 'disable') && a[0] === 'BLEND') state.blend = k === 'enable';
  else if (k === 'drawArrays' && state.screen) draws.push({ func: state.func, blend: state.blend, alpha: state.alpha, data: Array.from(state.vao.data) });
  return k === 'getShaderParameter' ? true : {};
} });
const el = id => ({ id, checked: true, hidden: false, dataset: {}, clientWidth: 800, clientHeight: 600, classList: { add() {}, remove() {} }, parentElement: { classList: { add() {}, remove() {} } }, addEventListener() {}, getContext: () => id === 'gl3d' ? gl : { clearRect() {}, drawImage() {} } });
const els = {}, window = {};
const range = (a, b) => Array.from({ length: b - a + 1 }, (_, i) => a + i);
const A = { id: 'A', x: 30, y: 40, w: 40, d: 14, fs: range(1, 4) };
const CAMS = [{ id: 'roof', b: 'A', f: 99, x: 50, y: 47, angle: 90, number: 1 }, { id: 'in', b: 'A', f: 2, x: 45, y: 46, angle: 0, number: 2 }];
Object.assign(globalThis, { ROOF: 99, BLDGS: [A], CONNS: [], SITE: { x: 0, y: 0, w: 100, d: 100 }, FACILITIES: [], INTERIORS: {}, NAMES: {}, floor: 'all', devicePixelRatio: 1,
  document: { getElementById: id => els[id] || (els[id] = el(id)), createElement: el }, ResizeObserver: class { observe() {} }, requestAnimationFrame: () => 1, fetch: () => new Promise(() => {}),
  interiorPartId: b => b.id, roomsFor: () => [], basementList: () => [], belongsToBuilding: () => true, selectedBuilding: () => 'all', esc: s => String(s),
  filtered: () => CAMS.filter(c => floor === 'all' || c.f === Number(floor)) });
new Function('window', fs.readFileSync(process.argv[1], 'utf8'))(window);
const M = window.Map3D, S = M.stride;
const ys = a => range(0, a.length / S - 1).map(i => a[i * S + 1]);
const look = () => {
  const hidden = draws.filter(d => d.func === 'GREATER'), first = draws.indexOf(hidden[0]), [marker, cone] = hidden;
  const same = d => draws.filter(x => x.func === 'LESS' && x.data.length === d.data.length && x.data.every((v, i) => v === d.data[i])).map(x => [x.blend, x.alpha]);
  const out = { hidden: hidden.map(d => [d.blend, d.alpha, d.data.length / S]), sceneBefore: first, solidMarker: same(marker), solidCone: same(cone), coneY: [...new Set(ys(cone.data).map(y => Math.round(y * 1000) / 1000))].sort((a, b) => a - b) };
  draws.length = 0; return out;
};
const out = {};
const step = (name, change) => { change(); if (name === 'exterior') M.open(); else { M.sync(); frames(); } out[name] = look(); };
let tick; globalThis.requestAnimationFrame = f => { tick = f; return 1; };
const frames = () => tick();
step('exterior', () => {});
step('section', () => { floor = '2'; });
step('noCoverage', () => { floor = 'all'; els.coverage.checked = false; CAMS.push({ ...CAMS[1], id: 'x' }); });
draws.length = 0;
console.log(JSON.stringify(out));
"""

SMALL_NODE = r"""
const fs = require('fs');
const window = {};
const app = fs.readFileSync(process.argv[2], 'utf8');
const attachedDoor = new Function(app.match(/^function attachedDoor\(r\)\{[\s\S]*?^\}/m)[0] + ';return attachedDoor;')();
const A = { id: 'A', x: 10, y: 20, w: 20, d: 12, fs: [1] };
let rooms = [];
Object.assign(globalThis, { ROOF: 99, attachedDoor, interiorPartId: b => b.id, roomsFor: () => rooms, basementList: () => [], ROOM_TYPES: { door: { color: '#338acb' }, classroom: { color: '#FFF0B3' }, stairs: { color: '#D8CCFF' }, other: { color: '#cccccc' } } });
new Function('window', fs.readFileSync(process.argv[1], 'utf8'))(window);
const M = window.Map3D, S = M.stride;
const tris = a => Array.from({ length: a.length / S / 3 }, (_, t) => [0, 1, 2].map(k => ({ p: a.slice((t * 3 + k) * S, (t * 3 + k) * S + 3), n: a.slice((t * 3 + k) * S + 3, (t * 3 + k) * S + 6) })));
// 크기가 음수인 상자는 윗면의 법선이 아래를 향한다.
const inverted = a => { const t = tris(a), hi = Math.max(...t.flat().map(v => v.p[1])); return t.filter(v => v.every(q => Math.abs(q.p[1] - hi) < 1e-6) && v[0].n[1] < 0).length; };
const span = (a, y) => tris(a).flat().filter(v => Math.abs(v.p[1] - y) < 1e-6).reduce((r, { p }) => [Math.min(r[0], p[0]), Math.max(r[1], p[0]), Math.min(r[2], p[2]), Math.max(r[3], p[2])], [1e9, -1e9, 1e9, -1e9]);
const out = { small: {} };
for (const type of ['classroom', 'stairs']) for (const pct of [1, 1.3, 2.1]) for (const [edge, r] of Object.entries({ west: { x: 0, y: 30, w: pct, d: 30 }, east: { x: 100 - pct, y: 30, w: pct, d: 30 }, north: { x: 30, y: 0, w: 30, d: pct }, south: { x: 30, y: 100 - pct, w: 30, d: pct } })) {
  rooms = [{ id: 'r', type, ...r }];
  const a = M.floorGeo(A, 1, false);
  out.small[[type, pct, edge].join(' ')] = inverted(a);
}
rooms = [{ id: 'r', type: 'classroom', x: 0, y: 30, w: 2, d: 30 }];
out.narrow = span(M.partGeo(A, false).floors[0].full.a, 2.9);
out.doors = [];
for (const door of [{ x: 30, y: 80, w: 10, d: 4 }, { x: 3, y: 40, w: 4, d: 20 }, { x: 45, y: 0, w: 12, d: 30 }]) {
  rooms = [{ id: 'd', type: 'door', ...door }];
  const wall = attachedDoor(rooms[0]).wall, seg = M.outline(A).find(s => s.side === wall), o = M.openings(A, 1, seg).find(x => x.door);
  const at = u => [0, 1].map(i => seg.a[i] + (seg.b[i] - seg.a[i]) * u / Math.hypot(seg.b[0] - seg.a[0], seg.b[1] - seg.a[1]));
  out.doors.push({ wall, open: [at(o.u0), at(o.u1)], sill: span(M.partGeo(A, false).floors[0].base.a, .07), line: seg.a });
}
console.log(JSON.stringify(out));
"""


def run_node(script, *files):
    res = subprocess.run(['node', '-e', script, *map(str, files)], capture_output=True, text=True, encoding='utf-8', timeout=60)
    if res.returncode:
        raise AssertionError(res.stderr)
    return json.loads(res.stdout)


QUALITY_NODE = r"""
const fs = require('fs'), src = fs.readFileSync(process.argv[1], 'utf8'), out = {};
const A = { id: 'A', x: 10, y: 20, w: 20, d: 12, fs: [1, 2] };
Object.assign(globalThis, { ROOF: 99, interiorPartId: b => b.id, roomsFor: () => [], basementList: () => [], ROOM_TYPES: { door: { color: '#338acb' }, other: { color: '#cccccc' } } });
const start = store => { globalThis.localStorage = store; const window = {}; new Function('window', src)(window); return window.Map3D; };
const box = init => { const v = { ...init }; return { getItem: k => v[k] ?? null, setItem: (k, x) => { v[k] = x; }, v }; };
const KEY = 'campusview-map-quality', empty = box({});
let M = start(empty); out.first = M.getQuality(); M.setQuality('low'); out.auto = [M.getQuality(), empty.v[KEY] ?? null]; M.setQuality('low', true); out.saved = empty.v[KEY];
out.again = start(empty).getQuality(); out.broken = start(box({ [KEY]: 'x' })).getQuality(); out.blocked = start({ getItem() { throw Error('x'); }, setItem() { throw Error('x'); } }).setQuality('low', true);
// 재질 표시는 무늬 번호의 소수 부분이다. 저품질 셰이더가 쓰는 번호(반올림)와 '무늬 없음'(-0.5 이하)이 그대로여야 한다.
const S = M.stride, layers = a => Array.from({ length: a.length / S }, (_, i) => a[i * S + 11]), part = M.partGeo(A, false), wall = layers(part.floors[0].walls[0].geo.a), all = [...wall, ...layers(part.roof.a)];
const paint = M.textureLayers.findIndex(l => l[1] === 'wall_paint_tile'); out.rounded = [...new Set(all.map(v => v < -.5 ? -1 : Math.round(v)))].sort((a, b) => a - b); out.expected = [-1, paint].sort((a, b) => a - b);
out.materials = [...new Set(all.map(v => (v - Math.floor(v)) * 16))].sort(); out.edge = Math.max(...all.filter(v => v < 0));
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 화면 품질 시험을 건너뜁니다.')
class Quality(unittest.TestCase):
    """화면 품질(고품질·저품질)은 이 컴퓨터에만 기억하고, 저품질의 모습은 바뀌지 않는다."""

    @classmethod
    def setUpClass(cls):
        cls.out = run_node(QUALITY_NODE, WEB / 'map3d.js')

    def test_only_a_choice_made_by_the_user_is_remembered(self):
        self.assertEqual(self.out['first'], 'high')
        self.assertEqual(self.out['auto'], ['low', None])
        self.assertEqual((self.out['saved'], self.out['again']), ('low', 'low'))

    def test_broken_or_blocked_storage_does_not_stop_the_map(self):
        self.assertEqual((self.out['broken'], self.out['blocked']), ('high', 'low'))

    def test_material_marks_do_not_change_the_low_quality_texture(self):
        self.assertEqual(self.out['rounded'], self.out['expected'])
        self.assertLess(self.out['edge'], -.5)
        self.assertEqual(self.out['materials'], [0, 1, 2, 3])

    def test_setting_is_on_the_map_toolbar(self):
        index = (WEB / 'index.html').read_text(encoding='utf-8')
        bar = index[index.index('id="bar3d"'):index.index('id="stage3d"')]
        for needle in ('id="quality3d"', 'value="high"', 'value="low"'):
            self.assertIn(needle, bar)


LOOK_NODE = r"""
const fs = require('fs'), window = {}, out = {};
const A = { id: 'A', x: 20, y: 25, w: 60, d: 14, fs: [1, 2, 3] };
const rooms = { 1: [{ id: 's', type: 'stairs', x: 0, y: 0, w: 8, d: 50 }, { id: 'd', type: 'door', wall: 's', offset: 50, span: 8, x: 46, y: 99, w: 8, d: 1 }], 3: [{ id: 's', type: 'stairs', x: 0, y: 0, w: 8, d: 50 }] };
Object.assign(globalThis, { ROOF: 99, SITE: { x: 0, y: 0, w: 100, d: 100 }, BLDGS: [A], CONNS: [], FACILITIES: [], FACILITY_TYPES: {}, interiorPartId: b => b.id, basementList: () => [],
  roomsFor: (b, f) => rooms[f] || [], attachedDoor: r => r, ROOM_TYPES: { door: { color: '#338acb' }, stairs: { color: '#cccccc' }, other: { color: '#cccccc' } } });
new Function('window', fs.readFileSync(process.argv[1], 'utf8'))(window);
const M = window.Map3D, S = M.stride, top = a => { let m = -1e9; for (let i = 1; i < a.length; i += S) m = Math.max(m, a[i]); return m; };
const has = (a, hex) => { const c = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255); for (let i = 0; i < a.length; i += S) if (c.every((v, k) => Math.abs(a[i + 6 + k] - v) < 1e-6)) return true; return false; };
const reach = a => { let m = -1e9; for (let i = 2; i < a.length; i += S) m = Math.max(m, a[i]); return m; };
const south = () => M.partGeo(A, false).floors[0].walls.find(w => w.n[1] === 1).geo.a, roof = () => top(M.partGeo(A, false).roof.a);
out.canopy = reach(south()) - 39; out.tower = roof(); rooms[99] = [{ id: 'x', type: 'other', x: 40, y: 40, w: 10, d: 10 }]; out.ownRoof = roof(); delete rooms[99];
A.name = '체육관'; delete rooms[3]; out.gym = [has(M.partGeo(A, false).roof.a, '#9aa196')]; rooms[99] = [{ id: 'x', type: 'other', x: 40, y: 40, w: 10, d: 10 }]; out.gym.push(has(M.partGeo(A, false).roof.a, '#9aa196')); delete rooms[99]; A.name = '본관'; out.gym.push(has(M.partGeo(A, false).roof.a, '#9aa196'));
CONNS.push({ id: 'c', x: 40, y: 39, w: 20, d: 6, fs: [1] }); out.blocked = reach(south()) - 39; CONNS.length = 0;
const field = (name, w = 45, d = 38) => { FACILITIES.splice(0, 9, { id: 'f', type: 'field', name, x: 5, y: 55, w, d }); const g = M.groundGeo(false).a; return ['#96442f', '#e6cfa0', '#5f93a8'].map(c => has(g, c)); };
out.fields = { plain: field('운동장'), sand: field('흙 운동장'), court: field('농구장'), small: field('운동장', 12, 12) };
FACILITIES.splice(0, 9, { id: 'g', type: 'gate', name: '정문', x: 55, y: 90, w: 12, d: 6 }); const paved = () => { const g = M.groundGeo(false).a, c = [0xb9, 0xa6, 0x8a].map(v => v / 255); let m = 0; for (let i = 0; i < g.length; i += S) if (c.every((v, k) => Math.abs(g[i + 6 + k] - v) < 1e-6)) m = Math.max(m, g[i + 2]); return m; };
out.path = [paved()]; FACILITIES.push({ id: 'f', type: 'field', name: '운동장', x: 0, y: 45, w: 100, d: 40 }); out.path.push(paved()); FACILITIES.pop(); out.finite = [true, false].every(q => M.groundGeo(q).a.every(Number.isFinite)); out.same = M.groundGeo(true).a.length === M.groundGeo(true).a.length;
const badge = (x, n = 1) => ({ g: { parts: Array(n).fill({ n: 28 }) }, s: [x, 100] }), box = o => [o.s[0] - 28, o.s[1] - 25, o.s[0] + 28, o.s[1] + 1], over = (a, b) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];
const list = [badge(100), badge(110), badge(120)], camera = [88, 88, 112, 112]; M.placeBadges(list, [camera]); const b = [camera, ...list.map(box)]; out.overlap = b.some((p, i) => b.some((q, j) => i < j && over(p, q))); out.moved = Math.max(...list.map((o, i) => Math.hypot(o.s[0] - 100 - i * 10, o.s[1] - 100)));
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 학교 모습 시험을 건너뜁니다.')
class Look(unittest.TestCase):
    """현관 지붕·옥탑·운동장·배지: 저장된 자료만으로 그린다."""

    @classmethod
    def setUpClass(cls):
        cls.out = run_node(LOOK_NODE, WEB / 'map3d.js')

    def test_canopy_only_over_a_door_that_leads_outside(self):
        self.assertGreater(self.out['canopy'], 2.5)
        self.assertLess(self.out['blocked'], .5)

    def test_stair_tower_gives_way_to_roof_rooms(self):
        self.assertGreater(self.out['tower'], self.out['ownRoof'] + 1)

    def test_round_roof_only_for_a_gym_without_roof_rooms(self):
        self.assertEqual(self.out['gym'], [True, False, False])

    def test_field_surface_follows_its_name(self):
        self.assertEqual(self.out['fields'], {'plain': [True, False, False], 'sand': [True, True, False], 'court': [False, False, True], 'small': [False, False, False]})

    def test_grounds_are_drawn_the_same_every_time(self):
        self.assertTrue(self.out['finite'] and self.out['same'])

    def test_path_reaches_the_gate_unless_a_field_is_in_the_way(self):
        clear, crossed = self.out['path']
        self.assertGreater(clear, 90)
        self.assertLess(crossed, 45)

    def test_badges_step_aside_without_going_far(self):
        self.assertFalse(self.out['overlap'])
        self.assertLess(self.out['moved'], 90)


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 CCTV 그리기 시험을 건너뜁니다.')
class CamerasStayVisible(unittest.TestCase):
    """벽·지붕에 가려진 CCTV 마커와 범위도 흐리게 겹쳐 그린다."""

    @classmethod
    def setUpClass(cls):
        cls.out = run_node(CAMERA_NODE, WEB / 'map3d.js')

    def test_hidden_parts_are_drawn_faded_after_the_scene_in_exterior_and_section(self):
        for key in ('exterior', 'section'):
            d = self.out[key]
            (marker_blend, marker_a, marker_n), (cone_blend, cone_a, cone_n) = d['hidden']
            self.assertTrue(marker_blend and cone_blend, key)
            self.assertTrue(0 < cone_a < marker_a < 1, key)
            self.assertTrue(marker_n > 0 and cone_n > 0, key)
            self.assertGreater(d['sceneBefore'], 0, key)
            self.assertEqual(d['solidMarker'], [[False, 1]], key)         # 보이는 부분은 예전처럼
            self.assertEqual(d['solidCone'], [[True, .28]], key)

    def test_roof_cone_lies_above_the_roof_and_floor_filter_is_kept(self):
        self.assertEqual(len(self.out['exterior']['coneY']), 2)
        self.assertGreater(self.out['exterior']['coneY'][1], 4 * 3.6 + .21 + .05)   # 지붕 윗면·옥상 실 바닥 위
        self.assertEqual(self.out['section']['coneY'], [3.8])                        # 2층을 고르면 2층 것만

    def test_coverage_switch_still_turns_the_range_off(self):
        self.assertEqual(self.out['noCoverage']['hidden'][1][2], 0)
        self.assertGreater(self.out['noCoverage']['hidden'][0][2], 0)


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 좁은 실·옛 출입문 시험을 건너뜁니다.')
class NarrowRoomsAndOldDoors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run_node(SMALL_NODE, WEB / 'map3d.js', WEB / 'app.js')

    def test_rooms_thinner_than_the_wall_make_no_inside_out_shapes(self):
        self.assertEqual({k: v for k, v in self.out['small'].items() if v}, {})

    def test_narrow_edge_room_keeps_its_east_west_partitions_inside_the_wall(self):
        x0, x1, z0, z1 = self.out['narrow']
        self.assertGreaterEqual(x0, 10.28 - 1e-6)
        self.assertLessEqual(x1, 10.4 + .07 + 1e-6)
        self.assertAlmostEqual(z0, 20 + 12 * .3 - .07, places=6)

    def test_old_doors_put_the_sill_where_the_opening_is(self):
        self.assertEqual([d['wall'] for d in self.out['doors']], ['s', 'w', 'n'])
        for d in self.out['doors']:
            x0, x1, z0, z1 = d['sill']
            (ax, az), (bx, bz) = d['open']
            if d['wall'] in 'ns':
                self.assertAlmostEqual(x0, min(ax, bx), places=6)
                self.assertAlmostEqual(x1, max(ax, bx), places=6)
                self.assertLess(abs((z0 + z1) / 2 - d['line'][1]), .25)
            else:
                self.assertAlmostEqual(z0, min(az, bz), places=6)
                self.assertAlmostEqual(z1, max(az, bz), places=6)
                self.assertLess(abs((x0 + x1) / 2 - d['line'][0]), .25)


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
