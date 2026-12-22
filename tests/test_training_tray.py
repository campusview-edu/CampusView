"""연수 이수증 in the tray program: compiled with the Windows C# compiler and driven from PowerShell by reflection,
against a real server in a temporary folder. Fictional sample school and made-up trainings only."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_staff import REPO  # noqa: E402
from test_training import PDF, TrainingBase  # noqa: E402

CSC = Path(os.environ.get('windir', r'C:\Windows')) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
WINDOWS = os.name == 'nt' and CSC.is_file() and bool(shutil.which('powershell'))

# Loads the compiled program and runs one step; the request and the answer are UTF-8 JSON files.
RUNNER = r'''param($exe, $in, $out)
$ErrorActionPreference = 'Stop'
$asm = [Reflection.Assembly]::LoadFrom($exe)
$req = Get-Content -Raw -Encoding UTF8 $in | ConvertFrom-Json
$safe = $asm.GetType('CampusTray.SafePath'); $api = $asm.GetType('CampusTray.TrainingClient')
function Invoke-Step($type, $name, [object[]]$a) {
    try { return $type.GetMethod($name).Invoke($null, $a) }
    catch { $e = $_.Exception; while ($e.InnerException) { $e = $e.InnerException }; throw $e }
}
$answer = @{}
try {
    switch ($req.op) {
        'resolve' { $answer.paths = @(foreach ($p in $req.paths) { Invoke-Step $safe 'Resolve' @([string]$req.root, [string]$p) }) }
        'upload' { $answer.path = Invoke-Step $api 'Upload' @([string]$req.server, [string]$req.token, [string]$req.cid, [string[]]$req.courses, [string]$req.file, [long]$req.max) }
        'download' {
            $r = Invoke-Step $api 'DownloadAll' @([string]$req.server, [string]$req.token, [string]$req.cid, [string]$req.folder, $null)
            $answer.added = $r.Added; $answer.updated = $r.Updated; $answer.failed = @($r.Failed)
        }
        'status' { $answer.people = @(Invoke-Step $api 'Status' @([string]$req.server, [string]$req.token, [string]$req.cid) | ForEach-Object { if ($_.Submitted) { $_.Name } }) }
        'excel' { Invoke-Step $api 'SaveExcel' @([string]$req.server, [string]$req.token, [string]$req.cid, [string]$req.file) | Out-Null }
        'load' {
            $o = Invoke-Step $api 'Load' @([string]$req.server, [string]$req.token)
            $answer.max = $o.MaxBytes; $answer.titles = @($o.Collections | ForEach-Object { $_.Title }); $answer.mine = @($o.Collections | ForEach-Object { $_.MyFiles } | ForEach-Object { $_.Path })
        }
        'close' { Invoke-Step $api 'SetClosed' @([string]$req.server, [string]$req.token, [string]$req.cid, [bool]$req.closed) | Out-Null }
        'closed' { $answer.closed = @((Invoke-Step $api 'Load' @([string]$req.server, [string]$req.token)).Collections | Where-Object { $_.Closed } | ForEach-Object { $_.Id }) }
        'delete' { Invoke-Step $api 'Delete' @([string]$req.server, [string]$req.token, [string]$req.fid) | Out-Null }
        'notify' { $answer.sent = Invoke-Step $api 'Notify' @([string]$req.server, [string]$req.token, [string]$req.cid, [string]$req.date) }
    }
} catch { $answer.error = $_.Exception.Message }
[IO.File]::WriteAllText($out, (ConvertTo-Json $answer -Depth 4 -Compress), (New-Object Text.UTF8Encoding $false))
'''


def compile_tray(folder):
    exe = folder / 'CampusTray.exe'
    res = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(REPO / 'build/build-tray.ps1'),
                          '-Out', str(exe), '-Version', '1.2.3'], capture_output=True, timeout=180)
    return exe, res.returncode, (res.stdout + res.stderr).decode('utf-8', 'replace')


@unittest.skipUnless(WINDOWS, 'Windows의 csc.exe와 PowerShell이 있어야 트레이 프로그램을 시험합니다.')
class TrayTraining(TrainingBase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.work = Path(os.path.realpath(tempfile.mkdtemp(prefix='campusview-tray-test-')))
        cls.exe, code, cls.log = compile_tray(cls.work)
        (cls.work / 'run.ps1').write_text(RUNNER, encoding='ascii')
        if code:
            raise AssertionError(cls.log)

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.work, ignore_errors=True)        # the exe stays loaded only until PowerShell ends

    def run_tray(self, op, **args):
        inp, out = self.work / 'in.json', self.work / 'out.json'
        out.unlink(missing_ok=True)
        inp.write_text(json.dumps({'op': op, **args}), encoding='utf-8')
        res = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(self.work / 'run.ps1'),
                              str(self.exe), str(inp), str(out)], capture_output=True, timeout=180)
        self.assertTrue(out.is_file(), (res.stdout + res.stderr).decode('utf-8', 'replace'))
        return json.loads(out.read_text(encoding='utf-8'))

    def test_compiles_without_warnings(self):
        self.assertNotIn('warning', self.log.lower())

    def test_server_paths_cannot_leave_the_chosen_folder(self):
        root = str(self.work / '받는 폴더')
        good = ['이나래(T002)/다문화 이해.pdf', '김선생/다문화 이해 외 1건 (2).pdf', '_CON/_NUL.pdf']
        bad = ['', 'a.pdf', 'a/b/c.pdf', '../a.pdf', 'a/../b.pdf', '../../a/b.pdf', './a.pdf', 'a/..', '.. /a.pdf', '.../a.pdf',
               '/a/b.pdf', '//host/share.pdf', '\\\\host\\share\\x.pdf', 'C:/x.pdf', 'C:x/y.pdf', 'C:\\x\\y.pdf', 'a\\..\\..\\b/c.pdf',
               'a/..\\..\\c.pdf', 'a/b.pdf:stream', 'a/b.exe', 'a/b.pdf.', 'a/b.pdf ', 'a./b.pdf', ' a/b.pdf', 'CON/a.pdf',
               'a/nul.pdf', 'a/COM1.x.pdf', 'a/b?.pdf', 'a/b\n.pdf', 'a//b.pdf', 'a/']
        out = self.run_tray('resolve', root=root, paths=good + bad)
        self.assertNotIn('error', out)
        got = dict(zip(good + bad, out['paths']))
        for rel in good:
            self.assertEqual(got[rel], str(Path(root, *rel.split('/'))), rel)
        self.assertEqual([rel for rel in bad if got[rel] is not None], [])
        self.assertEqual(self.run_tray('resolve', root='relative', paths=['a/b.pdf'])['paths'], [None])

    def test_upload_status_and_download_through_the_real_server(self):
        owner, b = self.teacher('T001'), self.teacher('T002')
        cid = self.collect(owner)
        server = f'http://127.0.0.1:{self.port}'
        teacher, collector = self.connect(b), self.connect(owner)
        seen = self.run_tray('load', server=server, token=teacher)
        self.assertEqual((seen['max'], seen['titles'], seen['mine']), (20 * 1024 * 1024, ['다문화교육 연수'], []), seen)

        # A file near the limit goes through (the JSON text is larger than the old 20,000,000 characters).
        big = PDF + b'x' * (19 * 1024 * 1024)
        pdf = self.work / '이수증.pdf'
        pdf.write_bytes(big)
        ids = self.course_ids(b, cid)
        args = dict(server=server, token=teacher, cid=cid, courses=[ids['다문화 이해']], file=str(pdf), max=seen['max'])
        sent = self.run_tray('upload', **args)
        self.assertEqual(sent.get('path'), '이나래(T002)/다문화 이해.pdf', sent)
        refused = self.run_tray('upload', **{**args, 'max': 1024 * 1024})
        self.assertIn('1MB까지', refused.get('error', ''), refused)

        self.assertIn('error', self.run_tray('status', server=server, token=teacher, cid=cid))     # not a collector
        self.assertEqual(self.run_tray('status', server=server, token=collector, cid=cid)['people'], ['이나래'])

        target = self.work / '내려받기'
        got = self.run_tray('download', server=server, token=collector, cid=cid, folder=str(target))
        self.assertEqual((got.get('added'), got.get('updated'), got.get('failed')), (1, 0, []), got)
        saved = target / '이나래(T002)' / '다문화 이해.pdf'
        self.assertEqual(saved.read_bytes(), big)
        saved.write_bytes(b'old')
        got = self.run_tray('download', server=server, token=collector, cid=cid, folder=str(target))
        self.assertEqual((got.get('added'), got.get('updated'), got.get('failed')), (0, 1, []), got)
        self.assertEqual(saved.read_bytes(), big)
        self.assertEqual([p.name for p in target.rglob('*') if p.is_file()], ['다문화 이해.pdf'])       # no temporary file left

        sheet = self.work / '현황.xlsx'
        self.assertNotIn('error', self.run_tray('excel', server=server, token=collector, cid=cid, file=str(sheet)))
        self.assertEqual(sheet.read_bytes()[:2], b'PK')
        told = self.run_tray('notify', server=server, token=collector, cid=cid, date='2027-04-19')
        self.assertGreater(told.get('sent', 0), 0, told)

        self.assertIn('error', self.run_tray('close', server=server, token=teacher, cid=cid, closed=True))
        self.assertNotIn('error', self.run_tray('close', server=server, token=collector, cid=cid, closed=True))
        closed = self.run_tray('closed', server=server, token=teacher)['closed']
        self.assertIn(closed, (cid, [cid]))
        self.assertIn('마감', self.run_tray('upload', **args).get('error', ''))
        fid = self.files(owner, cid)[0]['fileId']
        self.assertIn('마감', self.run_tray('delete', server=server, token=teacher, fid=fid).get('error', ''))


if __name__ == '__main__':
    unittest.main()
