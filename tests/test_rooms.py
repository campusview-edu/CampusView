"""교실 정보: 지도의 실과 교실 목록을 이름으로 맞추는 규칙(rooms.js)을 Node.js로 확인한다. 자료는 모두 가상."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = r"""
const fs = require('fs'), stub = new Proxy({}, { get: (t, k) => t[k] ??= () => {}, set: () => true });
const maps = [['a|2|1', '1학년 3반', '본관', 2], ['a|1|1', '과학실', '본관', 1], ['b|3|1', '과학실', '별관', 3], ['a|-1|1', '창고', '본관', -1], ['a|2|2', '창고', '본관', 2], ['a|1|9', '도서관', '본관', 1], ['a|1|8', '복도', '본관', 1, 'corridor']]
  .map(([key, name, building, f, type]) => ({ key, name, building, f, type: type || 'classroom' }));
globalThis.window = { addEventListener() {}, CampusUI: { h: s => s, el: () => stub }, CampusDeviceMap: { roomList: () => maps } };
globalThis.document = { body: { insertAdjacentHTML() {} }, addEventListener() {} };
eval(fs.readFileSync(process.argv[1], 'utf8'));
const R = window.CampusRooms, recs = [{ id: '1', name: '1-3 교실', use: '1학년 3반' }, { id: '2', name: '과학실', building: '별관', floor: '3층' }, { id: '3', name: '창고' }, { id: '4', name: '창고', floor: '지하 1층' }, { id: '5', name: '체육관' }, { id: '6', name: '무한상상실', use: '과학실' }];
R.use(recs);
console.log(JSON.stringify({ cls: ['1학년 3반', '1-3 교실', '1-3', '3학년 교무실', '과학실', '12학년 1반'].map(R.classOf), pair: recs.map(R.pair),
  back: maps.map(m => R.recordFor(m)?.id || ''), search: R.searchItems(recs).map(x => x.t + '/' + x.d) }));
"""


@unittest.skipUnless(shutil.which('node'), 'Node.js가 필요합니다')
class Pairing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        run = subprocess.run(['node', '-e', SCRIPT, str(REPO / 'app/web/rooms.js')], capture_output=True, text=True, encoding='utf-8', timeout=30)
        assert run.returncode == 0, run.stderr
        cls.out = json.loads(run.stdout)

    def test_class_names_written_differently_are_the_same_room(self):
        self.assertEqual(self.out['cls'], ['1-3', '1-3', '1-3', '', '', '12-1'])
        self.assertEqual(self.out['pair'][0], ['a|2|1'])

    def test_same_name_is_settled_by_building_and_floor_or_left_open(self):
        self.assertEqual(self.out['pair'][1], ['b|3|1'])
        self.assertEqual(self.out['pair'][2], ['a|-1|1', 'a|2|2'], 'two places and nothing to tell them apart: the person chooses')
        self.assertEqual(self.out['pair'][3], ['a|-1|1'])
        self.assertEqual(self.out['pair'][4:], [[], []], 'a use that is not a class does not make a match')

    def test_map_rooms_find_their_record_only_when_it_is_the_only_one(self):
        self.assertEqual(self.out['back'], ['1', '', '2', '', '3', '', ''])

    def test_search_lists_a_paired_room_once_and_skips_corridors(self):
        names = [x.split('/')[0] for x in self.out['search']]
        self.assertEqual(names.count('1-3 교실') + names.count('1학년 3반'), 1)
        self.assertIn('도서관', names)
        self.assertNotIn('복도', names)


class SampleSchool(unittest.TestCase):
    def test_sample_rooms_are_on_the_sample_map(self):
        text = (REPO / 'schools/sample/school.js').read_text(encoding='utf-8')
        school = json.loads(text[text.index('{'):text.rindex('}') + 1])
        drawn = {n.replace(' ', '') for floor in school['rooms']['main'].values() for n in floor}
        rooms = json.loads((REPO / 'schools/sample/staff-seed.json').read_text(encoding='utf-8'))['room']
        off = [r['name'] for r in rooms if not {r['name'].replace(' ', ''), r.get('use', '').replace(' ', '')} & drawn]
        self.assertEqual(off, ['체육관'], 'the gym shows what a room without a place on the map looks like')


if __name__ == '__main__':
    unittest.main()
