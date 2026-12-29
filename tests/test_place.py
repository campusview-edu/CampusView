"""기물 놓기: 부채꼴 손잡이의 값 범위, 위치 해제 때 대장 보존, 권한, 중복 생성 없음. 가상의 샘플 학교만 쓴다."""
import http.client
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_staff import Base, REPO  # noqa: E402

WEB = REPO / 'app' / 'web'
ROOM = 'main|1|room-1'

# app.js에서 손잡이 계산만 떼어 그대로 돌린다.
AIM_NODE = r"""
const fs = require('fs'), vm = require('vm');
const app = fs.readFileSync(process.argv[1], 'utf8').replace(/\r/g, '');
const a = app.indexOf('const AIM_HANDLES'), b = app.indexOf('function draw(){');
vm.runInThisContext(app.slice(a, b));
const at = { x: 0, y: 0 }, from = { angle: 350, fov: 70, range: 6 };
const point = (deg, r) => ({ x: r * Math.sin(deg * Math.PI / 180), y: -r * Math.cos(deg * Math.PI / 180) });
const drag = (h, d0, r0, d1, r1) => aimDrag(h, from, at, point(d0, r0), point(d1, r1));
const gap = s => { const p = Object.values(s); let m = 1e9; for (let i = 0; i < p.length; i++) for (let j = i + 1; j < p.length; j++) m = Math.min(m, Math.hypot(p[i][0] - p[j][0], p[i][1] - p[j][1])); return m; };
console.log(JSON.stringify({
  still: [drag('dir', 40, 5, 40, 5), drag('fovr', 40, 5, 40, 5), drag('range', 40, 9, 40, 9)],
  wrap: drag('dir', 350, 5, 20, 5),
  wide: [drag('fovr', 25, 5, 35, 5), drag('fovl', 315, 5, 305, 5)],
  fov: [drag('fovr', 0, 5, 170, 5), drag('fovr', 0, 5, -170, 5)],
  range: [drag('range', 0, 6, 0, 60), drag('range', 0, 6, 0, .05), drag('range', 0, 6, 0, 8.3)],
  near: drag('dir', 0, 5, 0, .05),
  // 거리가 아주 짧고 시야각이 가장 좁아도 네 손잡이가 겹치지 않는다.
  gaps: [gap(aimSpots([100, 100], [100, 98], [99.9, 98], [100.1, 98])), gap(aimSpots([0, 0], [0, 0], [0, 0], [0, 0])), gap(aimSpots([0, 0], [300, 0], [212, -212], [212, 212]))],
}));
"""

# devices-map.js를 그대로 돌리고 화면과 서버는 흉내 낸다: 새 기기 등록과 가구 저장.
STORE_NODE = r"""
const fs = require('fs'), vm = require('vm');
const stub = () => { const own = {}; return new Proxy(function () {}, { get: (t, k) => k === 'then' ? undefined : k === Symbol.toPrimitive ? () => '' : k in own ? own[k] : (own[k] = stub()), set: (t, k, v) => (own[k] = v, true), apply: () => stub(), construct: () => stub() }); };
const elements = {}, el = id => elements[id] ||= stub(), posts = [];
const document = stub(); document.getElementById = el; document.querySelector = () => stub(); document.body.classList = { contains: () => false, add() {}, remove() {} };
const item = (id, x) => ({ id, kind: 'desk_student', x, y: 1, w: 9, d: 9, rot: 0 });
const server = { furniture: { 'main|1|a': [item('mine', 1), item('gone', 2)], 'main|1|b': [] }, assets: [{ id: 'aaaaaaaaaaaaaaaa', kind: '데스크톱', name: '가상 PC', mgmtNo: 'S-001 ' }], printers: [{ id: 'bbbbbbbbbbbbbbbb', name: '가상 프린터', ip: '10.0.0.9' }] };
const reply = body => Promise.resolve({ ok: true, json: () => Promise.resolve(JSON.parse(JSON.stringify(body))) });
const fetch = (url, init) => {
  const body = init.body && JSON.parse(init.body);
  if (url.endsWith('/furniture')) { if (body) { posts.push([body.room, body.items.map(i => i.id)]); server.furniture[body.room] = body.items; } return reply({ rooms: server.furniture, camerasHidden: false, kinds: {} }); }
  if (url.endsWith('/assets')) { if (body) { posts.push(['asset', body.unique]); server.assets.push({ ...body, id: 'cccccccccccccccc' }); } return reply({ id: 'cccccccccccccccc', assets: server.assets, kinds: [], statuses: [] }); }
  if (url.endsWith('/printers')) { if (body) posts.push(['printer']); return reply({ printers: server.printers, statuses: [] }); }
  return reply({ rooms: {} });
};
const context = { document, fetch, console, setTimeout, clearTimeout, confirm: () => true, alert() {}, crypto: require('crypto').webcrypto, MutationObserver: class { observe() {} }, floorOptionsHtml: () => '', floorName: f => f + '', floorFromText: () => null, isFloorValue: () => false, interiorPart: () => null, interiorPartId: p => p.id, roomsFor: () => [],
  authState: { authenticated: true, csrfToken: 't' }, draft: null, layoutSession: null, interiorSession: null, siteSession: null, BLDGS: [], CONNS: [], NAMES: {}, floor: 'all', mode: 3 };
context.window = context; context.addEventListener = () => {}; context.draw = () => {};
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
(async () => {
  const D = context.CampusDeviceMap, out = {};
  await D.reload();
  out.twin = [await D.register('asset', { kind: '데스크톱', name: '다시', mgmtNo: 's-001' }), await D.register('printer', { name: '다시', ip: '10.0.0.9' })];
  out.twinPosts = posts.length;
  out.fresh = await D.register('asset', { kind: '데스크톱', name: '새 PC', mgmtNo: 'S-002' });
  out.freshPost = posts.pop();
  // 화면을 연 뒤에 다른 사람이 같은 실에 가구를 더 놓았다.
  server.furniture['main|1|a'].push(item('theirs', 3));
  const done = [];
  await D.saveFurniture([['main|1|a', { put: [], drop: ['mine', 'gone'] }], ['main|1|b', { put: [item('mine', 50)], drop: [] }]], (room, step) => done.push([room, step]));
  out.posts = posts; out.done = done;
  console.log(JSON.stringify(out));
})();
"""


# place.js를 통째로 돌린다. 화면·3D·서버는 흉내 내고, 실제 단추·목록·지도 누르기 처리기를 부른다.
FLOW_NODE = r"""
const fs = require('fs'), vm = require('vm');
const code = fs.readFileSync(process.argv[1], 'utf8');
const copy = v => v === undefined ? v : JSON.parse(JSON.stringify(v));
const node = () => { const n = { dataset: {}, style: {}, children: [], on: {}, value: '', checked: false, hidden: false, inert: false, textContent: '', innerHTML: '', classes: new Set() };
  n.classList = { add: (...c) => c.forEach(x => n.classes.add(x)), remove: (...c) => c.forEach(x => n.classes.delete(x)), toggle: (c, v) => (v ? n.classes.add(c) : n.classes.delete(c)), contains: c => n.classes.has(c) };
  n.addEventListener = (t, f) => { (n.on[t] ||= []).push(f); }; n.parentElement = { hidden: false };
  for (const k of ['setAttribute', 'append', 'prepend', 'after', 'remove', 'click', 'scrollIntoView']) n[k] = () => {};
  n.querySelector = () => null; n.querySelectorAll = () => []; n.contains = () => false; n.getBoundingClientRect = () => ({ left: 0, top: 0, width: 100, height: 100 }); return n; };
async function world(o = {}) {
  const els = {}, el = id => els[id] ||= node(), made = [], doc = {}, viewer = node(), tools = node(), log = { reload: 0, commits: [], spots: [], toasts: [] };
  let hook = null, hit = null;
  const g = { console, setTimeout, clearTimeout, el, esc: s => s, log };
  g.document = { getElementById: el, createElement: () => { const n = node(); made.push(n); return n; }, querySelector: s => s === '.viewer' ? viewer : s === '.edit-tools' ? tools : null, querySelectorAll: () => [], addEventListener: (t, f) => { (doc[t] ||= []).push(f); }, removeEventListener: (t, f) => { doc[t] = (doc[t] || []).filter(x => x !== f); }, body: node(), elementFromPoint: () => el('stage3d') };
  el('stage3d').contains = () => true;
  const cam = (id, n, more) => ({ id, number: n, name: `CCTV ${n}`, b: 'main', f: 1, x: 10, y: 10, mount: 'ceiling', angle: 0, fov: 70, range: 6, positionStatus: '사용자 확인', note: '', ...more });
  Object.assign(g, { cameras: o.cameras || [cam('c1', 1), cam('c2', 2)], camerasHidden: false, pendingSave: null, connectionMessage: '', history: [1], authState: { authenticated: true }, floor: '1', ROOF: 99, NAMES: {}, BLDGS: [], CONNS: [], server: { note: '' },
    floorName: f => f + '층', belongsToBuilding: () => true, selectedBuilding: () => 'all', editBusy: () => false, requireEditor: () => true, setHtml: (e, h) => { e.innerHTML = h; }, render() {}, syncAccessUI() {}, confirm: () => true, cameraColor: () => '#000', makeId: () => 'new-' + Math.random().toString(36).slice(2),
    toast: t => log.toasts.push(t), clone: copy, snapshot: () => ({ cameras: copy(g.cameras), structure: {}, interiors: {} }), restoreSnapshot: v => { g.cameras = copy(v.cameras); }, acceptServerState: s => { g.cameras = copy(s.cameras); } });
  g.commit = async (next, message) => {
    const mode = (o.modes || []).shift() || 'ok'; log.commits.push({ mode, next: copy(next) });
    if (mode === 'throw') throw Error('잘못된 기록 형식');
    if (mode === 'false') return false;
    g.pendingSave = { state: { cameras: copy(next) } };
    await null; log.during = { active: g.CampusPlace.active, inert: made.find(n => n.id === 'placePanel').inert };
    if (mode !== 'ok') { g.pendingSave.error = '실패 ' + mode; g.pendingSave.status = { 401: 401, 409: 409, 400: 400 }[mode]; return false; }
    g.pendingSave = null; g.cameras = copy(next); return true;
  };
  const items = copy(o.items || []), furniture = copy(o.furniture || {}), rect = { x: 0, y: 0, w: 100, d: 100 };
  g.CampusDeviceMap = { items: () => items, reload: async () => { log.reload++; }, furniture: () => ({ rooms: furniture, kinds: { desk: { name: '책상', w: 1, d: 1 } } }), waitingPcs: async () => 0, preview() {}, badgeOf: () => 'dev_pc', iconOf: () => '', where: d => d.room || '',
    hitTest: () => o.at || { b: 'main' }, roomAt: () => ({ key: 'main|1|full', name: '가득 찬 실', b: 'main', f: 1, rect }), roomInfo: key => ({ key, b: 'main', f: 1, name: key, rect }),
    saveSpots: async (moved, done) => { log.spots.push(copy(moved)); for (const [k] of moved) done(k); }, saveFurniture: async () => {} };
  g.Map3D = { active: false, setPlacing: h => { hook = h; }, refit() {}, redraw() {}, getExplode: () => false, placeHit: () => hit, toScreen: () => null, devPoint: () => null, camPoint: () => null, visibleCameras: () => [] };
  el('view3d').click = () => { setTimeout(() => { g.Map3D.active = true; }, 10); };
  g.CampusAPI = { state: async () => ({ cameras: o.latest, camerasHidden: false }) };
  g.window = g; g.innerHeight = 768; g.addEventListener = () => {};
  vm.createContext(g); vm.runInContext(code, g);
  const panel = made.find(n => n.id === 'placePanel'), pins = made.find(n => n.id === 'pins3d'), start = made.find(n => n.id === 'placeStart');
  const press = data => panel.on.click.forEach(f => f({ target: { closest: () => ({ dataset: data }) } }));
  const tap = h => { hit = h; return hook.tap(1, 1); };
  const drag = (id, h) => { hit = h; pins.on.pointerdown.forEach(f => f({ button: 0, pointerId: 1, clientX: 0, clientY: 0, preventDefault() {}, target: { closest: s => s === '[data-pl-pin]' ? { dataset: { plPin: id } } : null } })); for (const t of ['pointermove', 'pointerup']) [...(doc[t] || [])].forEach(f => f({ pointerId: 1, clientX: 20, clientY: 20 })); };
  const open = async () => { start.onclick(); await new Promise(r => setTimeout(r, 450)); };
  return { g, el, log, press, tap, drag, open, start, panel, save: () => el('plSave').onclick(), status: () => el('plStatus').textContent };
}
const outside = { x: -100.3, z: 200.3, f: 0, mount: 'wall', angle: 0 }, spot = { x: 30, z: 40, f: 1, mount: 'ceiling', angle: null };
(async () => {
  const out = {};
  { const w = await world(); w.start.onclick(); w.start.onclick(); await new Promise(r => setTimeout(r, 450)); out.twice = [w.log.reload, w.start.classes.has('primary'), w.el('add').classes.has('primary')]; }
  { // 부지 밖으로 밀린 좌표, 그리고 저장이 어떻게 실패하든 편집이 남는다
    const w = await world({ modes: ['throw', 'false', '401', '400', 'offline'] }); await w.open(); w.press({ pl: 'c1' }); w.tap(outside);
    out.fails = [];
    for (let i = 0; i < 5; i++) { await w.save(); out.fails.push([w.g.CampusPlace.active, w.g.cameras[0].x, w.g.cameras[0].y, w.g.pendingSave, w.panel.inert, w.el('plSave').disabled, /다시/.test(w.status())]); }
    out.during = w.log.during; await w.save(); out.done = [w.g.CampusPlace.active, w.g.cameras[0].x, w.g.cameras[0].y, w.log.commits.length]; }
  { // 다른 창이 먼저 저장: 그쪽 변경은 남기고 내 것만 다시 얹어 저장한다
    const base = (await world()).g.cameras, latest = copy(base); latest[0].note = '다른 창의 메모'; latest[1].x = 77;
    const w = await world({ modes: ['409'], latest }); await w.open(); w.press({ pl: 'c1' }); w.tap(spot); await w.save();
    out.conflict = [w.g.CampusPlace.active, w.g.pendingSave, w.g.history.length, w.g.cameras.map(c => [c.x, c.note])];
    await w.save(); out.resaved = [w.g.CampusPlace.active, w.log.commits[1].next.map(c => [c.x, c.note])]; }
  { // 실 구획이 없는 자리에 놓은 기기의 운영장소
    const item = { type: 'asset', id: 'a', kind: '데스크톱', name: 'PC', room: '가상 교무실', b: 'main', f: 1, x: 1, y: 1 };
    out.rooms = [];
    for (const at of [{ b: 'custom-' + 'a'.repeat(32) }, { b: 'main', room: '가상 과학실', roomId: 'r9' }]) { const w = await world({ items: [item], at }); await w.open(); w.press({ plTab: 'pc' }); w.press({ pl: 'asset|a' }); w.tap(spot); await w.save(); out.rooms.push(w.log.spots[0][0][1]); } }
  { // 가득 찬 실(300개)로 다른 실의 가구를 끌어 옮길 수 없다
    const item = id => ({ id, kind: 'desk', x: 1, y: 1, w: 1, d: 1, rot: 0 });
    const w = await world({ furniture: { 'main|1|full': Array.from({ length: 300 }, (_, i) => item('f' + i)), 'main|1|other': [item('mine')] } }); await w.open(); w.press({ plTab: 'furn' });
    w.drag('main|1|other~mine', spot); out.full = [w.el('plSave').disabled, /300개/.test(w.status())]; }
  console.log(JSON.stringify(out)); process.exit(0);
})();
"""


def node(script, path):
    done = subprocess.run(['node', '-e', script, str(path)], capture_output=True, text=True, encoding='utf-8', timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 건너뜁니다.')
class Handles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = node(AIM_NODE, WEB / 'app.js')

    def test_grabbing_without_moving_changes_nothing(self):
        self.assertEqual(self.out['still'], [{'angle': 350}, {'fov': 70}, {'range': 6}])

    def test_values_stay_inside_the_saved_ranges(self):
        self.assertEqual(self.out['wrap'], {'angle': 20})
        self.assertEqual(self.out['wide'], [{'fov': 90}, {'fov': 90}])
        self.assertEqual(self.out['fov'], [{'fov': 170}, {'fov': 10}])
        self.assertEqual(self.out['range'], [{'range': 25}, {'range': 1}, {'range': 8.5}])
        self.assertIsNone(self.out['near'])

    def test_handles_do_not_sit_on_each_other(self):
        for gap in self.out['gaps']:
            self.assertGreaterEqual(gap, 38)


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 건너뜁니다.')
class Stores(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = node(STORE_NODE, WEB / 'devices-map.js')

    def test_a_device_already_in_the_ledger_is_picked_not_made_twice(self):
        self.assertEqual(self.out['twin'], [{'key': 'asset|aaaaaaaaaaaaaaaa', 'existed': True}, {'key': 'printer|bbbbbbbbbbbbbbbb', 'existed': True}])
        self.assertEqual(self.out['twinPosts'], 0)
        self.assertEqual((self.out['fresh']['existed'], self.out['freshPost']), (False, ['asset', True]))

    def test_furniture_saves_only_what_changed_and_adds_before_it_removes(self):
        self.assertEqual(self.out['posts'], [['main|1|b', ['mine']], ['main|1|a', ['theirs']]])
        self.assertEqual(self.out['done'], [['main|1|b', 'put'], ['main|1|a', 'drop']])


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 건너뜁니다.')
class Flows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = node(FLOW_NODE, WEB / 'place.js')

    def test_pressing_start_twice_opens_one_session_and_marks_the_button(self):
        self.assertEqual(self.out['twice'], [1, True, False])

    def test_no_kind_of_save_failure_loses_the_edit(self):
        # 형식 오류, 저장 전 거절, 로그인 만료, 서버 거절, 연결 끊김 뒤에도 편집 중이고 다시 저장할 수 있다
        self.assertEqual(self.out['fails'], [[True, -100, 200, None, False, False, True]] * 5)
        self.assertEqual(self.out['during'], {'active': True, 'inert': True})
        self.assertEqual(self.out['done'], [False, -100, 200, 6])

    def test_a_conflict_keeps_both_peoples_changes(self):
        self.assertEqual(self.out['conflict'], [True, None, 0, [[30, '다른 창의 메모'], [77, '']]])
        self.assertEqual(self.out['resaved'], [False, [[30, '다른 창의 메모'], [77, '']]])

    def test_a_floor_without_rooms_keeps_the_written_place(self):
        roomless, moved = self.out['rooms']
        self.assertNotIn('room', roomless)
        self.assertEqual(moved['room'], '가상 과학실')

    def test_a_full_room_takes_no_furniture_from_another_room(self):
        self.assertEqual(self.out['full'], [True, True])


class Api(Base):
    def asset(self, admin, **more):
        return admin.post('/api/devices/assets', {'kind': '노트북', 'name': '가상 노트북', 'mgmtNo': 'V-100', **more})

    def test_the_same_management_number_is_not_registered_twice_from_the_map(self):
        admin = self.admin()
        status, out = self.asset(admin, mgmtNo='V-200', unique=True)
        self.assertEqual(status, 200, out)
        count = len(out['assets'])
        self.assertEqual(self.asset(admin, mgmtNo=' v-200 ', unique=True)[0], 409)
        self.assertEqual(len(admin.get('/api/devices/assets')[1]['assets']), count)
        # 빈 관리번호는 같은 번호로 보지 않는다.
        self.assertEqual(self.asset(admin, mgmtNo='', unique=True)[0], 200)
        self.assertEqual(self.asset(admin, mgmtNo='', unique=True)[0], 200)

    def test_taking_a_device_off_the_map_keeps_its_ledger_record(self):
        admin = self.admin()
        status, out = self.asset(admin, mgmtNo='V-300', b='main', f=1, x=10, y=10, room='가상 실', roomId='r1', serial='SN-1', owner='가상 담당')
        self.assertEqual(status, 200, out)
        aid = out['id']
        record = next(a for a in out['assets'] if a['id'] == aid)
        status, out = admin.post('/api/devices/assets', {**record, 'x': None, 'y': None, 'roomId': ''})
        self.assertEqual(status, 200, out)
        after = next(a for a in out['assets'] if a['id'] == aid)
        self.assertEqual((after['x'], after['y']), (None, None))
        for key in ('mgmtNo', 'serial', 'owner', 'room', 'b', 'f', 'name', 'kind'):
            self.assertEqual(after[key], record[key], key)
        history = admin.get(f'/api/devices/assets/{aid}/history')[1]['history']
        self.assertEqual([h['action'] for h in history], ['수정', '등록'])

    def test_only_an_administrator_can_place(self):
        public = self.client()
        for path, body in (('/api/devices/assets', {'kind': '노트북', 'unique': True}), ('/api/devices/printers', {'name': 'p', 'ip': '10.0.0.1'}),
                           ('/api/devices/furniture', {'room': ROOM, 'items': []})):
            self.assertEqual(public.post(path, body, csrf='')[0], 401, path)
        self.assertEqual(public.call('PUT', '/api/state', {}, csrf='')[0], 401)

    def test_devices_accept_the_ids_the_map_really_makes(self):
        admin = self.admin()
        for n, part in enumerate(('custom-' + 'a' * 32, 'link-' + 'b' * 32, 'x' * 80)):
            status, out = self.asset(admin, mgmtNo=part[:12], b=part, f=1, x=10, y=10)
            self.assertEqual(status, 200, out)
            status, out = admin.post('/api/devices/printers', {'name': '가상 프린터', 'ip': f'10.0.0.{20 + n}', 'b': part, 'f': 1, 'x': 10, 'y': 10})
            self.assertEqual(status, 200, out)
            status, out = admin.post('/api/devices/furniture', {'room': f'{part}|1|r1', 'items': [], 'cameras': 'full'})
            self.assertEqual(status, 200, out)
        self.assertEqual(self.asset(admin, b='x' * 81)[0], 400)

    def save_map(self, admin, state, cameras, held='full'):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=60)
        body = {'schema': state['schema'] if 'schema' in state else 'campusview-v3', 'cameras': cameras, 'structure': state['structure'], 'interiors': state['interiors']}
        conn.request('PUT', '/api/state', json.dumps(body).encode(), {'Cookie': '; '.join(f'{k}={v}' for k, v in admin.cookies.items()), 'Content-Type': 'application/json',
                     'Origin': f'http://127.0.0.1:{self.port}', 'X-CSRF-Token': admin.csrf, 'If-Match': str(state['revision']), 'X-Campus-Cameras': held})
        res = conn.getresponse()
        out = json.loads(res.read())
        conn.close()
        return res.status, out

    def test_cameras_made_and_taken_off_the_map_are_kept_and_a_blind_window_cannot_save(self):
        admin = self.admin()
        state = admin.get('/api/state')[1]
        # 지도의 「+ 새 CCTV 놓기」가 만드는 모양
        new = {'id': 'CCTV-test', 'number': 900, 'name': 'CCTV 900', 'monitor': '미지정', 'channel': None, 'b': state['structure']['buildings'][0]['id'], 'f': 1, 'x': 30, 'y': 30, 'mount': 'ceiling',
               'angle': 359, 'fov': 170, 'range': 25, 'installationType': 'installed', 'positionStatus': '사용자 확인', 'status': '미확인', 'checkedAt': '', 'note': ''}
        status, state = self.save_map(admin, state, state['cameras'] + [new])
        self.assertEqual(status, 200, state)
        off = {k: v for k, v in new.items() if k != 'mount'} | {'x': None, 'y': None, 'positionStatus': '미배치'}
        status, state = self.save_map(admin, state, [off if c['id'] == new['id'] else c for c in state['cameras']])
        self.assertEqual(status, 200, state)
        self.assertEqual(next(c for c in state['cameras'] if c['id'] == new['id'])['name'], 'CCTV 900')
        for bad in ({'fov': 171}, {'fov': 9}, {'range': 25.5}, {'angle': 360}):
            self.assertEqual(self.save_map(admin, state, [off | bad])[0], 400, bad)
        self.assertEqual(self.save_map(admin, state, [], held='hidden')[0], 412)
        self.assertEqual(self.save_map(admin, {**state, 'revision': state['revision'] - 1}, state['cameras'])[0], 409)


if __name__ == '__main__':
    unittest.main()
