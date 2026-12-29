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
