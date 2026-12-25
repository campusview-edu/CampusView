"""화면 규약(docs/UI-GUIDE.md): ui.css writes spacing, type size and radius through its variables only."""
import importlib.util
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WEB = REPO / 'app' / 'web'
TOKENS = re.compile(r'^(padding|margin|gap|row-gap|column-gap|font-size|border-radius)(-[a-z-]+)?$')


class UiRules(unittest.TestCase):
    def test_spacing_type_and_radius_use_tokens(self):
        css = re.sub(r'/\*.*?\*/', '', (WEB / 'ui.css').read_text(encoding='utf-8'), flags=re.S)
        bad = []
        for prop, value in re.findall(r'([a-z-]+)\s*:\s*([^;{}]+)', css):
            if TOKENS.match(prop):
                bad += [f'{prop}: {value}' for n in re.findall(r'(?<![\w-])(\d+(?:\.\d+)?)(?:px|rem|em)', value) if float(n) > 2]
        self.assertEqual(bad, [])

    def test_every_token_used_is_defined(self):
        css = (WEB / 'ui.css').read_text(encoding='utf-8')
        self.assertEqual(set(re.findall(r'var\((--[\w-]+)', css)) - set(re.findall(r'(--[\w-]+)\s*:', css)), set())

    def test_settings_hide_only_their_own_sections(self):
        """조회 비밀번호·새 버전 상자는 설정 칸 안에 옮겨 넣은 <section>이라, 안쪽까지 숨기면 칸이 비어 보인다."""
        home = (WEB / 'home.js').read_text(encoding='utf-8')
        self.assertIn("querySelectorAll('.hm-set-body>section')", home)
        self.assertNotIn("querySelectorAll('.hm-set-body section')", home)

    def test_phone_tables_name_every_value(self):
        """휴대폰에서는 표 머리가 사라지므로, 값만 보고 알 수 없는 칸에는 이름(data-l)이 있어야 한다."""
        for name, labels in (('devices-map.js', ('수량', '위치', '사용자', '상태')), ('devices-printer.js', ('모델', '위치', 'IP', '상태'))):
            text = (WEB / name).read_text(encoding='utf-8')
            for label in labels:
                self.assertIn(f'<td data-l="{label}">', text, name)

    def test_phone_menu_opens_whole_and_folds_after_a_choice(self):
        ui, css = ((WEB / n).read_text(encoding='utf-8') for n in ('ui.js', 'ui.css'))
        self.assertIn("if (e.target.closest('.nav')) { spread(false); reveal(); }", ui)
        self.assertIn('#navAll,#mapToolsAll{display:none}', css)
        # 「자리 찾기」는 접히는 곳이 아니라 지도 바로 위에 있어, 바로 가기로 가면 지도와 함께 보인다
        self.assertIn("document.querySelector('.map-state').insertAdjacentHTML('beforeend', '<label class=\"map-seat\">", (WEB / 'devices-map.js').read_text(encoding='utf-8'))
        for name in ('home.js', 'staff.js'):
            self.assertIn('seatFind', (WEB / name).read_text(encoding='utf-8'))

    def test_labels_have_no_pictographs(self):
        for path in [*WEB.glob('*.js'), *WEB.glob('*.html')]:
            text = path.read_text(encoding='utf-8')
            self.assertEqual(re.findall(r'[\U0001F000-\U0001FAFF▣▦▧◈◉⇧⇩⌕⎙✥]|＋ [가-힣]', text), [], path.name)

    def test_new_files_are_served_and_smoke_tested(self):
        server = (REPO / 'app/server/server.py').read_text(encoding='utf-8')
        build = (REPO / 'build/build.ps1').read_text(encoding='ascii')
        for src in re.findall(r'(?:src|href)="([\w.-]+\.(?:js|css))', (WEB / 'index.html').read_text(encoding='utf-8')):
            self.assertIn(src, server)
            self.assertIn(f"'{src}'", build)

    def test_map3d_is_wired_into_the_map_page(self):
        index = (WEB / 'index.html').read_text(encoding='utf-8')
        app = (WEB / 'app.js').read_text(encoding='utf-8')
        for needle in ('id="view3d"', 'id="stage3d"', 'id="gl3d"', 'src="map3d.js'):
            self.assertIn(needle, index)
        self.assertIn('Map3D.open()', app)
        self.assertIn('Map3D.close()', app)

    def test_both_copies_of_the_manual_match(self):
        self.assertEqual((REPO / 'docs/manual.html').read_text(encoding='utf-8'), (REPO / 'app/launchers/MANUAL-KO.html').read_text(encoding='utf-8'))


FLOOR_NODE = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const pick = (a, b) => src.slice(src.indexOf(a), src.indexOf(b));
const code = pick('const DEFAULT_LIMITS', 'function floorFromText') + src.match(/^function floorFromText.*$/m)[0] + '\n' + src.match(/^function validInteriorKey.*$/m)[0];
const run = new Function('ROOF', 'document', 'DEFAULT_STRUCTURE', 'floorName', 'floorText_', code + `
  const out = { def: { ...LIMITS }, choices: FLOOR_CHOICES.length };
  const t = () => ({ ok: [20, 21, -5, -6, 99, 0, 1.5].map(validFloor), text: ['20층', '21', '지하5층', 'b5', '지하6', '지하0', '99', '실외', '지하'].map(floorFromText),
    keys: ['A:20', 'A:21', 'A:-5', 'A:-6', 'custom-x:20', 'conn-0:20', 'conn-0:21', 'conn-0:99', 'A:99', 'A:0', 'A:01', 'hall:-1'].map(k => validInteriorKey(k, { buildings: [{ id: 'A' }, { id: 'custom-x' }, { id: 'hall' }], connections: [{}, {}] })), range: floorRangeText(), choices: FLOOR_CHOICES.length });
  out.d = t();
  applyFloorLimits({ maxFloor: 30, maxBasement: 2, maxBuildings: 60, maxInteriorKeys: 7 });
  out.n = t(); out.n.limits = { ...LIMITS };
  applyFloorLimits({ maxFloor: 'x', maxBasement: -1, maxBuildings: 1e9 });   // 엉뚱한 값은 무시
  out.bad = { ...LIMITS };
  return out;`);
console.log(JSON.stringify(run(99, { getElementById: () => null }, { buildings: [1, 2, 3, 4, 5] }, f => String(f))));
"""


class FloorLimits(unittest.TestCase):
    """층 상한은 서버(limits.py) 한 곳에서 정하고, 화면은 floorLimits로 받아 쓴다. app/web에 10/3/55/250이 남지 않는다."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('campus_limits_ui', REPO / 'app/server/limits.py')
        cls.limits = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.limits)
        cls.app = (WEB / 'app.js').read_text(encoding='utf-8')

    def test_default_before_session_equals_server_default(self):
        body = re.search(r'const DEFAULT_LIMITS=\{([^}]*)\}', self.app).group(1)
        got = {k: int(v) for k, v in re.findall(r'(\w+):(\d+)', body)}
        self.assertEqual(got, self.limits.public())

    def test_session_floor_limits_reach_the_client(self):
        self.assertIn('floorLimits', (WEB / 'sync.js').read_text(encoding='utf-8'))
        self.assertIn('applyFloorLimits', (WEB / 'sync.js').read_text(encoding='utf-8'))

    def test_no_hardcoded_floor_limits_left_in_web(self):
        index = (WEB / 'index.html').read_text(encoding='utf-8')
        for sel in ('layoutFirst', 'layoutLast', 'layoutBasement', 'recallFloor'):
            block = re.search(rf'<select id="{sel}"[^>]*>(.*?)</select>', index, flags=re.S).group(1)
            self.assertLessEqual(len(re.findall('<option', block)), 1, sel)   # 나머지는 app.js가 floorLimits로 채움
        banned = [r'length<=10&&', r'f<=10&&', r'b\.bf<=3', r'length<=55', r'length>=55', r'<=250', r'\[1-3\]\)\(\?:층', r'-\[1-3\]\|', r'\[-3,-2,-1', r'\|10\)\$']
        for pat in banned:
            self.assertNotRegex(self.app, pat)
        for name in ('devices-map.js', 'devices-printer.js'):
            js = (WEB / name).read_text(encoding='utf-8')
            self.assertNotRegex(js, r'\[0-[345]\]\$/')
            self.assertNotIn('1층~10층', js)

    @unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 층 상한 실행 시험을 건너뜁니다.')
    def test_client_validators_follow_the_limits(self):
        res = subprocess.run(['node', '-e', FLOOR_NODE, str(WEB / 'app.js')], capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr)
        o = json.loads(res.stdout)
        self.assertEqual(o['def'], self.limits.public())
        self.assertEqual(o['d']['ok'], [True, False, True, False, True, True, False])
        self.assertEqual(o['d']['text'], [20, None, -5, -5, None, None, 99, 0, -1])
        self.assertEqual(o['d']['keys'], [True, False, True, False, True, True, False, False, True, False, False, True])
        self.assertEqual(o['d']['choices'], 20 + 5 + 2)
        self.assertEqual(o['d']['range'], '지하1층~지하5층, 1층~20층')
        self.assertEqual(o['n']['limits'], {'maxFloor': 30, 'maxBasement': 2, 'roof': 99, 'outdoor': 0, 'maxBuildings': 60, 'maxConnections': 300, 'maxInteriorKeys': 7})
        self.assertEqual(o['n']['ok'], [True, True, False, False, True, True, False])   # 30층·지하2층으로 바뀐 뒤
        self.assertEqual(o['n']['choices'], 30 + 2 + 2)
        self.assertEqual(o['bad'], o['n']['limits'])

    def test_the_login_card_fits_a_phone(self):
        lock = (WEB / 'lock.html').read_text(encoding='utf8')
        rule = re.search(r'main\{[^}]*\}', lock)[0]
        self.assertIn('box-sizing:border-box', rule)        # 92vw has to hold the padding too
        self.assertIn('92vw', rule)


class Details(unittest.TestCase):
    """The small things every screen shares: saving shown on the button, checks on leaving a field, keypad, font."""
    def text(self, name):
        return (WEB / name).read_text(encoding='utf-8')

    def test_number_fields_open_a_number_keypad(self):
        for file in sorted([*WEB.glob('*.js'), WEB / 'index.html']):
            for tag in re.findall(r'<input\b[^>]*type="number"[^>]*', file.read_text(encoding='utf-8')):
                if 'min="-' not in tag:                # a telephone keypad has no minus sign
                    self.assertIn('inputmode="', tag, f'{file.name}: {tag}')

    def test_form_js_comes_before_whatever_saves(self):
        for name in ('index.html', 'lock.html', 'welcome.html'):
            first = re.search(r'<script src="/?([a-z0-9-]+\.js)', self.text(name))
            self.assertEqual(first[1], 'form.js', name)

    def test_the_page_shows_itself_even_without_scripts(self):
        self.assertIn('<body class="booting">', self.text('index.html'))
        self.assertRegex(self.text('style.css'), r'body\.booting>\*\{visibility:hidden;animation:boot-show 0s [\d.]+s forwards\}')

    def test_the_font_ships_with_its_licence(self):
        self.assertIn('SIL Open Font License', (WEB / 'fonts/SUIT-LICENSE.txt').read_text(encoding='utf-8'))
        self.assertEqual((WEB / 'fonts/SUIT-Variable.woff2').read_bytes()[:4], b'wOF2')
        for name in ('ui.css', 'lock.html'):
            self.assertIn("url('/fonts/SUIT-Variable.woff2?v=2')", self.text(name))

if __name__ == '__main__':
    unittest.main()
