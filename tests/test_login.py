"""Automatic tests for 1.2.8: the first-screen login window (교직원·조회 비밀번호·관리자, 「로그인 없이 보기」),
staff sign-in by name, the view lock saving, and what the tray program needs from the server (download and updates).

Standard library only:  python -m unittest discover -s tests -v
"""
import re
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_staff import INITIAL, REPO, Base  # noqa: E402

WEB = REPO / 'app/web'


class LoginWindow(Base):
    def tearDown(self):
        a = self.admin()
        a.post('/api/login-screen', {'show': True})
        a.post('/api/view-lock', {'enabled': False})

    def page(self, c):
        status, body = c.get('/')
        self.assertEqual(status, 200)
        return 'lock' if b'lock.js' in body else 'board' if b'school.js' in body else '?'

    def test_shown_first_by_default(self):
        self.assertEqual(self.page(self.client()), 'lock')
        self.assertTrue(self.client().get('/api/session')[1]['loginScreen'])

    def test_skipped_without_login(self):
        c = self.client()
        c.cookies['campusview_guest'] = '1'
        self.assertEqual(self.page(c), 'board')

    def test_skipped_when_signed_in(self):
        self.assertEqual(self.page(self.admin()), 'board')
        self.set_initial()
        c, status, out = self.staff_login('T003', INITIAL, new='own-password-3')
        self.assertEqual(status, 200, out)
        self.assertEqual(self.page(c), 'board')

    def test_school_can_turn_it_off(self):
        a = self.admin()
        self.assertEqual(self.client().post('/api/login-screen', {'show': False})[0], 401)
        self.assertEqual(a.post('/api/login-screen', {'show': 'no'})[0], 400)
        self.assertEqual(a.post('/api/login-screen', {'show': False})[0], 200)
        self.assertEqual(self.page(self.client()), 'board')
        self.assertFalse(self.client().get('/api/session')[1]['loginScreen'])

    def test_with_view_lock_guest_cookie_is_not_enough(self):
        a = self.admin()
        self.assertEqual(a.post('/api/view-lock', {'enabled': True, 'password': 'view-pass-1'})[0], 200)
        c = self.client()
        c.cookies['campusview_guest'] = '1'
        self.assertEqual(self.page(c), 'lock')
        self.assertEqual(c.get('/api/state')[0], 401)
        self.assertEqual(c.post('/api/view-login', {'password': 'view-pass-1'})[0], 200)
        self.assertEqual(self.page(c), 'board')

    def test_with_view_lock_and_window_off_lock_page_still_shown(self):
        a = self.admin()
        a.post('/api/login-screen', {'show': False})
        a.post('/api/view-lock', {'enabled': True, 'password': 'view-pass-1'})
        self.assertEqual(self.page(self.client()), 'lock')

    def test_view_lock_needs_a_password_to_turn_on(self):
        a = self.admin()
        a.call('POST', '/api/view-lock', {'enabled': False})
        with sqlite3.connect(self.db_path) as db:
            db.execute("DELETE FROM settings WHERE key='viewLock'")
        db.close()
        status, out = a.post('/api/view-lock', {'enabled': True})
        self.assertEqual(status, 400)
        self.assertEqual(a.post('/api/view-lock', {'enabled': True, 'password': 'view-pass-2'})[1], {'viewLocked': True})
        self.assertTrue(self.client().get('/api/session')[1]['viewLocked'])


class StaffByName(Base):
    # the sample staff list has two teachers called 이나래 (T002, T012)

    def by_name(self, name, password, new=None, sid=None):
        c = self.client()
        body = {'staffId': sid} if sid else {'name': name}
        body['password'] = password
        if new:
            body['newPassword'] = new
        status, out = c.post('/api/staff/login', body, csrf='')
        return c, status, out

    def test_unique_name_first_registration(self):
        self.set_initial()
        _, status, out = self.by_name('박다온', 'wrong-one')
        self.assertEqual(status, 401)
        _, status, out = self.by_name(' 박다온 ', INITIAL)
        self.assertEqual((status, out), (200, {'needNewPassword': True}))
        c, status, out = self.by_name('박다온', INITIAL, new='dahon-password')
        self.assertEqual(status, 200, out)
        self.assertEqual(out['staff']['id'], 'T003')
        self.assertEqual(self.by_name('박다온', 'dahon-password')[1], 200)
        self.assertEqual(self.by_name('박다온', INITIAL)[1], 401)

    def test_unknown_name_says_nothing_more(self):
        self.set_initial()
        status, out = self.by_name('없는사람', INITIAL)[1:]
        self.assertEqual(status, 401)
        self.assertEqual(out['error'], '이름 또는 비밀번호가 일치하지 않습니다.')

    def test_same_name_choose_only_after_initial_password(self):
        self.set_initial()
        status, out = self.by_name('이나래', 'guessing')[1:]
        self.assertEqual(status, 401)
        self.assertNotIn('choose', out)
        status, out = self.by_name('이나래', INITIAL)[1:]
        self.assertEqual(status, 200)
        self.assertEqual(sorted(x['id'] for x in out['choose']), ['T002', 'T012'])
        self.assertEqual(set(out['choose'][0]), {'id', 'dept', 'subject'})
        _, status, out = self.by_name(None, INITIAL, new='narae-twelve-pw', sid='T012')
        self.assertEqual(status, 200, out)
        # T012 has its own password now; the name and that password find T012 among the two
        _, status, out = self.by_name('이나래', 'narae-twelve-pw')
        self.assertEqual((status, out['staff']['id']), (200, 'T012'))
        # T002 is the only one left to register, so the initial password goes straight to it
        status, out = self.by_name('이나래', INITIAL)[1:]
        self.assertEqual((status, out), (200, {'needNewPassword': True}))

    def test_bad_input(self):
        for body in ({'name': '', 'password': 'x'}, {'name': 'x' * 41, 'password': 'x'}, {'name': 3, 'password': 'x'}):
            self.assertEqual(self.client().post('/api/staff/login', body, csrf='')[0], 400, body)


class Tray(Base):
    def test_version_tells_about_the_tray(self):
        out = self.client().get('/api/version')[1]
        self.assertIn('tray', out)
        self.assertFalse(out['tray'])                     # no CampusTray.exe in a test folder
        self.assertIsNone(out['trayVersion'])
        exe = self.tmp / 'dist/CampusTray.exe'
        exe.write_bytes(b'MZ' + b'\0' * 100)
        try:
            out = self.client().get('/api/version')[1]
            self.assertTrue(out['tray'])
            self.assertEqual(out['trayVersion'], out['version'])
            self.assertEqual(self.client().get('/CampusTray.exe')[0], 200)
        finally:
            exe.unlink()

    def test_page_has_tray_prompt(self):
        self.assertEqual(self.client().get('/tray.js')[0], 200)
        index = (WEB / 'index.html').read_text(encoding='utf-8')
        self.assertIn('tray.js', index)
        js = (WEB / 'tray.js').read_text(encoding='utf-8')
        for word in ('받기', '나중에', '다시 묻지 않기', 'Windows NT', "open('pc')", '업무데스크 오르빗', 'github.com/sced9120/work-dashboard/releases/latest'):
            self.assertIn(word, js)
        self.assertLess(index.index('traychoice.js'), index.index('"tray.js'))       # tray.js puts the two boxes in its window
        choice = (WEB / 'traychoice.js').read_text(encoding='utf-8')
        for word in ("box('tray'", "box('orbit'", '모두 무료', '본인의 API 키로 쓰는 부분 유료', '쓴 만큼의 요금은 키를 만든 선생님에게', '그림 멈추기'):
            self.assertIn(word, choice)
        css = (WEB / 'ui.css').read_text(encoding='utf-8')
        still, moving = css.split('@media(prefers-reduced-motion:no-preference){\n  .tv-a', 1)
        self.assertNotIn('animation:tv-', still)             # a PC with motion turned off gets a still picture
        self.assertEqual(set(re.findall(r'animation:(tv-[\w-]+)', css)), set(re.findall(r'@keyframes (tv-[\w-]+)', css)))
        self.assertIn("campus-staff-login", (WEB / 'staff.js').read_text(encoding='utf-8'))
        self.assertIn('알림 프로그램 받기', (WEB / 'home.js').read_text(encoding='utf-8'))


class Files(unittest.TestCase):
    def read(self, rel):
        return (REPO / rel).read_text(encoding='utf-8')

    def test_lock_page_tabs(self):
        html = self.read('app/web/lock.html')
        for tab in ('data-tab="staff"', 'data-tab="view"', 'data-tab="admin"', 'id="guest"', '로그인 없이 보기'):
            self.assertIn(tab, html)
        js = self.read('app/web/lock.js')
        self.assertIn("'/api/staff/login'", js)
        self.assertIn('campusview_guest', js)

    def test_view_lock_turns_on_with_password(self):
        js = self.read('app/web/access.js')
        self.assertIn("enabled = el('viewLockOn').checked || !!password", js)
        self.assertIn('viewLockState', js)
        self.assertIn('loginScreenOn', js)

    def test_tray_updates_itself(self):
        cs = self.read('app/tray/CampusTray.cs')
        for part in ('class Updater', '"/api/version"', '"/CampusTray.exe"', '--updated', 'FileVersionInfo', '.old'):
            self.assertIn(part, cs)
        ps = self.read('build/build-tray.ps1')
        self.assertIn('[string]$Version', ps)
        self.assertIn('BuildInfo', ps)
        self.assertRegex(self.read('build/build.ps1'), r"build-tray\.ps1'\) -Out .* -Version \$Version")
        for rel in ('build/build-tray.ps1', 'build/build.ps1'):
            self.assertIsNone(re.search(r'[^\x00-\x7f]', self.read(rel)), rel)

    def test_smoke_test_gets_past_the_login_window(self):
        self.assertIn('campusview_guest=1', self.read('build/build.ps1'))


if __name__ == '__main__':
    unittest.main()
