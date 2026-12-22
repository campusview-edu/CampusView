"""Automatic tests for 연수 이수증 취합 (server side). Fictional sample school and made-up trainings only."""
import base64
import http.client
import io
import json
import shutil
import socket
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
            DELETE FROM tr_file_courses; DELETE FROM tr_blocked; DELETE FROM tr_closed; DELETE FROM tr_deleted; DELETE FROM tr_notices; DELETE FROM tr_audit;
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


class ReusedCode(TrainingBase):
    def person(self, sid):
        return {'kind': 'staff', 'item': {'id': sid, 'name': '한새별', 'dept': '시험부'}}

    def test_a_reused_code_inherits_nothing_and_files_and_audit_stay(self):
        keeper, admin = self.teacher('T001'), self.admin()
        cid = self.collect(keeper)
        old = self.add_teacher('X9', '한새별')
        mine = self.collect(old, title='전임자의 취합')
        fid = self.upload(old, cid, ['다문화 이해'], PDF + b'predecessor')[1]['fileId']
        token = self.connect(old)
        before = admin.get('/api/training/admin/audit')[1]['audit']
        self.assertEqual(admin.post('/api/staff/admin/delete', {'kind': 'staff', 'id': 'X9'})[0], 200)
        self.signed_in.pop('X9')
        self.assertNotIn('X9', [o['staffId'] for o in admin.get('/api/training/admin/settings')[1]['organizers']])

        new = self.add_teacher('X9', '한새별')
        seen = self.overview(new)
        self.assertFalse(any(c['organizer'] or c['myFiles'] for c in seen['collections']))
        self.assertEqual(next(c for c in seen['collections'] if c['id'] == mine)['createdBy'], '(명렬에 없음)')
        self.assertEqual(new.get(f'/api/training/files?id={mine}')[0], 403)
        self.assertEqual(new.get(f'/api/training/file?id={fid}')[0], 404)
        self.assertEqual(new.post('/api/training/delete', {'fileId': fid})[0], 404)
        self.assertEqual(self.agent('GET', '/api/agent/training/me', token=token)[0], 401)
        self.assertEqual(self.upload(new, cid, ['다문화 이해'], PDF + b'successor')[0], 200)
        self.assertEqual(sorted((self.root / p).read_bytes() for p in self.on_disk()), [PDF + b'predecessor', PDF + b'successor'])
        self.assertEqual(keeper.get(f'/api/training/file?id={fid}'), (200, PDF + b'predecessor'))
        after = admin.get('/api/training/admin/audit')[1]['audit']
        self.assertTrue(all(row in after for row in before))
        self.assertIn(('X9', '교직원 삭제로 권한 해제'), [(r['target'], r['action']) for r in after])

    def test_a_block_does_not_pass_on_either(self):
        admin = self.admin()
        self.add_teacher('X8', '한새별')
        admin.post('/api/training/admin/block', {'staffId': 'X8', 'blocked': True})
        admin.post('/api/staff/admin/delete', {'kind': 'staff', 'id': 'X8'})
        self.signed_in.pop('X8')
        self.assertFalse(self.overview(self.add_teacher('X8', '한새별'))['blocked'])


class SampleRemoval(TrainingBase):
    def test_clearing_the_sample_staff_ends_their_access_too(self):
        owner, admin = self.teacher('T001'), self.admin()
        cid = self.collect(owner)
        self.upload(owner, cid, ['다문화 이해'])
        self.assertEqual(admin.post('/api/staff/admin/clear-sample', {})[0], 200)
        self.signed_in.clear()
        db = sqlite3.connect(self.db_path)
        left = db.execute("SELECT (SELECT COUNT(*) FROM tr_organizers), staff_id FROM tr_files").fetchone()
        db.close()
        self.assertEqual(left[0], 0)
        self.assertTrue(left[1].startswith('T001#'), left)
        self.assertEqual(len(self.on_disk()), 1)


class UploadGate(TrainingBase):
    def send(self, path, length, headers=(), body=b''):
        """Headers and at most `body`; the rest of the announced length never comes. Returns the status."""
        lines = [f'POST {path} HTTP/1.1', f'Host: 127.0.0.1:{self.port}', f'Origin: http://127.0.0.1:{self.port}',
                 'Content-Type: application/json', f'Content-Length: {length}', *headers]
        with socket.create_connection(('127.0.0.1', self.port), timeout=8) as s:
            s.sendall(('\r\n'.join(lines) + '\r\n\r\n').encode() + body)
            return int(s.recv(4096).split()[1])

    def limit(self, name, value):
        mod = self.server_mod.training
        self.addCleanup(setattr, mod, name, getattr(mod, name))
        setattr(mod, name, value)

    def test_an_unknown_sender_is_refused_before_the_body_is_read(self):
        signed_in = self.teacher('T001')
        cookie = 'Cookie: ' + '; '.join(f'{k}={v}' for k, v in signed_in.cookies.items())
        for length in (27 * MB, 40 * MB):
            for path, headers, status in (('/api/training/upload', (), 401),
                                          ('/api/agent/training/upload', (), 401),
                                          ('/api/agent/training/upload', ('Authorization: Bearer ' + 'x' * 43,), 401),
                                          ('/api/training/upload', (cookie,), 403),
                                          ('/api/training/upload', (cookie, 'X-CSRF-Token: wrong'), 403)):
                with self.subTest(length=length, path=path, headers=len(headers)):
                    self.assertEqual(self.send(path, length, headers), status)      # no body was sent at all

    def test_the_whole_body_has_a_deadline(self):
        token = self.connect(self.teacher('T001'))
        self.limit('UPLOAD_DEADLINE', 1)
        self.assertEqual(self.send('/api/agent/training/upload', 27 * MB, ('Authorization: Bearer ' + token,), b'{'), 400)

    def test_only_a_few_uploads_at_once(self):
        owner = self.teacher('T001')
        cid = self.collect(owner)
        self.limit('UPLOAD_WAIT', 0.1)
        slots = self.httpd.upload_slots
        for _ in range(self.server_mod.training.UPLOAD_SLOTS):
            self.assertTrue(slots.acquire(timeout=5))
        try:
            self.assertEqual(self.upload(owner, cid, ['다문화 이해'])[0], 503)
            self.assertEqual(owner.get('/api/training/me')[0], 200)
        finally:
            for _ in range(self.server_mod.training.UPLOAD_SLOTS):
                slots.release()
        for _ in range(self.server_mod.training.UPLOAD_SLOTS + 1):      # every slot is given back
            self.assertEqual(self.upload(owner, cid, ['다문화 이해'])[0], 200)


class Records(TrainingBase):
    def log(self, action):
        return [r for r in self.admin().get('/api/training/admin/audit')[1]['audit'] if r['action'] == action]

    def test_changes_to_a_collection_are_recorded(self):
        owner, b = self.teacher('T001'), self.teacher('T002')
        cid = self.collect(owner)
        self.assertEqual((self.log('취합 수정'), self.log('인정 연수 추가')), ([], []))
        self.collect(owner, id=cid, title='바꾼 제목', note='바꾼 안내', target='1학년', hours=5, start='2027-04-01', end='2027-11-30',
                     courses=['다문화 이해', '새 연수'])
        self.assertEqual(sorted(r['detail'].split(':')[0] for r in self.log('취합 수정')),
                         sorted(['제목', '안내', '대상', '시간', '기간 시작', '기간 끝']))
        self.assertIn('다문화교육 연수 → 바꾼 제목', [r['detail'].split(': ', 1)[1] for r in self.log('취합 수정')])
        b.post('/api/training/course', {'id': cid, 'name': '더한 연수'})
        b.post('/api/training/course', {'id': cid, 'name': '더한연수'})
        self.assertEqual(sorted((r['who'], r['detail']) for r in self.log('인정 연수 추가')), [('T001', '새 연수'), ('T002', '더한 연수')])

    def test_looking_at_others_is_recorded_once_an_hour(self):
        owner = self.teacher('T001')
        cid = self.collect(owner)
        for _ in range(3):
            self.assertEqual(owner.get(f'/api/training/status?id={cid}')[0], 200)
            self.files(owner, cid)
        for action in ('제출 현황 조회', '파일 목록 조회'):
            self.assertEqual([(r['who'], r['collection_id']) for r in self.log(action)], [('T001', cid)], action)
        db = sqlite3.connect(self.db_path)
        db.execute("UPDATE tr_audit SET at='2000-01-01T00:00:00+00:00'")
        db.commit()
        db.close()
        self.files(owner, cid)
        self.assertEqual(len(self.log('파일 목록 조회')), 2)

    def test_a_blocked_teacher_cannot_add_courses(self):
        owner, b = self.teacher('T001'), self.teacher('T002')
        cid = self.collect(owner)
        self.admin().post('/api/training/admin/block', {'staffId': 'T002', 'blocked': True})
        self.assertEqual(b.post('/api/training/course', {'id': cid, 'name': '막힌 연수'})[0], 403)
        self.assertNotIn('막힌 연수', self.course_ids(owner, cid))


class CloseAndDelete(TrainingBase):
    def test_a_closed_collection_takes_nothing_but_can_still_be_read(self):
        owner, b = self.teacher('T001'), self.teacher('T002')
        cid = self.collect(owner)
        fid = self.upload(b, cid, ['다문화 이해'])[1]['fileId']
        self.assertEqual(b.post('/api/training/close', {'id': cid, 'closed': True})[0], 403)      # not a collector
        self.assertEqual(owner.post('/api/training/close', {'id': cid, 'closed': 'yes'})[0], 400)
        for _ in range(2):
            self.assertEqual(owner.post('/api/training/close', {'id': cid, 'closed': True})[0], 200)
        self.assertTrue(self.collection(b, cid)['closed'])
        self.assertEqual(self.upload(b, cid, ['다문화 이해'])[0], 403)
        self.assertEqual(b.post('/api/training/course', {'id': cid, 'name': '새 연수'})[0], 403)
        self.assertEqual(owner.post('/api/training/notify', {'id': cid})[0], 403)
        body = {'id': cid, 'title': '다문화교육 연수', 'hours': 3, 'start': '2027-03-01', 'end': '2027-12-31'}
        self.assertEqual(owner.post('/api/training/save', {**body, 'courses': ['새 연수']})[0], 403)
        for path in (f'status?id={cid}', f'files?id={cid}', f'file?id={fid}', f'export.xlsx?id={cid}', 'export.xlsx'):
            with self.subTest(path=path):
                self.assertEqual(owner.get('/api/training/' + path)[0], 200)
        self.assertEqual(owner.post('/api/training/close', {'id': cid, 'closed': False})[0], 200)
        self.assertEqual(self.upload(b, cid, ['다문화 이해'])[0], 200)
        actions = [r['action'] for r in self.admin().get('/api/training/admin/audit')[1]['audit']]
        self.assertEqual((actions.count('취합 마감'), actions.count('취합 마감 해제')), (1, 1))

    def test_closing_ends_the_reminders_and_locks_files_title_and_period(self):
        owner, b, c = self.teacher('T001'), self.teacher('T002'), self.teacher('T003')
        cid = self.collect(owner)
        fid = self.upload(b, cid, ['다문화 이해'])[1]['fileId']
        token = self.connect(c)
        owner.post('/api/training/notify', {'id': cid})
        self.assertEqual(self.me(c)['count'], 1)
        self.assertEqual(owner.post('/api/training/close', {'id': cid, 'closed': True})[0], 200)
        self.assertEqual((self.me(c)['count'], self.me(c)['items'], self.me(owner)['items']), (0, [], []))
        self.assertEqual(self.agent('GET', '/api/agent/me', token=token)[1]['count'], 0)

        theirs = self.connect(b)
        self.assertEqual(b.post('/api/training/delete', {'fileId': fid})[0], 403)
        self.assertEqual(self.agent('POST', '/api/agent/training/delete', {'fileId': fid}, theirs)[0], 403)
        self.assertEqual(len(self.on_disk()), 1)
        mine = self.connect(owner)
        same = {'id': cid, 'title': '다문화교육 연수', 'note': '이수증 PDF를 올려 주세요.', 'target': '전 교직원', 'hours': 3,
                'start': '2027-03-01', 'end': '2027-12-31'}
        for change in ({'title': '바꾼 제목'}, {'start': '2027-04-01'}, {'end': '2027-11-30'}):
            with self.subTest(change=change):
                self.assertEqual(owner.post('/api/training/save', {**same, **change})[0], 403)
                self.assertEqual(self.agent('POST', '/api/agent/training/save', {**same, **change}, mine)[0], 403)
        self.assertEqual(owner.post('/api/training/save', {**same, 'note': '마감했습니다.'})[0], 200)
        kept = self.collection(owner, cid)
        self.assertEqual((kept['title'], kept['start'], kept['end']), ('다문화교육 연수', '2027-03-01', '2027-12-31'))

        self.assertEqual(owner.post('/api/training/close', {'id': cid, 'closed': False})[0], 200)
        self.assertEqual(self.me(c)['count'], 0)                        # not revived
        self.assertEqual(owner.post('/api/training/notify', {'id': cid})[0], 200)
        self.assertEqual(self.me(c)['count'], 1)
        self.assertEqual(b.post('/api/training/delete', {'fileId': fid})[0], 200)

    def test_only_the_administrator_deletes_and_the_pdf_files_stay(self):
        owner, b, c = self.teacher('T001'), self.teacher('T002'), self.teacher('T003')
        admin = self.admin()
        cid = self.collect(owner)
        fid = self.upload(b, cid, ['다문화 이해'], PDF + b'kept')[1]['fileId']
        kept = self.on_disk()
        owner.post('/api/training/notify', {'id': cid})
        self.assertEqual(self.me(c)['count'], 1)
        self.assertEqual(owner.post('/api/training/admin/delete', {'id': cid})[0], 401)
        status, out = admin.post('/api/training/admin/delete', {'id': cid})
        self.assertEqual((status, out['collections'], out['organizers']), (200, [], []), out)
        self.assertEqual(admin.post('/api/training/admin/delete', {'id': cid})[0], 404)
        self.assertEqual((self.overview(b)['collections'], self.me(c)['count']), ([], 0))
        for path in (f'status?id={cid}', f'files?id={cid}', f'file?id={fid}', f'export.xlsx?id={cid}', 'export.xlsx'):
            with self.subTest(path=path):
                self.assertEqual(owner.get('/api/training/' + path)[0], 404)
        self.assertEqual(b.post('/api/training/delete', {'fileId': fid})[0], 404)
        self.assertEqual(self.on_disk(), kept)

        mod = self.server_mod.training
        self.addCleanup(setattr, mod, 'MAX_COLLECTIONS', mod.MAX_COLLECTIONS)
        mod.MAX_COLLECTIONS = 1                                   # the deleted one is not counted
        again = self.collect(owner)
        self.assertNotIn(self.upload(b, again, ['다문화 이해'], PDF + b'new')[1]['path'], kept)
        self.assertEqual((self.root / kept[0]).read_bytes(), PDF + b'kept')
        self.assertIn('취합 삭제', [r['action'] for r in admin.get('/api/training/admin/audit')[1]['audit']])


class CourseKeys(TrainingBase):
    def test_which_spellings_are_the_same_course(self):
        key = self.server_mod.training.course_key
        for a, b in (('C++', 'C#'), ('C++', 'C'), ('C#', 'C'), ('1.5시간', '15시간'), ('1-2차', '12차'), ('1–2차', '12차'),
                     ('1~2차', '12차'), ('1/2차', '12차'), ('1~2차', '1/2차'), ('1~2차', '1-2차'), ('1/2차', '1-2차'),
                     ('1\u301c2차', '1-2차'), ('1\u223c2차', '1-2차')):
            with self.subTest(differ=(a, b)):
                self.assertNotEqual(key(a), key(b))
        for a, b in (('다문화 교육', '다문화교육'), ('다문화-교육', '다문화교육'), ('다문화.교육', '다문화교육'),
                     ('다문화/상호문화', '다문화상호문화'), ('다문화~상호문화', '다문화상호문화'), ('Ｃ＋＋ 기초', 'c++기초'),
                     ('1．5시간', '1.5 시간'), ('1 - 2차', '1-2차'), ('1–2차', '1-2차'),
                     ('1 ~ 2차', '1~2차'), ('1～2차', '1~2차'), ('1\u301c2차', '1~2차'), ('1\u223c2차', '1~2차'),
                     ('1 / 2차', '1/2차'), ('1／2차', '1/2차'), ('1\u20442차', '1/2차'), ('1\u22152차', '1/2차'),
                     ('연수 1.', '연수1'), ('연수 1~', '연수1'), ('연수 1/', '연수1')):
            with self.subTest(same=(a, b)):
                self.assertEqual(key(a), key(b))
        owner = self.teacher('T001')
        cid = self.collect(owner, courses=['C++', 'C#', 'C'])
        self.assertEqual(len(self.course_ids(owner, cid)), 3)
        self.assertEqual(owner.post('/api/training/course', {'id': cid, 'name': '++ #'})[0], 400)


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
