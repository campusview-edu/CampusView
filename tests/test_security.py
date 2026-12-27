"""What someone inside the school network without an account can do to the server: hold connections, send large or
oddly shaped requests, and read who has not registered yet. Standard library only.
"""
import inspect
import json
import re
import socket
import threading
import time
import unittest
from pathlib import Path

from test_staff import Base, INITIAL

REPO = Path(__file__).resolve().parent.parent


class Outside(Base):
    def raw(self, path, length, body=b'', extra=''):
        """Status line of a POST whose Content-Length says `length`, whatever is really sent."""
        with socket.create_connection(('127.0.0.1', self.port), timeout=10) as s:
            at = f'127.0.0.1:{self.port}'
            s.sendall(f'POST {path} HTTP/1.1\r\nHost: {at}\r\nOrigin: http://{at}\r\nContent-Type: application/json\r\nContent-Length: {length}\r\n{extra}\r\n'.encode() + body)
            s.shutdown(socket.SHUT_WR)
            return int(s.recv(400).split()[1])

    def test_only_a_signed_in_sender_may_send_much(self):
        big = 200_000
        for path in ('/api/login', '/api/staff/login', '/api/view-login', '/api/state', '/api/timetable/import', '/api/agent/connect', '/api/agent/save'):
            self.assertEqual(self.raw(path, big), 401, path)
        self.assertEqual(self.raw('/api/agent/save', big, extra='Authorization: Bearer ' + 'x' * 43 + '\r\n'), 401)
        # A signed-in sender is read, and answered by the route itself.
        a = self.admin()
        self.assertEqual(a.post('/api/features', {'pad': 'x' * big})[0], 400)
        self.set_initial()
        t, status, out = self.staff_login('T009', INITIAL, new='own-password-1')
        self.assertEqual(status, 200, out)
        self.assertEqual(t.post('/api/reminders/save', {'title': 'x' * big})[0], 400)

    def test_a_strange_body_gets_an_answer(self):
        deep = b'{"a":' + b'[' * 60_000
        self.assertEqual(self.raw('/api/login', len(deep), deep), 400)
        self.assertEqual(self.raw('/api/login', 'abc'), 400)
        self.assertEqual(self.raw('/api/login', '-5'), 400)

    def test_a_silent_connection_is_dropped(self):
        handler, server = self.server_mod.Handler, self.httpd
        self.assertEqual(handler.timeout, self.server_mod.HEADER_WAIT)
        handler.timeout = 1
        try:
            before = threading.active_count()
            held = [socket.create_connection(('127.0.0.1', self.port), timeout=10) for _ in range(20)]
            for s in held[:10]:
                s.sendall(b'GET / HTTP/1.1\r\nHost: x')
            self.assertEqual([s.recv(1) for s in held], [b''] * 20)       # closed by the server
            for s in held:
                s.close()
            end = time.monotonic() + 5
            while threading.active_count() > before and time.monotonic() < end:
                time.sleep(.05)
            self.assertLessEqual(threading.active_count(), before)
        finally:
            handler.timeout = self.server_mod.HEADER_WAIT

    def test_a_slow_reader_still_gets_the_whole_answer(self):
        handler = self.server_mod.Handler
        handler.timeout = 1
        try:
            with socket.create_connection(('127.0.0.1', self.port), timeout=10) as s:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
                s.sendall(f'GET /fonts/SUIT-Variable.woff2 HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n\r\n'.encode())
                time.sleep(2)
                got = b''
                while part := s.recv(1 << 20):
                    got += part
            head, _, body = got.partition(b'\r\n\r\n')
            self.assertEqual(len(body), int(re.search(rb'Content-Length: (\d+)', head)[1]))
        finally:
            handler.timeout = self.server_mod.HEADER_WAIT

    def test_the_accepting_thread_never_waits_for_a_handshake(self):
        self.assertIn('do_handshake_on_connect=False', inspect.getsource(self.server_mod.main))

    def test_who_has_not_registered_is_for_the_administrator(self):
        self.set_initial()
        t, status, out = self.staff_login('T010', INITIAL, new='own-password-2')
        self.assertEqual(status, 200, out)
        for who in (self.client(), t):
            for path in ('/api/staff/names', '/api/staff/data'):
                self.assertNotIn('registered', json.dumps(who.get(path)[1]), path)
        a = self.admin()
        for path in ('/api/staff/names', '/api/staff/data'):
            seen = {p['id']: p['registered'] for p in a.get(path)[1]['staff']}
            self.assertEqual((seen['T010'], seen['T011']), (True, False), path)


class Building(unittest.TestCase):
    def test_only_the_release_job_may_write(self):
        text = (REPO / '.github/workflows/release.yml').read_text(encoding='utf-8')
        self.assertRegex(text, r'(?m)^permissions:\n  contents: read$')
        self.assertEqual(text.count('contents: write'), 1)
        self.assertGreater(text.index('contents: write'), text.index("if: github.ref_type == 'tag'"))


if __name__ == '__main__':
    unittest.main()
