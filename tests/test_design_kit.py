"""Design kit: every sample school keeps the same room count in input, 2D and 3D."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[1] / 'design-kit'
NODE = shutil.which('node')
sys.path.insert(0, str(KIT.parent / 'app/server'))
import server  # noqa: E402

# Turns AI answers into app data twice: into an empty school, then over the result itself.
CONVERT = r'''
const fs = require('fs'); global.window = {}; require(process.argv[1]);
const { toCampus, PROMPT } = window.CampusAISchool, md = fs.readFileSync(process.argv[2], 'utf8'), out = { prompt: PROMPT };
const state = m => ({ schema: 'campusview-v3', cameras: [], structure: m.structure, interiors: m.interiors });
const first = toCampus(md, null, 'one'), roomsFor = (b, f) => first.interiors[b + ':' + f] || [];
const again = toCampus(md, { structure: first.structure, roomsFor }, 'two');
const other = toCampus({ buildings: [{ id: first.structure.buildings[0].id, name: '새 건물', fs: [1], rooms: { 1: ['과학실', '과학실', '기계실', '체육관', '교무실'] } }] }, { structure: first.structure, roomsFor }, 'three');
const big = toCampus({ site: { x: 0, y: 0, w: 390, d: 200 }, buildings: [{ name: '가', x: 300, y: 10, w: 77.7, d: 13, rooms: { 1: ['1-1'], '-1': ['창고'] } }] }, null, 'four');
Object.assign(out, { rooms: [first, again, other, big].map(m => m.rooms), states: [first, again, other, big].map(state), notes: [first, again, other, big].map(m => m.notes) });
out.errors = ['그냥 글', '{"buildings":[]}', '{"buildings":[{"name":"본관"}]}'].map(t => { try { toCampus(t, null, 'x'); return ''; } catch (e) { return e.message; } });
console.log(JSON.stringify(out));
'''

# 꺾인 통로: 겹치지 않고 이어져야 하고, 자리가 없으면 이유를 알려야 한다.
ROUTE = r'''
global.window = {}; require(process.argv[1]); const { linkRoute, toCampus } = window.CampusAISchool, site = { x: 0, y: 0, w: 200, d: 200 }, out = {};
const A = { x: 10, y: 10, w: 40, d: 12 }, B = { x: 70, y: 50, w: 20, d: 20 }, over = (p, q) => p.x < q.x + q.w - .011 && q.x < p.x + p.w - .011 && p.y < q.y + q.d - .011 && q.y < p.y + p.d - .011, touch = (p, q) => p.x <= q.x + q.w + .02 && q.x <= p.x + p.w + .02 && p.y <= q.y + q.d + .02 && q.y <= p.y + p.d + .02;
const good = (r, a, b, avoid) => r.every((q, i) => q.w >= 1 && q.d >= 1 && ![a, b, ...avoid].some(o => over(q, o)) && r.every((z, j) => i === j || !over(q, z)) && (!i || touch(q, r[i - 1]))) && touch(r[0], a) && touch(r[r.length - 1], b);
out.shapes = [['s', 'w'], ['s', 'n'], ['n', 'n'], ['w', 'e']].map(([p, q]) => { const r = linkRoute(A, p, B, q, { site }); return [r.length, good(r, A, B, [])]; });
const wall = { x: 25, y: 26, w: 60, d: 14 }, round = linkRoute(A, 's', B, 'n', { site, avoid: [wall] }); out.around = good(round, A, B, [wall]);
try { linkRoute(A, 's', { x: 10, y: 24, w: 40, d: 12 }, 's', { site: { x: 10, y: 10, w: 40, d: 26 } }); out.blocked = ''; } catch (e) { out.blocked = e.message; }
const m = toCampus({ site, buildings: [{ id: 'a', name: '본관', ...A, rooms: { 1: ['1-1'], 2: ['2-1'] } }, { id: 'b', name: '별관', ...B, rooms: { 1: ['과학실'], 2: ['도서관'] } }], connections: [{ from: 'a', to: 'b', fs: [2] }] }, null, 'x');
out.rooms = m.rooms; out.links = m.structure.connections; out.state = { schema: 'campusview-v3', cameras: [], structure: m.structure, interiors: m.interiors };
console.log(JSON.stringify(out));
'''


def node_version():
    if not NODE:
        return (0, 0)
    m = re.match(r'v(\d+)\.(\d+)', subprocess.run([NODE, '-v'], capture_output=True, text=True).stdout)
    return (int(m[1]), int(m[2])) if m else (0, 0)


@unittest.skipUnless(node_version() >= (22, 15), 'Node 22.15+ required')
class DesignKitTest(unittest.TestCase):
    def run_tool(self, *args):
        r = subprocess.run([NODE, *map(str, args)], capture_output=True, text=True, encoding='utf-8', timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def test_sample_counts_match(self):
        out = self.run_tool(KIT / 'tools/check.mjs')
        for n in (40, 24, 16, 7):
            self.assertIn(f'입력 {n} · 도면 {n} · 3D {n}실', out)

    def test_campusview_backup_opens_as_is(self):
        # 8 floors, basements, two touching blocks (L-shape), bridge, duplicate and long names
        out = self.run_tool(KIT / 'tools/check.mjs', KIT / 'schools/campus-export.json')
        self.assertIn('입력 10 · 도면 10 · 3D 10실', out)
        self.assertNotIn('겹쳐', out)
        self.assertNotIn('빠집니다', out)

    def test_presets_match_repository_samples(self):
        self.run_tool(KIT / 'tools/sync-presets.mjs', '--check')

    def test_prompt_example_passes(self):
        out = self.run_tool(KIT / 'tools/check.mjs', KIT / 'PROMPT.md')
        self.assertIn('입력 14 · 도면 14 · 3D 14실', out)
        self.assertNotIn('보정', out)

    def test_school_data_is_found_inside_a_web_page(self):
        # some AIs answer with a whole renderer page instead of JSON; only the data is used, no code runs
        example = re.search(r'```json\n(.*?)```', (KIT / 'PROMPT.md').read_text(encoding='utf-8'), re.S)[1]
        page = '<html><style>a{b:c}</style><script>const P = {a: {b: 1}};\nconst DATA = ' + example + ';\nfunction f() { return `${1}`; }</script></html>'
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'answer.html'
            path.write_text(page, encoding='utf-8')
            self.assertIn('입력 14 · 도면 14 · 3D 14실', self.run_tool(KIT / 'tools/check.mjs', path))

    def test_app_bundle_matches_kit(self):
        self.run_tool(KIT / 'tools/sync-app.mjs', '--check')
        self.assertIn("'/ai-school.js'", (KIT.parent / 'app/server/server.py').read_text(encoding='utf-8'))
        self.assertIn("'ai-school.js'", (KIT.parent / 'build/build.ps1').read_text(encoding='utf-8-sig'))

    def test_ai_answer_becomes_valid_app_data(self):
        out = json.loads(self.run_tool('-e', CONVERT, KIT.parent / 'app/web/ai-school.js', KIT / 'PROMPT.md'))
        self.assertEqual(out['rooms'], [14, 14, 5, 2])
        self.assertTrue(all(server.validate_state(s) for s in out['states']))
        for state, rooms in zip(out['states'], out['rooms']):
            drawn = [r for rs in state['interiors'].values() for r in rs if r['type'] in ('classroom', 'office', 'other') and r['name'] != '승강기']
            self.assertEqual(len(drawn), rooms)
        first, again, other, big = out['states']
        live = lambda s: [b['id'] for b in s['structure']['buildings'] if not b.get('deleted')]
        # same names keep their ids, so seats and furniture stay with the room
        self.assertEqual(live(first), live(again))
        self.assertEqual(first['interiors'], again['interiors'])
        # an AI id that happens to match another building must not take over its rooms
        self.assertFalse(set(live(first)) & set(live(other)))
        self.assertTrue(all(len(b['id']) <= 20 for b in other['structure']['buildings']))
        kinds = {r['name']: r['type'] for rs in other['interiors'].values() for r in rs}
        self.assertEqual([kinds[n] for n in ('과학실', '기계실', '체육관', '교무실')], ['classroom', 'other', 'other', 'office'])
        self.assertEqual(big['structure']['site']['w'], 300)
        self.assertTrue(any('줄였습니다' in n for n in out['notes'][3]))
        self.assertTrue(all(out['errors']))
        self.assertNotIn('한빛', out['prompt'])
        self.assertIn('화면을 만들지 마세요', out['prompt'])

    def test_corridors_bend_when_walls_do_not_face(self):
        import server
        out = json.loads(self.run_tool('-e', ROUTE, KIT.parent / 'app/web/ai-school.js'))
        self.assertEqual([n for n, ok in out['shapes'] if ok][:3], [2, 3, 3])
        self.assertTrue(all(ok for _, ok in out['shapes']))
        self.assertTrue(out['around'])
        self.assertIn('자리가 없습니다', out['blocked'])
        # one corridor stays one id, and its pieces do not count as rooms
        self.assertGreater(len(out['links']), 1)
        self.assertEqual(len({c['id'] for c in out['links']}), 1)
        self.assertEqual(out['rooms'], 4)
        self.assertTrue(server.validate_state(out['state']))

    def test_broken_input_survives(self):
        self.run_tool(KIT / 'tools/check.mjs', '--fuzz', 60)


if __name__ == '__main__':
    unittest.main()
