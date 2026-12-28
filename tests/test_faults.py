"""기기 고장 접수 and 기사님 연결. The relay's own code runs unchanged in tests/relay_mock.js; nothing calls the internet.

What a real Google account adds (permissions, quotas, its sign-in pages) is not covered here.
"""
import json
import re
import shutil
import sqlite3
import subprocess
import unittest
import urllib.request
from pathlib import Path

from test_swaps import SwapBase

HERE = Path(__file__).resolve().parent


class FaultBase(SwapBase):
    def setUp(self):
        super().setUp()
        self.f = self.server_mod.faults
        self.sql("DELETE FROM fx_tickets; DELETE FROM fx_notes; DELETE FROM rm_news; DELETE FROM assets; DELETE FROM asset_history;"
                 "DELETE FROM settings WHERE key IN ('faultLink','faultTechs','faultOptions','faultSync','grants');")
        self.a = self.admin()
        self.pc = self.asset(name='도서관 PC', kind='데스크톱', mgmtNo='가상-01', ip='192.0.2.7', serial='SN-SECRET')

    def sql(self, text):
        db = sqlite3.connect(self.db_path)
        db.executescript(text)
        db.commit()
        db.close()

    def rows(self, text, *args):
        db = sqlite3.connect(self.db_path)
        out = db.execute(text, args).fetchall()
        db.close()
        return out

    def ok(self, answer):
        self.assertEqual(answer[0], 200, answer[1])
        return answer[1]

    def asset(self, **more):
        return self.ok(self.a.post('/api/devices/assets', {'qty': 1, 'status': '사용', 'b': 'main', 'f': 1, 'room': '도서관', **more}))['id']

    def status(self, aid):
        return next(x['status'] for x in self.ok(self.a.get('/api/devices/assets'))['assets'] if x['id'] == aid)

    def report(self, c, **more):
        return c.post('/api/faults/report', {'target': self.pc, 'what': '전원이 켜지지 않습니다.', **more})

    def news(self, sid):
        return [n[0] for n in self.rows('SELECT title FROM rm_news WHERE staff_id=?', sid)]


class TicketTests(FaultBase):
    def test_a_report_in_the_real_school_wakes_the_sender(self):
        self.f.WAKE.clear()
        self.ok(self.report(self.teacher('T001')))
        self.assertTrue(self.f.WAKE.is_set())

    def test_report_and_finish_move_the_device_and_its_history(self):
        t = self.teacher('T001')
        made = self.ok(self.report(t))['tickets'][0]
        self.assertEqual((made['status'], made['place'], self.status(self.pc)), ('접수', '본관 1층 도서관', '점검 필요'))
        self.assertEqual(self.report(self.teacher('T002'))[0], 409)
        self.ok(self.a.post('/api/faults/note', {'id': made['id'], 'text': '전원선을 바꿨습니다.', 'status': '완료'}))
        self.assertEqual(self.status(self.pc), '사용')
        self.assertIn('고장 신고한 기기가 처리되었습니다', self.news('T001'))
        self.assertEqual(len(self.rows("SELECT 1 FROM asset_history WHERE by LIKE '고장 접수%'")), 2)

    def test_a_device_that_was_broken_already_works_after_the_repair(self):
        for before, end, after in (('고장', '완료', '사용'), ('고장', '취소', '고장'), ('보관', '완료', '보관'), ('폐기 예정', '완료', '폐기 예정'), ('사용', '수리 불가', '고장')):
            aid = self.asset(name='노트북', kind='노트북', status=before)
            made = next(x for x in self.ok(self.report(self.a, target=aid))['tickets'] if x['target'] == aid)
            self.ok(self.a.post('/api/faults/note', {'id': made['id'], 'status': '수리 중'}))
            self.ok(self.a.post('/api/faults/note', {'id': made['id'], 'status': end}))
            self.assertEqual(self.status(aid), after, (before, end))

    def test_a_group_keeps_its_status_and_may_be_reported_twice(self):
        t, many = self.teacher('T001'), self.asset(name='태블릿', kind='태블릿·단말기', qty=30)
        self.ok(self.report(t, target=many))
        self.ok(self.report(t, target=many, what='7번 화면이 깨졌습니다.'))
        self.assertEqual(self.status(many), '사용')

    def test_who_sees_and_does_what(self):
        self.assertEqual(self.client().get('/api/faults/list')[0], 401)
        a, b = self.teacher('T001'), self.teacher('T002')
        made = self.ok(self.report(a))['tickets'][0]
        seen = self.ok(b.get('/api/faults/list'))
        self.assertEqual((seen['tickets'], seen['reported']), ([], {self.pc: '접수'}))
        self.assertEqual(b.post('/api/faults/note', {'id': made['id'], 'text': 'x'})[0], 404)
        self.assertEqual(a.post('/api/faults/note', {'id': made['id'], 'status': '완료'})[0], 400)
        self.assertEqual(a.get('/api/faults/settings')[0], 403)
        self.assertEqual(a.post('/api/faults/code', {})[0], 403)
        self.ok(self.a.post('/api/grants', {'cap': 'faults', 'rules': [{'type': 'person', 'who': 'T002'}]}))
        self.assertEqual(len(self.ok(b.get('/api/faults/list'))['tickets']), 1)
        self.ok(b.post('/api/faults/note', {'id': made['id'], 'status': '수리 중'}))
        self.ok(a.post('/api/faults/note', {'id': made['id'], 'status': '취소'}))
        self.assertEqual(self.status(self.pc), '사용')
        self.ok(a.post('/api/faults/note', {'id': made['id'], 'status': '접수', 'text': '다시 꺼집니다.'}))
        self.assertEqual(self.status(self.pc), '점검 필요')
        self.ok(self.report(a, target='', kind='프린터', place='2층 복도'))
        self.assertIn('기기 고장이 접수되었습니다', self.news('T002'))

    def test_wrong_input_and_feature_off(self):
        t = self.teacher('T001')
        for more in ({'what': ' '}, {'what': '가' * 501}, {'target': 'none'}, {'target': '', 'kind': '없는 종류', 'place': '교실'}, {'target': '', 'kind': '노트북'}):
            self.assertEqual(self.report(t, **more)[0], 400, more)
        for url in ('http://script.google.com/macros/s/' + 'a' * 40 + '/exec', 'https://evil.example/macros/s/' + 'a' * 40 + '/exec', 'https://script.google.com.evil.example/macros/s/' + 'a' * 40 + '/exec', None):
            self.assertEqual(self.a.post('/api/faults/link', {'url': url})[0], 400, url)
        self.ok(self.a.post('/api/features', {'features': {'faults': 'off'}}))
        self.assertEqual(t.get('/api/faults/list')[0], 404)
        self.ok(self.a.post('/api/features', {'features': {'faults': 'on'}}))


@unittest.skipUnless(shutil.which('node'), 'node is needed to run the relay code')
class RelayTests(FaultBase):
    def setUp(self):
        super().setUp()
        code = self.ok(self.a.post('/api/faults/code', {}))['code']
        path = self.tmp / 'relay.gs'
        path.write_text(code, encoding='utf-8')
        self.node = subprocess.Popen(['node', str(HERE / 'relay_mock.js'), str(path)], stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.close_relay)
        self.base = f'http://127.0.0.1:{int(self.node.stdout.readline())}'
        self.url = self.base + '/macros/s/' + 'a' * 40 + '/exec'
        keep = self.f.URL, self.f.HOSTS
        self.addCleanup(lambda: (setattr(self.f, 'URL', keep[0]), setattr(self.f, 'HOSTS', keep[1])))
        self.f.URL, self.f.HOSTS = re.compile(re.escape(self.url)), re.compile(re.escape(self.base) + '/')
        self.ok(self.a.post('/api/faults/tech', {'do': 'save', 'name': '가상 기사', 'email': 'tech@example.com', 'kinds': ['데스크톱', '노트북']}))
        self.view = self.ok(self.a.post('/api/faults/link', {'url': self.url}))
        self.token = self.view['techs'][0]['link'].split('?k=')[1]

    def close_relay(self):
        self.node.kill()
        self.node.wait()
        self.node.stdout.close()

    def call(self, path, data=None):
        with urllib.request.urlopen(self.base + path, data=None if data is None else json.dumps(data).encode(), timeout=10) as r:
            return json.loads(r.read())

    def run_(self, name, *args):
        return self.call('/run', [name, list(args)])

    def sync(self):
        self.assertEqual(self.f.sync(self.httpd.store), '')

    def test_there_and_back(self):
        t = self.teacher('T001')
        made = self.ok(self.report(t))['tickets'][0]
        self.sync()
        page = self.run_('load', self.token)
        self.assertEqual([(x['no'], x['place'], x['status']) for x in page['tickets']], [(made['no'], '본관 1층 도서관', '접수')])
        out = self.run_('write', self.token, {'ticket': made['id'], 'text': '부품을 주문했습니다.', 'status': '부품 대기', 'visit': '2027-03-12'})
        self.assertTrue(out['tickets'][0]['notes'][0]['waiting'])
        self.sync()
        got = self.ok(t.get('/api/faults/list'))['tickets'][0]
        self.assertEqual((got['status'], got['visit'], got['notes'][0]['name'], got['notes'][0]['text']), ('부품 대기', '2027-03-12', '가상 기사', '부품을 주문했습니다.'))
        self.assertIn('고장 신고한 기기에 새 소식이 있습니다', self.news('T001'))
        self.assertNotIn('waiting', self.run_('load', self.token)['tickets'][0]['notes'][0])
        self.assertFalse([k for k in self.call('/peek')['store'] if k.startswith('n:')])
        self.ok(self.a.post('/api/faults/note', {'id': made['id'], 'text': '금요일 오후가 좋습니다.'}))
        self.run_('write', self.token, {'ticket': made['id'], 'text': '교체했습니다.', 'status': '완료'})
        self.sync()
        self.assertEqual(self.status(self.pc), '사용')
        self.assertEqual([n['text'] for n in self.run_('load', self.token)['tickets'][0]['notes']], ['부품을 주문했습니다.', '금요일 오후가 좋습니다.', '교체했습니다.'])
        # the next fault of the same device shows what was done before
        self.ok(self.report(t))
        self.sync()
        again = next(x for x in self.run_('load', self.token)['tickets'] if x['status'] == '접수')
        self.assertEqual(again['past'][0]['fix'], '교체했습니다.')

    def test_only_what_a_technician_needs_leaves_the_school(self):
        name = next(p['name'] for p in self.ok(self.client().get('/api/staff/data'))['staff'] if p['id'] == 'T001')
        self.pc = self.asset(name=f'{name} 노트북', kind='노트북', owner=name, ip='192.0.2.9', serial='SN-HIDDEN', host='PC-HIDDEN')
        self.ok(self.report(self.teacher('T001')))
        self.sync()
        held = json.dumps(self.call('/peek')['store'], ensure_ascii=False)
        self.assertIn('전원이 켜지지 않습니다.', held)
        self.assertEqual(self.run_('load', self.token)['tickets'][0]['by'], name)
        self.assertEqual(held.count(name), 1)             # the reporter only; the device named after them goes by its kind
        for secret in ('192.0.2.9', 'SN-HIDDEN', 'PC-HIDDEN', 'T001', self.token):
            self.assertNotIn(secret, held)
        stored = str(self.rows("SELECT value FROM settings WHERE key IN ('faultLink','faultTechs')"))
        for secret in (self.token, 'tech@example.com', '가상 기사', self.url):
            self.assertNotIn(secret, stored)

    def test_mail_once_and_only_to_the_technician(self):
        self.ok(self.report(self.teacher('T001')))
        self.sync(), self.sync()
        mails = self.call('/peek')['mails']
        self.assertEqual([m['to'] for m in mails], ['tech@example.com'])
        self.assertIn(self.token, mails[0]['body'])
        self.assertNotIn('전원이', mails[0]['body'])

    def test_how_to_get_past_the_password_goes_along_but_never_a_password(self):
        t = self.teacher('T001')
        self.assertEqual(self.report(t, access='1234')[0], 400)
        self.assertEqual(self.ok(self.report(t, access='keeper'))['tickets'][0]['access'], '학교 담당 선생님이 입력')
        self.sync()
        self.assertEqual(self.run_('load', self.token)['tickets'][0]['access'], '학교 담당 선생님이 입력')
        made = self.ok(self.report(t, target='', kind='프로젝터', place='1-1', access='self'))['tickets']
        self.assertEqual(next(x for x in made if x['kind'] == '프로젝터')['access'], '')

    def test_a_table_from_the_first_version_gains_the_column(self):
        db = sqlite3.connect(':memory:')
        db.row_factory = sqlite3.Row
        self.f.initialize(db)
        db.execute('ALTER TABLE fx_tickets DROP COLUMN access')
        self.f.initialize(db)
        self.f.initialize(db)
        self.assertIn('access', [c['name'] for c in db.execute('PRAGMA table_info(fx_tickets)')])

    def test_a_kind_nobody_covers_stays_inside_until_it_is_given_to_someone(self):
        made = self.ok(self.report(self.teacher('T001'), target='', kind='프로젝터', place='1-1'))['tickets'][0]
        self.sync()
        self.assertEqual(self.run_('load', self.token)['tickets'], [])
        self.ok(self.a.post('/api/faults/assign', {'id': made['id'], 'tech': self.view['techs'][0]['id']}))
        self.sync()
        self.assertEqual(len(self.run_('load', self.token)['tickets']), 1)

    def test_other_technicians_and_old_links_get_nothing(self):
        made = self.ok(self.report(self.teacher('T001')))['tickets'][0]
        view = self.ok(self.a.post('/api/faults/tech', {'do': 'save', 'name': '다른 기사', 'email': '', 'kinds': []}))
        other = view['techs'][1]['link'].split('?k=')[1]
        self.sync()
        self.assertEqual(self.run_('load', other)['tickets'], [])
        self.assertFalse(self.run_('write', other, {'ticket': made['id'], 'text': 'x'})['ok'])
        self.assertFalse(self.run_('load', 'x' * 43)['ok'])
        self.ok(self.a.post('/api/faults/tech', {'do': 'renew', 'id': view['techs'][0]['id']}))
        self.sync()
        self.assertFalse(self.run_('load', self.token)['ok'])

    def test_a_note_that_does_not_belong_is_dropped(self):
        made = self.ok(self.report(self.teacher('T001')))['tickets'][0]
        tech = self.view['techs'][0]['id']
        with self.httpd.store.connect() as db:
            bad = [{'id': 'note-0001', 'ticket': made['id'], 'tech': 'nobody', 'at': 1, 'text': 'x'}, {'id': 'note-0002', 'ticket': 'gone', 'tech': tech, 'at': 1, 'text': 'x'},
                   {'id': 'note-0003', 'ticket': made['id'], 'tech': tech, 'at': 'x', 'text': 'x'}, {'id': "'; --"}, None,
                   {'id': 'note-0004', 'ticket': made['id'], 'tech': tech, 'at': 1799999999000, 'text': '', 'status': '취소'}]
            self.assertEqual(sorted(self.f.take(db, self.httpd.store.staff_vault, bad)), ['note-0001', 'note-0002', 'note-0003', 'note-0004'])
            db.commit()
        self.assertEqual(self.rows('SELECT * FROM fx_notes'), [])

    def test_words_written_while_the_ticket_moved_on_are_kept_without_their_status(self):
        made = self.ok(self.report(self.teacher('T001')))['tickets'][0]
        self.sync()
        self.run_('write', self.token, {'ticket': made['id'], 'text': '확인했습니다.', 'status': '수리 불가'})
        self.ok(self.a.post('/api/faults/assign', {'id': made['id'], 'tech': ''}))
        self.sync()
        got = self.ok(self.a.get('/api/faults/list'))['tickets'][0]
        self.assertEqual((got['status'], got['notes'][0]['text']), ('접수', '확인했습니다.'))

    def test_reported_again_is_mailed_again(self):
        t = self.teacher('T001')
        made = self.ok(self.report(t))['tickets'][0]
        self.sync()
        self.ok(self.a.post('/api/faults/note', {'id': made['id'], 'status': '완료', 'visit': '2027-03-12'}))
        self.sync()
        again = self.ok(t.post('/api/faults/note', {'id': made['id'], 'status': '접수'}))['tickets'][0]
        self.sync()
        self.assertEqual((again['visit'], len(self.call('/peek')['mails'])), ('', 2))

    def test_switching_the_feature_off_empties_the_relay(self):
        self.ok(self.report(self.teacher('T001')))
        self.sync()
        self.ok(self.a.post('/api/features', {'features': {'faults': 'off'}}))
        self.sync()
        self.assertFalse(self.run_('load', self.token)['ok'])
        self.assertFalse([k for k in self.call('/peek')['store'] if k.startswith('t:')])
        self.ok(self.a.post('/api/features', {'features': {'faults': 'on'}}))
        self.sync()
        self.assertEqual(len(self.run_('load', self.token)['tickets']), 1)

    def test_an_older_code_at_google_is_noticed(self):
        self.sync()
        self.assertFalse(self.ok(self.a.get('/api/faults/settings'))['sync']['old'])
        relay = self.f.relay
        keep, relay.VERSION = relay.VERSION, relay.VERSION + 1
        try:
            self.sync()
            self.assertTrue(self.ok(self.a.get('/api/faults/settings'))['sync']['old'])
        finally:
            relay.VERSION = keep

    def test_what_does_not_fit_is_said(self):
        keep, self.f.MAX_OUT = self.f.MAX_OUT, 10
        try:
            self.ok(self.report(self.teacher('T001')))
            self.assertIn('1건은', self.f.sync(self.httpd.store))
        finally:
            self.f.MAX_OUT = keep

    def test_a_long_thread_fits_the_relay(self):
        made = self.ok(self.report(self.teacher('T001'), what='가' * 500))['tickets'][0]
        for i in range(12):
            self.ok(self.a.post('/api/faults/note', {'id': made['id'], 'text': f'{i}' + '나' * 490}))
        self.sync()
        notes = self.run_('load', self.token)['tickets'][0]['notes']
        self.assertTrue(notes[-1]['text'].startswith('11'))

    def test_wrong_key_says_what_to_do_and_unlink_empties_the_relay(self):
        with self.assertRaisesRegex(ValueError, '이 서버의 것이 아닙니다'):
            self.f.exchange(self.url, 'wrong')
        self.ok(self.report(self.teacher('T001')))
        self.sync()
        self.ok(self.a.post('/api/faults/unlink', {}))
        self.assertFalse([k for k in self.call('/peek')['store'] if k.startswith('t:')])
        self.assertFalse(self.run_('load', self.token)['ok'])
        self.assertEqual(self.ok(self.a.get('/api/faults/settings'))['techs'][0]['link'], '')

    def test_the_school_goes_on_when_google_is_unreachable(self):
        self.node.kill()
        self.node.wait()
        self.ok(self.report(self.teacher('T001')))
        self.assertIn('접속하지 못했습니다', self.f.sync(self.httpd.store))
        self.assertIn('접속하지 못했습니다', self.ok(self.a.get('/api/faults/settings'))['sync']['error'])

    def test_a_sign_in_page_is_refused(self):
        self.f.HOSTS = re.compile('https://never/')
        with self.assertRaisesRegex(ValueError, '모든 사용자'):
            self.f.exchange(self.url, 'k')


if __name__ == '__main__':
    unittest.main()
