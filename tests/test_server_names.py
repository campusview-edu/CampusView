"""Automatic tests for the campus-only server names, and what an administrator-only browser sees.

Standard library only:  python -m unittest discover -s tests -v
All names here are made up.
"""
import http.client
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_staff import ADMIN, INITIAL, REPO, Base  # noqa: E402

WEB = REPO / 'app/web'
KOREAN = '가상고현황판.home.arpa'
ASCII = 'xn--' + '가상고현황판'.encode('punycode').decode() + '.home.arpa'


class Names(Base):
    def setUp(self):
        super().setUp()
        self.a = self.admin()

    def tearDown(self):
        for n in self.a.get('/api/server-names')[1]['names']:
            self.a.post('/api/server-names', {'remove': n['name']})
        self.a.post('/api/view-lock', {'enabled': False})

    def raw(self, method, path, host, origin=None, body=None, client=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
        headers = {'Host': host}
        if client:
            headers['Cookie'] = '; '.join(f'{k}={v}' for k, v in client.cookies.items())
            headers['X-CSRF-Token'] = client.csrf
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers['Content-Type'] = 'application/json'
        if origin:
            headers['Origin'] = origin
        conn.request(method, path, data, headers)
        res = conn.getresponse()
        out = res.status, res.read()
        conn.close()
        return out

    def status(self, host):
        return self.raw('GET', '/api/session', host)[0]

    def add(self, name):
        return self.a.post('/api/server-names', {'add': name})

    def test_unregistered_name_is_refused_and_ip_and_localhost_still_work(self):
        p = self.port
        self.assertEqual(self.status(f'{ASCII}:{p}'), 403)
        self.assertEqual(self.status(f'127.0.0.1:{p}'), 200)
        self.assertEqual(self.status(f'localhost:{p}'), 200)
        self.assertEqual(self.status(f'[::1]:{p}'), 200)

    def test_registered_korean_name_is_stored_as_punycode_and_shown_in_korean(self):
        status, out = self.add('  ' + KOREAN.replace('home.arpa', 'Home.ARPA') + '.  ')
        self.assertEqual(status, 200, out)
        self.assertEqual(out['names'], [{'name': ASCII, 'label': KOREAN}])
        # the same name typed as punycode is not added twice
        self.assertEqual(len(self.add(ASCII)[1]['names']), 1)
        p = self.port
        for host in (f'{ASCII}:{p}', f'{ASCII.upper()}:{p}', f'{ASCII}.:{p}'):
            self.assertEqual(self.status(host), 200, host)
        self.assertEqual(self.raw('GET', '/', f'{ASCII}:{p}')[0], 200)

    def test_only_the_exact_name(self):
        """DNS rebinding and look-alikes: nothing but the registered name, on this server's port."""
        self.assertEqual(self.add('board.school.home.arpa')[0], 200)
        p = self.port
        self.assertEqual(self.status(f'board.school.home.arpa:{p}'), 200)
        for host in (f'evil.example:{p}', f'school.home.arpa:{p}', f'a.board.school.home.arpa:{p}',
                     f'board.school.home.arpa.evil.example:{p}', f'evilboard.school.home.arpa:{p}',
                     f'board.school.home.arpa..:{p}', f'board.school.home.arpa:{p + 1}', 'board.school.home.arpa',
                     f'user@board.school.home.arpa:{p}', f'board.school.home.arpa:{p}/x', f'*.school.home.arpa:{p}', f':{p}'):
            self.assertEqual(self.status(host), 403, host)

    def test_names_a_browser_would_refuse(self):
        xn = lambda text: 'xn--' + text.encode('punycode').decode()
        for bad in ('-가상.home.arpa', '가상-.home.arpa', '가상--현황.home.arpa', 'ab--cd.home.arpa', 'xn--.home.arpa',
                    f'{xn("-가상")}.home.arpa', f'{xn("가상-")}.home.arpa', f'{xn("가상--현황")}.home.arpa'):
            self.assertEqual(self.add(bad)[0], 400, bad)
        # '--' elsewhere is fine, and what the screen shows can be typed back in
        for good in ('a--b.home.arpa', '가상현--황.home.arpa', 'a-b.home.arpa', KOREAN):
            status, out = self.add(good)
            self.assertEqual(status, 200, out)
            saved = out['names'][-1]
            self.assertEqual(self.add(saved['label'])[1]['names'], out['names'], good)

    def test_odd_host_headers_are_refused(self):
        p = self.port
        for host in (f'@127.0.0.1:{p}', f':@127.0.0.1:{p}', f'127.0.0.1:{p}?', f'127.0.0.1:{p}#', f'127.0.0.1?x:{p}',
                     '127.0.0.1:0', f'localhost:0'):
            self.assertEqual(self.status(host), 403, host)
        for second in (f'127.0.0.1:{p}', 'evil.example'):
            conn = http.client.HTTPConnection('127.0.0.1', p, timeout=20)
            conn.putrequest('GET', '/api/session', skip_host=True)
            conn.putheader('Host', f'127.0.0.1:{p}')
            conn.putheader('Host', second)
            conn.endheaders()
            self.assertEqual(conn.getresponse().status, 403, second)
            conn.close()

    def test_origin_must_match_the_name_used(self):
        self.add(KOREAN)
        self.set_initial()
        p = self.port
        host, login = f'{ASCII}:{p}', {'username': ADMIN[0], 'password': ADMIN[1]}
        self.assertEqual(self.raw('POST', '/api/login', host, f'http://{host}', login)[0], 200)
        for origin in ('http://evil.example', f'http://127.0.0.1:{p}', f'https://{host}', None):
            self.assertEqual(self.raw('POST', '/api/login', host, origin, login)[0], 403, origin)
        self.assertEqual(self.raw('POST', '/api/login', f'evil.example:{p}', f'http://evil.example:{p}', login)[0], 403)
        # CSRF still applies to a signed-in request that comes in by name
        self.a.csrf, good = 'wrong', self.a.csrf
        self.assertEqual(self.raw('POST', '/api/server-names', host, f'http://{host}', {'add': 'x.home.arpa'}, self.a)[0], 403)
        self.a.csrf = good

    def test_names_only_for_computers_inside_the_school(self):
        self.add(KOREAN)
        names = self.server_mod.server_names
        for ip, ok in (('10.1.2.3', True), ('172.16.0.9', True), ('172.32.0.1', False), ('192.168.0.5', True),
                       ('127.0.0.1', True), ('169.254.3.4', True), ('::1', True), ('fe80::1', True), ('fd00::2', True),
                       ('::ffff:192.168.0.5', True), ('::ffff:8.8.8.8', False), ('8.8.8.8', False), ('100.64.0.1', False), ('', False)):
            self.assertIs(names.inside(ip), ok, ip)
        saved, names.INSIDE = names.INSIDE, ()          # as if this client were outside
        try:
            self.assertEqual(self.status(f'{ASCII}:{self.port}'), 403)
            self.assertEqual(self.status(f'127.0.0.1:{self.port}'), 200)   # IP access is as before
        finally:
            names.INSIDE = saved

    def test_first_administrator_still_needs_localhost(self):
        self.add(KOREAN)
        with self.httpd.store.connect() as db:
            admins = [tuple(r) for r in db.execute('SELECT * FROM admins')]
            db.execute('DELETE FROM admins')
        try:
            host = f'{ASCII}:{self.port}'
            self.assertFalse(json.loads(self.raw('GET', '/api/session', host)[1])['canSetup'])
            out = self.raw('POST', '/api/setup', host, f'http://{host}', {'username': 'first', 'password': 'first-password-1'})
            self.assertEqual(out[0], 403)
        finally:
            with self.httpd.store.connect() as db:
                db.executemany('INSERT INTO admins VALUES(?,?,?)', admins)

    def test_bad_names(self):
        for bad in ('', '   ', '.', 'a b.home.arpa', 'http://board.home.arpa', 'board.home.arpa/x', 'user@board.home.arpa',
                    'board.home.arpa:8766', '192.168.0.10', '10.0.0.1.', '2130706433', 'a.0x7f', '::1', '[::1]', 'localhost',
                    'LOCALHOST.', 'a.localhost', 'localhost.localdomain', '*.home.arpa', '-a.home.arpa', 'a-.home.arpa',
                    'a..home.arpa', 'a.home.arpa..', 'a_b.home.arpa', '○○고현황판.com', 'ａ.home.arpa', 'xn--.home.arpa',
                    'xn--abc-.home.arpa', 'a' * 64 + '.home.arpa', '가' * 60 + '.home.arpa', '.'.join(['abcdefghij'] * 25), 'a\tb', 'a\\b',
                    None, 7, ['a.home.arpa']):
            status, out = self.add(bad)
            self.assertEqual(status, 400, (bad, out))
        self.assertEqual(self.a.post('/api/server-names', {'add': 'a.home.arpa', 'remove': 'b.home.arpa'})[0], 400)
        self.assertEqual(self.a.post('/api/server-names', {})[0], 400)
        self.assertEqual(self.a.get('/api/server-names')[1]['names'], [])

    def test_limit_and_removal(self):
        for i in range(5):
            self.assertEqual(self.add(f'board{i}.home.arpa')[0], 200)
        self.assertEqual(self.add('board5.home.arpa')[0], 400)
        self.assertEqual(self.a.post('/api/server-names', {'remove': 'Board0.home.arpa.'})[0], 200)
        self.assertEqual(self.status(f'board0.home.arpa:{self.port}'), 403)
        self.assertEqual(self.status(f'board1.home.arpa:{self.port}'), 200)

    def test_only_the_administrator(self):
        self.set_initial()
        staff, status, out = self.staff_login('T004', INITIAL, new='own-password-4')
        self.assertEqual(status, 200, out)
        for c in (self.client(), staff):
            self.assertEqual(c.get('/api/server-names')[0], 401)
            self.assertEqual(c.post('/api/server-names', {'add': 'x.home.arpa'})[0], 401)
        self.assertEqual(self.a.post('/api/server-names', {'add': 'x.home.arpa'}, csrf='wrong')[0], 403)

    def test_tray_download_and_version_need_no_password(self):
        exe = self.tmp / 'dist/CampusTray.exe'
        exe.write_bytes(b'MZ-test')
        try:
            self.assertEqual(self.a.post('/api/view-lock', {'enabled': True, 'password': 'view-pass-1'})[0], 200)
            c = self.client()
            self.assertEqual(c.get('/CampusTray.exe'), (200, b'MZ-test'))
            self.assertTrue(c.get('/api/version')[1]['tray'])
            page = c.get('/')[1].decode('utf-8')
            self.assertIn('id="tray" class="tray" hidden><a href="/CampusTray.exe" download>', page)
        finally:
            exe.unlink()

    def test_admin_who_is_also_a_teacher_can_still_see_and_end_the_staff_login(self):
        self.set_initial()
        c, status, out = self.staff_login('T005', INITIAL, new='own-password-5')
        self.assertEqual(status, 200, out)
        self.assertIsNone(self.a.get('/api/staff/session')[1]['staff'])          # administrator only
        status, out = c.post('/api/login', {'username': ADMIN[0], 'password': ADMIN[1]})
        self.assertEqual(status, 200, out)
        info = c.get('/api/staff/session')[1]
        self.assertEqual((info['tier'], info['staff']['id']), ('admin', 'T005'))
        self.assertEqual(c.post('/api/staff/logout', {}, csrf=info['csrfToken'])[0], 200)
        self.assertIsNone(c.get('/api/staff/session')[1]['staff'])


class Screens(unittest.TestCase):
    def test_settings_and_admin_only_hiding_are_wired(self):
        home = (WEB / 'home.js').read_text(encoding='utf-8')
        self.assertIn('data-sec="address"', home)
        self.assertIn('.home.arpa', home)
        self.assertIn('/api/server-names', home)
        staff = (WEB / 'staff.js').read_text(encoding='utf-8')
        self.assertIn("classList.toggle('has-staff'", staff)
        self.assertIn('body.is-admin:not(.has-staff) :is(#staffLoginButton', staff)


if __name__ == '__main__':
    unittest.main()
