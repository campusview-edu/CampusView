"""Automatic tests for 1.2.8 floors: 지하 1~5층, 지상 1~20층, 옥상 99, and the one-time conversion of
saved 1.2.7 data (옥상 5, 지하는 B·D동 한 층) to the new floor numbers.

Standard library only:  python -m unittest discover -s tests -v
"""
import http.client
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_staff import REPO, Base, load, stage  # noqa: E402

# 예전 v2(1.2.7) 백업·업그레이드 호환성 검증용 가상 고정 픽스처(실제 학교 데이터 아님).
# schema 문자열 'geoje-jungang-v2'는 옛 백업 식별자 호환 단언이므로 그대로 유지한다.
V2_SEED = {
    'schema': 'geoje-jungang-v2',
    'cameras': [
        {
            'id': 'CCTV-001', 'number': 1, 'name': '가상 정문', 'monitor': '행정실', 'channel': 1,
            'b': 'outside', 'f': 0, 'x': 50.0, 'y': 90.0, 'angle': 0,
            'positionStatus': '사용자 확인', 'status': '미확인', 'note': '', 'checkedAt': '',
        },
    ],
    'structure': {
        'buildings': [
            {'id': 'D', 'x': 10, 'y': 10, 'w': 20, 'd': 10, 'fs': [1, 2, 3, 4]},
            {'id': 'B', 'x': 35, 'y': 10, 'w': 20, 'd': 10, 'fs': [1, 2, 3, 4]},
            {'id': 'C', 'x': 60, 'y': 10, 'w': 20, 'd': 10, 'fs': [1, 2, 3, 4]},
            {'id': 'hall', 'x': 35, 'y': 30, 'w': 20, 'd': 10, 'fs': [1, 2, 3]},
            {'id': 'A', 'x': 35, 'y': 50, 'w': 20, 'd': 10, 'fs': [1, 2, 3, 4]},
        ],
        'connections': [
            {'id': 'BD', 'x': 30, 'y': 13, 'w': 5, 'd': 4, 'fs': [1, 2]},
            {'id': 'BC', 'x': 55, 'y': 12, 'w': 5, 'd': 2, 'fs': [1, 2]},
            {'id': 'BC', 'x': 55, 'y': 16, 'w': 5, 'd': 2, 'fs': [3]},
            {'id': 'BH', 'x': 38, 'y': 20, 'w': 3, 'd': 10, 'fs': [1]},
            {'id': 'BH', 'x': 43, 'y': 20, 'w': 3, 'd': 10, 'fs': [2]},
            {'id': 'BH', 'x': 48, 'y': 20, 'w': 3, 'd': 10, 'fs': [3]},
            {'id': 'HA', 'x': 43, 'y': 40, 'w': 4, 'd': 10, 'fs': [1, 2]},
        ],
        'site': {'x': 0, 'y': 0, 'w': 100, 'd': 100},
        'facilities': [],
    },
    'interiors': {},
}


def v2_state():
    """A 1.2.7 school: roof camera (5), basement camera in B, a roof room in D, a basement room in B."""
    d = json.loads(json.dumps(V2_SEED))
    assert d['schema'] == 'geoje-jungang-v2'
    cams = d['cameras']
    base = dict(cams[0])
    cams.append({**base, 'id': 'CCTV-roof', 'number': 901, 'b': 'D', 'f': 5, 'x': 30.0, 'y': 12.0, 'positionStatus': '사용자 확인'})
    cams.append({**base, 'id': 'CCTV-b1', 'number': 902, 'b': 'B', 'f': -1, 'x': 20.0, 'y': 48.0, 'positionStatus': '사용자 확인'})
    cams.append({**base, 'id': 'CCTV-4f', 'number': 903, 'b': 'B', 'f': 4, 'x': 21.0, 'y': 48.0, 'positionStatus': '사용자 확인'})
    room = {'id': 'r1', 'name': '옥탑 계단실', 'type': 'stairs', 'x': 0, 'y': 0, 'w': 10, 'd': 50}
    d['interiors'] = {'D:5': [room], 'B:-1': [dict(room, name='기계실', type='other')], 'A:2': [dict(room, name='2-1', type='classroom')]}
    return d


class Upgrade(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='campusview-floors-'))
        stage(cls.tmp)
        cls.mod = load('campus_server_floor_upgrade', cls.tmp / 'server/server.py')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_v2_is_rejected_until_upgraded(self):
        old = v2_state()
        self.assertFalse(self.mod.validate_state(old))
        new = self.mod.upgrade_state(old)
        self.assertTrue(self.mod.validate_state(new))
        self.assertEqual(old['schema'], 'geoje-jungang-v2', 'the original is not changed')

    def test_upgrade_moves_roof_and_basements(self):
        new = self.mod.upgrade_state(v2_state())
        self.assertEqual(new['schema'], 'campusview-v3')
        f = {c['id']: c['f'] for c in new['cameras']}
        self.assertEqual(f['CCTV-roof'], 99)
        self.assertEqual(f['CCTV-b1'], -1)
        self.assertEqual(f['CCTV-4f'], 4)
        bf = {b['id']: b.get('bf', 0) for b in new['structure']['buildings']}
        self.assertEqual((bf['B'], bf['D'], bf['A'], bf['C'], bf['hall']), (1, 1, 0, 0, 0))
        self.assertEqual(sorted(new['interiors']), ['A:2', 'B:-1', 'D:99'])

    def test_upgrade_leaves_v3_alone(self):
        new = self.mod.upgrade_state(v2_state())
        self.assertIs(self.mod.upgrade_state(new), new)

    def test_bundled_seed_upgrades(self):
        self.assertTrue(self.mod.validate_state(self.mod.upgrade_state(V2_SEED)))
        bundled = json.loads((REPO / 'schools/sample/seed.json').read_text(encoding='utf-8'))
        self.assertTrue(self.mod.validate_state(self.mod.upgrade_state(bundled)))


class Rules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='campusview-floors-'))
        stage(cls.tmp)
        cls.mod = load('campus_server_floor_rules', cls.tmp / 'server/server.py')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def state(self):
        return self.mod.upgrade_state(v2_state())

    def building(self, d, bid):
        return next(b for b in d['structure']['buildings'] if b['id'] == bid)

    def test_twenty_floors(self):
        d = self.state()
        self.building(d, 'A')['fs'] = list(range(1, 21))
        self.assertTrue(self.mod.validate_state(d))
        self.building(d, 'A')['fs'] = list(range(1, 22))
        self.assertFalse(self.mod.validate_state(d), '21 floors rejected')
        self.building(d, 'A')['fs'] = [3, 4, 5, 6, 7, 8, 9, 10]
        self.assertTrue(self.mod.validate_state(d))
        self.building(d, 'A')['fs'] = [1, 3]
        self.assertFalse(self.mod.validate_state(d))

    def test_connections_reach_twenty_floors_too(self):
        d = self.state()
        d['structure']['connections'][0]['fs'] = list(range(1, 21))
        self.assertTrue(self.mod.validate_state(d))
        d['structure']['connections'][0]['fs'] = list(range(1, 22))
        self.assertFalse(self.mod.validate_state(d))

    def test_basement_count(self):
        d = self.state()
        for n, ok in ((0, True), (3, True), (5, True), (6, False), (-1, False), (True, False), ('2', False)):
            self.building(d, 'A')['bf'] = n
            self.assertEqual(self.mod.validate_state(d), ok, n)

    def test_no_basement_on_connections(self):
        d = self.state()
        d['structure']['connections'][0]['bf'] = 1
        self.assertFalse(self.mod.validate_state(d))

    def test_placed_basement_camera_needs_that_basement(self):
        d = self.state()
        cam = next(c for c in d['cameras'] if c['id'] == 'CCTV-b1')
        cam['f'] = -2
        self.assertFalse(self.mod.validate_state(d), 'B has only one basement floor')
        self.building(d, 'B')['bf'] = 2
        self.assertTrue(self.mod.validate_state(d))
        cam['b'], cam['f'] = 'A', -1
        self.assertFalse(self.mod.validate_state(d), 'A has no basement')
        self.building(d, 'A')['bf'] = 1
        self.assertTrue(self.mod.validate_state(d))

    def test_unplaced_record_keeps_its_floor(self):
        d = self.state()
        cam = next(c for c in d['cameras'] if c['id'] == 'CCTV-b1')
        cam.update(b='A', f=-5, x=None, y=None, positionStatus='미배치')
        self.assertTrue(self.mod.validate_state(d))

    def test_camera_floor_values(self):
        d = self.state()
        cam = next(c for c in d['cameras'] if c['id'] == 'CCTV-4f')
        self.building(d, 'B')['fs'] = list(range(1, 21))
        self.building(d, 'B')['bf'] = 5
        for f, ok in ((5, True), (10, True), (20, True), (99, True), (0, True), (21, False), (-5, True), (-6, False), (98, False), (True, False)):
            cam['f'] = f
            self.assertEqual(self.mod.validate_state(d), ok, f)

    def test_interior_keys(self):
        d = self.state()
        room = d['interiors']['A:2']
        for key, ok in (('A:10', True), ('A:20', True), ('A:-3', True), ('A:-5', True), ('C:99', True), ('hall:7', True), ('conn-0:10', True), ('conn-0:20', True),
                        ('A:21', False), ('A:-6', False), ('conn-0:21', False), ('A:5x', False), ('conn-0:99', False), ('conn-0:-1', False), ('A:0', False)):
            d['interiors'] = {key: room}
            self.assertEqual(self.mod.validate_state(d), ok, key)

    def test_device_floors(self):
        devices = self.mod.devices
        for f, ok in ((-5, True), (-3, True), (10, True), (20, True), (99, True), (0, True), (21, False), (-6, False), (50, False)):
            out = {}
            if ok:
                devices.clean_place({'f': f}, out)
                self.assertEqual(out['f'], f)
            else:
                with self.assertRaises(ValueError):
                    devices.clean_place({'f': f}, out)
        for key, ok in (('B|-5|r1', True), ('B|20|r1', True), ('B|10|r1', True), ('B|99|r1', True), ('B|21|r1', False), ('B|-6|r1', False)):
            self.assertEqual(bool(devices.SEAT_ROOM.fullmatch(key)), ok, key)

    def test_device_floor_rejects_bool(self):
        devices = self.mod.devices
        for f in (True, False):
            with self.assertRaises(ValueError, msg=repr(f)):
                devices.clean_place({'f': f}, {})

    def test_seat_room_floor_forms(self):
        devices = self.mod.devices
        for key, ok in (('B|0|r1', True), ('B|01|r1', False), ('B|-0|r1', False), ('B|00|r1', False), ('B|+1|r1', False)):
            self.assertEqual(bool(devices.SEAT_ROOM.fullmatch(key)), ok, key)

    def test_floor_regex_safe_with_match(self):
        import re
        lim = self.mod.limits
        rx = re.compile(lim.floor_regex())
        for n in ('1', '2', '9', '10', '19', '20', '-1', '-5', '0', '99'):
            self.assertEqual(rx.match(n).group(0), n, n)
        self.assertEqual(re.search(lim.floor_regex(), 'x20').group(0), '20')

    def test_ai_draft_allows_twenty_floors(self):
        current = self.state()
        raw = {'notes': '', 'buildings': [{'name': '본관', 'firstFloor': 1, 'lastFloor': 20, 'x': 10, 'y': 10, 'w': 20, 'd': 10,
                                           'rooms': [{'name': '10-1', 'floor': 20, 'type': 'classroom', 'x': 0, 'y': 0, 'w': 50, 'd': 50}]}]}
        out = self.mod.plans.convert(raw, current, self.mod.validate_state)
        self.assertEqual(out['structure']['buildings'][-1]['fs'], list(range(1, 21)))
        raw['buildings'][0]['lastFloor'] = 21
        with self.assertRaises(ValueError):
            self.mod.plans.convert(raw, current, self.mod.validate_state)


class LimitsConfig(unittest.TestCase):
    def test_single_source(self):
        tmp = Path(tempfile.mkdtemp(prefix='campusview-floors-'))
        try:
            stage(tmp)
            mod = load('campus_server_floor_limits', tmp / 'server/server.py')
            lim = mod.limits
            self.assertIs(mod.plans.limits, lim)
            self.assertIs(mod.devices.limits, lim)
            self.assertEqual((lim.MAX_FLOOR, lim.MAX_BASEMENT), (20, 5))
            self.assertEqual(mod.FLOORS, lim.FLOORS)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class Migration(unittest.TestCase):
    """A 1.2.7 database opened by 1.2.8: converted once, with a copy kept beside it."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='campusview-migrate-'))
        stage(self.tmp)
        self.mod = load('campus_server_migrate_' + self._testMethodName, self.tmp / 'server/server.py')
        self.db = self.tmp / 'runtime/campus.sqlite3'
        self.db.parent.mkdir()
        self.mod.Store(self.db)                 # a fresh database ...
        con = sqlite3.connect(self.db)          # ... turned back into what 1.2.7 left behind
        with con:
            con.execute("DELETE FROM settings WHERE key='floorModel'")
            con.execute('UPDATE state SET payload=?, revision=7 WHERE id=1', (json.dumps(v2_state(), ensure_ascii=False),))
            con.execute('INSERT INTO printers VALUES(?,?,?,?)', ('p1', json.dumps({'id': 'p1', 'name': '옥상 프린터', 'f': 5}), 'now', 'admin'))
            con.execute('INSERT INTO printers VALUES(?,?,?,?)', ('p2', json.dumps({'id': 'p2', 'name': '2층 프린터', 'f': 2}), 'now', 'admin'))
            con.execute('INSERT INTO assets VALUES(?,?,?,?)', ('a1', json.dumps({'id': 'a1', 'name': '지하 AP', 'f': -1}), 'now', 'admin'))
            con.execute('INSERT INTO seats VALUES(?,?,?,?)', ('D|5|r1', '[]', 'now', 'admin'))
            con.execute('INSERT INTO seats VALUES(?,?,?,?)', ('B|2|room-0', '[{"id":"s1"}]', 'now', 'admin'))
            con.execute('INSERT INTO furniture VALUES(?,?,?,?)', ('D|5|r1', '[{"id":"f1"}]', 'now', 'admin'))
        con.close()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def read(self, sql, *args):
        con = sqlite3.connect(self.db)
        try:
            return con.execute(sql, args).fetchall()
        finally:
            con.close()

    def test_everything_converted_once(self):
        self.mod.Store(self.db)
        state = json.loads(self.read('SELECT payload FROM state WHERE id=1')[0][0])
        self.assertEqual(state['schema'], 'campusview-v3')
        self.assertTrue(self.mod.validate_state(state))
        self.assertEqual({c['id']: c['f'] for c in state['cameras']}['CCTV-roof'], 99)
        self.assertIn('D:99', state['interiors'])
        self.assertEqual(self.read('SELECT revision FROM state WHERE id=1')[0][0], 7, 'revision unchanged')
        printers = {r[0]: json.loads(r[1])['f'] for r in self.read('SELECT id, payload FROM printers')}
        self.assertEqual(printers, {'p1': 99, 'p2': 2})
        self.assertEqual(json.loads(self.read('SELECT payload FROM assets')[0][0])['f'], -1)
        self.assertEqual(sorted(r[0] for r in self.read('SELECT room FROM seats')), ['B|2|room-0', 'D|99|r1'])
        self.assertEqual([r[0] for r in self.read('SELECT room FROM furniture')], ['D|99|r1'])
        self.assertEqual(self.read("SELECT value FROM settings WHERE key='floorModel'"), [('v3',)])

    def test_backup_copy_kept(self):
        self.mod.Store(self.db)
        backup = self.db.with_name('campus-before-1.2.8.sqlite3')
        self.assertTrue(backup.exists())
        con = sqlite3.connect(backup)
        try:
            old = json.loads(con.execute('SELECT payload FROM state WHERE id=1').fetchone()[0])
        finally:
            con.close()
        self.assertEqual(old['schema'], 'geoje-jungang-v2')

    def test_runs_only_once(self):
        self.mod.Store(self.db)
        con = sqlite3.connect(self.db)   # a real 5th-floor printer added after the update
        with con:
            con.execute('UPDATE printers SET payload=? WHERE id=?', (json.dumps({'id': 'p2', 'f': 5}), 'p2'))
        con.close()
        self.mod.Store(self.db)
        printers = {r[0]: json.loads(r[1])['f'] for r in self.read('SELECT id, payload FROM printers')}
        self.assertEqual(printers['p2'], 5, 'a 5th floor after the update stays the 5th floor')

    def test_fresh_install_needs_no_backup(self):
        fresh = self.tmp / 'runtime/fresh.sqlite3'
        self.mod.Store(fresh)
        self.assertFalse(fresh.with_name('fresh-before-1.2.8.sqlite3').exists())
        con = sqlite3.connect(fresh)
        try:
            self.assertEqual(json.loads(con.execute('SELECT payload FROM state').fetchone()[0])['schema'], 'campusview-v3')
        finally:
            con.close()


class Api(Base):
    def put(self, client, body, revision):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
        conn.request('PUT', '/api/state', json.dumps(body).encode(), {
            'Cookie': '; '.join(f'{k}={v}' for k, v in client.cookies.items()), 'Content-Type': 'application/json',
            'Origin': f'http://127.0.0.1:{self.port}', 'X-CSRF-Token': client.csrf, 'If-Match': str(revision)})
        res = conn.getresponse()
        out = json.loads(res.read() or b'{}')
        conn.close()
        return res.status, out

    def test_session_exposes_floor_limits(self):
        status, out = self.client().get('/api/session')
        self.assertEqual(status, 200)
        lim = out['floorLimits']
        self.assertEqual((lim['maxFloor'], lim['maxBasement'], lim['roof'], lim['outdoor']), (20, 5, 99, 0))
        self.assertEqual((lim['maxBuildings'], lim['maxInteriorKeys']), (100, 1000))

    def test_state_is_v3(self):
        status, state = self.client().get('/api/state')
        self.assertEqual(status, 200)
        self.assertEqual(state['schema'], 'campusview-v3')

    def test_old_window_saving_v2_is_upgraded(self):
        a = self.admin()
        rev = a.get('/api/state')[1]['revision']
        status, out = self.put(a, v2_state(), rev)
        self.assertEqual(status, 200, out)
        self.assertEqual(out['schema'], 'campusview-v3')
        self.assertEqual({c['id']: c['f'] for c in out['cameras']}['CCTV-roof'], 99)

    def test_save_twenty_floors_and_five_basements(self):
        a = self.admin()
        state = a.get('/api/state')[1]
        rev = state.pop('revision')
        for k in ('updatedAt', 'updatedBy'):
            state.pop(k, None)
        b = state['structure']['buildings'][0]
        b['fs'], b['bf'] = list(range(1, 21)), 5
        state['interiors'][b['id'] + ':-5'] = [{'id': 'r', 'name': '주차장', 'type': 'other', 'x': 0, 'y': 0, 'w': 100, 'd': 100}]
        status, out = self.put(a, state, rev)
        self.assertEqual(status, 200, out)
        self.assertEqual(out['structure']['buildings'][0]['bf'], 5)


if __name__ == '__main__':
    unittest.main()
