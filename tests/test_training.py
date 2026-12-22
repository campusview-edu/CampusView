"""Automatic tests for 연수 이수증 취합 (server side). Fictional sample school and made-up trainings only."""
import base64
import http.client
import io
import json
import shutil
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path

from test_reminders import ReminderBase
from test_staff import INITIAL

PDF = b'%PDF-1.4\n% sample certificate\n%%EOF\n'
MB = 1024 * 1024


class TrainingBase(ReminderBase):
    def setUp(self):
        super().setUp()
        db = sqlite3.connect(self.db_path)
        db.executescript('''DELETE FROM tr_collections; DELETE FROM tr_courses; DELETE FROM tr_organizers; DELETE FROM tr_files;
            DELETE FROM tr_file_courses; DELETE FROM tr_blocked; DELETE FROM tr_notices; DELETE FROM tr_audit;
            DELETE FROM settings WHERE key='trainingFolder';''')
        db.commit()
        db.close()
        self.root = self.db_path.parent / 'training'
        shutil.rmtree(self.root, ignore_errors=True)

    def collect(self, c, title='다문화교육 연수', courses=('다문화 이해', '다문화 수업 설계'), **over):
        body = {'title': title, 'note': '이수증 PDF를 올려 주세요.', 'target': '전 교직원', 'hours': 3,
                'start': '2027-03-01', 'end': '2027-12-31', 'courses': list(courses), **over}
        status, out = c.post('/api/training/save', body)
        self.assertEqual(status, 200, out)
        return out['id']

    def overview(self, c):
        status, out = c.get('/api/training/me')
        self.assertEqual(status, 200, out)
        return out

    def collection(self, c, cid):
        return next(x for x in self.overview(c)['collections'] if x['id'] == cid)

    def course_ids(self, c, cid):
        return {x['name']: x['id'] for x in self.collection(c, cid)['courses']}

    def upload(self, c, cid, names, blob=PDF):
        ids = self.course_ids(c, cid)
        return c.post('/api/training/upload', {'id': cid, 'courses': [ids[n] for n in names], 'file': base64.b64encode(blob).decode()})

    def files(self, c, cid):
        status, out = c.get(f'/api/training/files?id={cid}')
        self.assertEqual(status, 200, out)
        return out['files']

    def on_disk(self, root=None):
        root = root or self.root
        return sorted(p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file())

    def add_teacher(self, sid, name):
        status, out = self.admin().post('/api/staff/admin/save', {'kind': 'staff', 'item': {'id': sid, 'name': name, 'dept': '시험부'}})
        self.assertEqual(status, 200, out)

        def remove():
            self.admin().post('/api/staff/admin/delete', {'kind': 'staff', 'id': sid})
            self.signed_in.pop(sid, None)
        self.addCleanup(remove)
        return self.teacher(sid)

    def raw(self, path, token):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
        conn.request('GET', path, headers={'Authorization': 'Bearer ' + token})
        res = conn.getresponse()
        body = res.read()
        conn.close()
        return res.status, body


class Upload(TrainingBase):
    def test_upload_is_stored_as_teacher_and_course_and_not_in_the_database(self):
        owner, b = self.teacher('T001'), self.teacher('T002')
        cid = self.collect(owner)
        status, out = self.upload(b, cid, ['다문화 이해'])
        self.assertEqual((status, out['path']), (200, '이나래(T002)/다문화 이해.pdf'), out)     # the sample school has two 이나래
        self.assertEqual((self.root / out['path']).read_bytes(), PDF)
        status, out = self.upload(b, cid, ['다문화 이해', '다문화 수업 설계'])
        self.assertEqual((status, out['path'], out['replaced']), (200, '이나래(T002)/다문화 이해 외 1건.pdf', 1), out)
        self.assertEqual(self.on_disk(), ['이나래(T002)/다문화 이해 외 1건.pdf'])
        db = sqlite3.connect(self.db_path)
        stored = [v for row in db.execute('SELECT * FROM tr_files') for v in row]
        db.close()
        self.assertFalse(any(isinstance(v, bytes) for v in stored))

    def test_not_a_pdf_and_too_large_are_refused(self):
        owner = self.teacher('T001')
        cid = self.collect(owner)
        for blob in (b'PK\x03\x04 not a pdf', b'', b' %PDF-1.4'):
            with self.subTest(blob=blob):
                self.assertEqual(self.upload(owner, cid, ['다문화 이해'], blob)[0], 400)
        self.assertEqual(owner.post('/api/training/upload', {'id': cid, 'courses': [], 'file': ''})[0], 400)
        self.assertEqual(owner.post('/api/training/upload', {'id': cid, 'courses': ['0' * 16], 'file': ''})[0], 400)
        for size in (20 * MB + 1, 30 * MB):           # just over the file limit, and over the request limit
            with self.subTest(size=size):
                status, out = self.upload(owner, cid, ['다문화 이해'], PDF.ljust(size, b'0'))
                self.assertEqual(status, 413, out)
        self.assertEqual(self.on_disk(), [])
        self.assertEqual(self.upload(owner, cid, ['다문화 이해'], PDF.ljust(20 * MB, b'0'))[0], 200)

    def test_other_requests_keep_their_old_body_limit(self):
        mod = self.server_mod
        self.assertEqual(mod.MAX_BODY, 48 * MB)
        self.assertEqual(mod.training.UPLOAD_PATHS, {'/api/training/upload', '/api/agent/training/upload'})

    def test_same_teacher_and_course_replaces_only_that_course(self):
        owner = self.teacher('T001')
        cid = self.collect(owner)
        self.upload(owner, cid, ['다문화 이해', '다문화 수업 설계'], PDF + b'both')
        status, out = self.upload(owner, cid, ['다문화 이해'], PDF + b'new')
        self.assertEqual(status, 200, out)
        self.assertEqual(self.on_disk(), ['김가람/다문화 수업 설계.pdf', '김가람/다문화 이해.pdf'])
        self.assertEqual((self.root / '김가람/다문화 수업 설계.pdf').read_bytes(), PDF + b'both')
        self.upload(owner, cid, ['다문화 이해'], PDF + b'newer')
        self.assertEqual(self.on_disk(), ['김가람/다문화 수업 설계.pdf', '김가람/다문화 이해.pdf'])
        self.assertEqual((self.root / '김가람/다문화 이해.pdf').read_bytes(), PDF + b'newer')
        self.assertEqual([[c['name'] for c in f['courses']] for f in self.files(owner, cid)], [['다문화 수업 설계'], ['다문화 이해']])

    def test_same_course_name_in_two_collections_keeps_both_files(self):
        owner = self.teacher('T001')
        first, second = self.collect(owner), self.collect(owner, title='다문화교육 보충')
        self.upload(owner, first, ['다문화 이해'])
        self.assertEqual(self.upload(owner, second, ['다문화 이해'])[1]['path'], '김가람/다문화 이해 (2).pdf')
        self.assertEqual(len(self.on_disk()), 2)

    def test_only_my_own_files(self):
        owner, b, c = self.teacher('T001'), self.teacher('T002'), self.teacher('T003')
        cid = self.collect(owner)
        fid = self.upload(b, cid, ['다문화 이해'])[1]['fileId']
        self.assertEqual(self.collection(c, cid)['myFiles'], [])
        self.assertEqual(c.get(f'/api/training/file?id={fid}')[0], 404)
        self.assertEqual(c.post('/api/training/delete', {'fileId': fid})[0], 404)
        for path in (f'status?id={cid}', f'files?id={cid}', f'export.xlsx?id={cid}'):
            with self.subTest(path=path):
                self.assertEqual(c.get('/api/training/' + path)[0], 403)
        self.assertEqual(c.get('/api/training/export.xlsx')[0], 404)
        self.assertEqual(c.post('/api/training/notify', {'id': cid})[0], 403)
        self.assertEqual(c.post('/api/training/save', {'id': cid, 'title': 'x', 'hours': 1, 'start': '2027-01-01', 'end': '2027-01-02'})[0], 403)
        self.assertEqual(b.get(f'/api/training/file?id={fid}'), (200, PDF))
        self.assertEqual(b.post('/api/training/delete', {'fileId': fid})[0], 200)
        self.assertEqual(self.on_disk(), [])

    def test_without_a_personal_sign_in_nothing_works(self):
        owner = self.teacher('T001')
        cid = self.collect(owner)
        admin = self.admin()
        admin.post('/api/view-lock', {'enabled': True, 'password': 'view-password'})
        try:
            shared = self.client()
            self.assertEqual(shared.post('/api/view-login', {'password': 'view-password'})[0], 200)
            for who, c in (('nobody', self.client()), ('shared viewing password', shared), ('administrator', admin)):
                with self.subTest(who=who):
                    self.assertEqual(c.get('/api/training/me')[0], 401)
                    self.assertEqual(c.get(f'/api/training/files?id={cid}')[0], 401)
                    self.assertEqual(c.post('/api/training/organize', {'id': cid})[0], 401)
                    self.assertEqual(c.post('/api/training/upload', {'id': cid})[0], 401)
        finally:
            admin.post('/api/view-lock', {'enabled': False})
        self.assertEqual(self.agent('GET', '/api/agent/training/me')[0], 401)
        self.assertEqual(self.agent('POST', '/api/agent/training/upload', {'id': cid}, 'x' * 43)[0], 401)
        self.assertEqual(owner.post('/api/training/organize', {'id': cid}, csrf='wrong')[0], 403)


class Courses(TrainingBase):
    def test_spacing_case_and_punctuation_make_one_course(self):
        owner, b = self.teacher('T001'), self.teacher('T002')
        cid = self.collect(owner, courses=['AI 활용 (기초)'])
        for spelling in ('ai활용기초', ' Ai  활용-기초! ', 'ＡＩ 활용 [기초]'):
            with self.subTest(spelling=spelling):
                status, out = b.post('/api/training/course', {'id': cid, 'name': spelling})
                self.assertEqual((status, out['name'], out['existed']), (200, 'AI 활용 (기초)', True), out)
        status, out = b.post('/api/training/course', {'id': cid, 'name': 'AI 활용 심화'})
        self.assertEqual((status, out['existed']), (200, False), out)
        self.assertEqual(sorted(self.course_ids(owner, cid)), ['AI 활용 (기초)', 'AI 활용 심화'])
        for bad in ('', '  ', '!!! ...', 'x' * 81, None):
            with self.subTest(bad=bad):
                self.assertEqual(b.post('/api/training/course', {'id': cid, 'name': bad})[0], 400)


class SafeNames(TrainingBase):
    def inside(self):
        for path in self.on_disk():
            self.assertEqual(len(Path(path).parts), 2, path)
        self.assertEqual([p for p in self.db_path.parent.parent.rglob('*.pdf') if self.root not in p.parents], [])

    def test_hostile_course_names_stay_inside_the_folder(self):
        owner = self.teacher('T001')
        names = ['../../evil', '..\\..\\win', 'C:\\temp\\x', 'CON', 'nul.txt', 'a<b>:c"d|e?f*g', '끝에 점...', '긴' * 80]
        cid = self.collect(owner, courses=names)
        for name in names:
            with self.subTest(name=name):
                status, out = self.upload(owner, cid, [name])
                self.assertEqual(status, 200, out)
                stem = out['path'].split('/', 1)[1]
                self.assertNotRegex(stem, r'[<>:"/\\|?*]')
                self.assertLessEqual(len(stem), 64)
                self.assertNotIn(stem.split('.')[0].upper(), ('CON', 'NUL'))
        self.assertEqual(len(self.on_disk()), len(names))
        self.inside()

    def test_hostile_teacher_names_and_namesakes(self):
        owner = self.teacher('T001')
        cid = self.collect(owner)
        for sid, name, folder in (('X1', '../../밖', '_.._밖'), ('X2', 'CON', '_CON'), ('X3', '..', 'X3')):
            with self.subTest(name=name):
                status, out = self.upload(self.add_teacher(sid, name), cid, ['다문화 이해'])
                self.assertEqual((status, out['path']), (200, folder + '/다문화 이해.pdf'), out)
        b = self.teacher('T005')
        self.assertEqual(self.upload(b, cid, ['다문화 이해'])[1]['path'], '정마루/다문화 이해.pdf')
        twin = self.add_teacher('X4', '정마루')                      # a namesake who joined later
        self.assertEqual(self.upload(twin, cid, ['다문화 이해'], PDF + b'twin')[1]['path'], '정마루(X4)/다문화 이해.pdf')
        self.assertEqual(self.upload(b, cid, ['다문화 이해'], PDF + b'mine')[1]['path'], '정마루(T005)/다문화 이해.pdf')
        self.assertEqual((self.root / '정마루(X4)/다문화 이해.pdf').read_bytes(), PDF + b'twin')
        self.assertNotIn('정마루/다문화 이해.pdf', self.on_disk())
        self.inside()

    def test_administrator_chooses_the_folder(self):
        owner, admin = self.teacher('T001'), self.admin()
        cid = self.collect(owner)
        before = self.upload(owner, cid, ['다문화 이해'])[1]['fileId']
        custom = Path(tempfile.mkdtemp(prefix='campusview-cert-'))
        self.addCleanup(shutil.rmtree, custom, ignore_errors=True)
        for bad in ('relative/folder', str(self.tmp / 'dist/certs'), 7):
            with self.subTest(bad=bad):
                self.assertEqual(admin.post('/api/training/admin/folder', {'path': bad})[0], 400)
        self.assertEqual(owner.post('/api/training/admin/folder', {'path': str(custom)})[0], 401)
        status, out = admin.post('/api/training/admin/folder', {'path': str(custom)})
        self.assertEqual(status, 200, out)
        self.upload(owner, cid, ['다문화 수업 설계'])
        self.assertEqual(self.on_disk(custom), ['김가람/다문화 수업 설계.pdf'])
        self.assertEqual(owner.get(f'/api/training/file?id={before}'), (200, PDF))       # earlier files stay readable


class Collectors(TrainingBase):
    def actions(self, admin=None):
        return [(r['who'], r['action'], r['target']) for r in self.admin().get('/api/training/admin/audit')[1]['audit']]

    def test_becoming_a_collector_is_immediate_recorded_and_can_be_blocked(self):
        owner, b, c = self.teacher('T001'), self.teacher('T002'), self.teacher('T003')
        cid = self.collect(owner)
        fid = self.upload(c, cid, ['다문화 이해'])[1]['fileId']
        self.assertFalse(self.collection(b, cid)['organizer'])
        self.assertEqual(b.post('/api/training/organize', {'id': cid})[0], 200)
        self.assertTrue(self.collection(b, cid)['organizer'])
        listed = self.files(b, cid)
        self.assertEqual([(f['name'], f['path']) for f in listed], [('박다온', '박다온/다문화 이해.pdf')])
        self.assertEqual(b.get(f'/api/training/file?id={fid}'), (200, PDF))
        log = self.actions()
        for expected in (('T001', '담당자 지정', 'T001'), ('T002', '담당자 지정', 'T002'), ('T002', '파일 내려받기', 'T003')):
            self.assertIn(expected, log)

        admin = self.admin()
        self.assertEqual(b.post('/api/training/admin/block', {'staffId': 'T002', 'blocked': False})[0], 401)
        status, out = admin.post('/api/training/admin/block', {'staffId': 'T002', 'blocked': True, 'reason': '시험'})
        self.assertEqual((status, [x['staffId'] for x in out['blocked']]), (200, ['T002']), out)
        self.assertTrue(self.overview(b)['blocked'])
        for path in (f'status?id={cid}', f'files?id={cid}', f'file?id={fid}', 'export.xlsx'):
            with self.subTest(path=path):
                self.assertIn(b.get('/api/training/' + path)[0], (403, 404))
        self.assertEqual(b.post('/api/training/organize', {'id': cid})[0], 403)
        self.assertEqual(b.post('/api/training/notify', {'id': cid})[0], 403)
        self.assertEqual(self.upload(b, cid, ['다문화 이해'])[0], 200)             # their own certificate still goes in
        self.assertEqual(admin.post('/api/training/admin/block', {'staffId': 'T002', 'blocked': False})[0], 200)
        self.assertEqual(b.get(f'/api/training/file?id={fid}')[0], 200)

    def test_status_and_workbook_mark_who_handed_in(self):
        owner, b = self.teacher('T001'), self.teacher('T002')
        cid = self.collect(owner)
        self.collect(owner, title='다문화교육 연수')                    # same title: two sheets with different names
        self.upload(b, cid, ['다문화 이해'])
        status, out = owner.get(f'/api/training/status?id={cid}')
        self.assertEqual(status, 200, out)
        self.assertEqual(out['total'], len(self.overview_people(owner)))
        self.assertEqual([p['id'] for p in out['people'] if p['submitted']], ['T002'])
        self.assertEqual(out['submitted'], 1)

        status, blob = owner.get('/api/training/export.xlsx')
        self.assertEqual(status, 200)
        z = zipfile.ZipFile(io.BytesIO(blob))
        sheets = [n for n in z.namelist() if n.startswith('xl/worksheets/')]
        self.assertEqual(len(sheets), 2)
        self.assertIn('name="다문화교육 연수 (2)"', z.read('xl/workbook.xml').decode())
        rows = self.server_mod.devices.read_xlsx(blob)
        self.assertEqual(rows[0][:5], ['교직원코드', '이름', '부서', '직위', '제출'])
        self.assertEqual(len(rows) - 1, out['total'])
        self.assertEqual([r[0] for r in rows[1:] if r[4:5] == ['O']], ['T002'])
        text = ''.join(z.read(n).decode() for n in z.namelist())
        for private in ('생년월일', '휴대전화', '010-'):
            self.assertNotIn(private, text)

    def overview_people(self, c):
        return c.get('/api/reminders/me')[1]['people']

    def test_notice_reaches_only_those_who_have_not_handed_in(self):
        owner, b, c = self.teacher('T001'), self.teacher('T002'), self.teacher('T003')
        cid = self.collect(owner)
        self.upload(b, cid, ['다문화 이해'])
        self.assertEqual(self.me(c)['items'], [])                       # nothing is sent by itself
        status, out = owner.post('/api/training/notify', {'id': cid})
        self.assertEqual(status, 200, out)
        everyone = {p['id'] for p in self.overview_people(owner)}
        self.assertEqual(set(out['people']), everyone - {'T002'})
        self.assertEqual(self.me(b)['items'], [])
        alert = self.me(c)['alerts'][0]
        self.assertEqual((alert['title'], alert['note']), ('다문화교육 연수', '이수증 PDF를 올려 주세요.'))
        self.assertEqual(owner.post('/api/training/notify', {'id': cid, 'date': '2027-06-10'})[0], 200)
        self.assertEqual(self.me(c)['count'], 1)                        # replaced, not added, and shown at once
        self.upload(c, cid, ['다문화 이해'])
        self.assertEqual(self.me(c)['alerts'], [])                      # handing in ends it
        status, out = owner.post('/api/training/notify', {'id': cid, 'people': ['T002', 'T003', 'T004']})
        self.assertEqual((status, out['people']), (200, ['T004']), out)
        for bad in ({'date': '2027-04-11'}, {'date': '2027-07-01'}, {'date': 'soon'}, {'people': 'T004'}):
            with self.subTest(bad=bad):
                self.assertEqual(owner.post('/api/training/notify', {'id': cid, **bad})[0], 400)


class Tray(TrainingBase):
    def test_upload_and_collect_from_the_tray(self):
        a, b = self.connect(self.teacher('T001')), self.connect(self.teacher('T002'))
        status, out = self.agent('POST', '/api/agent/training/save',
                                 {'title': '다문화교육 연수', 'hours': 2, 'start': '2027-01-01', 'end': '2027-12-31', 'courses': ['다문화 이해']}, a)
        self.assertEqual(status, 200, out)
        cid = out['id']
        course = self.agent('GET', '/api/agent/training/me', token=b)[1]['collections'][0]['courses'][0]['id']
        status, out = self.agent('POST', '/api/agent/training/upload', {'id': cid, 'courses': [course], 'file': base64.b64encode(PDF).decode()}, b)
        self.assertEqual((status, out['path']), (200, '이나래(T002)/다문화 이해.pdf'), out)
        fid = out['fileId']
        self.assertEqual(self.raw(f'/api/agent/training/files?id={cid}', b)[0], 403)
        status, body = self.raw(f'/api/agent/training/files?id={cid}', a)
        self.assertEqual((status, json.loads(body)['files'][0]['path']), (200, '이나래(T002)/다문화 이해.pdf'))
        self.assertEqual(self.raw(f'/api/agent/training/file?id={fid}', a), (200, PDF))
        self.assertEqual(self.raw('/api/agent/training/export.xlsx', a)[1][:2], b'PK')
        self.assertEqual(self.agent('GET', '/api/agent/training/admin/audit', token=a)[0], 404)

    def test_password_change_ends_the_tray_access(self):
        c = self.teacher('T006')
        token = self.connect(c)
        self.assertEqual(self.agent('GET', '/api/agent/training/me', token=token)[0], 200)
        self.assertEqual(c.post('/api/staff/password', {'currentPassword': 'remind-pass-T006', 'newPassword': 'another-pass-1'})[0], 200)
        self.assertEqual(self.agent('GET', '/api/agent/training/me', token=token)[0], 401)


if __name__ == '__main__':
    unittest.main()
