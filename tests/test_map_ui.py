"""지도 UI 1단계: 첫 화면 입체 3D, 읽기 좋은 이름표, 입체 3D에서 층수·통로 편집.

app.js·map3d.js의 실제 코드를 Node.js에서 돌린다(Node.js가 없으면 건너뜀). 자료는 모두 가상 샘플(ㄱ자: 교실동 + 강당동, 별관)이다.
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

# app.js에서 구조 검증·적용·저장 흐름과 입체 3D 편집 부분을 그대로 가져오고, 화면(DOM)만 흉내 낸다.
EDIT_NODE = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8').replace(/\r/g, '');
const pick = (a, b) => { const i = src.indexOf(a), j = src.indexOf(b); if (i < 0 || j < 0) throw new Error('missing ' + a); return src.slice(i, j); };
const line = re => { const m = src.match(re); if (!m) throw new Error('missing ' + re); return m[0]; };
const block = name => line(new RegExp('^(async )?function ' + name + '\\([\\s\\S]*?\\n(?=(function|const|let|\\$|async|//))', 'm'));
const code = [
  pick('const DEFAULT_LIMITS', 'function floorFromText'),
  line(/^const DEFAULT_SITE=.*$/m), line(/^const FACILITY_TYPES=.*$/m), line(/^const DEFAULT_FACILITIES=.*$/m),
  line(/^function validSite\(.*$/m), line(/^function validFacilities\(.*$/m),
  line(/^const PART_ID_RE=.*$/m), line(/^const partIdOk=.*$/m), line(/^function validPart\(.*$/m), line(/^function validStructure\(.*$/m),
  line(/^function structure\(.*$/m), line(/^function setStructure\(.*$/m), line(/^function snapshot\(.*$/m), line(/^function restoreSnapshot\(.*$/m),
  line(/^function inferConnEnds.*$/m),
  pick('function deleteCorridorPreview', 'function deleteBuildingPreview'),
  pick('function transformCameras', 'function finishLayout'),
  pick('const OPPOSITE_SIDE', "$('solidPanel').onclick"),
  line(/^function leaveSolidEdit\(.*$/m), line(/^function setHtml\(.*$/m), line(/^function clampFloor\(.*$/m),
  'const bindReset = () => { ' + line(/\$\('reset'\)\.onclick=.*?(?=;\$\('plus'\))/) + ' };',
].join('\n');
const scenario = `
  const answers = { confirm: true };
  const elements = {}, $ = id => elements[id] ||= { textContent: '', innerHTML: '', value: '', checked: true, hidden: false, classList: { toggle() {} }, setAttribute() {} };
  const document = { querySelector: () => ({ classList: { toggle() {} } }) }, window = {};
  const confirm = () => answers.confirm, toast = () => {}, render = () => {}, draw = () => {}, requireEditor = () => true;
  let synced = 0, draft = null, saving = false, interiorSession = null, siteSession = null, angle = 0, zoom = 1, viewPan = {}, refits = 0, fits = 0;
  const syncLayoutFields = () => { synced++; }, fitDefaultView = () => { fits++; };
  const esc = s => String(s), layerList = () => [['all'], ['-1'], ['1'], ['2'], ['99'], ['0'], ['unknown']], syncBuildingNames = () => {}, setInteriors = v => { INTERIORS = JSON.parse(JSON.stringify(v)); };
  const clone = v => JSON.parse(JSON.stringify(v)), valid = () => true;
  let n = 0; const makeId = () => 'id' + (++n);
  const NAMES = { main: '교실동', hall: '강당동', annex: '별관' };
  const DEFAULT_STRUCTURE = { buildings: [] };
  let SITE = { x: 0, y: 0, w: 100, d: 100 }, FACILITIES = [], BLDGS = [], CONNS = [], INTERIORS = {}, floor = 'all', mode = 4, layoutIndex = 0, layoutSession = null;
  let cameras = [{ id: 'c1', number: 1, b: 'hall', f: -1, x: 63, y: 50, positionStatus: '사용자 확인' }];
`;
const setup = `
  setStructure({ buildings: [
      { id: 'main', x: 26, y: 28, w: 46, d: 13, fs: [1, 2, 3] },
      { id: 'hall', x: 58, y: 41, w: 14, d: 26, fs: [1, 2], bf: 1 },
      { id: 'annex', x: 26, y: 55, w: 18, d: 12, fs: [1, 2, 3] }], connections: [] });
  layoutSession = snapshot();
`;
const body = `
  const out = {}, b = id => BLDGS.find(x => x.id === id);
  const tryLink = (...a) => { try { return linkRect(...a); } catch (e) { return e.message; } };
  const A = { id: 'a', x: 10, y: 10, w: 20, d: 10 }, B = { id: 'b', x: 40, y: 14, w: 20, d: 20 };
  out.rect = {
    east: tryLink(A, 'e', B, 'w', 17), west: tryLink(B, 'w', A, 'e', 17), clamped: tryLink(A, 'e', B, 'w', 99),
    wrongSide: tryLink(A, 'e', B, 'e', 17), behind: tryLink(A, 'w', B, 'e', 17), same: tryLink(A, 'e', A, 'w', 17),
    touching: tryLink(A, 'e', { ...B, x: 30 }, 'w', 17), apart: tryLink(A, 'e', { ...B, y: 40 }, 'w', 17),
    narrow: tryLink(A, 'e', { ...B, y: 18 }, 'w', 19), south: tryLink(A, 's', { id: 'c', x: 15, y: 30, w: 30, d: 10 }, 'n'),
    blocked: tryLink(A, 'e', B, 'w', 17, [{ id: 'annex', x: 33, y: 10, w: 4, d: 20 }]),
  };
  // 층 +/−
  solidSelect('annex'); solidFloors('up', 1); out.up = b('annex').fs;
  solidFloors('down', 1); out.basement = [b('annex').bf, floor];
  solidUndoLast(); out.undo = [b('annex').bf, b('annex').fs.length, BLDGS[layoutIndex].id];
  solidFloors('up', -1); solidFloors('up', -1); solidFloors('up', -1); solidFloors('up', -1); out.lowest = b('annex').fs;
  solidSelect('hall'); answers.confirm = false; out.refused = [solidFloors('down', -1), b('hall').bf, cameras[0].f, solidUndo.length];
  answers.confirm = true; solidFloors('down', -1); out.accepted = [b('hall').bf, cameras[0].positionStatus, cameras[0].x];
  solidUndoLast(); out.restored = [b('hall').bf, cameras[0].positionStatus];
  // 통로: 두 벽을 골라 뒤에 붙이고, 삭제는 표시만
  restoreSnapshot(layoutSession); solidUndo = []; layoutIndex = 0;
  solidLink = {}; solidPick({ id: 'main', side: 's', x: 35, z: 41 }); solidPick({ id: 'hall', side: 'e', x: 72, z: 50 }); out.notFacing = [$('solidError').textContent, !!solidLink.to];
  solidPick({ id: 'annex', side: 'n', x: 37, z: 55 }); out.floorChoice = solidLink.floor;
  solidLinkFloor(1); solidLinkFloor(1); out.floorTop = solidLink.floor; solidLinkFloor(-1);
  solidAddLink(); out.first = JSON.parse(JSON.stringify(CONNS));
  solidLink = { from: { id: 'main', side: 's', x: 35, z: 41 }, to: { id: 'annex', side: 'n', x: 35, z: 55 }, floor: 2 };
  out.twice = [solidAddLink(), CONNS.length];
  solidLink = { from: { id: 'hall', side: 'w', x: 58, z: 60 }, to: { id: 'annex', side: 'e', x: 44, z: 60 }, floor: 2 };
  solidAddLink(); out.ids = CONNS.map(c => c.id); out.valid = validStructure(structure());
  solidDeleteLink(0); out.deleted = CONNS.map(c => [c.id, !!c.deleted]);
  solidUndoLast(); out.undeleted = CONNS.map(c => !!c.deleted);
  solidUndoLast(); out.unadded = CONNS.length;
  // 고른 뒤 층을 내려 함께 있는 층이 없어지면 선택을 푼다(2층에서 시작하는 필로티 건물)
  restoreSnapshot(layoutSession); solidUndo = []; BLDGS[2].fs = [2, 3]; $('solidError').textContent = '';
  solidSelect('main'); solidLink = {}; solidPick({ id: 'main', side: 's', x: 35, z: 41 }); solidPick({ id: 'annex', side: 'n', x: 35, z: 55 });
  out.pending = solidLink.floor; solidFloors('up', -1); solidFloors('up', -1); syncSolidUI();
  out.cleared = [JSON.stringify(solidLink), $('solidError').textContent, $('solidLinkGuide').innerHTML.includes('Infinity'), solidAddLink(), CONNS.length];
  // 없는 층을 보고 있으면 전체로
  out.clamp = [['-3', null, false], ['-1', null, false], ['4', null, false], ['4', {}, false], ['4', null, true]].map(([f, d, s]) => { floor = f; draft = d; saving = s; clampFloor(); return floor; });
  draft = null; saving = false;
  // 편집 화면이 실제로 바뀔 때만 정리: [지금 mode, 가려는 mode] → [남은 되돌리기, 고른 층, 입력칸을 덮어쓴 횟수]
  out.leave = [[4, 4], [2, 3], [3, 2], [2, 4], [4, 2], [4, 3]].map(([from, to]) => { mode = from; floor = '1'; solidUndo = [1]; synced = 0; leaveSolidEdit(to); return [solidUndo.length, floor, synced]; });
  // 「↺ 시점 초기화」는 구조 편집 중에도 입체 3D를 맞춘다
  window.Map3D = { refit: () => refits++, setEditing() {} }; bindReset();
  out.reset = [[4, true], [4, false], [3, false]].map(([m, editing]) => { mode = m; layoutSession = editing ? {} : null; refits = 0; fits = 0; $('reset').onclick(); return [refits, fits]; });
  // 같은 내용이면 DOM을 다시 쓰지 않는다
  let writes = 0; const el = { set innerHTML(v) { writes++; } }; setHtml(el, 'a'); setHtml(el, 'a'); setHtml(el, 'b'); out.writes = writes;
  return out;`;
console.log(JSON.stringify(new Function('ROOF', scenario + code + setup + body)(99)));
"""

VIEW_NODE = r"""
const fs = require('fs');
const window = {};
globalThis.SITE = { x: 0, y: 0, w: 100, d: 100 };
new Function('window', fs.readFileSync(process.argv[1], 'utf8'))(window);
const M = window.Map3D, out = {};
const corners = (b, h) => [b.x, b.x + b.w].flatMap(x => [b.y, b.y + b.d].flatMap(z => [[x, 0, z], [x, h, z]]));
const L = [{ x: 26, y: 28, w: 46, d: 13 }, { x: 58, y: 41, w: 14, d: 26 }];
const pts = L.flatMap(b => corners(b, 14.4));
const project = (v, asp, p) => {
  const c = Math.cos(v.pitch), e = [v.tx + v.dist * c * Math.sin(v.yaw), v.ty + v.dist * Math.sin(v.pitch), v.tz + v.dist * c * Math.cos(v.yaw)];
  const sub = (a, b) => a.map((x, i) => x - b[i]), dot = (a, b) => a.reduce((s, x, i) => s + x * b[i], 0), norm = a => a.map(x => x / Math.hypot(...a));
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const f = norm(sub([v.tx, v.ty, v.tz], e)), r = norm(cross(f, [0, 1, 0])), u = cross(r, f), d = sub(p, e), z = dot(d, f), t = Math.tan(.35);
  return [dot(d, r) / z / t / asp, dot(d, u) / z / t];
};
out.fit = [1.4, .5].map(asp => {
  const v = M.frameView(pts, asp), xy = pts.map(p => project(v, asp, p)), xs = xy.map(p => p[0]), ys = xy.map(p => p[1]);
  return { dist: v.dist, x: [Math.min(...xs), Math.max(...xs)], y: [Math.min(...ys), Math.max(...ys)], site: M.viewFor(SITE, 14.4, asp).dist };
});
// 클릭: 남쪽에서 북쪽을 바라보면 남쪽 벽, 위에서 내려다보며 지붕 가장자리를 누르면 가까운 벽
const box = { b: { id: 'a', x: 40, y: 40, w: 20, d: 10 }, lo: 0, hi: 10 }, south = { yaw: 0, pitch: .12, dist: 80, tx: 50, ty: 5, tz: 45 };
out.hit = { south: M.hitPart(south, 0, 0, 1.4, [box]).side, miss: M.hitPart(south, .99, .99, 1.4, [box]),
  west: M.hitPart({ ...south, yaw: -Math.PI / 2 }, 0, 0, 1.4, [box]).side };
const top = { yaw: 0, pitch: 1.45, dist: 80, tx: 58, ty: 10, tz: 45 };
out.hit.roof = M.hitPart(top, 0, 0, 1.4, [box]).side;
const nearer = { b: { id: 'front', x: 40, y: 60, w: 20, d: 4 }, lo: 0, hi: 10 };
out.hit.nearest = M.hitPart(south, 0, 0, 1.4, [box, nearer]).id;
// 이름표: 겹치면 숨기고, 실이 화면에서 넓으면 위아래로 비켜 세운다
const label = (name, x, y, room) => ({ name, x, y, w: 60, h: 20, room });
out.labels = M.placeLabels([label('a', 100, 100, 0), label('hidden', 110, 105, 30), label('moved', 110, 105, 200), label('far', 400, 100, 0)], []).map(l => [l.name, l.y]);
out.blocked = M.placeLabels([label('under', 100, 100, 200)], [[60, 60, 140, 140]]).length;
// 첫 화면: WebGL2가 되면 mode 4, 안 되면 그대로(알림 없음)
const start = kind => {
  const w = {}; let renders = 0, lost = 0;
  globalThis.mode = 3; globalThis.render = () => { renders++; };
  const gl = { getExtension: () => ({ loseContext: () => { lost++; } }) };
  // 'software'는 성능 경고를 거절하면 컨텍스트를 주지 않는 PC
  globalThis.document = { createElement: () => ({ getContext: (type, o) => kind === 'none' || kind === 'software' && o?.failIfMajorPerformanceCaveat ? null : gl }) };
  new Function('window', fs.readFileSync(process.argv[1], 'utf8'))(w);
  return [globalThis.mode, renders, lost];
};
out.start = { yes: start('gpu'), software: start('software'), no: start('none') };
// 고른 층·건물에서 보이는 대상
Object.assign(globalThis, { ROOF: 99, basementList: b => Array.from({ length: b.bf || 0 }, (_, i) => i - b.bf), belongsToBuilding: (id, s) => s === 'all' || id === s,
  BLDGS: [{ id: 'main', x: 26, y: 28, w: 46, d: 13, fs: [1, 2, 3] }, { id: 'hall', x: 58, y: 41, w: 14, d: 26, fs: [1, 2], bf: 1 }], CONNS: [] });
const range = () => { const p = M.focusPoints(); return [0, 1, 2].map(i => [Math.min(...p.map(v => v[i])), Math.max(...p.map(v => v[i]))].map(n => Math.round(n * 100) / 100)); };
out.focus = [['all', 'all'], ['-1', 'all'], ['1', 'all'], ['all', 'hall']].map(([f, b]) => { globalThis.floor = f; globalThis.selectedBuilding = () => b; return range(); });
console.log(JSON.stringify(out));
"""


def run_node(script, *files):
    res = subprocess.run(['node', '-e', script, *map(str, files)], capture_output=True, text=True, encoding='utf-8', timeout=60)
    if res.returncode:
        raise AssertionError(res.stderr)
    return json.loads(res.stdout)


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 입체 3D 편집 시험을 건너뜁니다.')
class SolidEditing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run_node(EDIT_NODE, WEB / 'app.js')

    def test_link_runs_straight_between_two_facing_walls(self):
        r = self.out['rect']
        self.assertEqual(r['east'], {'x': 30, 'w': 10, 'y': 15.5, 'd': 3})
        self.assertEqual(r['west'], r['east'])
        self.assertEqual(r['clamped'], {'x': 30, 'w': 10, 'y': 17, 'd': 3})     # 겹치는 구간(14~20) 안에 머문다
        self.assertEqual(r['narrow'], {'x': 30, 'w': 10, 'y': 18, 'd': 2})
        self.assertEqual(r['south'], {'y': 20, 'd': 10, 'x': 21, 'w': 3})

    def test_link_is_refused_with_a_reason(self):
        r = self.out['rect']
        for key, word in (('wrongSide', '마주 보지'), ('behind', '마주 보지'), ('same', '같은 건물'), ('touching', '붙어'),
                          ('apart', '겹치는 구간'), ('blocked', '별관 건물')):
            self.assertIn(word, r[key], key)
        self.assertEqual(self.out['notFacing'][1], False)
        self.assertIn('마주 보지', self.out['notFacing'][0])

    def test_floor_steps_and_undo(self):
        self.assertEqual(self.out['up'], [1, 2, 3, 4])
        self.assertEqual(self.out['basement'], [1, '-1'])                # 지하를 늘리면 그 층 단면을 보여 준다
        self.assertEqual(self.out['undo'], [0, 4, 'annex'])              # 되돌려도 고른 건물은 그대로
        self.assertEqual(self.out['lowest'], [1])                        # 지상 1층 아래로는 안 내려간다

    def test_removing_a_basement_asks_before_unplacing_its_cctv(self):
        self.assertEqual(self.out['refused'], [False, 1, -1, 4])         # 거절하면 그대로, 되돌리기 목록도 그대로
        self.assertEqual(self.out['accepted'], [0, '미배치', None])
        self.assertEqual(self.out['restored'], [1, '사용자 확인'])

    def test_new_link_is_appended_without_fill_and_stored_like_old_ones(self):
        first = self.out['first']
        self.assertEqual(len(first), 1)
        self.assertEqual(set(first[0]), {'id', 'from', 'to', 'x', 'y', 'w', 'd', 'fs'})    # fill·bf 없음: 건물과 구분
        self.assertEqual((first[0]['from'], first[0]['to'], first[0]['y'], first[0]['d'], first[0]['fs']), ('main', 'annex', 41, 14, [2]))
        self.assertEqual(self.out['floorChoice'], 2)
        self.assertEqual(self.out['floorTop'], 3)
        self.assertEqual(self.out['twice'], [False, 1])
        self.assertTrue(self.out['valid'])

    def test_deleting_a_link_keeps_its_place_in_the_list(self):
        a, b = self.out['ids']
        self.assertEqual(self.out['deleted'], [[a, True], [b, False]])   # 'conn-<번호>' 실내 자료가 밀리지 않는다
        self.assertEqual(self.out['undeleted'], [False, False])
        self.assertEqual(self.out['unadded'], 1)


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 검토 반영 시험을 건너뜁니다.')
class ReviewFixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run_node(EDIT_NODE, WEB / 'app.js')

    def test_losing_the_common_floor_clears_the_picked_walls(self):
        self.assertEqual(self.out['pending'], 2)
        picked, message, infinity, added, links = self.out['cleared']
        self.assertEqual((picked, infinity, added, links), ('{}', False, False, 0))
        self.assertIn('함께 있는 층이 없어', message)

    def test_a_floor_that_no_longer_exists_falls_back_to_all(self):
        self.assertEqual(self.out['clamp'], ['all', '-1', 'all', '4', '4'])     # 위치 지정·저장 중에는 건드리지 않는다
        app = (WEB / 'app.js').read_text(encoding='utf-8')
        self.assertIn('function render(){clampFloor();', app)

    def test_only_leaving_the_3d_panel_drops_undo_and_typed_values_are_never_overwritten(self):
        self.assertEqual(self.out['leave'], [[1, '1', 0], [1, '1', 0], [1, '1', 0], [1, '1', 0], [0, 'all', 0], [0, 'all', 0]])

    def test_view_reset_works_during_3d_editing(self):
        self.assertEqual(self.out['reset'], [[1, 0], [1, 1], [0, 1]])

    def test_unchanged_panel_content_is_not_rewritten(self):
        self.assertEqual(self.out['writes'], 2)


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 시점·이름표 시험을 건너뜁니다.')
class FirstViewAndLabels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run_node(VIEW_NODE, WEB / 'map3d.js')

    def test_first_view_fills_the_canvas_with_the_buildings(self):
        for r in self.out['fit']:
            self.assertLessEqual(max(-r['x'][0], r['x'][1]), .91)
            self.assertLessEqual(max(-r['y'][0], r['y'][1]), .85)
            self.assertGreater(max(r['x'][1] - r['x'][0], (r['y'][1] - r['y'][0]) * .9 / .84), 1.7)   # 가로·세로 중 하나는 거의 가득
            self.assertLess(r['dist'], r['site'] * .9)                     # 부지 전체를 담던 거리보다 가깝다

    def test_clicking_finds_the_building_and_wall(self):
        self.assertEqual(self.out['hit'], {'south': 's', 'miss': None, 'west': 'w', 'roof': 'e', 'nearest': 'front'})

    def test_overlapping_room_names_are_hidden_or_moved_aside(self):
        self.assertEqual(self.out['labels'], [['a', 100], ['moved', 127], ['far', 100]])
        self.assertEqual(self.out['blocked'], 0)

    def test_the_map_starts_in_solid_3d_only_where_webgl2_is_fast_and_releases_the_probe(self):
        self.assertEqual(self.out['start'], {'yes': [4, 1, 1], 'software': [3, 0, 0], 'no': [3, 0, 0]})

    def test_the_view_frames_what_the_floor_and_building_choice_shows(self):
        everything, basement, first, hall = self.out['focus']
        self.assertEqual(everything[0], [26, 72])
        self.assertEqual((basement[0], basement[2]), ([58, 72], [41, 67]))      # 지하는 그 층이 있는 강당동만
        self.assertEqual(basement[1], [-3.95, 0])                             # 지하 한 층만, 지표면까지
        self.assertEqual(first[1], [0, 7.2])                                     # 고른 층 위는 담지 않는다
        self.assertEqual(hall[0], [58, 72])


class Page(unittest.TestCase):
    def test_edit_panel_sits_right_above_the_3d_canvas_and_versions_were_raised(self):
        index = (WEB / 'index.html').read_text(encoding='utf-8')
        self.assertLess(index.index('id="solidPanel"'), index.index('id="stage3d"'))
        for needle in ('style.css?v=28', 'app.js?v=51', 'devices-map.js?v=17', 'map3d.js?v=19', 'place.js?v=4'):
            self.assertIn(needle, index)

    def test_recall_lives_in_the_add_window_and_stays_usable_there(self):
        """「CCTV 등록」 창이 열려 있으면 editBusy()가 참이므로, 창 안의 번호로 놓기는 editBusy()로 막으면 안 된다."""
        index = (WEB / 'index.html').read_text(encoding='utf-8')
        window = index[index.index('<dialog id="editor">'):]
        self.assertLess(window.index('id="cameraRecall"'), window.index('</dialog>'))
        self.assertEqual(window.count('form="cameraRecallForm"'), 4)
        app = (WEB / 'app.js').read_text(encoding='utf-8')
        body = app[app.index('function recallCamera()'):app.index("$('recallNumber').oninput")]
        self.assertNotIn('editBusy()', body)
        line = next(x for x in app.splitlines() if "'recallNumber','recallBuilding'" in x)
        self.assertNotIn('editBusy()', line)

    def test_editors_dock_beside_the_map(self):
        """입력 칸이 지도를 밀어 내리지 않게 네 편집 칸 모두 지도 바로 앞의 .edit-dock이어야 한다."""
        index = (WEB / 'index.html').read_text(encoding='utf-8')
        for name in ('sitePanel', 'layoutPanel', 'interiorPanel', 'solidPanel'):
            self.assertIn(f'<section id="{name}" class="edit-dock" hidden', index)
        css = (WEB / 'ui.css').read_text(encoding='utf-8')
        self.assertIn('.viewer>.edit-dock:not([hidden])~.canvas-wrap{grid-column:2', css)

    def test_everything_above_the_map_shares_one_bar(self):
        """보는 방식·층·보기 단추는 한 줄, 편집 단추는 관리자 전용 상자, 「끌어서 배치」도 그 안에."""
        index = (WEB / 'index.html').read_text(encoding='utf-8')
        bar = index[index.index('class="viewer-bar"'):index.index('id="sitePanel"')]
        for needle in ('id="floorLayers"', 'id="reset"', 'id="bar3d"', 'id="explode3d"', 'class="edit-tools" data-admin-only'):
            self.assertIn(needle, bar)
        tools = bar[bar.index('class="edit-tools"'):]
        for needle in ('id="add"', 'id="editSite"', 'id="editInterior"', 'id="editLayout"', 'id="undo"'):
            self.assertIn(needle, tools)
        self.assertIn("querySelector('.edit-tools').prepend(start)", (WEB / 'place.js').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
