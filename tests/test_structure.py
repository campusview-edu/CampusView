"""Building/connection structure is school data: any number of buildings (1 or more) and connections (0 or more).

The server (server.py validate_state) and the web page (app.js validStructure/valid/validInteriors) must give the
same answer for the same state. The page's functions are run with Node (skipped when Node is missing).

Standard library only:  python -m unittest discover -s tests -v
"""
import http.client
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_floors import V2_SEED  # noqa: E402
from test_staff import REPO, Base, load, stage  # noqa: E402

WEB = REPO / 'app' / 'web'
SAMPLE = json.loads((REPO / 'schools/sample/seed.json').read_text(encoding='utf-8'))

NODE = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
const pick = (a, b) => src.slice(src.indexOf(a), src.indexOf(b));
const line = re => { const m = src.match(re); if (!m) throw new Error('missing ' + re); return m[0]; };
const code = [
  pick('const DEFAULT_LIMITS', 'function floorFromText'),
  line(/^const DEFAULT_SITE=.*$/m), line(/^const FACILITY_TYPES=.*$/m), line(/^const DEFAULT_FACILITIES=.*$/m),
  line(/^function validSite\(.*$/m), line(/^function validFacilities\(.*$/m),
  line(/^const ROOM_TYPES=.*$/m), line(/^function validDoor\(.*$/m), line(/^function validRoom\(.*$/m),
  line(/^const PART_ID_RE=.*$/m), line(/^const partIdOk=.*$/m), line(/^function validInteriorKey\(.*$/m), line(/^function validInteriors\(.*$/m),
  line(/^function validPart\(.*$/m), line(/^function validStructure\(.*$/m), line(/^function partIdSet\(.*$/m),
  line(/^function validPhoto\(.*$/m), line(/^function valid\(arr.*$/m),
].join('\n');
const run = new Function('ROOF', 'cases', code + `
  return cases.map(s => !!s.structure && validStructure(s.structure) && valid(s.cameras, s.structure) && validInteriors(s.interiors, s.structure));`);
console.log(JSON.stringify(run(99, cases)));
"""

NODE_LINKS = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const seed = JSON.parse(fs.readFileSync(0, 'utf8'));
const line = re => { const m = src.match(re); if (!m) throw new Error('missing ' + re); return m[0]; };
const code = [src.slice(src.indexOf('const MINIMAL_STRUCTURE'), src.indexOf('const ROOMS=')),
  line(/^function connName.*$/m), line(/^function rebuildNames.*$/m), line(/^function inferConnEnds.*$/m), line(/^function belongsToBuilding.*$/m)].join('\n');
const run = new Function('seed', code + `
  BLDGS = seed.buildings.map(b => ({ ...b })); CONNS = seed.connections.map(c => ({ ...c })); inferConnEnds(); rebuildNames();
  const of = sel => [...new Set(CONNS.map(c => c.id))].filter(id => belongsToBuilding(id, sel));
  return { names: NAMES, B: of('B'), D: of('D'), hall: of('hall'), A: of('A'), C: of('C'), all: of('all') };`);
console.log(JSON.stringify(run(seed)));
"""


def part(i, x=10, fs=(1, 2), **extra):
    return {'id': i, 'x': x, 'y': 10, 'w': 20, 'd': 10, 'fs': list(fs), **extra}


def conn(i, **extra):
    return {'id': i, 'x': 35, 'y': 12, 'w': 4, 'd': 4, 'fs': [1], **extra}


ROOM = {'id': 'r1', 'name': '교실', 'type': 'classroom', 'x': 0, 'y': 0, 'w': 50, 'd': 50}


def state(buildings, connections, cameras=None, interiors=None):
    return {'schema': 'campusview-v3', 'cameras': cameras or [], 'structure': {'buildings': buildings, 'connections': connections},
            'interiors': interiors or {}}


def camera(b, **extra):
    return {'id': 'c1', 'number': 1, 'name': '현관', 'monitor': '행정실', 'channel': 1, 'b': b, 'f': 1, 'x': 15, 'y': 15, 'angle': 0,
            'positionStatus': '사용자 확인', 'status': '미확인', 'note': '', 'checkedAt': '', **extra}


def cases():
    """(name, state, expected). 서버와 화면이 모두 이 기대값과 같아야 한다."""
    legacy = json.loads(json.dumps(V2_SEED))
    legacy['schema'] = 'campusview-v3'
    for b in legacy['structure']['buildings']:
        if b['id'] in ('B', 'D'):
            b['bf'] = 1
    legacy['cameras'] = [dict(c, f=99 if c.get('f') == 5 else c.get('f')) for c in legacy['cameras']]
    three = [part('P', 10), part('Q', 40), part('R', 70)]
    out = [
        ('기존 5동·7통로 상태', legacy, True),
        ('현재 샘플 시드(가상 A)', SAMPLE, True),
        ('건물 1개·통로 0개', state([part('solo')], []), True),
        ('건물 3개·통로 2개', state(three, [conn('PQ', **{'from': 'P', 'to': 'Q'}), conn('QR', **{'from': 'Q', 'to': 'R'})]), True),
        ('양 끝을 적지 않은 통로(예전 저장본)', state(three, [conn('PQ')]), True),
        ('건물 0개', state([], []), False),
        ('건물 id 중복', state([part('P'), part('P', 40)], []), False),
        ('없는 건물을 잇는 통로(from)', state(three, [conn('PX', **{'from': 'P', 'to': 'X'})]), False),
        ('없는 건물을 잇는 통로(to만 있음)', state(three, [conn('PX', to='P')]), False),
        ('같은 건물끼리 잇는 통로', state(three, [conn('PP', **{'from': 'P', 'to': 'P'})]), False),
        ('통로 id가 건물 id와 같음', state(three, [conn('P')]), False),
        ('통로 id 형식 오류', state(three, [conn('a b')]), False),
        ('건물 id 형식 오류(공백)', state([part('a b')], []), False),
        ('건물 id 예약어(unknown)', state([part('unknown')], []), False),
        ('건물 id가 conn-숫자', state([part('conn-1')], []), False),
        ('건물 이름 빈칸', state([part('P', name=' ')], []), False),
        ('건물 이름 61자', state([part('P', name='가' * 61)], []), False),
        ('건물 이름 60자', state([part('P', name='가' * 60)], []), True),
        ('건물 100개', state([part(f'b{i}', fs=(1,)) for i in range(100)], []), True),
        ('건물 101개', state([part(f'b{i}', fs=(1,)) for i in range(101)], []), False),
        ('통로 300개', state(three, [conn('PQ') for _ in range(300)]), True),
        ('통로 301개', state(three, [conn('PQ') for _ in range(301)]), False),
        ('통로에 지하층', state(three, [conn('PQ', bf=1)]), False),
        ('임의 건물 id의 실내 키', state(three, [], interiors={'P:2': [ROOM], 'R:-1': [ROOM], 'Q:99': [ROOM]}), True),
        ('없는 건물의 실내 키', state(three, [], interiors={'Z:1': [ROOM]}), False),
        ('통로 번호 실내 키', state(three, [conn('PQ'), conn('QR')], interiors={'conn-0:1': [ROOM], 'conn-1:20': [ROOM]}), True),
        ('없는 통로 번호의 실내 키', state(three, [conn('PQ'), conn('QR')], interiors={'conn-2:1': [ROOM]}), False),
        ('통로가 없는데 conn 실내 키', state(three, [], interiors={'conn-0:1': [ROOM]}), False),
        ('통로 실내 키는 지하·옥상 없음', state(three, [conn('PQ')], interiors={'conn-0:99': [ROOM]}), False),
        ('conn 번호 앞 0', state(three, [conn('PQ')], interiors={'conn-00:1': [ROOM]}), False),
        ('CCTV가 임의 건물 id', state(three, [], cameras=[camera('Q')]), True),
        ('CCTV가 통로 id', state(three, [conn('PQ')], cameras=[camera('PQ')]), True),
        ('CCTV가 없는 건물 id', state(three, [], cameras=[camera('Z')]), False),
        ('CCTV가 실외', state(three, [], cameras=[camera('outside', f=0)]), True),
        *[(f'CCTV 붙인 곳 {m}', state(three, [], cameras=[{**camera('Q'), 'mount': m}]), ok) for m, ok in (('ceiling', True), ('wall', True), ('corner', True), ('pole', True), ('floor', False), ('', False), (None, False))],
        ('CCTV 위치 all(화면 필터용 예약어)', state(three, [], cameras=[camera('all')]), False),
        ('실내 키 conn-유니코드 숫자', state(three, [conn('PQ')], interiors={'conn-\u0660:1': [ROOM]}), False),
        ('실내 키 층이 유니코드 숫자', state(three, [conn('PQ')], interiors={'P:\u0661': [ROOM]}), False),
        ('건물 id가 conn-유니코드 숫자', state([part('conn-\u0661')], []), False),
    ]
    return out


class ServerRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='campusview-structure-'))
        stage(cls.tmp)
        cls.mod = load('campus_server_structure_rules', cls.tmp / 'server/server.py')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_server_matches_expectations(self):
        for name, st, expected in cases():
            self.assertEqual(self.mod.validate_state(st), expected, name)

    def test_no_five_building_assumption_left_in_server(self):
        for name in ('BIDS', 'CIDS', 'NAMES', 'OLD_SCHEMA'):
            self.assertFalse(hasattr(self.mod, name), name)
        self.assertEqual(self.mod.LEGACY_SCHEMA, 'geoje-jungang-v2')   # 값은 옛 백업 호환을 위해 그대로

    def test_legacy_v2_upgrade_still_works(self):
        up = self.mod.upgrade_state(json.loads(json.dumps(V2_SEED)))
        self.assertTrue(self.mod.validate_state(up))
        self.assertEqual({b['id']: b.get('bf', 0) for b in up['structure']['buildings']}, {'D': 1, 'B': 1, 'C': 0, 'hall': 0, 'A': 0})


    def test_ai_draft_replaces_a_structure_with_more_than_five_buildings(self):
        ids = [f'b{i}' for i in range(8)]
        links = [conn('L67', **{'from': 'b6', 'to': 'b7'}), conn('L05', **{'from': 'b0', 'to': 'b5'})]
        current = state([part(i, x=1 + n * 2, fs=(1,)) for n, i in enumerate(ids)], links)
        self.assertTrue(self.mod.validate_state(current))
        raw = {'notes': '', 'buildings': [{'name': '신축동', 'firstFloor': 1, 'lastFloor': 2, 'x': 10, 'y': 10, 'w': 20, 'd': 10, 'rooms': []}]}
        out = self.mod.plans.convert(raw, current, self.mod.validate_state)
        built = out['structure']['buildings']
        self.assertEqual([b['id'] for b in built[:8]], ids)
        self.assertTrue(all(b.get('deleted') for b in built[:8]) and not built[8].get('deleted'))
        self.assertTrue(all(c.get('deleted') for c in out['structure']['connections']))
        self.assertIsNotNone(self.mod.validate_structure(out['structure']))


class DefaultFromSeed(unittest.TestCase):
    """기본 구조는 학교 시드의 structure에서 읽는다. 시드가 없거나 비어 있으면 최소 기본(건물 1개, 통로 0개)."""

    def stage_with(self, seed):
        tmp = Path(tempfile.mkdtemp(prefix='campusview-seed-'))
        self.addCleanup(shutil.rmtree, tmp, True)
        stage(tmp)
        seed_path = tmp / 'server/seed.json'
        if seed is None:
            seed_path.unlink()
        else:
            seed_path.write_text(json.dumps(seed), encoding='utf-8')
        return load('campus_server_seed_' + str(abs(hash(str(seed)))), tmp / 'server/server.py')

    def test_sample_seed_is_the_default(self):
        mod = self.stage_with(SAMPLE)
        d = mod.default_structure()
        self.assertEqual([b['id'] for b in d['buildings']], ['main'])
        self.assertEqual(len(d['connections']), 0)
        self.assertTrue(mod.validate_state(mod.load_seed()))

    def test_custom_seed_is_the_default(self):
        seed = json.loads(json.dumps(SAMPLE))
        seed['structure'] = {'buildings': [part('X', name='가동'), part('Y', 50, name='나동')], 'connections': [conn('XY', **{'from': 'X', 'to': 'Y'})]}
        seed['cameras'] = []
        mod = self.stage_with(seed)
        self.assertEqual([b['id'] for b in mod.default_structure()['buildings']], ['X', 'Y'])
        self.assertTrue(mod.validate_state(mod.load_seed()))

    def test_missing_or_empty_seed_gives_minimal_default(self):
        for seed in (None, {}, {'schema': 'campusview-v3', 'cameras': [], 'structure': {}, 'interiors': {}}):
            mod = self.stage_with(seed)
            d = mod.default_structure()
            self.assertEqual((len(d['buildings']), len(d['connections'])), (1, 0), seed)
            self.assertTrue(mod.validate_state(mod.load_seed()), seed)


class OneBuildingSchool(Base):
    """시드가 비어 있어도 서버가 뜨고, 기본 구조가 /api/state로 내려가며, 건물 1개 상태를 저장할 수 있다."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='campusview-test-'))
        stage(cls.tmp)
        (cls.tmp / 'server/seed.json').write_text('{}', encoding='utf-8')
        cls.start()

    def test_boot_and_default(self):
        status, out = self.client().get('/api/state')
        self.assertEqual(status, 200)
        self.assertEqual((len(out['structure']['buildings']), len(out['structure']['connections'])), (1, 0))
        self.assertEqual(out['defaultStructure'], out['structure'])

    def test_save_three_buildings_two_connections(self):
        a = self.admin()
        rev = a.get('/api/state')[1]['revision']
        body = three_school()
        conn_ = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
        conn_.request('PUT', '/api/state', json.dumps(body).encode(), {
            'Cookie': '; '.join(f'{k}={v}' for k, v in a.cookies.items()), 'Content-Type': 'application/json',
            'Origin': f'http://127.0.0.1:{self.port}', 'X-CSRF-Token': a.csrf, 'If-Match': str(rev)})
        res = conn_.getresponse()
        out = json.loads(res.read() or b'{}')
        conn_.close()
        self.assertEqual(res.status, 200, out)
        self.assertEqual((len(out['structure']['buildings']), len(out['structure']['connections'])), (3, 2))


def three_school():
    return state([part('P', 10, name='가동'), part('Q', 40, name='나동'), part('R', 70, name='다동')],
                 [conn('PQ', **{'from': 'P', 'to': 'Q'}), conn('QR', **{'from': 'Q', 'to': 'R'})],
                 interiors={'P:1': [ROOM], 'conn-1:1': [ROOM]})


class SampleSeedBoots(Base):
    """현재 샘플 시드(schools/sample, 가상 A)로 서버 기동·로드가 동작하고, 기본 구조가 시드의 structure와 같다."""

    def test_state_and_default_structure(self):
        status, out = self.client().get('/api/state')
        self.assertEqual(status, 200)
        self.assertEqual([b['id'] for b in out['structure']['buildings']], ['main'])
        self.assertEqual(len(out['structure']['connections']), 0)
        self.assertEqual(out['defaultStructure']['buildings'], SAMPLE['structure']['buildings'])
        self.assertEqual(out['defaultStructure']['connections'], SAMPLE['structure']['connections'])

    def test_state_is_still_valid_for_the_page_rules(self):
        status, out = self.client().get('/api/state')
        self.assertTrue(self.server_mod.validate_state({k: out[k] for k in ('schema', 'cameras', 'structure', 'interiors')}))


@unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 화면 검증 실행 시험을 건너뜁니다.')
class WebMatchesServer(unittest.TestCase):
    def test_web_validators_give_the_same_answers(self):
        items = cases()
        res = subprocess.run(['node', '-e', NODE, str(WEB / 'app.js')], input=json.dumps([c[1] for c in items]), capture_output=True,
                             text=True, encoding='utf-8', timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr)
        got = json.loads(res.stdout)
        self.assertEqual(len(got), len(items))
        for (name, _, expected), web in zip(items, got):
            self.assertEqual(web, expected, name)

    def test_connection_links_and_names_come_from_the_structure(self):
        """통로가 어느 건물에 속하는지(from·to 또는 닿은 건물)와 이름은 구조 데이터에서 나온다. 5동 표를 쓰던 때와 같은 결과."""
        res = subprocess.run(['node', '-e', NODE_LINKS, str(WEB / 'app.js')], input=json.dumps(V2_SEED['structure']), capture_output=True,
                             text=True, encoding='utf-8', timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr)
        o = json.loads(res.stdout)
        self.assertEqual((o['B'], o['D'], o['hall'], o['A'], o['C']), (['BD', 'BC', 'BH'], ['BD'], ['BH', 'HA'], ['HA'], ['BC']))
        self.assertEqual(o['all'], ['BD', 'BC', 'BH', 'HA'])
        self.assertEqual(o['names']['hall'], '강당동')
        self.assertEqual(o['names']['BH'], 'B–강당 연결통로')

    def test_connection_labels_have_no_fixed_names_and_survive_zero_connections(self):
        """통로 0개·건물 1개 구조에서도 라벨 생성이 예외 없이 빈 목록이고, 라벨은 from·to 건물 이름에서 나온다(draw는 CONNS[0]를 쓰지 않는다)."""
        app = (WEB / 'app.js').read_text(encoding='utf-8')
        self.assertNotIn('CONNS[0]', app)
        self.assertNotIn("'B–D'", app)
        one = {'buildings': [{'id': 'main', 'name': '본관', 'x': 10, 'y': 10, 'w': 40, 'd': 10, 'fs': [1]}], 'connections': []}
        res = subprocess.run(['node', '-e', NODE_LABELS, str(WEB / 'app.js')], input=json.dumps([one, PRESET_B, V2_SEED['structure']]),
                             capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr)
        empty, b, legacy = json.loads(res.stdout)
        self.assertEqual(empty, [])
        self.assertTrue(b and any(l['title'] == '본관–별동' for l in b), b)
        self.assertEqual(len({(l['x'], l['y']) for l in legacy}), len(legacy))
        self.assertTrue(all(l['title'] for l in legacy))


NODE_LABELS = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const line = re => { const m = src.match(re); if (!m) throw new Error('missing ' + re); return m[0]; };
const code = [src.slice(src.indexOf('const MINIMAL_STRUCTURE'), src.indexOf('const ROOMS=')),
  line(/^function connName.*$/m), line(/^function rebuildNames.*$/m), line(/^function inferConnEnds.*$/m), line(/^function connLabels.*$/m)].join('\n');
const run = new Function('input', code + `
  return input.map(seed => { BLDGS = seed.buildings.map(b => ({ ...b })); CONNS = seed.connections.map(c => ({ ...c })); inferConnEnds(); rebuildNames(); return connLabels(); });`);
console.log(JSON.stringify(run(input)));
"""


LEGACY_LAYOUT = {
    'buildings': [{'id': 'D', 'x': 12, 'y': 10, 'w': 70, 'd': 8, 'fs': [1, 2, 3, 4]}, {'id': 'B', 'x': 8, 'y': 45, 'w': 84, 'd': 9, 'fs': [1, 2, 3, 4]},
                  {'id': 'C', 'x': 58, 'y': 29, 'w': 27, 'd': 7, 'fs': [2, 3, 4]}, {'id': 'hall', 'x': 59, 'y': 66, 'w': 28, 'd': 14, 'fs': [1, 2, 3]}],
    'connections': [{'id': 'BD', 'x': 44, 'y': 18, 'w': 8, 'd': 27, 'fs': [1, 2, 3, 4]}, {'id': 'BC', 'x': 58, 'y': 36, 'w': 4, 'd': 9, 'fs': [2, 3, 4]},
                    {'id': 'BC', 'x': 81, 'y': 36, 'w': 4, 'd': 9, 'fs': [2, 3, 4]}, {'id': 'BH', 'x': 86, 'y': 54, 'w': 4, 'd': 10, 'fs': [2]},
                    {'id': 'BH', 'x': 73, 'y': 61, 'w': 13, 'd': 3, 'fs': [2]}, {'id': 'BH', 'x': 73, 'y': 64, 'w': 4, 'd': 2, 'fs': [2]}],
}
PRESET_B = json.loads((REPO / 'schools/sample/presets/b/seed.json').read_text(encoding='utf-8'))['structure']

# 5동 시절의 followCorridors(건물 id 하드코딩)를 그대로 옮긴 기준 구현. 같은 입력에서 지금 구현과 같은 결과여야 한다.
NODE_FOLLOW = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const line = re => { const m = src.match(re); if (!m) throw new Error('missing ' + re); return m[0]; };
const code = [line(/^function inferConnEnds.*$/m), src.slice(src.indexOf('function followCorridors'), src.indexOf('function moveCorridorCameras')),
  line(/^function connHasRoof.*$/m)].join('\n');
const reference = `function refFollow(v,old,next){
 const moved=[];
 for(let i=0;i<v.connections.length;i++){
  const c=v.connections[i],northId=c.id==='BD'?'D':c.id==='BC'?'C':null;
  if(c.deleted||!northId||![northId,'B'].includes(old.id))continue;
  const n=v.buildings.find(b=>b.id===northId),south=v.buildings.find(b=>b.id==='B');
  const left=Math.max(n.x,south.x),right=Math.min(n.x+n.w,south.x+south.w),y=n.y+n.d,d=south.y-y;
  const fs=[...c.fs];
  if(right-left<1||d<1||!fs.length)throw Error('x');
  const w=Math.min(c.w*next.w/old.w,right-left),center=next.x+(c.x+c.w/2-old.x)*next.w/old.w;
  const updated={...c,x:Math.max(left,Math.min(right-w,center-w/2)),y,w:Math.max(1,w),d,fs};
  updated.x=Math.max(left,Math.min(right-updated.w,updated.x));
  v.connections[i]=updated;moved.push({old:c,next:updated});
 }
 return moved;
}`;
const run = new Function('input', 'NAMES', code + reference + `
  const prep = st => { BLDGS = st.buildings.map(b => ({ ...b })); CONNS = st.connections.map(c => ({ ...c })); inferConnEnds(); return { buildings: BLDGS.map(b => ({ ...b })), connections: CONNS.map(c => ({ ...c })) }; };
  const out = {};
  const attempt = (fn, v, old, next) => { try { return { moved: fn(v, old, next), v }; } catch (e) { return { error: e.message }; } };
  const copy = o => JSON.parse(JSON.stringify(o));
  out.same = input.moves.map(m => {
    const base = prep(input.legacy), old = base.buildings.find(b => b.id === m.id), next = { ...old, ...m.set };
    const a = copy(base), b = copy(base);
    a.buildings[a.buildings.indexOf(a.buildings.find(x => x.id === m.id))] = next; b.buildings[b.buildings.indexOf(b.buildings.find(x => x.id === m.id))] = next;
    const ra = attempt(followCorridors, a, old, next), rb = attempt(refFollow, b, old, next);
    return { generic: ra.error ? 'error' : ra.v.connections, ref: rb.error ? 'error' : rb.v.connections };
  });
  const base = prep(input.preset), old = base.buildings.find(b => b.id === 'main');
  out.preset = input.presetMoves.map(set => {
    const v = copy(base), next = { ...old, ...set };
    v.buildings[v.buildings.findIndex(b => b.id === 'main')] = next;
    const r = attempt(followCorridors, v, old, next);
    return r.error ? { error: r.error } : { link: r.v.connections[0], n: r.moved.length };
  });
  const bent = { buildings: [{ id: 'main', x: 10, y: 10, w: 40, d: 12, fs: [1, 2] }, { id: 'annex', x: 30, y: 60, w: 40, d: 12, fs: [1, 2] }], connections: [[20, 22, 3, 21], [23, 40, 37, 3], [57, 43, 3, 17]].map(([x, y, w, d]) => ({ id: 'L', from: 'main', to: 'annex', x, y, w, d, fs: [2] })) };
  out.bent = [follow => copy(follow), v => { v.connections = [{ ...v.connections[0], x: 35, d: 38 }]; return v; }].map(make => { const v = make(copy(bent)), was = copy(v.connections), o = v.buildings[0], next = { ...o, y: 13 }; v.buildings[0] = next; const moved = followCorridors(v, o, next).length; return [moved, JSON.stringify(v.connections) === JSON.stringify(was)]; });
  const legacy = prep(input.legacy);
  out.roof = legacy.connections.map(c => connHasRoof(c));
  out.presetRoof = prep(input.preset).connections.map(c => connHasRoof(c));
  return out;`);
console.log(JSON.stringify(run(input, { main: '본관', annex: '별동', D: 'D동', B: 'B동', C: 'C동' })));
"""


class FollowCorridorsAndRoof(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which('node'):
            raise unittest.SkipTest('Node.js가 없어 통로 따라 이동 시험을 건너뜁니다.')
        moves = [{'id': i, 'set': s} for i, s in (('B', {'w': 60}), ('B', {'x': 20}), ('B', {'x': 30, 'w': 40}), ('D', {'w': 40}), ('D', {'x': 30}),
                                                  ('C', {'x': 50, 'w': 20}), ('C', {'w': 10}), ('B', {'y': 25}), ('hall', {'x': 10}))]
        preset_moves = [{'w': 40}, {'w': 56}, {'d': 6}, {'y': 28, 'd': 6}]
        res = subprocess.run(['node', '-e', NODE_FOLLOW, str(WEB / 'app.js')], input=json.dumps({'legacy': LEGACY_LAYOUT, 'preset': PRESET_B, 'moves': moves, 'presetMoves': preset_moves}),
                             capture_output=True, text=True, encoding='utf-8', timeout=60)
        assert res.returncode == 0, res.stderr
        cls.out = json.loads(res.stdout)

    def test_bent_corridor_is_never_torn_apart(self):
        # 꺾인 통로는 통째로 그대로, 곧은 통로 하나는 건물을 따라간다
        self.assertEqual(self.out['bent'], [[0, True], [1, False]])

    def test_same_result_as_the_old_five_building_code(self):
        for i, m in enumerate(self.out['same']):
            self.assertEqual(m['generic'], m['ref'], i)
        self.assertTrue(any(m['generic'] != 'error' for m in self.out['same']))

    def test_preset_b_link_follows_the_moved_building(self):
        resized, no_gap, shorter, shifted = self.out['preset']
        self.assertEqual(resized['n'], 1)
        link = resized['link']
        self.assertEqual((link['id'], link['x'], link['w']), ('link', 55, 15))    # 본관 오른쪽 끝(15+40)에서 별동 왼쪽(70)까지
        self.assertGreaterEqual(link['y'], 30)
        self.assertLessEqual(link['y'] + link['d'], 37)
        self.assertIn('본관–별동', no_gap['error'])
        self.assertEqual(shorter['n'], 1)
        self.assertEqual(shifted['n'], 1)
        self.assertGreaterEqual(shifted['link']['y'], 30)

    def test_corridor_roof_comes_from_the_ends_not_an_id(self):
        self.assertEqual(self.out['roof'], [True, False, False, False, False, False])    # BD만 두 건물의 모든 층(1~4)을 덮는다
        self.assertEqual(self.out['presetRoof'], [False])


class SeedErrors(unittest.TestCase):
    def stage_with(self, seed_text):
        tmp = Path(tempfile.mkdtemp(prefix='campusview-seed-err-'))
        self.addCleanup(shutil.rmtree, tmp, True)
        stage(tmp)
        (tmp / 'server/seed.json').write_text(seed_text, encoding='utf-8')
        return tmp, load('campus_server_seed_err_' + str(abs(hash(seed_text))), tmp / 'server/server.py')

    def test_unreadable_seed_gives_minimal_default(self):
        tmp, mod = self.stage_with('{}')
        seed_path = tmp / 'server/seed.json'
        real = Path.read_text

        def fail(self_, *a, **k):
            if self_ == seed_path:
                raise PermissionError('denied')
            return real(self_, *a, **k)
        Path.read_text = fail
        try:
            self.assertEqual(len(mod.default_structure()['buildings']), 1)
            self.assertTrue(mod.validate_state(mod.load_seed()))
        finally:
            Path.read_text = real

    def test_camera_pointing_at_missing_building_names_the_cause(self):
        seed = json.loads(json.dumps(SAMPLE))
        seed['cameras'] = [camera('nowhere')]
        _, mod = self.stage_with(json.dumps(seed))
        self.assertFalse(mod.validate_state(mod.load_seed()))
        msg = mod.seed_problem(mod.load_seed())
        self.assertIn('nowhere', msg)
        self.assertIn('#1', msg)


if __name__ == '__main__':
    unittest.main()
