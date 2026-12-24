"""Automatic tests for 서버 자료 백업·되돌리기: database plus 연수 이수증 PDFs. Fictional sample school only."""
import shutil
import sqlite3
import subprocess
import sys
import time
import unittest

from test_staff import REPO
from test_training import PDF, TrainingBase


class Backup(TrainingBase):
    def setUp(self):
        super().setUp()
        self.mod = self.server_mod.backups
        self.folder = self.db_path.parent / 'backups'
        shutil.rmtree(self.folder, ignore_errors=True)

    def kept(self):
        return sorted(p.name for p in (self.folder / 'certificates').iterdir())

    def hand_in(self, blob=PDF):
        owner, b = self.teacher('T001'), self.teacher('T002')
        cid = self.collect(owner)
        status, out = self.upload(b, cid, ['다문화 이해'], blob)
        self.assertEqual(status, 200, out)
        return b, cid, out

    def test_backup_holds_database_and_pdfs_but_not_the_key(self):
        _, _, out = self.hand_in()
        done = self.mod.make(self.db_path, self.folder)
        self.assertEqual((done['pdfs'], done['missing']), (1, []))
        self.assertEqual(self.kept(), [out['fileId'] + '.pdf'])
        self.assertEqual((self.folder / 'certificates' / self.kept()[0]).read_bytes(), PDF)
        self.assertFalse(list(self.folder.rglob('*.key')) + list(self.folder.rglob('*.tmp')))
        info = self.mod.status(self.folder)
        self.assertEqual((info['count'], info['last']['ok'], info['running'], info['due']), (1, True, False, False))

    def test_missing_pdf_is_reported_not_hidden(self):
        _, _, out = self.hand_in()
        (self.root / out['path']).unlink()
        self.assertEqual(self.mod.make(self.db_path, self.folder)['missing'], [out['path']])
        self.assertEqual(self.mod.status(self.folder)['last']['missingCount'], 1)

    def test_old_automatic_copies_go_and_their_pdfs_with_them(self):
        b, cid, first = self.hand_in()
        self.mod.make(self.db_path, self.folder, auto=True)
        status, second = self.upload(b, cid, ['다문화 이해'], PDF + b'new')
        self.assertEqual(status, 200, second)
        self.mod.make(self.db_path, self.folder, auto=True)
        self.assertEqual(self.kept(), sorted(f['fileId'] + '.pdf' for f in (first, second)), 'both copies are still referred to')
        for _ in range(self.mod.KEEP_AUTO):
            self.mod.make(self.db_path, self.folder, auto=True)
        self.assertEqual(len(self.mod.listing(self.folder)), self.mod.KEEP_AUTO)
        self.assertEqual(self.kept(), [second['fileId'] + '.pdf'])

    def test_copies_made_by_hand_are_never_deleted(self):
        name = self.mod.make(self.db_path, self.folder)['name']
        for _ in range(self.mod.KEEP_AUTO + 2):
            self.mod.make(self.db_path, self.folder, auto=True)
        self.assertIn(name, [b['name'] for b in self.mod.listing(self.folder)])

    def test_full_disk_fails_with_a_message_and_leaves_nothing_half_done(self):
        spare, self.mod.SPARE = self.mod.SPARE, 1 << 62
        try:
            with self.assertRaises(self.mod.BackupError):
                self.mod.make(self.db_path, self.folder)
        finally:
            self.mod.SPARE = spare
        info = self.mod.status(self.folder)
        self.assertEqual((info['count'], info['last']['ok']), (0, False))
        self.assertIn('공간', info['last']['error'])

    def test_restore_brings_back_rows_and_files_and_keeps_the_current_data(self):
        _, _, out = self.hand_in()
        name = self.mod.make(self.db_path, self.folder)['name']
        place = self.tmp / 'another pc/runtime'
        db_path = place / 'campus.sqlite3'
        place.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, place.parent)
        db_path.write_bytes(b'what was here before')
        done = self.mod.restore(name, self.folder, db_path)
        self.assertEqual((done['pdfs'], done['missing']), (1, []))
        self.assertEqual((place / 'training' / out['path']).read_bytes(), PDF)
        self.assertEqual(next(place.glob('before-restore-*/campus.sqlite3')).read_bytes(), b'what was here before')
        db = sqlite3.connect(db_path)
        self.assertEqual(db.execute('SELECT COUNT(*) FROM tr_files').fetchone()[0], 1)
        db.close()

    def test_restore_falls_back_when_the_schools_folder_is_not_there(self):
        _, _, out = self.hand_in()
        blocked = self.tmp / 'a file, not a folder'
        blocked.write_text('x')
        db = sqlite3.connect(self.db_path)
        db.execute('UPDATE tr_files SET root=?', (str(self.root),))
        db.commit()
        name = self.mod.make(self.db_path, self.folder)['name']
        db.close()
        copy = sqlite3.connect(self.folder / name)
        copy.execute('UPDATE tr_files SET root=?', (str(blocked / 'D'),))
        copy.commit()
        copy.close()
        db_path = self.tmp / 'moved/runtime/campus.sqlite3'
        self.addCleanup(shutil.rmtree, self.tmp / 'moved')
        self.assertEqual(self.mod.restore(name, self.folder, db_path)['pdfs'], 1)
        self.assertEqual((db_path.parent / 'training' / out['path']).read_bytes(), PDF)
        db = sqlite3.connect(db_path)
        self.assertEqual(db.execute('SELECT root FROM tr_files').fetchone()[0], '')
        db.close()

    def test_restore_refuses_other_files(self):
        self.folder.mkdir()
        (self.folder / 'campus-20270101-000000.sqlite3').write_bytes(b'not a database at all')
        for name in ('../campus.sqlite3', 'campus-20270101-000000.sqlite3', 'campus-20270102-000000.sqlite3'):
            with self.subTest(name=name), self.assertRaises(self.mod.BackupError):
                self.mod.restore(name, self.folder, self.tmp / 'nowhere/campus.sqlite3')

    def test_only_the_administrator_sees_and_starts_it(self):
        self.assertEqual(self.client().get('/api/server-backup')[0], 401)
        self.assertIn(self.client().post('/api/server-backup', {})[0], (401, 403))
        a = self.admin()
        self.assertEqual(a.post('/api/server-backup', {})[0], 202)
        for _ in range(100):
            info = a.get('/api/server-backup')[1]
            if info['count'] and not info['running']:
                break
            time.sleep(.05)
        self.assertEqual(info['last']['ok'], True, info)

    def test_command_line_tools(self):
        """03-Backup.cmd and 05-Restore.cmd, in a folder laid out like the installed program."""
        _, _, out = self.hand_in()
        home = self.tmp / 'installed'
        self.addCleanup(shutil.rmtree, home)
        shutil.copytree(REPO / 'app/tools', home / 'tools')
        (home / 'server').mkdir()
        shutil.copy(REPO / 'app/server/backups.py', home / 'server')
        shutil.copytree(self.root, home / 'runtime/training')
        src, dst = sqlite3.connect(self.db_path), sqlite3.connect(home / 'runtime/campus.sqlite3')
        src.backup(dst)
        src.close()
        dst.close()
        run = lambda tool, text='': subprocess.run([sys.executable, '-X', 'utf8', '-B', str(home / 'tools' / tool)], input=text, capture_output=True, text=True, encoding='utf-8')
        done = run('backup.py')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('PDF 1개', done.stdout)
        shutil.rmtree(home / 'runtime')
        self.assertNotEqual(run('restore.py', '1\n아니오\n').returncode, 0)
        self.assertFalse((home / 'runtime').exists(), 'nothing changes without 예')
        done = run('restore.py', '1\n예\n')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((home / 'runtime/training' / out['path']).read_bytes(), PDF)
        self.assertEqual((REPO / 'app/launchers/05-Restore.cmd').read_bytes(), (REPO / 'app/launchers/03-Backup.cmd').read_bytes().replace(b'backup.py', b'restore.py'))


if __name__ == '__main__':
    unittest.main()
