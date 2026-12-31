"""첫 접속·내려받기 경고 안내, 접속 안내문 복사(localhost 제외), 1.2.16 실행 방식 안내 검증.

Standard library only:  python -m unittest tests/test_warning_guide.py -v
"""
import importlib.util
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WEB = REPO / 'app' / 'web'

GUIDE_NODE = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const start = src.indexOf('const address = (name, info) =>');
const end = src.indexOf('function paintGuide()');
if (start < 0 || end < 0 || end <= start) throw new Error('helpers not found');
const code = src.slice(start, end);
const api = new Function('location', code + '\nreturn { address, isLocalHost, parseGuideAddress, defaultGuideUrl, buildAccessGuide };')(
  { hostname: 'localhost', origin: 'http://localhost:8766' }
);
const infoPlain = { names: [], port: 8766, https: false, lan: true };
const infoNamed = { names: [{ name: 'xn--9i1b74a22c91a.home.arpa', label: '가상고현황판.home.arpa' }], port: 8766, https: false, lan: true };
const infoHttps = { names: [], port: 8766, https: true, lan: true };
const infoHttpsNamed = { names: [{ name: 'board.home.arpa', label: 'board.home.arpa' }], port: 8766, https: true, lan: true };
const out = {
  localHosts: ['localhost', 'LOCALHOST.', 'sub.localhost', '127.0.0.1', '127.0.1.5', '::1', '[::1]', '0.0.0.0', ''].map(api.isLocalHost),
  nonLocalHosts: ['192.168.0.20', '10.1.2.3', 'board.home.arpa'].map(api.isLocalHost),
  defaults: {
    localEmpty: api.defaultGuideUrl(infoPlain, { hostname: 'localhost', origin: 'http://localhost:8766' }),
    loopbackEmpty: api.defaultGuideUrl(infoPlain, { hostname: '127.0.0.1', origin: 'http://127.0.0.1:8766' }),
    localNamed: api.defaultGuideUrl(infoNamed, { hostname: 'localhost', origin: 'http://localhost:8766' }),
    lanIp: api.defaultGuideUrl(infoPlain, { hostname: '192.168.0.20', origin: 'http://192.168.0.20:8766' }),
    httpsNamed: api.defaultGuideUrl(infoHttpsNamed, { hostname: 'localhost', origin: 'https://localhost:8766' }),
  },
  guides: {
    localhost: api.buildAccessGuide('http://localhost:8766', infoPlain, '샘플고'),
    loopback: api.buildAccessGuide('http://127.0.0.1:8766', infoPlain, '샘플고'),
    ipv6Loopback: api.buildAccessGuide('http://[::1]:8766', infoPlain, '샘플고'),
    empty: api.buildAccessGuide('', infoPlain, '샘플고'),
    lanIp: api.buildAccessGuide('http://192.168.0.20:8766', infoPlain, '샘플고'),
    koreanName: api.buildAccessGuide('http://가상고현황판.home.arpa:8766', infoNamed, '샘플고'),
    httpsLanIp: api.buildAccessGuide('https://192.168.0.20:8766', infoHttps, '샘플고'),
    httpsBareHost: api.buildAccessGuide('192.168.0.20:8766', infoHttps, '샘플고'),
    httpsNamed: api.buildAccessGuide('https://board.home.arpa:8766', infoHttpsNamed, '샘플고'),
  },
};
console.log(JSON.stringify(out));
"""


def read_text(path):
    return path.read_text(encoding='utf-8')


class WarningGuideText(unittest.TestCase):
    """로그인 화면, 트레이 설치 창, 접속 안내문, 매뉴얼의 경고 안내 문구와 안전 규칙 확인."""

    def assert_has_all_four_warnings(self, text, label):
        for needle in (
            '주의 요함',
            '안전하지 않음',
            'http',
            '이 사이트는 보안 연결을 지원하지 않습니다',
            '사이트 계속 방문',
            'Edge',
            '…',
            '유지',
            'Windows의 PC 보호',
            '추가 정보',
            '실행',
            '버전마다',
            '학교에서 알려 준 주소일 때만',
        ):
            self.assertIn(needle, text, f'{label}: missing {needle!r}')

    def assert_never_disables_security(self, text, label):
        for pat in (
            r'보안\s*기능을?\s*끄(?!지)',
            r'보안\s*기능\s*해제',
            r'스마트스크린을?\s*끄(?!지)',
            r'SmartScreen을?\s*끄(?!지)',
            r'방화벽을?\s*끄(?!지)',
            r'백신을?\s*끄(?!지)',
            r'실시간\s*보호를?\s*끄(?!지)',
        ):
            self.assertNotRegex(text, pat, f'{label}: must not tell users to disable security ({pat})')

    def test_login_screen_has_collapsible_warning_guide_near_tray(self):
        lock = read_text(WEB / 'lock.html')
        # 기존 시험(test_server_names.py)이 확인하는 트레이 링크 마크업을 유지해야 한다.
        self.assertIn('id="tray" class="tray" hidden><a href="/CampusTray.exe" download>', lock)
        m = re.search(r'<details[^>]*id="warnGuide"[^>]*>(.*?)</details>', lock, flags=re.S)
        self.assertIsNotNone(m, 'lock.html must have a collapsible <details id="warnGuide">')
        self.assertNotIn(' open', m.group(0).split('>', 1)[0], 'warning guide should start collapsed')
        self.assertLess(lock.index('id="tray"'), lock.index('id="warnGuide"'))
        self.assert_has_all_four_warnings(m.group(1), 'lock.html')
        self.assert_never_disables_security(lock, 'lock.html')
        # CSP 위반 방지: 인라인 스크립트와 인라인 이벤트 핸들러 금지
        for script_tag in re.findall(r'<script\b[^>]*>(.*?)</script>', lock, flags=re.S | re.I):
            self.assertEqual(script_tag.strip(), '', 'lock.html must not contain inline scripts')
        self.assertNotRegex(lock, r'\bon[a-z]+\s*=', 'lock.html must not contain inline event handlers')

    def test_staff_login_modal_has_collapsible_warning_guide_near_tray(self):
        staff = read_text(WEB / 'staff.js')
        m = re.search(r'id="slTray".*?<details class="warn-guide">(.*?)</details>', staff, flags=re.S)
        self.assertIsNotNone(m, 'staff.js #slTray must have a collapsible warning guide')
        self.assert_has_all_four_warnings(m.group(1), 'staff.js')
        self.assert_never_disables_security(m.group(1), 'staff.js')

    def test_tray_and_reminders_refine_existing_notice_without_duplication(self):
        for name in ('tray.js', 'reminders.js'):
            text = read_text(WEB / name)
            self.assertEqual(text.count('Windows의 PC 보호'), 1, f'{name} should not duplicate Windows PC 보호 notice')
            for needle in ('Edge', '…', '유지', '추가 정보', '실행', '버전마다', '학교에서 알려 준 주소일 때만'):
                self.assertIn(needle, text, f'{name}: missing {needle!r}')
            self.assert_never_disables_security(text, name)

    def test_admin_address_section_has_copyable_guide_and_localhost_guard(self):
        home = read_text(WEB / 'home.js')
        sec = re.search(r'<section data-sec="address"[^>]*>(.*?)</section>', home, flags=re.S)
        self.assertIsNotNone(sec)
        for needle in ('id="snGuideBox"', 'id="snGuideUrl"', 'id="snGuideWarn"', 'id="snGuideText"', 'id="snGuideCopy"'):
            self.assertIn(needle, sec.group(1))
        self.assertIn('window.CampusUI.copy(', home)
        self.assert_has_all_four_warnings(home, 'home.js')
        self.assert_never_disables_security(home, 'home.js')

    @unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 접속 안내문 실행 시험을 건너뜁니다.')
    def test_access_guide_excludes_localhost_and_formats_lan_address(self):
        res = subprocess.run(['node', '-e', GUIDE_NODE, str(WEB / 'home.js')], capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertTrue(all(data['localHosts']), data['localHosts'])
        self.assertFalse(any(data['nonLocalHosts']), data['nonLocalHosts'])
        self.assertEqual(data['defaults']['localEmpty'], '')
        self.assertEqual(data['defaults']['loopbackEmpty'], '')
        self.assertEqual(data['defaults']['localNamed'], 'http://가상고현황판.home.arpa:8766')
        self.assertEqual(data['defaults']['lanIp'], 'http://192.168.0.20:8766')
        self.assertEqual(data['defaults']['httpsNamed'], 'https://board.home.arpa:8766')

        for key in ('localhost', 'loopback', 'ipv6Loopback', 'empty'):
            g = data['guides'][key]
            self.assertFalse(g['ok'], key)
            self.assertEqual(g['text'], '', key)
            self.assertNotIn('localhost', g['text'].lower())
            self.assertNotIn('127.0.0.1', g['text'])
            self.assertIn('다른 PC에서 쓸', g['warning'], key)

        for key, expected_url in (('lanIp', 'http://192.168.0.20:8766'), ('koreanName', 'http://가상고현황판.home.arpa:8766')):
            g = data['guides'][key]
            self.assertTrue(g['ok'], key)
            self.assertEqual(g['warning'], '', key)
            self.assertIn(expected_url, g['text'], key)
            self.assertNotIn('localhost', g['text'].lower(), key)
            self.assertNotIn('127.0.0.1', g['text'], key)
            self.assert_has_all_four_warnings(g['text'], key)
            self.assert_never_disables_security(g['text'], key)

        for key, expected_url in (
            ('httpsLanIp', 'https://192.168.0.20:8766'),
            ('httpsBareHost', 'https://192.168.0.20:8766'),
            ('httpsNamed', 'https://board.home.arpa:8766'),
        ):
            g = data['guides'][key]
            self.assertTrue(g['ok'], key)
            self.assertEqual(g['warning'], '', key)
            self.assertIn(expected_url, g['text'], key)
            self.assertNotIn('http 주소라서', g['text'], key)
            self.assertNotIn('보안 연결을 지원하지 않습니다', g['text'], key)
            self.assertNotIn('사이트 계속 방문', g['text'], key)
            for needle in ('인증서', '[고급]', '계속', '학교에서 알려 준 주소일 때만', 'Edge', '…', '유지', 'Windows의 PC 보호', '추가 정보', '실행', '버전마다'):
                self.assertIn(needle, g['text'], f'{key}: missing {needle!r}')
            self.assert_never_disables_security(g['text'], key)

    def test_manual_has_warning_guide_and_new_launcher_behavior(self):
        manual = read_text(REPO / 'docs/manual.html')
        launcher_manual = read_text(REPO / 'app/launchers/MANUAL-KO.html')
        self.assertEqual(manual, launcher_manual, 'docs/manual.html and app/launchers/MANUAL-KO.html must be identical')
        self.assert_has_all_four_warnings(manual, 'docs/manual.html')
        self.assert_never_disables_security(manual, 'docs/manual.html')
        self.assertIn('보안 기능을 끄지', manual)
        for needle in (
            '바탕화면',
            'CampusView.exe',
            '검은 창 없이',
            '주소창 없는 전용 창(Edge)',
            '20초',
            '시계 옆 아이콘만 보',
            '시계 옆',
            '[열기]',
            '[다른 PC에서 접속 허용]',
            '[끄기]',
            '전용 창을 닫아도 서버는 켜져',
            '창만 다시 열',
            '문제 해결용',
            '1.2.15에서 [지금 업데이트]',
            '검은 창이 잠깐 떴다가 사라',
            '서버를 끈 채 설치 파일',
            '(1.2.7)',
            '(1.2.8)',
        ):
            self.assertIn(needle, manual, f'docs/manual.html: missing {needle!r}')
        for stale in ('서버 창을 닫고', '서버 실행 창이 켜져 있는지', '서버 실행 창 제목'):
            self.assertNotIn(stale, manual, f'docs/manual.html still has stale text: {stale!r}')

    def test_text_guides_match_new_launcher_behavior(self):
        for rel in ('app/launchers/INSTALL-KO.txt', 'app/launchers/MANUAL-KO.txt'):
            text = read_text(REPO / rel)
            for needle in (
                'CampusView.exe',
                '시계 옆',
                '[열기]',
                '[다른 PC에서 접속 허용]',
                '[끄기]',
                '20초',
                'Windows의 PC 보호',
                '문제 해결용',
                '1.2.15에서 [지금 업데이트]',
                '검은 창이 잠깐 떴다가 사라',
            ):
                self.assertIn(needle, text, f'{rel}: missing {needle!r}')
            for stale in ('01-Start-Local.cmd를 더블클릭', '서버 실행 창이 켜져 있는지'):
                self.assertNotIn(stale, text, f'{rel} still has stale text: {stale!r}')
            self.assert_never_disables_security(text, rel)

    def test_web_ui_matches_new_launcher_behavior(self):
        setup = read_text(WEB / 'setup.js')
        home = read_text(WEB / 'home.js')
        access = read_text(WEB / 'access.js')
        for stale in ('검은 창', '현황판 시작 (학교망 공유)'):
            self.assertNotIn(stale, setup)
            self.assertNotIn(stale, home)
            self.assertNotIn(stale, access)
        self.assertIn('[다른 PC에서 접속 허용]', setup)
        self.assertIn('[다른 PC에서 접속 허용]', home)
        self.assertIn('시계 옆', access)

    def test_changelog_has_1_2_16_entry(self):
        changelog = read_text(REPO / 'CHANGELOG.md')
        self.assertIn('## [1.2.16] — 2026-12-31', changelog)
        self.assertLess(changelog.index('## [1.2.16] — 2026-12-31'), changelog.index('## [1.2.15]'))
        spec = importlib.util.spec_from_file_location('campus_release_notes_wg', REPO / 'build/release_notes.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        section = mod.notes(changelog, '1.2.16')
        for needle in (
            'CampusView.exe',
            '전용 창(Edge)',
            '20초',
            '[다른 PC에서 접속 허용]',
            '[끄기]',
            '1.2.15에서 [지금 업데이트]',
            '검은 창이 잠깐 떴다가 사라',
            '접속 안내문',
            'localhost',
            'Windows의 PC 보호',
        ):
            self.assertIn(needle, section, f'CHANGELOG 1.2.16 missing {needle!r}')


if __name__ == '__main__':
    unittest.main()
