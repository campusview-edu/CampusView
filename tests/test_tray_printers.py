"""[이 PC 등록]이 함께 올리는 프린터 (tray → 프린터 목록). Fictional sample school and made-up printers only."""
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

from test_pcs import INFO, PLACE, PcBase
from test_staff import REPO
from test_training_tray import WINDOWS, compile_tray

LASER = {'name': '2층 교무실 흑백', 'ip': '10.77.1.20', 'driver': 'SampleCo Laser 100', 'mac': '02:00:00:00:00:20', 'ipp': True}
COLOR = {'name': '2층 컬러', 'ip': '10.77.1.21', 'driver': '', 'mac': '', 'ipp': False}


class PrinterBase(PcBase):
    def setUp(self):
        super().setUp()
        db = sqlite3.connect(self.db_path)
        db.executescript('DELETE FROM printers;')
        db.commit()
        db.close()

    def push(self, token, printers, place=PLACE):
        return self.agent('POST', '/api/agent/printers', {'place': place, 'printers': printers}, token)

    def printers(self, client=None):
        return (client or self.boss).get('/api/devices/printers')[1]['printers']


class Sending(PrinterBase):
    def test_new_ones_are_added_at_the_chosen_place_without_approval(self):
        token = self.connect(self.teacher('T001'))
        self.assertIs(self.agent('GET', '/api/agent/pc', token=token)[1]['printers'], True)
        status, out = self.push(token, [LASER, COLOR])
        self.assertEqual((status, out), (200, {'added': 2, 'known': 0, 'skipped': []}))
        got = {p['ip']: p for p in self.printers()}
        p = got['10.77.1.20']
        self.assertEqual((p['name'], p['driver'], p['mac'], p['ipp'], p['b'], p['f'], p['room'], p['status']),
                         ('2층 교무실 흑백', 'SampleCo Laser 100', '02:00:00:00:00:20', True, 'main', 2, '2층 교무실', '사용'))
        self.assertEqual((p['source'], p['sentBy'], p['updatedBy'], p['driverInf']), ('tray', '김가람', '알림 프로그램', ''))

    def test_only_the_administrator_sees_who_sent_it(self):
        self.push(self.connect(self.teacher('T001')), [LASER])
        for client in (self.client(), self.teacher('T002')):
            [p] = self.printers(client)
            for private in ('ip', 'mac', 'source', 'sentBy', 'sentStaff', 'sentDevice'):
                self.assertNotIn(private, p)
            self.assertNotIn('김가람', json.dumps(p, ensure_ascii=False))

    def test_needs_a_connected_tray_program(self):
        web = self.teacher('T001')
        self.assertEqual(self.push(None, [LASER])[0], 401)
        self.assertEqual(self.push('x' * 43, [LASER])[0], 401)
        self.assertEqual(web.post('/api/agent/printers', {'place': PLACE, 'printers': [LASER]})[0], 401, 'a web login is not enough')
        token = self.connect(web)
        self.agent('POST', '/api/agent/disconnect', {}, token)
        self.assertEqual(self.push(token, [LASER])[0], 401)
        self.assertEqual(self.printers(), [])

    def test_what_is_in_the_list_is_never_changed(self):
        status, out = self.boss.post('/api/devices/printers', {**LASER, 'name': '관리자가 적은 이름', 'driver': 'Admin Driver', 'b': 'main', 'f': 1,
                                                                'room': '1-1', 'driverInf': r'\\server\drivers\x.inf', 'note': '메모'})
        self.assertEqual(status, 200, out)
        before = self.printers()
        token = self.connect(self.teacher('T001'))
        other_name = {**LASER, 'name': '다른 이름', 'driver': 'Other'}
        moved = {**COLOR, 'mac': LASER['mac']}                  # the same printer on a new address
        self.assertEqual(self.push(token, [other_name, moved])[1], {'added': 0, 'known': 2, 'skipped': []})
        self.assertEqual(self.printers(), before)
        self.assertEqual(self.push(token, [{**COLOR, 'ip': '10.77.1.30'}, {**COLOR, 'ip': '10.77.1.30'}])[1]['added'], 1)

    def test_one_address_sent_by_several_pcs_at_once_becomes_one_printer(self):
        tokens = [self.connect(self.teacher(sid)) for sid in ('T001', 'T002', 'T003')]
        batch = [{**COLOR, 'name': f'P{n}', 'ip': f'10.77.2.{n}'} for n in range(1, 11)]
        start, results = threading.Barrier(9), []

        def go(token):
            start.wait()
            results.append(self.push(token, batch))
        threads = [threading.Thread(target=go, args=(t,)) for t in tokens * 3]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual([s for s, _ in results], [200] * 9, results)
        self.assertEqual(sum(o['added'] for _, o in results), 10)
        self.assertEqual(sorted(p['ip'] for p in self.printers()), sorted(p['ip'] for p in batch))

    def test_a_second_printer_of_one_name_gets_a_number(self):
        token = self.connect(self.teacher('T001'))
        long = '가' * 60
        self.push(token, [{**COLOR, 'name': 'Laser', 'ip': '10.77.3.1'}, {**COLOR, 'name': long, 'ip': '10.77.3.3'}])
        self.push(token, [{**COLOR, 'name': 'laser', 'ip': '10.77.3.2'}, {**COLOR, 'name': long, 'ip': '10.77.3.4'}])
        names = {p['ip']: p['name'] for p in self.printers()}
        self.assertEqual((names['10.77.3.2'], names['10.77.3.4']), ('laser (2)', '가' * 56 + ' (2)'))

    def test_only_school_network_addresses(self):
        token = self.connect(self.teacher('T001'))
        bad = ['127.0.0.1', '169.254.3.4', '8.8.8.8', '0.0.0.0', '255.255.255.255', '224.0.0.1', '192.0.2.5', '100.64.0.1', '172.32.0.1',
               '::1', '::ffff:10.0.0.1', 'printer.local', '10.77.1.20 ', '010.77.1.20', '']
        for at in range(0, len(bad), 20):
            out = self.push(token, [{**LASER, 'ip': ip} for ip in bad[at:at + 20]])[1]
            self.assertEqual((out['added'], len(out['skipped'])), (0, len(bad[at:at + 20])), out)
        self.assertEqual(self.push(token, [{**LASER, 'ip': 168427777}])[1]['added'], 0)
        self.assertEqual(self.printers(), [])
        ok = [{**COLOR, 'name': f'n{i}', 'ip': ip} for i, ip in enumerate(('10.0.0.9', '172.16.0.9', '172.31.255.9', '192.168.0.9'))]
        self.assertEqual(self.push(token, ok)[1]['added'], 4)

    def test_lengths_control_characters_and_shapes(self):
        token = self.connect(self.teacher('T001'))
        bad = [{**LASER, 'name': 'a' * 61}, {**LASER, 'driver': 'a' * 121}, {**LASER, 'name': 'a\nb'}, {**LASER, 'driver': 'a\x00'},
               {**LASER, 'name': 'a\u2028b'}, {**LASER, 'mac': 'zz'}, {**LASER, 'name': '  '}, {**LASER, 'name': 5}, 'x', None]
        out = self.push(token, bad)[1]
        self.assertEqual((out['added'], len(out['skipped'])), (0, len(bad)), out)
        for body in ({'place': PLACE}, {'place': PLACE, 'printers': 'x'}, {'place': PLACE, 'printers': [LASER] * 21},
                     {'place': {'b': 'nowhere', 'f': 1, 'room': ''}, 'printers': [LASER]}, {'printers': [LASER]}):
            self.assertEqual(self.agent('POST', '/api/agent/printers', body, token)[0], 400, body)
        self.assertEqual(self.printers(), [])

    def test_name_and_driver_cannot_leave_the_quotes_of_the_connect_script(self):
        token = self.connect(self.teacher('T001'))
        evil = "x'; Start-Process calc; '‘’‚‛$(calc)`\"&|<>%"
        out = self.push(token, [{**LASER, 'name': evil, 'driver': evil, 'driverInf': r'\\evil\share\x.inf', 'note': evil, 'status': '고장'}])[1]
        self.assertEqual(out['added'], 1, out)
        [p] = self.printers()
        self.assertEqual((p['driverInf'], p['note'], p['status']), ('', '', '사용'), 'nothing else the PC sends is read')
        for value in (p['name'], p['driver']):
            self.assertFalse(set(value) & set('\'"`$;&|<>%‘’‚‛'), value)
        script = self.download(f'/api/devices/printers/{p["id"]}/connect.cmd')
        line = next(l for l in script.splitlines() if l.startswith('$Name = '))
        self.assertEqual(line, f"$Name = '{p['name']}'; $IP = '10.77.1.20'; $Driver = '{p['driver']}'; $Inf = ''; $Ipp = $true")

    def download(self, path):
        import http.client
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
        conn.request('GET', path, headers={'Cookie': '; '.join(f'{k}={v}' for k, v in self.boss.cookies.items())})
        body = conn.getresponse().read().decode('utf-8')
        conn.close()
        return body

    def test_one_computer_or_teacher_has_a_limit(self):
        teacher = self.teacher('T001')
        token = self.connect(teacher)
        many = lambda start: [{**COLOR, 'name': f'p{i}', 'ip': f'10.77.4.{i}'} for i in range(start, start + 20)]
        self.assertEqual(self.push(token, many(1))[1]['added'], 20)
        out = self.push(token, many(21))[1]
        self.assertEqual((out['added'], len(out['skipped'])), (10, 10), out)
        self.assertEqual(self.push(self.connect(teacher), many(100))[1]['added'], 0, 'connecting again does not start over')
        self.assertEqual(self.push(token, many(1))[1]['known'], 20)
        self.assertEqual(self.push(self.connect(self.teacher('T002')), many(100))[1]['added'], 20)

    def test_the_mark_survives_edits_and_imports(self):
        self.push(self.connect(self.teacher('T001')), [LASER])
        [p] = self.printers()
        edit = {k: v for k, v in p.items() if k not in ('updatedAt', 'updatedBy', 'source', 'sentBy', 'sentStaff', 'sentDevice')}
        self.assertEqual(self.boss.post('/api/devices/printers', {**edit, 'note': '고침'})[0], 200)
        for mode in ({}, {'mode': 'overwrite'}):
            self.assertEqual(self.boss.post('/api/devices/printers/import', {'items': [{'name': 'x', 'ip': p['ip'], 'model': 'M'}], **mode})[0], 200)
            [now] = self.printers()
            self.assertEqual((now['source'], now['sentBy'], now['note']), ('tray', '김가람', '고침'))
        forged = {'name': 'y', 'ip': '10.77.5.5', 'source': 'tray', 'sentBy': '남'}
        self.boss.post('/api/devices/printers', forged)
        self.assertNotIn('source', next(q for q in self.printers() if q['ip'] == '10.77.5.5'))

    def test_a_deleted_printer_comes_back_only_when_a_teacher_registers_again(self):
        self.asset()
        token = self.connect(self.teacher('T001'))
        self.push(token, [LASER])
        self.boss.post('/api/devices/printers/delete', {'id': self.printers()[0]['id']})
        self.send(token)                                        # the PC registration and its daily refresh add none
        self.send(token, mgmt=None)
        self.assertEqual(self.printers(), [])
        self.assertEqual(self.push(token, [LASER])[1]['added'], 1)

    def test_the_printer_feature_switches_it_off_and_leaves_pc_registration(self):
        self.asset()
        token = self.connect(self.teacher('T001'))
        features = self.boss.get('/api/features')[1]['features']
        self.assertEqual(self.boss.post('/api/features', {'features': {**features, 'printers': 'off'}})[0], 200)
        self.assertIs(self.agent('GET', '/api/agent/pc', token=token)[1]['printers'], False)
        self.assertEqual(self.push(token, [LASER])[0], 404)
        self.assertEqual(self.send(token)[1]['pc']['state'], 'linked')

    def test_an_older_tray_registers_as_before(self):
        self.asset()
        token = self.connect(self.teacher('T001'))
        status, out = self.send(token, {**INFO})
        self.assertEqual((status, out['pc']['state']), (200, 'linked'))
        self.assertEqual(self.printers(), [])

    def test_a_request_that_waited_out_a_reset_adds_nothing(self):
        token = self.connect(self.teacher('T001'))
        gate, results = self.httpd.store.gate, []
        with gate.alone():
            waiting = threading.Thread(target=lambda: results.append(self.push(token, [LASER])))
            waiting.start()
            time.sleep(1)
            gate.moved()
        waiting.join()
        self.assertEqual(results[0][0], 409, results)
        self.assertEqual(self.printers(), [])


# Loads the compiled tray and runs the printer steps on made-up queues; the answer is a UTF-8 JSON file.
RUNNER = r'''param($exe, $in, $out)
$ErrorActionPreference = 'Stop'
$asm = [Reflection.Assembly]::LoadFrom($exe)
$req = Get-Content -Raw -Encoding UTF8 $in | ConvertFrom-Json
$scan = $asm.GetType('CampusTray.PrinterScan'); $type = $asm.GetType('CampusTray.Printer'); $api = $asm.GetType('CampusTray.Api')
$listType = [Collections.Generic.List``1].MakeGenericType($type)
$queues = [Activator]::CreateInstance($listType)
foreach ($q in $req.queues) {
    $p = [Activator]::CreateInstance($type)
    foreach ($f in $q.PSObject.Properties) { $type.GetField($f.Name).SetValue($p, $f.Value) }
    $queues.Add($p)
}
$found = $scan.GetMethod('Sift').Invoke($null, [object[]]@(,$queues))
$answer = @{ found = @($found | ForEach-Object { @{ name = $_.Name; ip = $_.Ip; driver = $_.Driver; ok = $_.Ok } }) }
$answer.open = $scan.GetMethod('Open').Invoke($null, [object[]]@('127.0.0.1', [int]$req.port, 1500))
$answer.shut = $scan.GetMethod('Open').Invoke($null, [object[]]@('127.0.0.1', [int]$req.closed, 500))
$place = [Activator]::CreateInstance([Collections.Generic.Dictionary[string,object]])
$place.Add('b', 'main'); $place.Add('f', 2); $place.Add('room', [string]$req.room)
$ticked = [Activator]::CreateInstance($listType)
foreach ($p in $found) { if ($p.Ok) { $ticked.Add($p) } }
$body = $scan.GetMethod('Body').Invoke($null, [object[]]@($place, $ticked))
$call = $api.GetMethods() | Where-Object { $_.Name -eq 'Call' -and $_.GetParameters().Count -eq 4 }
$sent = $call.Invoke($null, [object[]]@([string]$req.server, [string]$req.token, '/api/agent/printers', $body))
$answer.added = $sent['added']; $answer.known = $sent['known']
[IO.File]::WriteAllText($out, (ConvertTo-Json $answer -Depth 4 -Compress), (New-Object Text.UTF8Encoding $false))
'''


@unittest.skipUnless(WINDOWS, 'Windows의 csc.exe와 PowerShell이 있어야 트레이 프로그램을 시험합니다.')
class TrayScan(PrinterBase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.work = Path(os.path.realpath(tempfile.mkdtemp(prefix='campusview-tray-printer-test-')))
        cls.exe, code, cls.log = compile_tray(cls.work)
        if code:
            raise AssertionError(cls.log)
        (cls.work / 'run.ps1').write_text(RUNNER, encoding='ascii')

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.work, ignore_errors=True)

    def test_picks_healthy_network_printers_and_sends_them(self):
        q = lambda name, port, **over: {'Name': name, 'Port': port, **over}
        queues = [
            q('교무실 흑백', 'PORT_A', Host='10.77.6.1', Driver='SampleCo Laser'),
            q('교무실 흑백 (복사본 1)', 'PORT_A2', Host='10.77.6.1'),          # the same address twice
            q('IP 이름 포트', 'IP_10.77.6.2', Driver='Microsoft IPP Class Driver'),
            q('IPP 주소 포트', 'http://10.77.6.3:631/ipp/print'),
            q('꺼진 프린터', '10.77.6.4', Offline=True),
            q('용지 없음', '10.77.6.5', Error=4),
            q('용지 부족', '10.77.6.6', Error=3),
            q('USB 프린터', 'USB001'), q('Sample PDF', 'PORTPROMPT:'), q('가상', 'nul:'),
            q('공유 프린터', r'\\10.77.6.9\queue'), q(r'\\other-pc\shared', '10.77.6.10'),
            q('바깥 주소', 'x', Host='8.8.8.8'), q('자기 자신', 'x', Host='127.0.0.1'), q('링크 로컬', '169.254.1.1'),
        ]
        with socket.socket() as listener, socket.socket() as unused:
            listener.bind(('127.0.0.1', 0))
            listener.listen()
            unused.bind(('127.0.0.1', 0))
            inp, out = self.work / 'in.json', self.work / 'out.json'
            inp.write_text(json.dumps({'queues': queues, 'port': listener.getsockname()[1], 'closed': unused.getsockname()[1],
                                       'server': f'http://127.0.0.1:{self.port}', 'token': self.connect(self.teacher('T001')), 'room': '2층 교무실'}), encoding='utf-8')
            res = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(self.work / 'run.ps1'),
                                  str(self.exe), str(inp), str(out)], capture_output=True, timeout=180)
        self.assertTrue(out.is_file(), (res.stdout + res.stderr).decode('utf-8', 'replace'))
        got = json.loads(out.read_text(encoding='utf-8'))
        self.assertEqual({f['ip']: f['ok'] for f in got['found']},
                         {'10.77.6.1': True, '10.77.6.2': True, '10.77.6.3': True, '10.77.6.4': False, '10.77.6.5': False, '10.77.6.6': True})
        self.assertEqual(next(f['driver'] for f in got['found'] if f['ip'] == '10.77.6.2'), '')
        self.assertEqual((got['open'], got['shut'], got['added'], got['known']), (True, False, 4, 0))
        self.assertEqual(sorted(p['ip'] for p in self.printers()), ['10.77.6.1', '10.77.6.2', '10.77.6.3', '10.77.6.6'])

    def test_compiles_without_warnings(self):
        self.assertNotIn('warning', self.log.lower())


class Compatibility(unittest.TestCase):
    def test_the_tray_looks_for_printers_only_when_the_server_says_so_and_sends_them_after_the_pc(self):
        cs = (REPO / 'app/tray/Pc.cs').read_text(encoding='utf-8')
        self.assertIn('d.TryGetValue("printers", out takes)', cs)       # an older server has no such key
        send = cs[cs.index('async void Send('):]
        self.assertLess(send.index('"/api/agent/pc"'), send.index('SendPrinters('))
        self.assertNotIn('/api/agent/printers', cs[:cs.index('public class Printer')])   # the daily refresh sends none


if __name__ == '__main__':
    unittest.main()
