"""자료 취합: three ways to answer, who sees what, the Excel form, and what is deleted when.

The fictional sample school, with the clock pinned to Monday 12 April 2027.
"""
import base64
import io
import json
import shutil
import sqlite3
import threading
import unittest
import zipfile
from datetime import timedelta
from pathlib import Path

from test_reminders import MONDAY, ReminderBase
from test_trial import ADMIN, Base as BlankBase

ALL = [{'type': 'all', 'who': ''}]
PDF, PNG = b'%PDF-1.4\n%%EOF\n', b'\x89PNG\r\n\x1a\n....'
HEAD = ['동아리 이름', '인원']


def person(*ids):
    return [{'type': 'person', 'who': i} for i in ids]


def b64(blob):
    return base64.b64encode(blob).decode()


class CollectBase(ReminderBase):
    def setUp(self):
        super().setUp()
        self.sql('DELETE FROM cl_items; DELETE FROM cl_forms; DELETE FROM cl_answers; DELETE FROM cl_ballots; DELETE FROM cl_files; DELETE FROM cl_trash; DELETE FROM rm_news; '
                 "DELETE FROM tr_blocked; DELETE FROM settings WHERE key='features';")
        self.root = self.db_path.parent / 'collect'
        shutil.rmtree(self.root, ignore_errors=True)
        self.httpd.store.collect_swept = None

    def admin(self):
        if 'admin' not in self.signed_in:
            self.signed_in['admin'] = super().admin()
        return self.signed_in['admin']

    def sql(self, text):
        db = sqlite3.connect(self.db_path)
        db.executescript(text)
        db.commit()
        db.close()

    def rows(self, query, *args):
        db = sqlite3.connect(self.db_path)
        out = db.execute(query, args).fetchall()
        db.close()
        return out

    def ok(self, answer):
        self.assertEqual(answer[0], 200, answer[1])
        return answer[1]

    def refused(self, answer, status, word=''):
        self.assertEqual(answer[0], status, answer[1])
        self.assertIn(word, answer[1]['error'])

    def make(self, c, kind='line', rules=ALL, **more):
        return c.post('/api/collect/save', {'title': '협의회 참석', 'note': '', 'kind': kind, 'rules': rules, 'due': '2027-04-16', **more})

    def new(self, c, *args, **more):
        return self.ok(self.make(c, *args, **more))['id']

    def xlsx(self, rows, name='시트'):
        return self.server_mod.devices.write_xlsx([{'name': name, 'rows': rows}])

    def table(self, c, rows=(HEAD,), rules=ALL, **more):
        return self.new(c, 'table', rules, form=b64(self.xlsx(rows)), formName='동아리.xlsx', **more)

    def upload(self, c, iid, blob, name):
        return c.post('/api/collect/upload', {'id': iid, 'name': name, 'file': b64(blob)})

    def fill(self, c, iid, rows, name='동아리.xlsx'):
        return self.upload(c, iid, self.xlsx(rows), name)

    def result(self, c, iid):
        status, blob = c.get(f'/api/collect/result.xlsx?id={iid}')
        self.assertEqual(status, 200, blob)
        return blob, {s['name']: s['rows'] for s in self.server_mod.timetable.read_workbook(blob)}

    def inbox(self, c):
        return {x['id']: x for x in self.ok(c.get('/api/collect/me'))['inbox']}

    def detail(self, c, iid):
        return self.ok(c.get(f'/api/collect/detail?id={iid}'))

    def news(self, sid):
        return [r[0] for r in self.rows('SELECT title FROM rm_news WHERE staff_id=? AND acked=0', sid)]

    def day(self, n):
        """n days later, with a screen opened: that is when things are deleted."""
        self.at(MONDAY + timedelta(days=n))
        self.client().get('/api/session')

    def on_disk(self):
        return sorted(p.name for p in self.root.rglob('*') if p.is_file())


class Lines(CollectBase):
    def test_choices_answers_and_who_sees_them(self):
        a, b, c = self.teacher('T001'), self.teacher('T002'), self.teacher('T003')
        iid = self.new(a, choices=['참석', '불참'])
        self.assertIn('낼 자료: 협의회 참석', self.news('T002'))
        self.assertEqual(self.news('T001'), [], 'the asker is not told about their own request')
        self.assertEqual((self.inbox(b)[iid]['asked'], self.inbox(b)[iid]['mine']), (True, None))
        self.refused(b.post('/api/collect/answer', {'id': iid, 'answer': '글쎄요'}), 400, '보기')
        self.ok(b.post('/api/collect/answer', {'id': iid, 'answer': '불참'}))
        self.ok(b.post('/api/collect/answer', {'id': iid, 'answer': '참석'}))
        self.assertEqual(self.inbox(b)[iid]['mine']['answer'], '참석')
        self.assertEqual(self.news('T002'), [], 'nobody is asked for what they have handed in')
        got = self.detail(a, iid)
        self.assertEqual([p['answer'] for p in got['people'] if p['done']], ['참석'])
        self.assertEqual(got['waiting'], len(got['people']) - 1)
        for path in (f'detail?id={iid}', f'result.xlsx?id={iid}'):
            self.refused(c.get('/api/collect/' + path), 404)
        self.refused(c.get(f'/api/collect/shared?id={iid}'), 403)
        self.assertNotIn('참석', json.dumps(self.inbox(c)[iid]['mine']))
        self.assertTrue(any(p['answer'] == '참석' for p in self.detail(self.admin(), iid)['people']))
        self.assertTrue(self.rows("SELECT 1 FROM tr_audit WHERE action='취합한 답 보기' AND collection_id=?", iid))
        rows = self.result(a, iid)[1]['제출 현황']
        self.assertEqual(rows[0], ['이름', '부서', '직위', '답', '낸 때'])
        self.assertEqual([r[3] for r in rows[1:] if r[3]], ['참석'])
        self.ok(b.post('/api/collect/withdraw', {'id': iid}))
        self.assertIsNone(self.inbox(b)[iid]['mine'])

    def test_spacing_in_a_choice_does_not_split_the_count(self):
        a = self.teacher('T001')
        iid = self.new(a, choices=['늦게  참석', '불참'])
        self.refused(self.make(a, choices=['늦게  참석', '늦게 참석']), 400, '다르게')
        self.ok(a.post('/api/collect/answer', {'id': iid, 'answer': self.inbox(a)[iid]['choices'][0]}))
        self.assertEqual([p['answer'] for p in self.detail(a, iid)['people'] if p['done']], self.detail(a, iid)['choices'][:1])

    def test_answers_seen_by_everyone_only_when_it_was_so_from_the_start(self):
        a, b, c = self.teacher('T001'), self.teacher('T002'), self.teacher('T003')
        iid = self.new(a, rules=person('T002'))
        self.ok(b.post('/api/collect/answer', {'id': iid, 'answer': '짧은 글'}))
        edit = {'id': iid, 'title': '협의회', 'rules': person('T002'), 'due': '2027-04-16', 'open': True}
        self.refused(a.post('/api/collect/save', edit), 403, '이미 답한')
        shared = self.new(a, rules=person('T002'), open=True)
        self.ok(b.post('/api/collect/answer', {'id': shared, 'answer': '보임'}))
        self.assertEqual([x['answer'] for x in self.ok(b.get(f'/api/collect/shared?id={shared}'))['answers']], ['보임'])
        self.refused(c.get(f'/api/collect/shared?id={shared}'), 404)

    def test_bad_input(self):
        a = self.teacher('T001')
        for more, word in (({'title': ''}, '제목'), ({'due': '2027-04-11'}, '마감'), ({'due': '2030-01-01'}, '1년'), ({'due': None}, '마감'), ({'rules': []}, '받을 사람'),
                           ({'rules': [{'type': 'dept', 'who': '없는 부서'}]}, '명렬'), ({'rules': [{'type': 'x', 'who': ''}]}, '형식'), ({'rules': 'all'}, '받을 사람'),
                           ({'kind': 'poll'}, '방법'), ({'kind': ['line']}, '방법'), ({'choices': ['하나']}, '두 개'), ({'choices': ['가', '가']}, '다르게'), ({'choices': ['가'] * 13}, '12'),
                           ({'keep': 31}, '며칠'), ({'keep': True}, '며칠'), ({'open': 'yes'}, '서로 보이게'), ({'kind': 'file', 'open': True}, '서로 보이게'), ({'title': 5}, '제목')):
            with self.subTest(more=more):
                self.refused(a.post('/api/collect/save', {'title': '제목', 'kind': 'line', 'rules': ALL, 'due': '2027-04-16', **more}), 400, word)
        self.assertEqual(self.ok(a.get('/api/collect/me'))['made'], [])
        iid = self.new(a)
        for answer in ('', None, 7, 'ㄱ' * 201):
            self.assertEqual(a.post('/api/collect/answer', {'id': iid, 'answer': answer})[0], 400)
        for bad in (None, 3, '', '0' * 16, '../x'):
            self.assertEqual(a.post('/api/collect/answer', {'id': bad, 'answer': '네'})[0], 404)
        self.assertEqual(self.upload(a, iid, PDF, 'a.pdf')[0], 400)


class Choices(CollectBase):
    MENU = ['가', '나', '다', '라']

    def answer(self, c, iid, value):
        return c.post('/api/collect/answer', {'id': iid, 'answer': value})

    def test_several_choices_and_ranks_are_counted(self):
        a, b, c = self.teacher('T001'), self.teacher('T002'), self.teacher('T003')
        many = self.new(a, choices=self.MENU, pick='many', max=2)
        self.ok(self.answer(b, many, ['다', '가']))
        self.ok(self.answer(c, many, ['가']))
        self.refused(self.answer(c, many, ['가', '나', '다']), 400, '2개까지')
        self.refused(self.answer(c, many, ['가', '가']), 400, '두 번')
        self.refused(self.answer(c, many, []), 400)
        self.refused(self.answer(c, many, ['없음']), 400, '보기에')
        got = self.detail(a, many)
        self.assertEqual([r['counts'] for r in got['result']['rows']], [[2], [0], [1], [0]])
        self.assertIn('가, 다', [p['answer'] for p in got['people']])
        rank = self.new(a, choices=self.MENU, pick='rank', max=3)
        self.ok(self.answer(b, rank, ['라', '가']))
        self.ok(self.answer(c, rank, ['가', '라', '나']))
        got = self.detail(a, rank)
        self.assertEqual([r['counts'] for r in got['result']['rows']], [[1, 1, 0], [0, 0, 1], [0, 0, 0], [1, 1, 0]])
        self.assertIn('1순위 라, 2순위 가', [p['answer'] for p in got['people']])
        book = self.result(a, rank)[1]
        self.assertEqual(list(book), ['집계', '제출 현황'])
        self.assertEqual(book['집계'][1][:5], ['가', '1', '1', '0', '2'])
        self.refused(self.make(a, choices=self.MENU, pick='all'), 400)

    def test_without_names_nothing_joins_answer_and_person(self):
        a, admin = self.teacher('T001'), self.admin()
        iid = self.new(a, choices=self.MENU, secret=True, open=True)
        voters = [self.teacher(x) for x in ('T002', 'T003', 'T004')]
        for c, v in zip(voters, '가가나'):
            self.ok(self.answer(c, iid, v))
        self.refused(self.answer(voters[0], iid, '나'), 403, '바꿀 수 없습니다')
        self.refused(voters[0].post('/api/collect/withdraw', {'id': iid}), 403)
        for c in (a, admin):
            got = self.detail(c, iid)
            self.assertEqual({p['answer'] for p in got['people']}, {''})
            self.assertEqual(sum(p['done'] for p in got['people']), 3)
            self.assertEqual((got['result']['rows'], bool(got['result']['hidden'])), ([], True))
        self.assertEqual({r[0] for r in self.rows('SELECT answer FROM cl_answers WHERE item_id=?', iid)}, {''})
        self.assertEqual([r[1] for r in self.rows('PRAGMA table_info(cl_ballots)')], ['id', 'item_id', 'answer'])
        self.assertEqual(list(self.result(a, iid)[1]), ['제출 현황'])
        self.ok(a.post('/api/collect/close', {'id': iid}))
        self.assertEqual([r['counts'] for r in self.detail(a, iid)['result']['rows']], [[2], [1], [0], [0]])
        shared = self.ok(voters[2].get('/api/collect/shared?id=' + iid))
        self.assertEqual((shared['answers'], len(shared['result']['rows'])), ([], 4))
        self.refused(a.post('/api/collect/reopen', {'id': iid, 'due': '2027-04-20'}), 403, '다시 열 수 없습니다')
        self.ok(a.post('/api/collect/delete', {'id': iid}))
        self.assertEqual(self.rows('SELECT * FROM cl_ballots'), [])

    def test_too_few_answers_without_names_stay_hidden(self):
        a = self.teacher('T001')
        iid = self.new(a, secret=True)
        for x in ('T002', 'T003'):
            self.ok(self.answer(self.teacher(x), iid, '의견'))
        self.ok(a.post('/api/collect/close', {'id': iid}))
        got = self.detail(a, iid)['result']
        self.assertEqual(got['texts'], [])
        self.assertIn('짐작', got['hidden'])


class Notices(CollectBase):
    def test_read_confirmed_and_printed(self):
        a, b = self.teacher('T001'), self.teacher('T002')
        self.refused(self.make(a, 'check'), 400, '전할 내용')
        self.refused(self.make(a, 'check', note='가' * 2001), 400, '2000자')
        iid = self.new(a, 'check', person('T002', 'T003'), note='첫 줄\n둘째 줄\x07')
        self.assertEqual(self.detail(a, iid)['note'], '첫 줄\n둘째 줄')
        self.assertIn('읽을 전달사항', str(self.news('T002')))
        self.refused(b.post('/api/collect/answer', {'id': iid, 'answer': '네'}), 400)
        self.refused(self.teacher('T004').post('/api/collect/check', {'id': iid}), 404)
        self.ok(b.post('/api/collect/check', {'id': iid}))
        at = self.rows('SELECT at FROM cl_answers WHERE item_id=?', iid)
        self.ok(b.post('/api/collect/check', {'id': iid}))
        self.assertEqual(self.rows('SELECT at FROM cl_answers WHERE item_id=?', iid), at)
        self.assertEqual(self.news('T002'), [])
        rows = self.result(a, iid)[1]['등록부']
        self.assertIn('2명 중 1명 확인', rows[1][0])
        self.assertIn('전자서명은 아닙니다', rows[2][0])
        self.assertEqual([bool(r[4]) for r in rows if r and r[0] in ('1', '2')].count(True), 1)


class People(CollectBase):
    def test_groups_follow_the_staff_list(self):
        a = self.teacher('T001')
        groups = self.ok(a.get('/api/collect/people'))
        self.assertTrue(groups['dept'] and groups['position'] and groups['heads'])
        head = self.new(a, rules=[{'type': 'head', 'who': ''}])
        self.assertEqual(len(self.detail(a, head)['people']), groups['heads'])
        self.ok(self.admin().post('/api/staff/admin/save', {'kind': 'staff', 'item': {'id': 'N001', 'name': '새교사', 'dept': '새부서'}}))
        iid = self.new(a, rules=[{'type': 'dept', 'who': '새부서'}])
        self.assertEqual([p['name'] for p in self.detail(a, iid)['people']], ['새교사'])
        n = self.teacher('N001')
        self.ok(n.post('/api/collect/answer', {'id': iid, 'answer': '네'}))
        for sid, dept in (('N001', '옮긴부서'), ('N002', '새부서')):       # one leaves the department after answering, one joins
            self.ok(self.admin().post('/api/staff/admin/save', {'kind': 'staff', 'item': {'id': sid, 'name': '새교사' if sid == 'N001' else '온교사', 'dept': dept}}))
        self.assertEqual([(p['name'], p['asked'], p['done']) for p in self.detail(a, iid)['people']], [('온교사', True, False), ('새교사', False, True)])
        self.refused(n.post('/api/collect/answer', {'id': iid, 'answer': '아니오'}), 404)
        # the 교직원코드 goes to somebody else: the answer stays under the old name, and nothing passes on
        mine = self.new(n, rules=person('N001', 'T001'))
        for sid in ('N001', 'N002'):
            self.ok(self.admin().post('/api/staff/admin/delete', {'kind': 'staff', 'id': sid}))
        self.signed_in.pop('N001')
        self.ok(self.admin().post('/api/staff/admin/save', {'kind': 'staff', 'item': {'id': 'N001', 'name': '다음교사', 'dept': '새부서'}}))
        try:
            n = self.teacher('N001')
            self.assertEqual(self.ok(n.get('/api/collect/me'))['made'], [])
            self.assertIsNone(self.inbox(n)[iid]['mine'])
            self.assertNotIn(mine, self.inbox(n))
            self.assertEqual([(p['name'], p['done']) for p in self.detail(a, iid)['people']], [('다음교사', False), ('새교사', True)])
            self.assertEqual([p['id'] for p in self.detail(self.admin(), mine)['people']], ['T001'])
        finally:
            self.admin().post('/api/staff/admin/delete', {'kind': 'staff', 'id': 'N001'})
            self.signed_in.pop('N001', None)

    def test_reminding_once_a_day_only_those_who_have_not_answered(self):
        a, b = self.teacher('T001'), self.teacher('T002')
        iid = self.new(a, rules=person('T001', 'T002', 'T003'))
        self.refused(a.post('/api/collect/nag', {'id': iid}), 400, '오늘은 이미')       # the request itself was today's notice
        self.ok(b.post('/api/collect/answer', {'id': iid, 'answer': '네'}))
        self.day(1)
        self.refused(b.post('/api/collect/nag', {'id': iid}), 404)
        self.sql('UPDATE rm_news SET acked=1')
        self.assertEqual(self.ok(a.post('/api/collect/nag', {'id': iid}))['sent'], 1)
        self.assertEqual((self.news('T001'), self.news('T002'), len(self.news('T003'))), ([], [], 1))
        self.refused(a.post('/api/collect/nag', {'id': iid}), 400, '오늘은 이미')

    def test_editing_tells_only_the_new_people(self):
        a = self.teacher('T001')
        iid = self.new(a, rules=person('T002'))
        self.sql('UPDATE rm_news SET acked=1')
        edit = {'id': iid, 'title': '바뀐 제목', 'rules': person('T002', 'T003'), 'due': '2027-04-20', 'keep': 7}
        self.refused(self.teacher('T002').post('/api/collect/save', edit), 404)
        self.ok(a.post('/api/collect/save', edit))
        self.assertEqual((self.news('T002'), self.news('T003')), ([], ['낼 자료: 바뀐 제목']))
        self.ok(a.post('/api/collect/save', {**edit, 'rules': person('T002')}))
        self.assertEqual(self.news('T003'), [], 'no longer asked')

    def test_editing_corrects_notices_nobody_has_read_yet(self):
        a = self.teacher('T001')
        iid = self.new(a, rules=person('T002', 'T003'))
        self.sql("UPDATE rm_news SET acked=1 WHERE staff_id='T003'")
        self.ok(a.post('/api/collect/save', {'id': iid, 'title': '바뀐 제목', 'rules': person('T002', 'T003'), 'due': '2027-04-20'}))
        self.assertEqual((self.news('T002'), self.news('T003')), (['낼 자료: 바뀐 제목'], []))
        self.assertIn('4월 20일', self.rows("SELECT note FROM rm_news WHERE staff_id='T002' AND acked=0")[0][0])

    def test_signed_in_teachers_only_and_the_switch(self):
        a, guest, admin = self.teacher('T001'), self.client(), self.admin()
        iid = self.new(a)
        self.assertEqual((guest.get('/api/collect/me')[0], guest.post('/api/collect/save', {})[0], guest.post('/api/collect/upload', {})[0]), (401, 401, 401))
        self.assertEqual(a.post('/api/collect/answer', {'id': iid, 'answer': '네'}, csrf='x')[0], 403)
        self.assertEqual(a.post('/api/collect/upload', {'id': iid}, csrf='x')[0], 403)
        self.refused(self.make(admin), 403, '본인 로그인')
        self.assertEqual([x['id'] for x in self.ok(admin.get('/api/collect/me'))['made']], [iid])
        self.ok(admin.post('/api/training/admin/block', {'staffId': 'T001', 'blocked': True, 'reason': '시험'}))
        self.refused(self.make(a), 403, '차단')
        self.refused(a.get(f'/api/collect/detail?id={iid}'), 404)
        self.ok(admin.post('/api/training/admin/block', {'staffId': 'T001', 'blocked': False, 'reason': ''}))
        self.ok(admin.post('/api/features', {'features': {'collect': 'off'}}))
        self.assertEqual((a.get('/api/collect/me')[0], a.post('/api/collect/answer', {'id': iid, 'answer': '네'})[0]), (404, 404))


class Files(CollectBase):
    def test_hand_in_replace_and_download(self):
        a, b, c = self.teacher('T001'), self.teacher('T002'), self.teacher('T003')
        iid = self.new(a, 'file')
        self.ok(self.upload(b, iid, PDF, '../../계획서.pdf'))
        first = self.on_disk()
        self.ok(self.upload(b, iid, PNG, 'C:\\사진\\점검.PNG'))
        self.assertEqual(len(self.on_disk()), 1)
        self.assertNotEqual(self.on_disk(), first)
        mine = self.inbox(b)[iid]['mine']['file']
        self.assertEqual(mine['shown'], '점검.png')
        self.assertEqual(b.get(f'/api/collect/file?id={mine["id"]}'), (200, PNG))
        self.assertEqual(a.get(f'/api/collect/file?id={mine["id"]}'), (200, PNG))
        self.assertEqual(c.get(f'/api/collect/file?id={mine["id"]}')[0], 404)
        status, blob = a.get(f'/api/collect/files.zip?id={iid}')
        self.assertEqual(status, 200, blob)
        self.assertEqual(zipfile.ZipFile(io.BytesIO(blob)).namelist(), ['이나래_점검.png'])
        self.assertEqual(c.get(f'/api/collect/files.zip?id={iid}')[0], 404)
        self.ok(b.post('/api/collect/withdraw', {'id': iid}))
        self.assertEqual(self.on_disk(), [])
        self.refused(a.get(f'/api/collect/files.zip?id={iid}'), 404, '아직')

    def test_refused_files_leave_nothing(self):
        a = self.teacher('T001')
        iid = self.new(a, 'file')
        macro = io.BytesIO()
        with zipfile.ZipFile(macro, 'w') as z:
            z.writestr('xl/vbaProject.bin', b'x')
        for blob, name, word in ((b'MZ..', 'a.exe', '파일만'), (b'MZ..', 'a.pdf', '파일만'), (PDF, 'a', '파일만'), (b'', 'a.pdf', '빈 파일'),
                                 (macro.getvalue(), 'a.xlsm', '매크로'), (macro.getvalue(), 'a.xlsx', '매크로'), (macro.getvalue(), 'a.docx', '매크로')):
            with self.subTest(name=name, word=word):
                self.refused(self.upload(a, iid, blob, name), 400, word)
        self.assertEqual(self.upload(a, iid, PDF.ljust(20 * 1024 * 1024 + 1, b'0'), 'a.pdf')[0], 413)
        self.assertEqual(a.post('/api/collect/upload', {'id': iid, 'name': None, 'file': 5})[0], 400)
        mod, total = self.server_mod.collect, self.server_mod.collect.MAX_TOTAL
        self.ok(self.upload(self.teacher('T002'), iid, PDF, 'a.pdf'))
        mod.MAX_TOTAL = len(PDF)
        try:
            self.refused(self.upload(a, iid, PDF, 'b.pdf'), 400, '더 받을 수 없습니다')
        finally:
            mod.MAX_TOTAL = total
        self.assertEqual(len(self.on_disk()), 1)

    def test_two_uploads_of_one_person_at_once_keep_one_file(self):
        a = self.teacher('T001')
        iid, got = self.new(a, 'file'), []
        many = [threading.Thread(target=lambda n=n: got.append(self.upload(a, iid, PDF + b'%d' % n, 'a.pdf')[0])) for n in range(4)]
        for t in many:
            t.start()
        for t in many:
            t.join()
        self.assertEqual((got, len(self.on_disk()), len(self.rows('SELECT 1 FROM cl_files'))), ([200] * 4, 1, 1))

    def test_backup_and_restore(self):
        a, mod = self.teacher('T001'), self.server_mod.backups
        iid = self.new(a, 'file')
        self.ok(self.upload(a, iid, PDF, 'a.pdf'))
        name, folder = self.on_disk()[0], self.db_path.parent / 'collect-backups'
        self.addCleanup(shutil.rmtree, folder, True)
        done = mod.make(self.db_path, folder)
        self.assertEqual((done['pdfs'], done['missing']), (1, []))
        place = self.tmp / 'restored'
        self.addCleanup(shutil.rmtree, place, True)
        out = mod.restore(done['name'], folder, place / 'campus.sqlite3')
        self.assertEqual((out['pdfs'], out['missing']), (1, []))
        self.assertEqual((place / 'collect' / iid / name).read_bytes(), PDF)


class Tables(CollectBase):
    def test_form_is_filled_and_joined(self):
        a, b, c = self.teacher('T001'), self.teacher('T002'), self.teacher('T003')
        form = [['2027 동아리 계획'], HEAD, ['예) 탐구반', '20']]
        sent = self.xlsx(form)                    # 파일 안에 만든 시각이 있어, 다시 만들어 비교하면 가끔 다르다
        out = self.ok(self.make(a, 'table', form=b64(sent), formName='동아리.xlsx'))
        iid = out['id']
        self.assertEqual((out['head'], out['columns']), (2, HEAD))
        self.assertEqual(b.get(f'/api/collect/form.xlsx?id={iid}'), (200, sent))
        self.assertEqual(self.ok(self.fill(b, iid, form[:2] + [form[2], ['바둑반', '12'], [], ['=1+1', '-3']]))['count'], 2)
        self.ok(self.fill(c, iid, form[:2] + [['+82 합창', '@SUM(A1)']]))
        blob, sheets = self.result(a, iid)
        rows = sheets['합친 표']
        self.assertEqual(rows[0][2:], ['2027 동아리 계획', ''])
        self.assertEqual(rows[1], ['이름', '부서'] + HEAD)
        self.assertEqual(sorted(r[2:] for r in rows[2:]), sorted([['바둑반', '12'], ['=1+1', '-3'], ['+82 합창', '@SUM(A1)']]))
        self.assertEqual({r[0] for r in rows[2:]}, {p['name'] for p in self.detail(a, iid)['people'] if p['done']})
        with zipfile.ZipFile(io.BytesIO(blob)) as z:                       # text in text-formatted cells, no formula anywhere
            xml, styles = z.read('xl/worksheets/sheet1.xml').decode(), z.read('xl/styles.xml').decode()
        self.assertNotIn('<f', xml)
        self.assertEqual(xml.count('<c '), xml.count('t="inlineStr"'))
        self.assertNotIn('<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId', styles)
        self.ok(self.fill(b, iid, form[:2] + [['새 줄', '1']]))             # handing in again replaces
        self.assertEqual(len(self.result(a, iid)[1]['합친 표']), 4)

    def test_what_does_not_fit_the_form_is_refused_with_the_reason(self):
        a = self.teacher('T001')
        iid = self.table(a, [HEAD, ['예) 탐구반', '20']])
        blank = [HEAD, ['예) 탐구반', '20']]
        for rows, word in (([['동아리', '인원'], ['가', '1']], '「동아리 이름」이어야 하는데 「동아리」'), ([HEAD + ['비고'], ['가', '1', '']], '「빈칸」이어야'), ([HEAD[:1], ['가']], '「인원」이어야'),
                           (blank, '채운 줄이 없습니다'), ([HEAD], '채운 줄이 없습니다'), ([], '빈 파일'), ([HEAD, ['가', '1', '밖']], '양식에 없는 칸'), ([HEAD, ['가' * 1001, '1']], '1000자'),
                           ([HEAD] + [[f'{n}', '1'] for n in range(501)], '500줄')):
            with self.subTest(word=word):
                self.refused(self.fill(a, iid, rows), 400, word)
        good = self.xlsx([HEAD, ['가', '1']])
        for blob, name, word in ((good, 'a.xlsm', '매크로'), (good, 'a.xls', '.xlsx'), (PDF, 'a.xlsx', '.xlsx'), (b'PK\x03\x04broken', 'a.xlsx', '엑셀'), (good[:-60], 'a.xlsx', '엑셀')):
            with self.subTest(name=name, word=word):
                self.refused(self.upload(a, iid, blob, name), 400, word)
        self.refused(self.upload(a, iid, b'PK\x03\x04'.ljust(5 * 1024 * 1024 + 1, b'0'), 'a.xlsx'), 413, '5MB')
        self.assertEqual(self.rows('SELECT 1 FROM cl_answers'), [])
        self.ok(self.fill(a, iid, [[' 동아리\n이름 ', '인원'], ['가', '1']]))      # only the spacing differs

    def test_bad_forms(self):
        a = self.teacher('T001')
        for rows, more, word in (([], {}, '빈 파일'), ([HEAD], {'head': 2}, '비어'), ([HEAD], {'head': 11}, '1부터'), ([HEAD], {'head': True}, '1부터'), ([[str(n) for n in range(41)]], {}, '40개'),
                                 ([HEAD], {'formName': 'a.xlsm'}, '매크로'), ([HEAD], {'form': ''}, '빈 파일'), ([HEAD], {'form': '%%'}, '읽을 수')):
            with self.subTest(word=word, more=more):
                self.refused(self.make(a, 'table', **{'form': b64(self.xlsx(rows)), 'formName': 'a.xlsx', **more}), 400, word)
        self.assertEqual(self.rows('SELECT 1 FROM cl_items'), [])

    def test_formulas_come_as_values_and_dates_as_dates(self):
        blob = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(self.xlsx([HEAD]))) as src, zipfile.ZipFile(blob, 'w') as z:
            ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
            for name in src.namelist():
                text = src.read(name)
                if name == 'xl/styles.xml':
                    text = (f'<styleSheet {ns}><numFmts><numFmt numFmtId="170" formatCode="[h]:mm"/><numFmt numFmtId="171" formatCode="yyyy&quot;년&quot;"/></numFmts>'
                            '<cellXfs><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="170"/><xf numFmtId="171"/><xf numFmtId="22"/></cellXfs></styleSheet>')
                if name == 'xl/worksheets/sheet1.xml':
                    text = (f'<worksheet {ns}><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>{HEAD[0]}</t></is></c><c r="B1" t="inlineStr"><is><t>{HEAD[1]}</t></is></c></row>'
                            '<row r="2"><c r="A2" s="1"><v>46489</v></c><c r="B2"><f>0.1+0.2</f><v>0.30000000000000004</v></c></row>'
                            '<row r="3"><c r="A3" s="2"><v>1.5</v></c><c r="B3" s="3"><v>46489</v></c></row>'
                            '<row r="4"><c r="A4" s="4"><v>46489.375</v></c><c r="B4" s="1"><v>0.5</v></c></row></sheetData></worksheet>')
                z.writestr(name, text)
        a = self.teacher('T001')
        iid = self.table(a)
        self.assertEqual(self.ok(self.upload(a, iid, blob.getvalue(), 'a.xlsx'))['count'], 3)
        self.assertEqual([r[2:] for r in self.result(a, iid)[1]['합친 표'][1:]], [['2027-04-12', '0.3'], ['1.5', '2027-04-12'], ['2027-04-12 09:00', '12:00']])


class Ending(CollectBase):
    def test_closing_and_opening_again(self):
        a, b = self.teacher('T001'), self.teacher('T002')
        iid = self.new(a, rules=person('T002'))
        self.day(4)
        self.ok(b.post('/api/collect/answer', {'id': iid, 'answer': '마지막 날'}))
        self.day(5)                                                         # the day after the last day
        for path, more in (('answer', {'answer': '늦음'}), ('withdraw', {}), ('nag', {})):
            c = a if path == 'nag' else b
            self.refused(c.post('/api/collect/' + path, {'id': iid, **more}), 403, '마감된')
        self.refused(a.post('/api/collect/save', {'id': iid, 'title': '협의회', 'rules': person('T002'), 'due': '2027-04-30'}), 403, '다시 열기')
        self.refused(b.post('/api/collect/reopen', {'id': iid, 'due': '2027-04-20'}), 404)
        self.refused(a.post('/api/collect/reopen', {'id': iid, 'due': '2027-04-16'}), 400)
        self.ok(a.post('/api/collect/reopen', {'id': iid, 'due': '2027-04-20'}))
        self.ok(b.post('/api/collect/answer', {'id': iid, 'answer': '고침'}))
        self.ok(a.post('/api/collect/close', {'id': iid}))
        self.refused(b.post('/api/collect/answer', {'id': iid, 'answer': '늦음'}), 403, '마감된')

    def test_files_and_answers_go_after_the_asker_was_told(self):
        a, b = self.teacher('T001'), self.teacher('T002')
        old, table = self.new(a, 'file', keep=7), self.table(a, keep=30)
        self.ok(self.upload(b, old, PDF, 'a.pdf'))
        self.ok(self.fill(b, table, [HEAD, ['가', '1']]))
        self.ok(self.admin().post('/api/features', {'features': {'collect': 'off'}}))      # switched off, what is due still goes
        self.day(7)             # closed after 16 April, so the files go on 23 April and the notice comes on the 20th
        self.assertEqual(self.news('T001'), [])
        self.day(8)
        self.assertEqual(self.news('T001'), ['취합한 자료가 곧 지워집니다'])
        self.assertEqual(len(self.on_disk()), 1)
        self.day(10)
        self.assertEqual(len(self.on_disk()), 1)
        self.day(11)
        self.assertEqual((self.on_disk(), self.rows('SELECT item_id FROM cl_answers')), ([], [(table,)]))
        self.sql("DELETE FROM settings WHERE key='features'")
        seen = self.detail(a, old)
        self.assertEqual((seen['wiped'], seen['wipe']), ('2027-04-23', ''))
        self.refused(a.get(f'/api/collect/files.zip?id={old}'), 404, '지웠습니다')
        self.refused(a.post('/api/collect/reopen', {'id': old, 'due': '2027-04-30'}), 403, '다시 열 수 없습니다')
        self.assertNotIn(old, self.inbox(b))
        self.day(200)
        self.assertEqual(self.rows('SELECT id FROM cl_items'), [(table,)])

    def test_never_deleted_without_a_notice_first(self):
        a = self.teacher('T001')
        iid = self.new(a, keep=7)
        self.ok(a.post('/api/collect/answer', {'id': iid, 'answer': '네'}))
        self.day(60)                                                        # nobody opened a screen for weeks
        self.assertEqual((len(self.news('T001')), len(self.rows('SELECT 1 FROM cl_answers'))), (1, 1))
        self.assertEqual(self.detail(a, iid)['wipe'], '2027-06-14')
        self.day(62)
        self.assertEqual(len(self.rows('SELECT 1 FROM cl_answers')), 1)
        self.day(63)
        self.assertEqual(self.rows('SELECT 1 FROM cl_answers'), [])

    def test_opening_again_calls_the_deletion_off(self):
        a = self.teacher('T001')
        iid = self.new(a, keep=7)
        self.day(8)
        self.assertEqual(len(self.news('T001')), 1)
        self.ok(a.post('/api/collect/save', {'id': iid, 'title': '협의회', 'rules': ALL, 'due': '2027-04-16', 'keep': 30}))
        self.assertEqual(self.news('T001'), [], 'kept longer: the notice named the old day')
        self.ok(a.post('/api/collect/reopen', {'id': iid, 'due': '2027-04-30'}))
        self.assertEqual(self.news('T001'), [])
        self.day(15)
        self.assertFalse(self.detail(a, iid)['closed'])

    def test_a_file_that_cannot_be_deleted_is_tried_again(self):
        a = self.teacher('T001')
        iid = self.new(a, 'file')
        self.ok(self.upload(a, iid, PDF, 'a.pdf'))
        real = Path.unlink

        def stuck(path, *args, **kw):
            raise PermissionError('open elsewhere')
        Path.unlink = stuck
        try:
            self.ok(a.post('/api/collect/delete', {'id': iid}))
        finally:
            Path.unlink = real
        self.assertEqual((len(self.on_disk()), len(self.rows('SELECT 1 FROM cl_trash'))), (1, 1))
        self.day(1)
        self.assertEqual((self.on_disk(), self.rows('SELECT 1 FROM cl_trash')), ([], []))

    def test_asker_and_administrator_delete_for_good(self):
        a, b = self.teacher('T001'), self.teacher('T002')
        iid = self.new(a, 'file')
        self.ok(self.upload(b, iid, PDF, 'a.pdf'))
        self.refused(b.post('/api/collect/delete', {'id': iid}), 404)
        self.ok(self.admin().post('/api/collect/delete', {'id': iid}))
        self.assertEqual((self.on_disk(), self.rows('SELECT 1 FROM cl_answers'), self.news('T003')), ([], [], []))


class EmptySchool(BlankBase):
    def test_a_school_with_nobody_in_it(self):
        b = self.browser()
        self.assertEqual(b.get('/api/collect/me')[0], 401)
        self.assertEqual(b.post('/api/setup', ADMIN)[0], 200)
        self.assertEqual(b.post('/api/login', ADMIN)[0], 200)
        status, out = b.get('/api/collect/me')
        self.assertEqual((status, out['inbox'], out['made'], out['signedIn']), (200, [], [], False))
        self.assertEqual(b.get('/api/collect/people'), (200, {'dept': [], 'position': [], 'heads': 0, 'total': 0, 'person': []}))


if __name__ == '__main__':
    unittest.main()
