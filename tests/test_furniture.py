"""실 내부 구조도(가구 배치): 저장 검증, 관리자 전용 저장, 그림 파일 제공. 가상의 샘플 학교만 쓴다."""
import json
import re
import shutil
import subprocess
import sys
import unittest
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_staff import Base, REPO, load  # noqa: E402

ROOM = 'B|1|room-1'
ITEM = {'id': 'f1', 'kind': 'desk_student', 'x': 10, 'y': 20, 'w': 12.5, 'd': 8, 'rot': 90}


class Validation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dev = load('devices_furniture', REPO / 'app/server/devices.py')

    def test_accepts_a_valid_item(self):
        self.assertEqual(self.dev.clean_furniture([ITEM]), [ITEM])

    def test_rejects_bad_input(self):
        for bad in ({**ITEM, 'kind': '../../etc'}, {**ITEM, 'rot': 45}, {**ITEM, 'rot': True}, {**ITEM, 'x': 101}, {**ITEM, 'w': 0},
                    {**ITEM, 'id': 'A B'}, {**ITEM, 'x': 'a'}, 'text'):
            with self.assertRaises(ValueError, msg=bad):
                self.dev.clean_furniture([bad])
        with self.assertRaises(ValueError):
            self.dev.clean_furniture([ITEM, ITEM])
        with self.assertRaises(ValueError):
            self.dev.clean_furniture([{**ITEM, 'id': f'i{n}'} for n in range(301)])

    def test_every_kind_has_a_drawing(self):
        for kind in self.dev.FURNITURE:
            self.assertTrue((REPO / 'app/web/props/icons/top' / f'{kind}.svg').is_file(), kind)
        drawn = {p.stem for p in (REPO / 'app/web/props/icons/top').glob('*.svg')}
        self.assertEqual(drawn, set(self.dev.FURNITURE))


# devices-map.js를 그대로 돌리고 화면(DOM)과 서버는 흉내 낸다. 로그인 전에 연 배치도를 로그인 뒤에 저장하는 순서.
SCREEN_NODE = r"""
const fs = require('fs'), vm = require('vm');
const stub = () => { const own = {}; return new Proxy(function () {}, { get: (t, k) => k === 'then' ? undefined : k === Symbol.toPrimitive ? () => '' : k in own ? own[k] : (own[k] = stub()), set: (t, k, v) => (own[k] = v, true), apply: () => stub() }); };
const elements = {}, el = id => elements[id] ||= stub(), classes = new Set(), sent = [];
let watch = () => {}, visible = false, fetched = 0, holding = null;
const desk = { id: 'f1', kind: 'desk_student', x: 1, y: 1, w: 9, d: 9, rot: 0 }, camera = { ...desk, id: 'cam1', kind: 'cctv' };
const document = stub();
document.getElementById = el;
document.querySelector = () => stub();
document.body.classList = { contains: c => classes.has(c), add: () => {}, remove: () => {} };
const reply = body => Promise.resolve({ ok: true, json: () => Promise.resolve(body) });
const fetch = (url, init) => {
  if (init.method === 'POST') {
    if (!url.endsWith('/furniture')) return reply({ rooms: {} });
    sent.push(JSON.parse(init.body));
    return reply({ rooms: { 'B|1|room-1': [desk, camera] }, camerasHidden: false });
  }
  if (!url.endsWith('/furniture')) return reply({ printers: [], assets: [], kinds: [], statuses: [], rooms: {} });
  fetched++;
  const body = { rooms: { 'B|1|room-1': visible ? [desk, camera] : [desk] }, camerasHidden: !visible, kinds: {} };
  if (holding) return new Promise(done => holding.push(() => done({ ok: true, json: () => Promise.resolve(body) })));
  return reply(body);
};
const context = { document, fetch, console, setTimeout, clearTimeout, confirm: () => true, alert: () => {}, crypto: require('crypto').webcrypto,
  MutationObserver: class { constructor(f) { watch = f; } observe() {} },
  authState: { authenticated: false, csrfToken: 't' }, draft: null, layoutSession: null, interiorSession: null, siteSession: null,
  BLDGS: [], CONNS: [], NAMES: {}, floor: 'all', mode: 3, isFloorValue: () => false, floorName: f => f + '층', floorOptionsHtml: () => '', floorFromText: () => null,
  interiorPartId: p => p.id, interiorPart: () => ({ id: 'B', x: 0, y: 0, w: 50, d: 50 }), roomsFor: () => [{ id: 'room-1', name: '가상 교실', x: 0, y: 0, w: 50, d: 50 }] };
context.window = context;
context.addEventListener = () => {};
context.draw = () => {};
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
const settle = () => new Promise(r => setTimeout(r, 20));
const sign = async (name, on) => { visible = on; context.authState.authenticated = on; on ? classes.add(name) : classes.delete(name); watch(); await settle(); };
(async () => {
  await settle();
  const out = { first: fetched };
  context.CampusDeviceMap.openRoom('B|1|room-1');
  await sign('is-admin', true); out.login = fetched;
  await el('rpSave').onclick(); await el('rpSave').onclick();
  out.saves = sent.map(b => [b.cameras, b.items.map(i => i.id)]);
  await sign('is-admin', false); out.logout = fetched;
  out.shown = context.CampusFurniture.rooms['B|1|room-1'].length;
  await sign('has-staff', true); out.staff = fetched;
  watch(); await settle(); out.unrelated = fetched;
  // A load sent before a save answers only after it, with what was there before.
  visible = false; holding = [];
  const late = context.CampusDeviceMap.reload(); await settle();
  const answers = holding; holding = null; visible = true;
  await el('rpSave').onclick();
  answers.forEach(f => f()); await late; await settle();
  out.late = context.CampusFurniture.rooms['B|1|room-1'].length;
  console.log(JSON.stringify(out));
})();
"""


class Screen(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 화면 시험을 건너뜁니다.')
    def test_signing_in_or_out_reloads_and_a_plan_opened_before_says_it_had_no_cameras(self):
        done = subprocess.run(['node', '-e', SCREEN_NODE, str(REPO / 'app/web/devices-map.js')], capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), {'first': 1, 'login': 2, 'saves': [['hidden', ['f1']], ['full', ['f1', 'cam1']]],
                                                    'logout': 3, 'shown': 1, 'staff': 4, 'unrelated': 4, 'late': 2})


class Api(Base):
    def test_save_is_admin_only_and_public_can_read(self):
        public = self.client()
        self.assertEqual(public.post('/api/devices/furniture', {'room': ROOM, 'items': [ITEM]}, csrf='')[0], 401)
        admin = self.admin()
        status, out = admin.post('/api/devices/furniture', {'room': ROOM, 'items': [ITEM]})
        self.assertEqual(status, 200, out)
        self.assertEqual(out['rooms'][ROOM], [ITEM])
        status, out = public.get('/api/devices/furniture')
        self.assertEqual(status, 200)
        self.assertEqual(out['rooms'][ROOM], [ITEM])
        self.assertEqual(out['kinds']['desk_student']['name'], '학생 책상')
        self.assertEqual(admin.post('/api/devices/furniture', {'room': ROOM, 'items': [{**ITEM, 'kind': 'nope'}]})[0], 400)
        self.assertEqual(admin.post('/api/devices/furniture', {'room': 'bad room', 'items': []})[0], 400)
        status, out = admin.post('/api/devices/furniture', {'room': ROOM, 'items': []})
        self.assertNotIn(ROOM, out['rooms'])

    def test_a_save_made_without_seeing_cameras_keeps_them(self):
        camera = {**ITEM, 'id': 'cam1', 'kind': 'cctv'}
        admin = self.admin()
        def save(items, **more):
            status, out = admin.post('/api/devices/furniture', {'room': ROOM, 'items': items, **more})
            self.assertEqual(status, 200, out)
            return [i['id'] for i in out['rooms'].get(ROOM, [])]
        self.addCleanup(lambda: save([], cameras='full'))
        save([ITEM, camera], cameras='full')
        status, out = self.client().get('/api/devices/furniture')
        self.assertEqual((out['camerasHidden'], [i['id'] for i in out['rooms'][ROOM]]), (True, ['f1']))
        self.assertFalse(admin.get('/api/devices/furniture')[1]['camerasHidden'])
        # The screen was loaded before the sign-in: it never had the camera, so leaving it out means nothing.
        self.assertEqual(save(out['rooms'][ROOM], cameras='hidden'), ['f1', 'cam1'])
        self.assertEqual(save([], cameras='hidden'), ['cam1'])
        self.assertEqual(save([ITEM]), ['f1', 'cam1'], 'an old page that does not say what it saw')
        self.assertEqual(save([ITEM, {**camera, 'id': 'cam2'}], cameras='hidden'), ['f1', 'cam2', 'cam1'])
        # Who saw the cameras can still take them away.
        self.assertEqual(save([ITEM], cameras='full'), ['f1'])

    def test_kept_cameras_count_toward_the_limit_and_a_refused_save_changes_nothing(self):
        admin = self.admin()
        def save(items, cameras):
            return admin.post('/api/devices/furniture', {'room': ROOM, 'items': items, 'cameras': cameras})
        self.addCleanup(save, [], 'full')
        desks = [{**ITEM, 'id': f'd{n}'} for n in range(300)]
        self.assertEqual(save(desks[:299] + [{**ITEM, 'id': 'cam1', 'kind': 'cctv'}], 'full')[0], 200)
        stored = lambda: admin.get('/api/devices/furniture')[1]['rooms'][ROOM]
        before = stored()
        status, out = save(desks, 'hidden')
        self.assertEqual(status, 400, out)
        self.assertEqual(stored(), before)
        self.assertEqual(save(desks[:299], 'hidden')[0], 200, 'nothing is left locked')
        self.assertIn('cam1', [i['id'] for i in stored()])

    def test_the_font_is_kept_by_the_browser(self):
        with urllib.request.urlopen(f'http://127.0.0.1:{self.port}/fonts/SUIT-Variable.woff2?v=2') as r:
            self.assertEqual(r.headers['Content-Type'], 'font/woff2')
            self.assertIn('immutable', r.headers['Cache-Control'])
        self.assertEqual(self.client().get('/fonts/SUIT-LICENSE.txt')[0], 404)

    def test_props_are_served_only_from_known_folders(self):
        c = self.client()
        status, body = c.get('/props/icons/top/desk_student.svg')
        self.assertEqual(status, 200)
        self.assertTrue(body.startswith(b'<svg'))
        for bad in ('/props/icons/top/nope.svg', '/props/../server/server.py', '/props/icons/top/desk_student.png', '/props/other/x.svg', '/props/icons/top/%2e%2e/a.svg'):
            self.assertEqual(c.get(bad)[0], 404, bad)


if __name__ == '__main__':
    unittest.main()
