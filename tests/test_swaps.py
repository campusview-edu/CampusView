"""Automatic tests for stage 3 (date-specific swaps: 날짜별 교체).

The fictional sample school's timetable is used, with the clock pinned to Monday 8 March 2027 (the sample timetable
starts on 2 March 2027). Standard library only:  python -m unittest discover -s tests -v
"""
import base64
import http.client
import io
import json
import tempfile
import unittest
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from xml.dom import minidom

from test_staff import INITIAL
from test_timetable import TimetableBase, stage_with_timetable

MON, TUE, NEXT_MON = '2027-03-08', '2027-03-09', '2027-03-15'


class SwapBase(TimetableBase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='campusview-swap-test-'))
        stage_with_timetable(cls.tmp)
        cls.start()
        cls.server_mod.swaps.TODAY = date(2027, 3, 8)
        cls.server_mod.swaps.NOW = datetime(2027, 3, 7, 20, 0)
        cls.signed_in = {}

    def setUp(self):
        super().setUp()
        self.server_mod.swaps.NOW = datetime(2027, 3, 7, 20, 0)
        a = self.admin()
        a.post('/api/swaps/settings', {'settings': {'approval': 'manager', 'requests': 'on', 'expire': 'lesson'}})
        # Each test starts from a clean slate of swap requests.
        import sqlite3
        db = sqlite3.connect(self.db_path)
        db.executescript('DELETE FROM sw_bundles; DELETE FROM sw_answers; DELETE FROM sw_changes; DELETE FROM sw_template;')
        db.commit()
        db.close()

    signed_in = {}

    def teacher(self, sid):
        # Sign each teacher in once per test class: the server limits how often one PC may try to sign in.
        if sid in self.signed_in:
            return self.signed_in[sid]
        self.httpd.store.attempts = {}
        password = f'swap-password-{sid}'
        c, status, _ = self.staff_login(sid, password)
        if status != 200:
            self.set_initial()
            c, status, out = self.staff_login(sid, INITIAL, new=password)
            self.assertEqual(status, 200, out)
        self.signed_in[sid] = c
        return c

    def candidates(self, c, iso, period, cls, teacher, bundle=None):
        q = f'/api/swaps/candidates?date={iso}&period={period}&cls={cls}&teacher={teacher}' + (f'&bundle={bundle}' if bundle else '')
        status, out = c.get(q)
        self.assertEqual(status, 200, out)
        return out

    def add_swap(self, c, iso, period, cls, teacher, partner, **extra):
        item = {'type': 'swap', 'date': iso, 'period': period, 'cls': cls, 'teacher': teacher,
                'date2': partner['date'], 'period2': partner['period'], 'teacher2': partner['teacher'], **extra}
        return c.post('/api/swaps/item/add', {'item': item})

    def week(self, start=MON):
        status, out = self.client().get(f'/api/swaps/week?start={start}')
        self.assertEqual(status, 200, out)
        return out


class Partners(SwapBase):
    def officer_is(self, sid):
        give = lambda rules: self.assertEqual(self.admin().post('/api/grants', {'cap': 'timetable', 'rules': rules})[0], 200)
        give([{'type': 'person', 'who': sid}])
        self.addCleanup(give, [])

    def first_partner(self, c, iso=MON, period=1, cls='1-1', teacher='T004', same_day=True):
        out = self.candidates(c, iso, period, cls, teacher)
        self.assertEqual(out['lesson']['teacherName'], '최라온')
        partners = [p for p in out['swaps'] if p['teacherId'] and (p['sameDay'] or not same_day)]
        self.assertTrue(partners, out)
        return partners[0]


class Requests(Partners):
    def test_the_week_names_its_days_off(self):
        friday = (date.fromisoformat(MON) + timedelta(days=4)).isoformat()
        boss = self.admin()
        save = lambda **item: self.assertEqual(boss.post('/api/staff/admin/save', {'kind': 'event', 'item': item})[0], 200)
        save(title='가상 기념일', start=friday, category='공휴일')
        save(title='1학년 가상 휴업', start=MON, category='휴업일', note="대상: 1학년")
        self.assertEqual(self.week()['off'], {friday: '가상 기념일'})        # only some grades: still a school day

    def test_clash_is_refused_on_the_practice_timetable(self):
        c = self.teacher('T004')
        # 김가람 teaches 1-3 in period 1 on Monday, so swapping 1-1 period 1 with 김가람's period 3 would clash.
        status, out = self.add_swap(c, MON, 1, '1-1', 'T004', {'date': MON, 'period': 3, 'teacher': 'T001'})
        self.assertEqual(status, 400, out)
        self.assertIn('함께', out['error'])

    def test_swap_request_acceptance_approval_and_form(self):
        c = self.teacher('T004')
        p = self.first_partner(c)
        status, out = self.add_swap(c, MON, 1, '1-1', 'T004', p)
        self.assertEqual(status, 200, out)
        bid = out['bundle']['id']
        self.assertEqual(out['bundle']['status'], 'draft')
        self.assertEqual(len(out['bundle']['rows']), 2)
        status, out = c.post('/api/swaps/send', {'bundleId': bid, 'reason': '출장(가상)'})
        self.assertEqual(status, 200, out)
        self.assertEqual(out['bundle']['status'], 'asked')
        self.assertEqual(self.week()['changes'], [], 'nothing changes before approval')

        partner = self.teacher(p['teacherId'])
        status, me = partner.get('/api/swaps/me')
        self.assertEqual(status, 200, me)
        self.assertEqual(me['waiting'], 1)
        item = me['inbox'][0]['items'][0]['id']
        # Someone not in the swap cannot answer it.
        stranger = self.teacher('T017') if p['teacherId'] != 'T017' else self.teacher('T016')
        self.assertEqual(stranger.post('/api/swaps/answer', {'bundleId': bid, 'itemId': item, 'answer': 'yes'})[0], 403)
        status, out = partner.post('/api/swaps/answer', {'bundleId': bid, 'itemId': item, 'answer': 'yes'})
        self.assertEqual(status, 200, out)
        self.assertEqual(out['bundle']['status'], 'agreed')

        # Teachers cannot approve; the administrator approves several at once with one result each.
        self.assertEqual(c.post('/api/swaps/approve', {'bundleIds': [bid]})[0], 403)
        a = self.admin()
        news = lambda who: [n for n in who.get('/api/reminders/me')[1]['alerts'] if n.get('news')]
        for who in (c, partner, stranger):                      # left over from the other tests of this class
            who.post('/api/reminders/ack', {'keys': [n['key'] for n in news(who)]})
        status, out = a.post('/api/swaps/approve', {'bundleIds': [bid, 999]})
        self.assertEqual(status, 200, out)
        self.assertEqual([r['ok'] for r in out['results']], [True, False])
        changes = self.week()['changes']
        self.assertEqual(len(changes), 2)
        self.assertTrue(any(ch['date'] == MON and ch['period'] == 1 and ch['afterId'] == p['teacherId'] for ch in changes))
        self.assertEqual(self.week(NEXT_MON)['changes'], [], 'a one-off swap does not repeat')
        # Both teachers are told, on the web and in the tray; nobody else is. Reading it once is enough.
        [mine] = news(c)
        self.assertEqual(mine['title'], '시간표가 바뀌었습니다')
        self.assertIn('1교시 1-1', mine['note'])
        self.assertIn('선생님이 대신합니다', mine['note'])
        self.assertIn('새로 맡은 수업입니다', mine['note'])
        self.assertEqual(len(news(partner)), 1)
        self.assertEqual(news(stranger), [])
        me = c.get('/api/reminders/me')[1]
        self.assertEqual(me['count'], len([x for x in me['alerts'] if not x['acked']]))
        stranger.post('/api/reminders/ack', {'keys': [mine['key']]})
        self.assertEqual(len(news(c)), 1, 'only the receiver can dismiss it')
        self.assertEqual(c.post('/api/reminders/ack', {'keys': [mine['key']]})[0], 200)
        self.assertEqual(news(c), [])

        status, form = c.get(f'/api/swaps/form.xlsx?id={bid}')
        self.assertEqual(status, 200)
        self.assertTrue(form.startswith(b'PK'))
        z = zipfile.ZipFile(io.BytesIO(form))
        xml = z.read('xl/worksheets/sheet1.xml').decode()
        self.assertIn('<pageSetUpPr fitToPage="1"/>', xml)
        self.assertIn('<pageSetup paperSize="9" orientation="portrait" fitToWidth="1" fitToHeight="0"/>', xml)
        self.assertIn('<mergeCell ref="B7:F7"/>', xml)
        self.assertIn('<c r="F7" t="inlineStr" s="2">', xml, 'the frame of the merged reason is drawn all the way')
        self.assertIn("'신청서'!$10:$10</definedName>", z.read('xl/workbook.xml').decode())
        self.assertIn('<c r="A10" t="inlineStr" s="1"><is><t xml:space="preserve">날짜<', xml)
        self.assertEqual(self.client().get(f'/api/swaps/form.xlsx?id={bid}')[0], 401)
        self.assertEqual(c.get(f'/api/swaps/form.hwpx?id={bid}')[0], 404, 'no school form uploaded yet')

        status, out = a.post('/api/swaps/revoke', {'bundleId': bid, 'note': '시험'})
        self.assertEqual(status, 200, out)
        self.assertEqual(self.week()['changes'], [])
        self.assertEqual([n['title'] for n in news(c)], ['수업 교체가 취소되었습니다'])
        self.assertIn('원래대로 수업합니다', news(c)[0]['note'])
        [one] = news(partner)
        self.assertEqual(one['title'], '수업 교체가 취소되었습니다', 'the unread notice of the approval is replaced')
        self.assertEqual(partner.post('/api/reminders/done', {'id': one['id'], 'done': True})[0], 200, 'an older tray sends done')
        self.assertEqual(news(partner), [])

    def test_decline_sends_back_for_fixing(self):
        c = self.teacher('T004')
        p = self.first_partner(c)
        out = self.add_swap(c, MON, 1, '1-1', 'T004', p)[1]
        bid = out['bundle']['id']
        c.post('/api/swaps/send', {'bundleId': bid, 'reason': '연수(가상)'})
        partner = self.teacher(p['teacherId'])
        item = partner.get('/api/swaps/me')[1]['inbox'][0]['items'][0]['id']
        status, out = partner.post('/api/swaps/answer', {'bundleId': bid, 'itemId': item, 'answer': 'no', 'comment': '그 시간 안 됩니다'})
        self.assertEqual(out['bundle']['status'], 'fix')
        self.assertEqual(c.post('/api/swaps/send', {'bundleId': bid})[0], 409, 'the declined swap must come out first')
        status, out = c.post('/api/swaps/item/remove', {'bundleId': bid, 'itemId': item})
        self.assertEqual(status, 200, out)
        others = [x for x in self.candidates(c, TUE, 6, '1-1', 'T004', bid)['swaps'] if x['teacherId'] and x['teacherId'] != p['teacherId']]
        self.assertTrue(others)
        q = others[0]
        status, out = c.post('/api/swaps/item/add', {'bundleId': bid, 'item': {'type': 'swap', 'date': TUE, 'period': 6, 'cls': '1-1',
                                                                                'teacher': 'T004', 'date2': q['date'], 'period2': q['period'],
                                                                                'teacher2': q['teacher']}})
        self.assertEqual(status, 200, out)
        status, out = c.post('/api/swaps/send', {'bundleId': bid})
        self.assertEqual(status, 200, out)
        self.assertEqual(out['bundle']['status'], 'asked')
        self.assertEqual([x['parties'][0]['id'] for x in out['bundle']['items']], [q['teacherId']])

    def test_past_dates_and_teachers_outside_the_swap(self):
        c = self.teacher('T004')
        status, out = c.post('/api/swaps/item/add', {'item': {'type': 'cover', 'date': '2027-03-05', 'period': 1, 'cls': '1-1',
                                                              'teacher': 'T004', 'cover': 'T005'}})
        self.assertEqual(status, 400, out)
        # 김가람's lesson does not involve 최라온, so 최라온 cannot ask for it.
        status, out = c.post('/api/swaps/item/add', {'item': {'type': 'cover', 'date': MON, 'period': 3, 'cls': '1-1',
                                                              'teacher': 'T001', 'cover': 'T005'}})
        self.assertEqual(status, 403, out)
        self.assertEqual(self.client().get('/api/swaps/me')[0], 401)

    def test_weekly_repeat_and_automatic_approval_setting(self):
        a = self.admin()
        self.assertEqual(a.post('/api/swaps/settings', {'settings': {'approval': 'agreed'}})[0], 200)
        c = self.teacher('T004')
        cover = next(x for x in self.candidates(c, MON, 1, '1-1', 'T004')['covers'] if x['key'].startswith('T') and x['lessons'] == 0)
        status, out = c.post('/api/swaps/item/add', {'item': {'type': 'cover', 'date': MON, 'period': 1, 'cls': '1-1', 'teacher': 'T004',
                                                              'cover': cover['key'], 'until': NEXT_MON}})
        self.assertEqual(status, 200, out)
        bid = out['bundle']['id']
        self.assertEqual(len(out['bundle']['rows']), 2)
        c.post('/api/swaps/send', {'bundleId': bid, 'reason': '연수(가상)'})
        coverer = self.teacher(cover['key'])
        item = coverer.get('/api/swaps/me')[1]['inbox'][0]['items'][0]['id']
        status, out = coverer.post('/api/swaps/answer', {'bundleId': bid, 'itemId': item, 'answer': 'yes'})
        self.assertEqual(status, 200, out)
        self.assertEqual(out['bundle']['status'], 'approved', 'this school approves once everyone accepts')
        self.assertEqual(len(self.week(MON)['changes']), 1)
        self.assertEqual(len(self.week(NEXT_MON)['changes']), 1)

    def test_approval_checks_again_against_what_was_approved_first(self):
        c = self.teacher('T004')
        covers = [x for x in self.candidates(c, MON, 1, '1-1', 'T004')['covers'] if x['key'].startswith('T')][:2]
        bids = []
        for cover in covers:
            out = c.post('/api/swaps/item/add', {'item': {'type': 'cover', 'date': MON, 'period': 1, 'cls': '1-1', 'teacher': 'T004',
                                                           'cover': cover['key']}})[1]
            bids.append(out['bundle']['id'])
            c.post('/api/swaps/send', {'bundleId': bids[-1], 'reason': '출장(가상)'})
            t = self.teacher(cover['key'])
            item = t.get('/api/swaps/me')[1]['inbox'][0]['items'][0]['id']
            self.assertEqual(t.post('/api/swaps/answer', {'bundleId': bids[-1], 'itemId': item, 'answer': 'yes'})[1]['bundle']['status'], 'agreed')
        status, out = self.admin().post('/api/swaps/approve', {'bundleIds': bids})
        self.assertEqual([r['ok'] for r in out['results']], [True, False])
        self.assertIn('최라온', out['results'][1]['error'])
        self.assertEqual(len(self.week()['changes']), 1)

    def test_unapproved_requests_expire_at_the_first_lesson(self):
        c = self.teacher('T004')
        cover = next(x for x in self.candidates(c, MON, 1, '1-1', 'T004')['covers'] if x['key'].startswith('T'))
        bid = c.post('/api/swaps/item/add', {'item': {'type': 'cover', 'date': MON, 'period': 1, 'cls': '1-1', 'teacher': 'T004',
                                                       'cover': cover['key']}})[1]['bundle']['id']
        c.post('/api/swaps/send', {'bundleId': bid, 'reason': '병가(가상)'})
        self.server_mod.swaps.NOW = datetime(2027, 3, 8, 8, 40)
        mine = c.get('/api/swaps/me')[1]['mine']
        self.assertEqual(mine[0]['status'], 'expired')

    def test_requests_can_be_turned_off_but_the_officer_can_still_publish(self):
        a = self.admin()
        a.post('/api/swaps/settings', {'settings': {'requests': 'off'}})
        c = self.teacher('T004')
        status, out = c.post('/api/swaps/item/add', {'item': {'type': 'cover', 'date': MON, 'period': 1, 'cls': '1-1', 'teacher': 'T004',
                                                              'cover': 'T005'}})
        self.assertEqual(status, 403, out)
        self.assertFalse(c.get('/api/swaps/me')[1]['canRequest'])
        status, out = a.post('/api/swaps/item/add', {'direct': True, 'item': {'type': 'cover', 'date': '2027-03-03', 'period': 1,
                                                                               'cls': '1-1', 'teacher': 'T004', 'cover': 'T005'}})
        self.assertEqual(status, 200, out)
        bid = out['bundle']['id']
        status, out = a.post('/api/swaps/publish', {'bundleId': bid, 'reason': '학교 행사(가상)'})
        self.assertEqual(status, 200, out)
        self.assertEqual(out['bundle']['status'], 'approved')
        self.assertEqual(len(self.week('2027-03-01')['changes']), 1)
        self.assertEqual(c.post('/api/swaps/settings', {'settings': {'requests': 'on'}})[0], 403)
        self.assertEqual(a.post('/api/swaps/settings', {'settings': {'approval': 'nobody'}})[0], 400)


def hwpx(section_xml):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr(zipfile.ZipInfo('mimetype'), 'application/hwp+zip')
        z.writestr('Contents/header.xml', '<?xml version="1.0"?><hh:head xmlns:hh="urn:h"/>', zipfile.ZIP_DEFLATED)
        z.writestr('Contents/section0.xml', section_xml, zipfile.ZIP_DEFLATED)
    return buf.getvalue()


SECTION = ('<?xml version="1.0" encoding="UTF-8"?><hs:sec xmlns:hs="urn:s" xmlns:hp="urn:p">'
           '<hp:p><hp:run><hp:t>신청자: {{신청자}}</hp:t></hp:run></hp:p>'
           '<hp:p><hp:run><hp:t>{{날</hp:t></hp:run><hp:run><hp:t>짜1}} {{교시1}}교시 {{전1}} → {{후1}}</hp:t></hp:run></hp:p>'
           '<hp:p><hp:run><hp:t>{{모르는표시}} {{사유}}</hp:t></hp:run></hp:p></hs:sec>')


class Notices(Partners):
    """Who hears of a request, and when: the one asked, then the officer, then the one who asked."""
    def news(self, who, about):
        return [n for n in who.get('/api/reminders/me')[1]['alerts'] if n.get('about') == about]

    def setUp(self):
        super().setUp()
        with self.httpd.store.connect() as db:
            db.execute('DELETE FROM rm_news')
            db.commit()
        self.c = self.teacher('T004')
        self.p = self.first_partner(self.c)
        self.other = self.teacher(self.p['teacherId'])
        self.boss = next(s for s in ('T016', 'T017', 'T018') if s != self.p['teacherId'])
        self.officer = self.teacher(self.boss)

    def ask(self):
        out = self.add_swap(self.c, MON, 1, '1-1', 'T004', self.p)[1]
        self.bid = out['bundle']['id']
        self.item = out['bundle']['items'][0]['id']
        self.assertEqual(self.news(self.other, 'swapask'), [])          # only a draft
        status, out = self.c.post('/api/swaps/send', {'bundleId': self.bid, 'reason': '출장(가상)'})
        self.assertEqual(status, 200, out)

    def answer(self, yes):
        status, out = self.other.post('/api/swaps/answer', {'bundleId': self.bid, 'itemId': self.item, 'answer': yes, 'comment': ''})
        self.assertEqual(status, 200, out)

    def test_each_step_tells_the_next_person_and_takes_back_what_is_settled(self):
        self.officer_is(self.boss)
        self.ask()
        got = self.news(self.other, 'swapask')
        self.assertEqual(len(got), 1)
        self.assertIn('최라온 선생님이 수업 교체를 부탁했습니다', got[0]['title'])
        self.assertIn('출장(가상)', got[0]['note'])
        self.assertEqual((self.news(self.c, 'swapask'), self.news(self.officer, 'swapok')), ([], []))
        self.answer('yes')
        self.assertEqual((self.news(self.other, 'swapask'), len(self.news(self.officer, 'swapok'))), ([], 1))
        self.assertEqual(self.admin().post('/api/swaps/approve', {'bundleIds': [self.bid]})[1]['results'][0]['ok'], True)
        self.assertEqual(self.news(self.officer, 'swapok'), [])
        self.assertEqual(len(self.news(self.c, 'swap')), 1)              # 시간표가 바뀌었습니다, as before

    def test_a_refusal_goes_back_and_cancelling_leaves_nothing(self):
        self.ask()
        self.answer('no')
        self.assertIn('거절', self.news(self.c, 'swapback')[0]['title'])
        self.assertEqual(self.c.post('/api/swaps/cancel', {'bundleId': self.bid})[0], 200)
        self.assertEqual(self.news(self.c, 'swapback'), [])
        self.ask()
        self.assertEqual(self.c.post('/api/swaps/cancel', {'bundleId': self.bid})[0], 200)
        self.assertEqual(self.news(self.other, 'swapask'), [])

    def test_a_rejected_or_expired_request_is_told_to_its_owner(self):
        self.ask()
        self.assertEqual(self.admin().post('/api/swaps/reject', {'bundleId': self.bid, 'note': '행사와 겹침'})[0], 200)
        got = self.news(self.c, 'swapback')
        self.assertIn('반려', got[0]['title'])
        self.assertIn('행사와 겹침', got[0]['note'])
        self.assertEqual(self.news(self.other, 'swapask'), [])
        self.ask()
        self.server_mod.swaps.NOW = datetime(2027, 3, 8, 8, 41)
        self.week()
        self.assertEqual([n['title'] for n in self.news(self.c, 'swapback')][0], '교체 요청이 승인 전에 끝났습니다')
        self.assertEqual(self.news(self.other, 'swapask'), [])


class Orbit(Partners):
    """업무데스크 오르빗 asks and answers over /api/agent/swaps/* as the teacher who connected it."""
    def agent(self, sid):
        code = self.teacher(sid).post('/api/reminders/code', {})[1]['code']
        self.httpd.store.attempts = {}
        token = self.call('POST', 'connect', {'code': code, 'name': 'PC'})[1]['token']
        return lambda method, route, body=None: self.call(method, 'swaps/' + route, body, token)

    def call(self, method, route, body=None, token=''):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
        try:
            conn.request(method, '/api/agent/' + route, json.dumps(body) if body is not None else None,
                         {'Content-Type': 'application/json', 'Origin': f'http://127.0.0.1:{self.port}', **({'Authorization': 'Bearer ' + token} if token else {})})
            r = conn.getresponse()
            return r.status, json.loads(r.read())
        finally:
            conn.close()

    def test_asking_and_answering(self):
        me = self.agent('T004')
        status, out = me('GET', f'candidates?date={MON}&period=1&cls=1-1&teacher=T004')
        self.assertEqual(status, 200, out)
        p = next(x for x in out['swaps'] if x['teacherId'] and x['sameDay'])
        item = {'type': 'swap', 'date': MON, 'period': 1, 'cls': '1-1', 'teacher': 'T004', 'date2': p['date'], 'period2': p['period'], 'teacher2': p['teacher']}
        status, out = me('POST', 'item/add', {'item': item})
        self.assertEqual(status, 200, out)
        bid = out['bundle']['id']
        status, out = me('POST', 'send', {'bundleId': bid, 'reason': '출장(가상)'})
        self.assertEqual((status, out['bundle']['status']), (200, 'asked'))
        self.assertEqual(self.teacher('T004').get('/api/swaps/me')[1]['mine'][0]['id'], bid)      # one list, wherever it was sent from
        them = self.agent(p['teacherId'])
        status, out = them('GET', 'me')
        self.assertEqual((status, out['waiting'], out['canManage']), (200, 1, False))
        self.assertEqual(them('POST', 'cancel', {'bundleId': bid})[0], 404)            # not theirs
        status, out = them('POST', 'answer', {'bundleId': bid, 'itemId': out['inbox'][0]['items'][0]['id'], 'answer': 'yes', 'comment': ''})
        self.assertEqual((status, out['bundle']['status']), (200, 'agreed'))
        self.assertEqual(self.week()['changes'], [])                                   # the officer still approves
        self.assertEqual(me('POST', 'cancel', {'bundleId': bid})[1]['bundle']['status'], 'cancelled')

    def test_a_connected_computer_never_gets_the_officers_rights(self):
        self.officer_is('T004')
        self.assertTrue(self.teacher('T004').get('/api/swaps/me')[1]['canManage'])
        me = self.agent('T004')
        self.assertFalse(me('GET', 'me')[1]['canManage'])
        for route in ('manage', 'week', 'bundle?id=1', 'form.xlsx?id=1', '../reminders/me', 'settings'):
            self.assertEqual(me('GET', route)[0], 404, route)
        for route in ('approve', 'reject', 'revoke', 'publish', 'settings', 'template'):
            self.assertEqual(me('POST', route, {'bundleIds': [1], 'bundleId': 1})[0], 404, route)
        other = {'type': 'cover', 'date': MON, 'period': 1, 'cls': '1-1', 'teacher': 'T004', 'cover': 'T017'}
        self.assertEqual(me('POST', 'item/add', {'direct': True, 'item': other})[0], 403)

    def test_without_a_token_or_the_timetable_there_is_nothing(self):
        self.assertEqual(self.call('GET', 'swaps/me')[0], 401)
        self.assertEqual(self.call('POST', 'swaps/answer', {}, 'x' * 43)[0], 401)
        me, a = self.agent('T004'), self.admin()
        old = a.get('/api/features')[1]['features']
        self.assertEqual(a.post('/api/features', {'features': {**old, 'timetable': 'off'}})[0], 200)
        try:
            self.assertEqual(me('GET', 'me')[0], 404)
        finally:
            self.assertEqual(a.post('/api/features', {'features': old})[0], 200)


class Forms(SwapBase):
    def test_school_hwpx_form_is_filled_and_stays_well_formed(self):
        a = self.admin()
        bad = a.post('/api/swaps/template', {'fileName': '양식.hwp', 'file': base64.b64encode(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1' + b'0' * 100).decode()})
        self.assertEqual(bad[0], 400)
        self.assertIn('HWPX', bad[1]['error'])
        status, out = a.post('/api/swaps/template', {'fileName': '교체 신청서.hwpx', 'file': base64.b64encode(hwpx(SECTION)).decode()})
        self.assertEqual(status, 200, out)
        self.assertEqual(out['template']['tokens'], ['신청자', '날짜1', '교시1', '전1', '후1', '사유'])

        c = self.teacher('T004')
        cover = next(x for x in self.candidates(c, MON, 1, '1-1', 'T004')['covers'] if x['key'].startswith('T'))
        bid = c.post('/api/swaps/item/add', {'item': {'type': 'cover', 'date': MON, 'period': 1, 'cls': '1-1', 'teacher': 'T004',
                                                       'cover': cover['key']}})[1]['bundle']['id']
        c.post('/api/swaps/send', {'bundleId': bid, 'reason': '출장 <가상> & 연수'})
        status, blob = c.get(f'/api/swaps/form.hwpx?id={bid}')
        self.assertEqual(status, 200)
        z = zipfile.ZipFile(io.BytesIO(blob))
        self.assertEqual(z.infolist()[0].filename, 'mimetype')
        self.assertEqual(z.infolist()[0].compress_type, zipfile.ZIP_STORED)
        xml = z.read('Contents/section0.xml').decode()
        minidom.parseString(xml)
        text = ''.join(n.data for n in minidom.parseString(xml).getElementsByTagName('hp:t')[0].childNodes)
        self.assertIn('최라온', text)
        self.assertIn('3월 8일(월)', xml)
        self.assertIn(f'영어 {cover["name"]}', xml)
        self.assertIn('출장 &lt;가상&gt; &amp; 연수', xml)
        self.assertIn('{{모르는표시}}', xml, 'unknown marks are left as they are')
        self.assertEqual(a.post('/api/swaps/template', {'remove': True})[0], 200)

    def test_manage_view_and_bundle_view(self):
        a = self.admin()
        status, out = a.get('/api/swaps/manage')
        self.assertEqual(status, 200, out)
        self.assertEqual(out['stale'], [])
        self.assertIn('신청자', out['tokens'])
        c = self.teacher('T004')
        self.assertEqual(c.get('/api/swaps/manage')[0], 403)
        status, me = c.get('/api/swaps/me')
        self.assertTrue(me['canRequest'])
        self.assertFalse(me['canManage'])
        bid = c.post('/api/swaps/item/add', {'item': {'type': 'cover', 'date': MON, 'period': 1, 'cls': '1-1', 'teacher': 'T004',
                                                       'cover': 'T005'}})[1]['bundle']['id']
        self.assertEqual(c.get(f'/api/swaps/bundle?id={bid}')[0], 200)
        self.assertEqual(self.teacher('T017').get(f'/api/swaps/bundle?id={bid}')[0], 404, 'a draft is only the owner\'s')
        self.assertEqual(a.get(f'/api/swaps/bundle?id={bid}')[0], 200)


class Screens(SwapBase):
    def test_swaps_js_is_served_loaded_after_timetable_and_packaged(self):
        status, body = self.client().get('/swaps.js')
        self.assertEqual(status, 200)
        self.assertIn(b'CampusSwaps', body)
        repo = Path(__file__).resolve().parent.parent
        html = (repo / 'app/web/index.html').read_text(encoding='utf-8')
        self.assertGreater(html.index('swaps.js'), html.index('timetable.js'))
        self.assertIn("'swaps.js'", (repo / 'build/build.ps1').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
