"""교사 PC 자동 등록 (tray → 정보화기기). Fictional sample school and made-up computers only."""
import http.client
import json
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from test_reminders import ReminderBase
from test_staff import REPO, stage

INFO = {'name': 'T-ROOM-01', 'maker': 'SampleCo', 'model': 'Desk 100', 'serial': 'SN-AAA-1', 'os': 'Windows 11 Pro 24H2 (26100)'}
PLACE = {'b': 'main', 'f': 2, 'room': '2층 교무실'}


class PcBase(ReminderBase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='campusview-pc-test-'))
        stage(cls.tmp)
        cls.start()
        cls.signed_in = {}

    def setUp(self):
        super().setUp()
        db = sqlite3.connect(self.db_path)
        db.executescript("DELETE FROM pc_devices; DELETE FROM assets; DELETE FROM asset_history; DELETE FROM settings WHERE key='features';")
        db.commit()
        db.close()
        self.boss = self.admin()

    def asset(self, **over):
        status, out = self.boss.post('/api/devices/assets', {'kind': '데스크톱', 'name': '교무실 PC', 'mgmtNo': 'PC-2023-01', 'qty': 1, 'status': '사용', 'spec': 'i5/8GB', 'note': '왼쪽 자리', **over})
        self.assertEqual(status, 200, out)
        return out['id']

    def assets(self):
        return self.boss.get('/api/devices/assets')[1]['assets']

    def send(self, token, info=INFO, mgmt='PC-2023-01', place=PLACE):
        return self.agent('POST', '/api/agent/pc', {'info': info, **({'mgmtNo': mgmt, 'place': place} if mgmt is not None else {})}, token)

    def waiting(self):
        return self.boss.get('/api/devices/pcs')[1]['waiting']


class Registering(PcBase):
    def test_known_number_brings_the_ledger_up_to_date_and_keeps_what_people_wrote(self):
        aid = self.asset()
        token = self.connect(self.teacher('T001'))
        status, out = self.agent('GET', '/api/agent/pc', token=token)
        self.assertEqual((status, out['pc']['state']), (200, 'none'))
        self.assertEqual(out['buildings'][0]['floors'], [1, 2, 3])
        status, out = self.send(token, mgmt=' pc-2023-01 ')
        self.assertEqual((status, out['pc']['state']), (200, 'linked'), out)
        [a] = self.assets()
        self.assertEqual((a['id'], a['host'], a['model'], a['serial'], a['os'], a['room'], a['f']), (aid, 'T-ROOM-01', 'SampleCo Desk 100', 'SN-AAA-1', INFO['os'], '2층 교무실', 2))
        self.assertEqual((a['name'], a['spec'], a['note'], a['mgmtNo']), ('교무실 PC', 'i5/8GB', '왼쪽 자리', 'PC-2023-01'))
        self.assertEqual(a['owner'], '김가람')
        self.assertEqual(self.waiting(), [])
        history = self.boss.get(f'/api/devices/assets/{aid}/history')[1]['history']
        self.assertTrue(any('알림 프로그램' in h['by'] for h in history), history)

    def test_a_pc_without_a_serial_does_not_take_over_a_record_that_has_one(self):
        self.asset(serial='SN-LEDGER', host='OLD-HOST')
        token = self.connect(self.teacher('T001'))
        for serial in ('', 'To be filled by O.E.M.'):
            out = self.send(token, {**INFO, 'serial': serial})[1]
            self.assertEqual(out['pc']['state'], 'wait', out)
            self.assertIn('일련번호', out['pc']['reason'])
        [a] = self.assets()
        self.assertEqual((a['serial'], a['host'], a['room']), ('SN-LEDGER', 'OLD-HOST', ''))
        self.assertEqual(len(self.waiting()), 1)

    def test_a_record_that_is_not_a_pc_is_never_written_over(self):
        aid = self.asset(kind='네트워크 장비', name='복도 스위치', ip='192.0.2.9')
        token = self.connect(self.teacher('T001'))
        out = self.send(token)[1]
        self.assertEqual(out['pc']['state'], 'wait', out)
        self.assertIn('컴퓨터가 아닌', out['pc']['reason'])
        [a] = self.assets()
        self.assertEqual((a['ip'], a['host'], a['serial'], a['room']), ('192.0.2.9', '', '', ''))
        # A record linked by mistake before this check: the daily refresh leaves it alone too.
        [w] = self.waiting()
        db = sqlite3.connect(self.db_path)
        db.execute("UPDATE pc_devices SET state='linked', asset_id=? WHERE device_id=?", (aid, w['id']))
        db.commit()
        db.close()
        self.send(token, mgmt=None)
        self.assertEqual((self.assets()[0]['host'], self.assets()[0]['ip']), ('', '192.0.2.9'))

    def test_a_handwritten_pc_record_without_a_serial_is_still_updated(self):
        self.asset(kind='노트북')
        token = self.connect(self.teacher('T001'))
        self.assertEqual(self.send(token, {**INFO, 'serial': ''})[1]['pc']['state'], 'linked')
        self.assertEqual(self.assets()[0]['host'], 'T-ROOM-01')

    def test_a_matching_serial_registers_and_another_serial_is_not_refreshed_over_it(self):
        aid = self.asset(serial=' sn-aaa-1 ')
        token = self.connect(self.teacher('T001'))
        self.assertEqual(self.send(token)[1]['pc']['state'], 'linked')
        self.assertEqual(self.assets()[0]['host'], 'T-ROOM-01')
        self.asset(id=aid, serial='SN-NEW-OWNER', host='NEW-HOST')
        self.send(token, mgmt=None)
        self.assertEqual((self.assets()[0]['serial'], self.assets()[0]['host']), ('SN-NEW-OWNER', 'NEW-HOST'))

    def test_daily_refresh_leaves_a_record_that_now_stands_for_several(self):
        aid = self.asset()
        token = self.connect(self.teacher('T001'))
        self.assertEqual(self.send(token)[1]['pc']['state'], 'linked')
        self.asset(id=aid, qty=5, host='', os='')
        self.send(token, mgmt=None)
        self.assertEqual((self.assets()[0]['host'], self.assets()[0]['os']), ('', ''))

    def test_accepting_onto_a_record_that_is_no_computer_gives_it_the_chosen_kind(self):
        aid = self.asset(kind='네트워크 장비', name='복도 스위치')
        token = self.connect(self.teacher('T001'))
        self.assertEqual(self.send(token)[1]['pc']['state'], 'wait')
        [w] = self.waiting()
        ask = {'id': w['id'], 'mgmtNo': 'PC-2023-01', 'kind': '노트북'}
        status, out = self.boss.post('/api/devices/pcs/accept', ask)
        self.assertEqual((status, out['asset']['kind']), (409, '네트워크 장비'))
        status, out = self.boss.post('/api/devices/pcs/accept', {**ask, 'replace': True})
        self.assertEqual((status, out['assets'][0]['id'], out['assets'][0]['kind']), (200, aid, '노트북'), out)
        self.send(token, {**INFO, 'os': 'Windows 11 Pro 25H2 (26200)'}, None)
        self.assertEqual(self.assets()[0]['os'], 'Windows 11 Pro 25H2 (26200)', 'it is a computer now, so it is refreshed')

    def test_daily_refresh_changes_facts_only_and_quietly_for_an_unregistered_pc(self):
        self.asset(owner='최라온')
        token = self.connect(self.teacher('T001'))
        self.assertEqual(self.send(token, mgmt=None)[1]['pc']['state'], 'none')
        self.assertNotIn('host', {k: v for k, v in self.assets()[0].items() if v})
        self.send(token)
        self.assertEqual(self.assets()[0]['owner'], '최라온', 'the name in the ledger stays')
        self.send(token, {**INFO, 'os': 'Windows 11 Pro 25H2 (26200)'}, None)
        a = self.assets()[0]
        self.assertEqual((a['os'], a['room']), ('Windows 11 Pro 25H2 (26200)', '2층 교무실'))

    def test_doubtful_ones_wait_for_the_administrator(self):
        token = self.connect(self.teacher('T001'))
        out = self.send(token, mgmt='PC-9999')[1]
        self.assertEqual(out['pc']['state'], 'wait')
        self.assertIn('관리대장에 없는', out['pc']['reason'])
        self.assertEqual(self.assets(), [])
        self.asset(serial='SN-OTHER')
        self.assertIn('다른 PC', self.send(token)[1]['pc']['reason'])
        self.assertEqual(self.assets()[0]['serial'], 'SN-OTHER')
        [w] = self.waiting()                                   # one computer waits once, with its latest answer
        self.assertEqual((w['by'], w['mgmtNo'], w['info']['name']), ('김가람', 'PC-2023-01', 'T-ROOM-01'))
        # An existing record is changed only when the administrator says so.
        status, out = self.boss.post('/api/devices/pcs/accept', {'id': w['id'], 'mgmtNo': 'PC-2023-01', 'kind': '데스크톱'})
        self.assertEqual((status, out['asset']['serial']), (409, 'SN-OTHER'))
        status, out = self.boss.post('/api/devices/pcs/accept', {'id': w['id'], 'mgmtNo': 'PC-2023-01', 'kind': '데스크톱', 'replace': True})
        self.assertEqual((status, out['waiting'], out['assets'][0]['serial']), (200, [], 'SN-AAA-1'))
        self.assertEqual(self.agent('GET', '/api/agent/pc', token=token)[1]['pc']['state'], 'linked')

    def test_administrator_adds_or_drops(self):
        t1, t2 = self.connect(self.teacher('T001')), self.connect(self.teacher('T002'))
        self.send(t1, mgmt='PC-NEW-1')
        self.send(t2, {**INFO, 'name': 'MINE', 'serial': 'SN-B'}, 'PC-NEW-2')
        by = {w['info']['name']: w['id'] for w in self.waiting()}
        status, out = self.boss.post('/api/devices/pcs/accept', {'id': by['T-ROOM-01'], 'mgmtNo': 'PC-NEW-1', 'kind': '노트북'})
        self.assertEqual(status, 200, out)
        self.assertEqual([(a['kind'], a['name'], a['owner'], a['b'], a['mgmtNo']) for a in out['assets']], [('노트북', 'T-ROOM-01', '김가람', 'main', 'PC-NEW-1')])
        self.assertEqual(self.boss.post('/api/devices/pcs/drop', {'id': by['MINE']})[1]['waiting'], [])
        self.assertEqual(self.boss.post('/api/devices/pcs/drop', {'id': by['MINE']})[0], 404)
        self.assertEqual(self.agent('GET', '/api/agent/pc', token=t2)[1]['pc']['state'], 'dropped')
        self.assertEqual(len(self.assets()), 1)

    def test_second_pc_cannot_take_a_registered_number_but_the_same_pc_can_connect_again(self):
        self.asset()
        t1, t2 = self.connect(self.teacher('T001')), self.connect(self.teacher('T002'))
        self.send(t1)
        self.boss.post('/api/devices/assets', {**{k: v for k, v in self.assets()[0].items() if k not in ('updatedAt', 'updatedBy')}, 'serial': ''})
        self.assertIn('이미 등록', self.send(t2, {**INFO, 'name': 'OTHER', 'serial': 'SN-Z'})[1]['pc']['reason'])
        self.agent('POST', '/api/agent/disconnect', {}, t1)
        again = self.connect(self.teacher('T003'))
        self.assertEqual(self.send(again, mgmt=None)[1]['pc']['state'], 'linked', 'the computer keeps its record')

    def test_only_the_five_facts_are_kept_and_bad_input_is_refused(self):
        token = self.connect(self.teacher('T001'))
        self.send(token, {**INFO, 'programs': ['x'], 'serial': 'To be filled by O.E.M.'}, 'PC-1')
        [w] = self.waiting()
        self.assertEqual(sorted(w['info']), ['ip', 'maker', 'model', 'name', 'os', 'serial'])
        self.assertEqual(w['info']['serial'], '')
        for info, mgmt, place in ((INFO, '', PLACE), (INFO, 'A', {'b': 'nowhere', 'f': 1, 'room': ''}), (INFO, 'A', {'b': 'main', 'f': 77, 'room': ''}),
                                  (INFO, 'A', {}), ({**INFO, 'name': ''}, 'A', PLACE), ('x', 'A', PLACE), (INFO, 5, PLACE)):
            self.assertEqual(self.send(token, info, mgmt, place)[0], 400, (info, mgmt, place))
        self.assertEqual(self.send('wrong')[0], 401)

    def test_who_may_see_it(self):
        self.asset()
        self.send(self.connect(self.teacher('T001')))
        self.assertEqual(self.client().get('/api/devices/pcs')[0], 401)
        self.assertEqual(self.teacher('T002').get('/api/devices/pcs')[0], 401)
        guest = self.client().get('/api/devices/assets')[1]['assets'][0]
        for private in ('serial', 'ip', 'host', 'os'):
            self.assertNotIn(private, guest)

    def test_switched_off_with_the_asset_feature(self):
        token = self.connect(self.teacher('T001'))
        self.assertEqual(self.boss.post('/api/features', {'features': {**self.boss.get('/api/features')[1]['features'], 'assets': 'off'}})[0], 200)
        self.assertEqual(self.agent('GET', '/api/agent/pc', token=token)[0], 404)
        self.assertEqual(self.send(token)[0], 404)

    def test_buildings_returns_rooms_saved_under_colon_keys(self):
        def put_state(body, revision):
            conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
            conn.request('PUT', '/api/state', json.dumps(body).encode(), {
                'Cookie': '; '.join(f'{k}={v}' for k, v in self.boss.cookies.items()), 'Content-Type': 'application/json',
                'Origin': f'http://127.0.0.1:{self.port}', 'X-CSRF-Token': self.boss.csrf, 'If-Match': str(revision)})
            res = conn.getresponse()
            out = json.loads(res.read())
            conn.close()
            return res.status, out

        orig = self.boss.get('/api/state')[1]
        base = {k: orig[k] for k in ('schema', 'cameras', 'structure', 'interiors')}
        edited = json.loads(json.dumps(base))
        for b in edited['structure']['buildings']:
            if b['id'] == 'main':
                b['bf'] = 1
        room = lambda rid, name, kind='classroom': {'id': rid, 'name': name, 'type': kind, 'x': 0, 'y': 0, 'w': 20, 'd': 20}
        edited['interiors'] = {
            **edited['interiors'],
            'main:-1': [room('b1', '기계실', 'other')],
            'main:1': [room('r1', '1-1'), room('r2', '행정실', 'office'), {'id': 'd1', 'name': '정문', 'type': 'door', 'x': 45, 'y': 99, 'w': 10, 'd': 1, 'wall': 's', 'span': 10, 'offset': 50}],
            'main:2': [room('r3', '교무실', 'office')],
            'main:99': [room('rf', '옥탑 계단실', 'stairs')],
        }
        status, saved = put_state(edited, orig['revision'])
        self.assertEqual(status, 200, saved)
        try:
            token = self.connect(self.teacher('T001'))
            status, out = self.agent('GET', '/api/agent/pc', token=token)
            self.assertEqual(status, 200, out)
            main = next(b for b in out['buildings'] if b['id'] == 'main')
            self.assertEqual(main['floors'], [-1, 1, 2, 3])
            self.assertEqual(main['rooms'], {'-1': ['기계실'], '1': ['1-1', '행정실'], '2': ['교무실']})
        finally:
            status, restored = put_state(base, saved['revision'])
            self.assertEqual(status, 200, restored)


class Tray(unittest.TestCase):
    def test_reads_only_what_was_agreed_and_only_after_the_teacher_registers(self):
        cs = (REPO / 'app/tray/Pc.cs').read_text(encoding='utf-8')
        for part in ('Win32_BIOS', 'SystemManufacturer', 'SystemProductName', 'MachineName', 'CurrentBuild', '설치한 프로그램이나 사용 기록은 모으지 않습니다'):
            self.assertIn(part, cs)
        for never in ('Win32_Product', 'Uninstall', 'UserName', 'GetProcesses'):
            self.assertNotIn(never, cs)
        self.assertLess(cs.index('state != "linked"'), cs.index('{ { "info", info } }'))
        ps = (REPO / 'build/build-tray.ps1').read_text(encoding='utf-8')
        self.assertIn('Pc.cs', ps)
        self.assertIn('System.Management.dll', ps)


if __name__ == '__main__':
    unittest.main()
