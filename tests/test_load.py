"""Many people opening the screen at the same moment: turns, kept screen files, shared requests.

Standard library only:  python -m unittest discover -s tests -v
"""
import gzip
import http.client
import json
import re
import shutil
import sqlite3
import subprocess
import threading
import time
import unittest
from datetime import date, timedelta

from test_staff import INITIAL, REPO, Base

SHARE_NODE = r'''
let sent=0;const reply=(b,t)=>new Response(b,{headers:{'content-type':t}});
globalThis.window=globalThis;
globalThis.fetch=u=>{const k=++sent;return new Promise((ok,no)=>setTimeout(()=>u.includes('bad')?no(new TypeError('x')):ok(u.includes('file')?reply('bytes','application/zip'):reply(JSON.stringify({k}),'application/json; charset=utf-8')),30))};
require('vm').runInThisContext(require('fs').readFileSync(process.argv[1],'utf8'));
(async()=>{
 const json=async u=>(await(await fetch(u)).json()).k,count=async f=>{const a=sent,r=await f();return [sent-a,r]};
 const out={};
 out.same=(await count(()=>Promise.all([json('/api/a'),json('/api/a'),CampusAPI.request('/api/a').then(x=>x.k)])))[0];
 out.later=(await count(()=>json('/api/a')))[0];
 out.write=(await count(async()=>{const a=json('/api/a'),p=fetch('/api/s',{method:'POST'}),b=json('/api/a');await p;return Promise.all([a,b,json('/api/a')])}))[0];
 out.file=await count(()=>Promise.all(['/api/file','/api/file'].map(async u=>(await fetch(u)).text())));
 out.bad=await count(()=>Promise.all([1,2].map(()=>fetch('/api/bad').catch(e=>e.message))));
 out.lost=await fetch('/api/bad',{method:'POST'}).catch(e=>e.message);
 const stop=new AbortController();setTimeout(()=>stop.abort(),5);
 out.stop=(await Promise.all([fetch('/api/a',{signal:stop.signal}).catch(e=>e.name),json('/api/a')])).map(x=>typeof x==='number'||x);
 console.log(JSON.stringify(out));
})();
'''


class ManyAtOnce(Base):
    def ask(self, path):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=30)
        try:
            conn.request('GET', path)
            res = conn.getresponse()
            return res.status, res.getheader('Cache-Control'), res.read()
        finally:
            conn.close()

    def free(self):
        """How many turns are free once everyone is done."""
        for _ in range(100):
            if self.httpd.turns._value == self.server_mod.TURNS:
                break
            time.sleep(.02)
        return self.httpd.turns._value

    def test_everyone_is_answered_and_every_turn_comes_back(self):
        paths = ['/api/session', '/api/state', '/api/version', '/', '/no-such-file', '/api/no-such-thing', '/api/staff/data', '/api/server-names']
        got, threads = [], [threading.Thread(target=lambda p=p: got.append((p, self.ask(p)[0]))) for p in paths * 12]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        self.assertEqual(len(got), len(paths) * 12)
        self.assertEqual({s for p, s in got if p in ('/api/session', '/api/state', '/api/version', '/')}, {200})
        self.assertEqual({s for p, s in got if p.startswith('/no-') or p.startswith('/api/no-')}, {404})
        self.assertEqual(self.free(), self.server_mod.TURNS)
        self.assertGreaterEqual(self.server_mod.Server.request_queue_size, 100)

    def test_a_turn_ends_before_the_answer_is_sent(self):
        """Someone on a slow phone who does not read the answer must not hold a turn."""
        seen, handler = [], self.httpd.RequestHandlerClass
        flush = handler.flush_headers
        handler.flush_headers = lambda h: (seen.append(h.turn), flush(h))[1]
        try:
            self.assertEqual([self.ask(p)[0] for p in ('/api/session', '/', '/api/state')], [200] * 3)
        finally:
            handler.flush_headers = flush
        self.assertEqual(seen, [False] * 3)

    def test_a_failure_gives_the_turn_back(self):
        handler = self.httpd.RequestHandlerClass
        answer, handler.answer = handler.answer, lambda h: 1 / 0
        self.httpd.handle_error = lambda *a: None
        try:
            for _ in range(5):
                with self.assertRaises((http.client.HTTPException, OSError)):
                    self.ask('/api/session')
        finally:
            handler.answer = answer
            del self.httpd.handle_error
        self.assertEqual(self.free(), self.server_mod.TURNS)
        self.assertEqual(self.ask('/api/session')[0], 200)

    def test_what_reaches_outside_does_not_queue(self):
        for path in ('/api/update', '/api/server-names', '/api/server-backup', '/api/devices/networks', '/api/collect/item/3/files.zip'):
            self.assertTrue(self.server_mod.OWN_PACE.fullmatch(path), path)
        for path in ('/api/session', '/api/collect/me', '/api/timetable/data', '/'):
            self.assertFalse(self.server_mod.OWN_PACE.fullmatch(path), path)

    def test_screen_files_are_kept_by_their_content(self):
        page = (REPO / "app/web/index.html").read_text(encoding="utf8")
        plain = re.findall(r'"([a-z0-9-]+\.(?:js|css)\?v=\d+)"', page)
        self.assertGreater(len(plain), 30)
        name = 'app.js'
        mark = self.server_mod.file_mark(name)
        self.assertRegex(mark, r'^[0-9a-f]{12}$')
        self.assertIn('immutable', self.ask(f'/{name}?v=1.{mark}')[1])
        self.assertEqual(self.ask(f'/{name}?v=1.000000000000')[1], 'no-store', 'an address made from other content')
        self.assertEqual(self.ask(f'/{name}?v=1')[1], 'no-store')
        for own in (n for n in self.server_mod.SCHOOL_FILES if (self.dist() / n).is_file()):      # differs between schools and between trial and real use
            self.assertEqual(self.ask(f'/{own}?v=1.{self.server_mod.file_mark(own)}')[1], 'no-store', own)
        file = self.dist() / name
        before = file.read_bytes()
        try:
            file.write_bytes(before + b'\n// changed\n')
            self.assertNotEqual(self.server_mod.file_mark(name), mark, 'an update changes the address')
        finally:
            file.write_bytes(before)

    def test_large_text_goes_out_compressed(self):
        def ask(path, takes):
            conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=30)
            conn.request('GET', path, headers={'Accept-Encoding': takes} if takes else {})
            res = conn.getresponse(); body = res.read(); conn.close()
            self.assertEqual(int(res.getheader('Content-Length')), len(body))
            return res.getheader('Content-Encoding'), body
        with self.httpd.store.connect() as db:
            row = tuple(db.execute('SELECT payload FROM state WHERE id=1').fetchone())
            db.execute('UPDATE state SET payload=? WHERE id=1', (json.dumps({**json.loads(row[0]), 'interiors': {'x:1': [{'id': f'r{i}', 'name': f'교실 {i}'} for i in range(400)]}}),))
            db.commit()
        self.addCleanup(self.put_back, row)
        for path in ('/app.js', '/api/state'):
            how, small = ask(path, 'br, gzip;q=1.0, deflate')
            self.assertEqual(how, 'gzip', path)
            for takes in ('', 'br', 'gzip;q=0', 'identity'):
                self.assertEqual(ask(path, takes), (None, gzip.decompress(small)), (path, takes))
        self.assertLess(len(ask('/app.js', 'gzip')[1]) * 2, len(ask('/app.js', '')[1]))
        self.assertIsNone(ask('/api/version', 'gzip')[0], 'small answers stay as they are')

    def put_back(self, row):
        with self.httpd.store.connect() as db:
            db.execute('UPDATE state SET payload=? WHERE id=1', row)
            db.commit()

    def dist(self):
        return self.server_mod.ROOT / 'dist'

    def test_the_page_carries_the_marks(self):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=30)
        conn.request('GET', '/', headers={'Cookie': 'campusview_guest=1'})
        html = conn.getresponse().read().decode()
        conn.close()
        links = re.findall(r'"/?([a-z0-9-]+\.(?:js|css))\?v=([^"]*)"', html)
        self.assertTrue(links)
        for name, v in links:
            self.assertEqual(v.partition('.')[2], self.server_mod.file_mark(name), name)


class FirstMorning(Base):
    """The day everyone gets the first password."""
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        me = cls()
        me.setUp()
        cls.boss = me.admin()
        me.set_initial()
        cls.ids = [cls.boss.post('/api/staff/admin/save', {'kind': 'staff', 'item': {'name': f'가상{n:02d}'}})[1]['id'] for n in range(24)]

    def test_one_shared_pc_is_not_locked_out(self):
        for sid in self.ids[:14]:
            first = self.client().post('/api/staff/login', {'staffId': sid, 'password': INITIAL})
            self.assertEqual((first[0], first[1].get('needNewPassword')), (200, True), first)
            self.assertEqual(self.client().post('/api/staff/login', {'staffId': sid, 'password': INITIAL, 'newPassword': 'my-own-' + sid})[0], 200)
        # wrong ones still count, whoever signs in between
        got = []
        for _ in range(12):
            got.append(self.client().post('/api/staff/login', {'staffId': self.ids[0], 'password': 'guess-guess'})[0])
            self.client().post('/api/staff/login', {'staffId': self.ids[1], 'password': 'my-own-' + self.ids[1]})
        self.assertEqual(got, [401] * 10 + [429] * 2)

    def test_the_slow_part_does_not_hold_the_file(self):
        """While a password is being worked out, someone else can save."""
        staff, held = self.server_mod.staff, []
        real = staff._hash

        def slow(password, salt):
            db = sqlite3.connect(self.db_path, timeout=0)
            try:
                db.execute('BEGIN IMMEDIATE')
                db.rollback()
            except sqlite3.OperationalError as e:
                held.append(str(e))
            finally:
                db.close()
            return real(password, salt)
        staff._hash = slow
        try:
            sid = self.ids[20]
            self.assertEqual(self.client().post('/api/staff/login', {'staffId': sid, 'password': INITIAL, 'newPassword': 'my-own-pass'})[0], 200)
            self.assertEqual(self.client().post('/api/staff/login', {'staffId': sid, 'password': 'my-own-pass'})[0], 200)
            self.assertEqual(self.client().post('/api/staff/login', {'name': '가상20', 'password': 'wrong-pass'})[0], 401)
        finally:
            staff._hash = real
        self.assertEqual(held, [])

    def test_an_account_reset_meanwhile_is_not_overwritten(self):
        staff, sid = self.server_mod.staff, self.ids[21]
        real = staff._hash

        def meanwhile(password, salt):
            if password == 'late-late':
                with self.httpd.store.connect() as db:
                    db.execute("UPDATE staff SET pw_salt='00', pw_hash='first' WHERE id=?", (sid,))
            return real(password, salt)
        staff._hash = meanwhile
        try:
            status, out = self.client().post('/api/staff/login', {'staffId': sid, 'password': INITIAL, 'newPassword': 'late-late'})
        finally:
            staff._hash = real
        self.assertEqual(status, 409, out)
        with self.httpd.store.connect() as db:
            self.assertEqual(db.execute('SELECT pw_hash FROM staff WHERE id=?', (sid,)).fetchone()[0], 'first')


class SavingTogether(Base):
    def test_writers_wait_in_line_and_always_leave_it(self):
        store, held = self.httpd.store, self.httpd.store.line.locked
        with store.connect() as db:
            db.execute('SELECT 1')
            self.assertFalse(held(), 'readers do not wait')
            for leave in (db.commit, db.rollback):
                db.execute('BEGIN IMMEDIATE')
                self.assertTrue(held())
                leave()
                self.assertFalse(held())
            db.execute('BEGIN IMMEDIATE')
            with self.assertRaises(sqlite3.OperationalError):
                db.execute('BEGIN IMMEDIATE')            # a mistake inside does not let anyone else in early
            self.assertTrue(held())
        self.assertFalse(held(), 'closing is leaving')
        with self.assertRaises(ZeroDivisionError), store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            1 / 0
        self.assertFalse(held())
        got = []

        def add(n):
            with store.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                row = db.execute("SELECT value FROM settings WHERE key='testLine'").fetchone()
                db.execute("INSERT OR REPLACE INTO settings VALUES('testLine',?)", (str(int(row[0]) + 1 if row else 1),))
                db.commit()
                got.append(n)
        many = [threading.Thread(target=add, args=(n,)) for n in range(40)]
        for m in many:
            m.start()
        for m in many:
            m.join(30)
        with store.connect() as db:
            self.assertEqual((len(got), db.execute("DELETE FROM settings WHERE key='testLine' RETURNING value").fetchone()[0]), (40, '40'))

    def test_received_reminders_do_not_cost_a_question_each(self):
        reminders, asked = self.server_mod.reminders, []
        with self.httpd.store.connect() as db:
            people = [r[0] for r in db.execute('SELECT id FROM staff ORDER BY id LIMIT 4')]
            due = (date.today() + timedelta(days=5)).isoformat()
            db.set_trace_callback(asked.append)
            counts = []
            for _ in range(2):
                for n in range(8):
                    reminders.write(db, people[0], 'save', {'title': f'기한 {n}', 'note': '', 'date': due, 'time': '', 'leads': ['d1'], 'people': people[1:]})
                asked.clear()
                seen = reminders.view(db, people[1])
                counts.append(len(asked))
            self.assertEqual((len(seen['items']), seen['items'][0]['total'], seen['items'][0]['doneCount']), (16, 3, 0))
            self.assertNotIn('people', seen['items'][0])
            self.assertEqual(counts[0], counts[1])
            db.rollback()


class SharedRequests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js가 없어 조회 나눠 쓰기 실행 시험을 건너뜁니다.')
    def test_the_same_question_is_asked_once(self):
        res = subprocess.run(['node', '-e', SHARE_NODE, str(REPO / 'app/web/sync.js')], capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr)
        out = json.loads(res.stdout)
        self.assertEqual(out['same'], 1)
        self.assertEqual(out['later'], 1, 'an answer is never reused after it came')
        self.assertEqual(out['write'], 4, 'nothing is shared across a save')
        self.assertEqual(out['file'], [2, ['bytes', 'bytes']])
        self.assertEqual(out['bad'][0], 1)
        self.assertEqual(set(out['bad'][1]), {'서버에 연결할 수 없습니다. 잠시 뒤 다시 열어 주세요.'})
        self.assertIn('적은 내용은 그대로 있습니다', out['lost'], 'a save that never arrived says so in Korean')
        self.assertEqual(out['stop'], ['AbortError', True], 'one screen giving up does not stop the other')


if __name__ == '__main__':
    unittest.main()
