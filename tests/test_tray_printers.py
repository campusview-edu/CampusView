"""[이 PC 등록]이 함께 올리는 프린터 (tray → 프린터 목록). Fictional sample school and made-up printers only."""
import http.server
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

LASER = {'name': '2층 교무실 흑백', 'ip': '10.77.1.20', 'driver': 'SampleCo Laser 100', 'ipp': True}
COLOR = {'name': '2층 컬러', 'ip': '10.77.1.21', 'driver': '', 'ipp': False}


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
                         ('2층 교무실 흑백', 'SampleCo Laser 100', '', True, 'main', 2, '2층 교무실', '사용'))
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
        self.assertEqual(self.push(token, [other_name])[1], {'added': 0, 'known': 1, 'skipped': []})
        self.assertEqual(self.printers(), before)
        self.assertEqual(self.push(token, [{**COLOR, 'ip': '10.77.1.30'}, {**COLOR, 'ip': '10.77.1.30'}])[1]['added'], 1)

    def test_a_shared_mac_does_not_hide_a_printer(self):
        gateway = '02:00:00:00:00:fe'                           # what Proxy ARP answers for every other subnet
        self.boss.post('/api/devices/printers', {'name': 'far one', 'ip': '10.77.8.1', 'mac': gateway})
        token = self.connect(self.teacher('T001'))
        out = self.push(token, [{**COLOR, 'ip': '10.77.8.2', 'mac': gateway}, {**COLOR, 'name': 'b', 'ip': '10.77.8.3', 'mac': gateway}])[1]
        self.assertEqual((out['added'], out['known']), (2, 0), out)
        self.assertEqual([p['mac'] for p in self.printers() if p.get('source')], ['', ''], 'a MAC the tray sends is not read')

    def while_another_writes(self, request, change):
        """Hold the database's write lock, start the request, make a change, let go: what the request then sees."""
        other = sqlite3.connect(self.db_path, isolation_level=None, timeout=10)
        other.execute('BEGIN IMMEDIATE')
        results = []
        thread = threading.Thread(target=lambda: results.append(request()))
        thread.start()
        time.sleep(1.5)
        change(other)
        other.execute('COMMIT')
        other.close()
        thread.join()
        return results[0]

    def insert(self, ip):
        payload = json.dumps({'name': 'tray one', 'ip': ip, 'source': 'tray'})
        return lambda db: db.execute('INSERT INTO printers VALUES(?,?,?,?)', ('f' * 16, payload, '2027-01-01', 'x'))

    def test_an_administrator_saving_while_the_tray_adds_makes_no_second_row(self):
        status, _ = self.while_another_writes(lambda: self.boss.post('/api/devices/printers', {'name': 'a', 'ip': '10.77.7.1'}), self.insert('10.77.7.1'))
        self.assertEqual(status, 409)
        self.assertEqual(len(self.printers()), 1)

    def test_an_import_while_the_tray_adds_makes_no_second_row(self):
        status, out = self.while_another_writes(
            lambda: self.boss.post('/api/devices/printers/import', {'items': [{'name': 'a', 'ip': '10.77.7.2'}]}), self.insert('10.77.7.2'))
        self.assertEqual((status, out['added'], out['updated']), (200, 0, 1), out)
        self.assertEqual(len(self.printers()), 1)

    def test_saving_an_edit_does_not_bring_back_a_printer_deleted_meanwhile(self):
        pid = self.boss.post('/api/devices/printers', {'name': 'a', 'ip': '10.77.7.3'})[1]['id']
        status, _ = self.while_another_writes(lambda: self.boss.post('/api/devices/printers', {'id': pid, 'name': 'b', 'ip': '10.77.7.3'}),
                                              lambda db: db.execute('DELETE FROM printers WHERE id=?', (pid,)))
        self.assertEqual(status, 404)
        self.assertEqual(self.printers(), [])

    def test_placeholders_and_brackets_in_names_stay_as_written(self):
        name, driver = '__IP__ __DRIVER__ [1]', '__INF__ __IPP__'
        pid = self.boss.post('/api/devices/printers', {'name': name, 'ip': '10.77.7.4', 'driver': driver, 'driverInf': r'\\server\d\x.inf'})[1]['id']
        script = self.download(f'/api/devices/printers/{pid}/connect.cmd')
        line = next(l for l in script.splitlines() if l.startswith('$Name = '))
        self.assertEqual(line, f"$Name = '{name}'; $IP = '10.77.7.4'; $Driver = '{driver}'; $Inf = '\\\\server\\d\\x.inf'; $Ipp = $false")
        for wildcard in ('Get-Printer -Name', 'Get-PrinterDriver -Name'):
            self.assertNotIn(wildcard, script)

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
        bad = ['10.77.1.0', '10.77.1.255', '192.168.255.255', '127.0.0.1', '169.254.3.4', '8.8.8.8', '0.0.0.0', '255.255.255.255', '224.0.0.1', '192.0.2.5', '100.64.0.1', '172.32.0.1',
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
               {**LASER, 'name': 'a\u2028b'}, {**LASER, 'name': '  '}, {**LASER, 'name': 5}, 'x', None]
        out = self.push(token, bad)[1]
        self.assertEqual((out['added'], len(out['skipped'])), (0, len(bad)), out)
        for body in ({'place': PLACE}, {'place': PLACE, 'printers': 'x'}, {'place': PLACE, 'printers': [LASER] * 21},
                     {'place': {'b': 'nowhere', 'f': 1, 'room': ''}, 'printers': [LASER]}, {'printers': [LASER]}):
            self.assertEqual(self.agent('POST', '/api/agent/printers', body, token)[0], 400, body)
        for mark in ('\x85', '\x9f', '\u2028', '\u2029', '\n'):
            self.assertEqual(self.push(token, [LASER], {**PLACE, 'room': f'a{mark}b'})[0], 400, repr(mark))
        self.assertEqual(self.printers(), [])

    def test_off_in_a_school_without_the_asset_ledger(self):
        token = self.connect(self.teacher('T001'))
        features = self.boss.get('/api/features')[1]['features']
        self.assertEqual(self.boss.post('/api/features', {'features': {**features, 'assets': 'off'}})[0], 200)
        self.assertEqual(self.push(token, [LASER])[0], 404)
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
$answer.ports = @($scan.GetMethod('OpenPorts').Invoke($null, [object[]]@('127.0.0.1', [int[]]@($req.port, $req.closed), 1500)))
# nobody answers here (a documentation address): the try still under way is closed without bringing the program down
$answer.silent = @($scan.GetMethod('OpenPorts').Invoke($null, [object[]]@('192.0.2.1', [int[]]@(9100), 200)))
[GC]::Collect(); [GC]::WaitForPendingFinalizers()
# a lookup that fails, on a healthy and on an offline queue; an address that is none among those to try
$odd = [Activator]::CreateInstance($listType)
foreach ($x in @(@('a', 'no-such-printer.invalid', $false), @('b', 'other-missing.invalid', $true), @('c', '10.77.6.30', $false))) {
    $p = [Activator]::CreateInstance($type); $p.Name = $x[0]; $p.Host = $x[1]; $p.Offline = $x[2]; $odd.Add($p)
}
$clock = [Diagnostics.Stopwatch]::StartNew()
$sifted = $scan.GetMethod('Sift').Invoke($null, [object[]]@(,$odd))
$answer.seconds = $clock.Elapsed.TotalSeconds
$answer.odd = @($sifted | ForEach-Object { $_.Ip })
$broken = [Activator]::CreateInstance($listType)
$p = [Activator]::CreateInstance($type); $p.Name = 'bad'; $p.Ip = 'not an address'; $p.Ok = $true; $broken.Add($p)
$answer.broken = @($scan.GetMethod('Check').Invoke($null, [object[]]@(,$broken)) | ForEach-Object { $_.Ok })
$answer.hosts = @(foreach ($texts in $req.places) { $scan.GetMethod('FirstHost').Invoke($null, [object[]]@(,[string[]]$texts)) })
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
            places = [['http://[fe80::1]:80/a', 'http://10.77.6.20:80/WebServices'], ['http://[fe80::1]/a'], ['http://printer-7:80/x']]
            inp.write_text(json.dumps({'places': places, 'queues': queues, 'port': listener.getsockname()[1], 'closed': unused.getsockname()[1],
                                       'server': f'http://127.0.0.1:{self.port}', 'token': self.connect(self.teacher('T001')), 'room': '2층 교무실'}), encoding='utf-8')
            res = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(self.work / 'run.ps1'),
                                  str(self.exe), str(inp), str(out)], capture_output=True, timeout=180)
        self.assertTrue(out.is_file(), (res.stdout + res.stderr).decode('utf-8', 'replace'))
        got = json.loads(out.read_text(encoding='utf-8'))
        self.assertEqual({f['ip']: f['ok'] for f in got['found']},
                         {'10.77.6.1': True, '10.77.6.2': True, '10.77.6.3': True, '10.77.6.4': False, '10.77.6.5': False, '10.77.6.6': True})
        self.assertEqual(next(f['driver'] for f in got['found'] if f['ip'] == '10.77.6.2'), '')
        self.assertEqual((got['ports'], got['added'], got['known']), ([True, False], 4, 0))
        self.assertEqual(got['silent'], [False])
        self.assertEqual((got['odd'], got['broken'], got['hosts']), (['10.77.6.30'], [False], ['10.77.6.20', '', 'printer-7']))
        self.assertLess(got['seconds'], 6, 'names that do not resolve share one short wait')
        self.assertEqual(sorted(p['ip'] for p in self.printers()), ['10.77.6.1', '10.77.6.2', '10.77.6.3', '10.77.6.6'])

    def test_compiles_without_warnings(self):
        self.assertNotIn('warning', self.log.lower())


# Runs the window's own steps, without showing it, against a stand-in server that answers badly.
WINDOW = r'''param($exe, $server, $folder, $out)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
$asm = [Reflection.Assembly]::LoadFrom($exe)
$hidden = [Reflection.BindingFlags]'Instance,NonPublic'
$type = $asm.GetType('CampusTray.Printer'); $cfg = $asm.GetType('CampusTray.Config')
$cfg.GetField('Folder').SetValue($null, [string]$folder)
$cfg.GetField('Server').SetValue($null, [string]$server)
$cfg.GetField('Token').SetValue($null, 'stand-in-token-0123456789')
$form = [Activator]::CreateInstance($asm.GetType('CampusTray.PcForm'))
function Field($n) { $form.GetType().GetField($n, $hidden).GetValue($form) }
function Method($n, [object[]]$a) { $form.GetType().GetMethod($n, $hidden).Invoke($form, $a) }
function Pump($until) { $t = [Diagnostics.Stopwatch]::StartNew(); while (-not (& $until)) { [Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 20; if ($t.ElapsedMilliseconds -gt 30000) { throw 'the window stayed busy' } } }
$null = Method 'Open' $null
Pump { (Field 'send').Enabled }
$answer = @{ only = (Field 'only').Text; results = @() }
$list = [Activator]::CreateInstance([Collections.Generic.List``1].MakeGenericType($type))
$p = [Activator]::CreateInstance($type); $p.Name = 'sample'; $p.Ip = '10.77.6.40'; $p.Ok = $true; $list.Add($p)
$null = Method 'ShowPrinters' (,$list)
$answer.listed = (Field 'only').Text
(Field 'number').Text = 'PC-1'; (Field 'room').Text = 'office'
foreach ($round in 1..3) {
    $null = Method 'Send' @($null, [EventArgs]::Empty)
    Pump { $form.Enabled -and (Field 'state').Text.Contains("`n") }
    $answer.results += (Field 'state').Text
}
[IO.File]::WriteAllText($out, (ConvertTo-Json $answer -Compress), (New-Object Text.UTF8Encoding $false))
'''


@unittest.skipUnless(WINDOWS, 'Windows의 csc.exe와 PowerShell이 있어야 트레이 프로그램을 시험합니다.')
class TrayWindow(unittest.TestCase):
    def test_a_bad_answer_about_printers_leaves_the_pc_registered_and_the_window_usable(self):
        answers = [(200, b'{"ok": 1}'), (200, b'{"added": "x", "known": 0, "skipped": 0}'), (500, b'oops')]

        class Stand(http.server.BaseHTTPRequestHandler):
            def answer(self, status, body):
                self.send_response(status)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):                                   # an older server: no 'printers' key
                self.answer(200, b'{"pc": {"state": "none"}, "buildings": []}')

            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                self.answer(*(answers.pop(0) if self.path == '/api/agent/printers' else (200, b'{"pc": {"state": "linked", "reason": ""}}')))

            def log_message(self, *args):
                pass

        work = Path(os.path.realpath(tempfile.mkdtemp(prefix='campusview-tray-window-test-')))
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Stand)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            exe, code, log = compile_tray(work)
            self.assertEqual(code, 0, log)
            (work / 'window.ps1').write_text(WINDOW, encoding='ascii')
            res = subprocess.run(['powershell', '-NoProfile', '-STA', '-ExecutionPolicy', 'Bypass', '-File', str(work / 'window.ps1'), str(exe),
                                  f'http://127.0.0.1:{server.server_address[1]}', str(work), str(work / 'out.json')], capture_output=True, timeout=180)
            self.assertTrue((work / 'out.json').is_file(), (res.stdout + res.stderr).decode('utf-8', 'replace'))
            got = json.loads((work / 'out.json').read_text(encoding='utf-8'))
        finally:
            server.shutdown()
            server.server_close()
            shutil.rmtree(work, ignore_errors=True)
        self.assertNotIn('프린터', got['only'], 'no list, so the window speaks of none')
        self.assertIn('프린터', got['listed'])
        self.assertEqual(answers, [])
        for text in got['results']:
            self.assertIn('등록되어 있습니다', text)
            self.assertIn('PC 등록은 끝났습니다', text)


# Printers that all answer at once, checked from a thread pool as small as a two-core PC's.
FEW_CORES = r'''param($exe, $count, $out)
$ErrorActionPreference = 'Stop'
$asm = [Reflection.Assembly]::LoadFrom($exe)
$scan = $asm.GetType('CampusTray.PrinterScan'); $type = $asm.GetType('CampusTray.Printer')
$null = [Threading.ThreadPool]::SetMinThreads(2, 2)
$list = [Activator]::CreateInstance([Collections.Generic.List``1].MakeGenericType($type))
foreach ($i in 1..[int]$count) { $p = [Activator]::CreateInstance($type); $p.Name = "p$i"; $p.Ip = '127.0.0.77'; $p.Ok = $true; $list.Add($p) }
$clock = [Diagnostics.Stopwatch]::StartNew()
$checked = $scan.GetMethod('Check').Invoke($null, [object[]]@(,$list))
$seconds = $clock.Elapsed.TotalSeconds
$answer = @{ seconds = $seconds; ok = @($checked | Where-Object { $_.Ok -and $_.Ipp }).Count }
[IO.File]::WriteAllText($out, (ConvertTo-Json $answer -Compress), (New-Object Text.UTF8Encoding $false))
'''


@unittest.skipUnless(WINDOWS, 'Windows의 csc.exe와 PowerShell이 있어야 트레이 프로그램을 시험합니다.')
class TrayCheck(unittest.TestCase):
    def test_printers_that_answer_at_once_are_not_delayed_on_a_small_pc(self):
        work = Path(os.path.realpath(tempfile.mkdtemp(prefix='campusview-tray-check-test-')))
        listeners = []
        try:
            for port in (9100, 631, 515):                       # the ports the tray tries, on a loopback address of our own
                s = socket.socket()
                listeners.append(s)
                try:
                    s.bind(('127.0.0.77', port))
                except OSError:
                    self.skipTest(f'port {port} is taken on this PC')
                s.listen(64)
            exe, code, log = compile_tray(work)
            self.assertEqual(code, 0, log)
            (work / 'few.ps1').write_text(FEW_CORES, encoding='ascii')
            res = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(work / 'few.ps1'), str(exe),
                                  '24', str(work / 'out.json')], capture_output=True, timeout=180)
            self.assertTrue((work / 'out.json').is_file(), (res.stdout + res.stderr).decode('utf-8', 'replace'))
            got = json.loads((work / 'out.json').read_text(encoding='utf-8'))
        finally:
            for s in listeners:
                s.close()
            shutil.rmtree(work, ignore_errors=True)
        self.assertEqual(got['ok'], 24)
        self.assertLess(got['seconds'], 1.4, 'every one answers: none should use up the 1.5 s wait')


class Compatibility(unittest.TestCase):
    def test_the_tray_looks_for_printers_only_when_the_server_says_so_and_sends_them_after_the_pc(self):
        cs = (REPO / 'app/tray/Pc.cs').read_text(encoding='utf-8')
        self.assertIn('d.TryGetValue("printers", out takes)', cs)       # an older server has no such key
        send = cs[cs.index('async void Send('):]
        self.assertLess(send.index('"/api/agent/pc"'), send.index('SendPrinters('))
        self.assertNotIn('/api/agent/printers', cs[:cs.index('public class Printer')])   # the daily refresh sends none


if __name__ == '__main__':
    unittest.main()
