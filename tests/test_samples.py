"""Automatic tests for the three fictional sample school presets (A, B, C).

Verifies that all three presets in schools/sample/presets/{a,b,c} work via configuration/input
alone without code changes, preserve exact room counts, exclude non-room spaces, keep duplicate
and long room names, retain type-word room names, and that root schools/sample matches preset A.

Standard library only:  python -X utf8 -m unittest discover -s tests -v
"""
from collections import Counter
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_staff import REPO, load, stage  # noqa: E402

SAMPLE_DIR = REPO / 'schools/sample'
PRESETS_DIR = SAMPLE_DIR / 'presets'
WEB = REPO / 'app/web'

EXPECTED_COUNTS = {'a': 24, 'b': 16, 'c': 7}
EXCLUDED_WORDS = ('계단', '엘리베이터', '승강기', '복도', '화장실', '현관', '통로')

NODE_ROOMS = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const payload = JSON.parse(fs.readFileSync(0, 'utf8'));
const line = re => { const m = src.match(re); if (!m) throw new Error('missing ' + re); return m[0]; };
const code = [
  line(/^const ROOM_TYPES=.*$/m),
  line(/^function validDoor\(.*$/m),
  line(/^function validRoom\(.*$/m),
  line(/^function defaultRooms\(.*$/m),
].join('\n');
const run = new Function('ROOF', 'BLDGS', 'ROOMS', 'payload', code + `
  const out = [];
  for (const b of BLDGS) {
    for (const f of b.fs) {
      const rs = defaultRooms(b.id, f);
      out.push({ b: b.id, f, allValid: rs.every(validRoom), rooms: rs.filter(r => r.id !== 'corridor') });
    }
  }
  return out;
`);
console.log(JSON.stringify(run(99, payload.buildings, payload.rooms, payload)));
"""


def parse_js_var(path, prefix):
    text = path.read_text(encoding='utf-8').strip()
    idx = text.index(prefix)
    body = text[idx + len(prefix):].strip()
    if body.endswith(';'):
        body = body[:-1].strip()
    return json.loads(body)


def load_preset(name):
    folder = PRESETS_DIR / name
    seed = json.loads((folder / 'seed.json').read_text(encoding='utf-8'))
    school = parse_js_var(folder / 'school.js', 'window.CAMPUS_SCHOOL=')
    cameras = parse_js_var(folder / 'data.js', 'window.CAMPUS_SEED =')
    return seed, school, cameras


def flatten_rooms(rooms_map):
    return [room for floors in rooms_map.values() for names in floors.values() for room in names]


def stage_preset(tmp, name):
    stage(tmp)
    folder = PRESETS_DIR / name
    shutil.copy(folder / 'seed.json', tmp / 'server/seed.json')
    for fname in ('school.js', 'data.js'):
        shutil.copy(folder / fname, tmp / 'dist' / fname)


class SamplePresets(unittest.TestCase):
    def test_presets_stage_and_pass_validate_state(self):
        """(a) 각 프리셋을 stage() 방식으로 임시 학교 폴더 시드에 넣으면 서버 validate_state를 통과한다."""
        for name in ('a', 'b', 'c'):
            with self.subTest(preset=name):
                tmp = Path(tempfile.mkdtemp(prefix=f'campusview-preset-{name}-'))
                self.addCleanup(shutil.rmtree, tmp, True)
                stage_preset(tmp, name)
                mod = load(f'campus_server_preset_{name}', tmp / 'server/server.py')
                seed, _, cameras = load_preset(name)
                loaded = mod.load_seed()
                self.assertEqual(loaded['schema'], 'campusview-v3')
                self.assertTrue(mod.validate_state(loaded))
                self.assertEqual(mod.default_structure(), seed['structure'])
                self.assertEqual(cameras, seed['cameras'])

                db_path = tmp / 'runtime/campus.sqlite3'
                db_path.parent.mkdir(exist_ok=True)
                mod.Store(db_path)
                con = sqlite3.connect(db_path)
                try:
                    stored = json.loads(con.execute('SELECT payload FROM state WHERE id=1').fetchone()[0])
                finally:
                    con.close()
                self.assertTrue(mod.validate_state(stored))
                self.assertEqual(stored['structure'], seed['structure'])

    def test_room_counts_and_excluded_non_room_spaces(self):
        """(b) rooms 합계가 A 24, B 16, C 7이며 계단·엘리베이터·복도·화장실·현관·통로는 rooms에 없다."""
        for name, expected in EXPECTED_COUNTS.items():
            with self.subTest(preset=name):
                _, school, _ = load_preset(name)
                names = flatten_rooms(school['rooms'])
                self.assertEqual(len(names), expected)
                for room in names:
                    for word in EXCLUDED_WORDS:
                        self.assertNotIn(word, room, f'{name}: {room!r} contains excluded word {word!r}')

    def test_structure_building_and_floor_keys_match_rooms(self):
        """(c) 구조 JSON의 건물·층 키와 school.js rooms 키가 정확히 일치한다."""
        for name in ('a', 'b', 'c'):
            with self.subTest(preset=name):
                seed, school, _ = load_preset(name)
                buildings = seed['structure']['buildings']
                rooms = school['rooms']
                self.assertEqual(set(rooms.keys()), {b['id'] for b in buildings})
                for b in buildings:
                    expected_floors = {str(f) for f in b['fs']}
                    self.assertEqual(set(rooms[b['id']].keys()), expected_floors, b['id'])
                    for fk, rlist in rooms[b['id']].items():
                        self.assertIsInstance(rlist, list)
                        self.assertGreater(len(rlist), 0, (b['id'], fk))
                        for r in rlist:
                            self.assertIsInstance(r, str)
                            self.assertTrue(1 <= len(r.strip()) <= 60, r)

    def test_preset_b_keeps_duplicate_pair_and_long_name(self):
        """(d) 프리셋 B는 같은 이름 실 중복 1쌍과 긴 이름이 있어도 16실이 그대로 유지된다."""
        seed, school, _ = load_preset('b')
        self.assertEqual([b['id'] for b in seed['structure']['buildings']], ['main', 'annex'])
        self.assertEqual(len(seed['structure']['connections']), 1)
        names = flatten_rooms(school['rooms'])
        self.assertEqual(len(names), 16)
        counts = Counter(names)
        dups = {k: v for k, v in counts.items() if v > 1}
        self.assertEqual(len(dups), 1, dups)
        self.assertEqual(list(dups.values()), [2], dups)
        self.assertEqual(len(set(names)), 15)
        long_names = [n for n in names if len(n) >= 20]
        self.assertTrue(long_names, 'preset B should contain a long room name')
        self.assertTrue(all(len(n) <= 60 for n in long_names), long_names)

    def test_preset_c_keeps_type_word_room_names(self):
        """(e) 프리셋 C의 '도서관'·'행정실'·'교무실'처럼 종류 단어와 같은 이름 실이 누락되지 않는다."""
        seed, school, _ = load_preset('c')
        self.assertEqual([b['id'] for b in seed['structure']['buildings']], ['main'])
        self.assertEqual(seed['structure']['buildings'][0]['fs'], [1])
        self.assertEqual(len(seed['structure']['connections']), 0)
        names = flatten_rooms(school['rooms'])
        self.assertEqual(len(names), 7)
        for required in ('도서관', '행정실', '교무실'):
            self.assertIn(required, names)

    def test_root_sample_matches_preset_a(self):
        """(f) 루트 schools/sample의 seed.json·school.js·data.js는 presets/a와 동일한 내용이다."""
        for fname in ('seed.json', 'school.js', 'data.js'):
            with self.subTest(file=fname):
                root_bytes = (SAMPLE_DIR / fname).read_bytes()
                preset_bytes = (PRESETS_DIR / 'a' / fname).read_bytes()
                self.assertEqual(root_bytes, preset_bytes)

    @unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 화면 실 생성 검증을 건너뜁니다.')
    def test_web_default_rooms_match_input_rooms(self):
        """화면 defaultRooms()가 세 프리셋의 입력 실을 누락·잘림 없이 그대로 생성한다."""
        for name, expected in EXPECTED_COUNTS.items():
            with self.subTest(preset=name):
                seed, school, _ = load_preset(name)
                payload = {'buildings': seed['structure']['buildings'], 'rooms': school['rooms']}
                res = subprocess.run(['node', '-e', NODE_ROOMS, str(WEB / 'app.js')],
                                     input=json.dumps(payload, ensure_ascii=False),
                                     capture_output=True, text=True, encoding='utf-8', timeout=60)
                self.assertEqual(res.returncode, 0, res.stderr)
                floors = json.loads(res.stdout)
                self.assertTrue(all(fl['allValid'] for fl in floors))
                generated = [r for fl in floors for r in fl['rooms']]
                non_excluded = [r for r in generated if r['type'] not in ('corridor', 'stairs', 'restroom')]
                self.assertEqual(len(generated), expected)
                self.assertEqual(len(non_excluded), expected)
                self.assertEqual([r['name'] for r in generated], flatten_rooms(school['rooms']))


if __name__ == '__main__':
    unittest.main()
