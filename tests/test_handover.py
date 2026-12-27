"""인수인계 장 and 다음 업무분장: who sees a sheet, the yearly notices, work that is cut up or joined, comparing two tables.

Only the fictional sample school, with the clock pinned.
"""
import base64
import io
import json
import sqlite3
import time
import unittest
import zipfile
from datetime import date, datetime

from test_swaps import SwapBase

BODY = {'about': '기기를 관리합니다.', 'left': [{'what': '공유기 교체', 'until': '2월 말', 'state': '견적 받음'}], 'year': [{'when': '3월', 'what': '수량 확인', 'tip': ''}, {'when': '9월', 'what': '수요 조사', 'tip': '공문이 옴'}],
        'where': [{'place': '공유 폴더', 'path': '연구정보부'}], 'who': [], 'tips': '천천히 하세요.'}


class Handover(SwapBase):
    def setUp(self):
        super().setUp()
        for t in ('ho_sheets', 'rm_news'):
            self.sql(f'DELETE FROM {t}')
        self.sql("DELETE FROM settings WHERE key='dutyNext'")
        self.at(date(2027, 12, 1))
        self.days(ask='2027-12-15', close='2028-01-31', give='2028-02-20')
        self.a = self.admin()
        self.duties = {d['title']: d for d in self.a.get('/api/staff/data')[1]['duties']}
        self.first = getattr(type(self), 'first', None) or dict(self.duties)
        type(self).first = self.first

    def tearDown(self):
        self.at(date(2027, 12, 1))
        self.sql("DELETE FROM staff_records WHERE kind='duty'")                  # the table as it was
        for d in self.first.values():
            self.sql("INSERT INTO staff_records VALUES('duty',?,?,NULL,'2027-01-01','시험')", d['id'], json.dumps({k: v for k, v in d.items() if k != 'id'}, ensure_ascii=False))
        self.server_mod.staff.TODAY = None

    def at(self, day, hour=9):
        self.server_mod.staff.TODAY = day
        self.server_mod.reminders.NOW = datetime(day.year, day.month, day.day, hour)

    def sql(self, text, *args):
        db = sqlite3.connect(self.db_path, timeout=10)
        rows = db.execute(text, args).fetchall()
        db.commit()
        db.close()
        return rows

    def days(self, **s):
        self.sql("INSERT OR REPLACE INTO settings VALUES('handover',?)", json.dumps({'on': True, 'sent': [], **s}))

    def kept(self):
        return json.loads(self.sql("SELECT value FROM settings WHERE key='handover'")[0][0])

    def ok(self, answer):
        self.assertEqual(answer[0], 200, answer[1])
        return answer[1]

    def do(self, c, action, **data):
        return c.post('/api/handover/' + action, data)

    def sheets(self, c):
        return {x['title']: x for x in self.ok(c.get('/api/handover/list'))['sheets']}

    def news(self, sid, tag='%'):
        return self.sql('SELECT title, note FROM rm_news WHERE staff_id=? AND (tag LIKE ? OR tag LIKE ?) AND acked=0', sid, f'ho{tag}:%', f'handover:{tag}')

    def give_duty(self, title, sid):
        d = self.duties[title]
        self.ok(self.a.post('/api/staff/admin/save', {'kind': 'duty', 'item': {**d, 'staffId': sid}}))

    def written(self, title='정보화 기기·네트워크', sid='T005', name=None, **body):
        c = self.teacher(sid)
        x = self.ok(self.do(c, 'add', duty=self.duties[title]['id'], **({'title': name} if name else {})))['sheet']
        return c, self.ok(self.do(c, 'save', id=x['id'], rev=x['rev'], body={**BODY, **body}, done=True))['sheet']

    # ------------------------------------------------------------ one sheet, from hand to hand
    def test_who_sees_a_sheet_and_taking_it_over(self):
        c, x = self.written()
        b, other = self.teacher('T006'), self.teacher('T007')
        path = '/api/handover/sheet?id=' + x['id']
        self.assertEqual([y['when'] for y in x['body']['year']], ['3월', '9월'])
        self.assertEqual([k.get(path)[0] for k in (c, self.a, b, other, self.client())], [200, 200, 404, 404, 401])
        self.assertEqual(self.do(b, 'save', id=x['id'], rev=x['rev'], body=BODY)[0], 404)
        self.assertEqual(self.do(self.a, 'save', id=x['id'], rev=x['rev'], body=BODY)[0], 403)      # the administrator reads
        self.give_duty('정보화 기기·네트워크', 'T006')
        self.assertEqual(self.ok(b.get(path))['role'], 'next')
        self.assertEqual(self.do(b, 'save', id=x['id'], rev=x['rev'], body=BODY)[0], 403)
        x = self.ok(self.do(c, 'save', id=x['id'], rev=x['rev'], body={**BODY, 'tips': '하나 더'}))['sheet']      # the writer still may
        self.assertEqual(self.do(c, 'save', id=x['id'], rev=x['rev'] - 1, body=BODY)[0], 409)
        self.assertEqual(self.do(c, 'take', id=x['id'])[0], 409)
        x = self.ok(self.do(b, 'take', id=x['id']))['sheet']
        self.assertEqual((x['role'], x['body']['tips'], x['writer']), ('own', '하나 더', '정마루'))
        self.assertIn('강바다', self.news('T005')[0][1])
        self.assertEqual(self.ok(c.get(path))['role'], 'past')
        self.assertEqual(self.do(c, 'save', id=x['id'], rev=x['rev'], body=BODY)[0], 403)
        # on to a third teacher before anybody changed a word: the one in the middle keeps it until then
        self.give_duty('정보화 기기·네트워크', 'T007')
        self.assertEqual([self.ok(k.get(path))['role'] for k in (c, b, other)], ['past', 'own', 'next'])
        self.ok(self.do(b, 'save', id=x['id'], rev=x['rev'], body=BODY))
        self.assertEqual(c.get(path)[0], 404)                       # now it is the words of the second

    def test_what_may_be_written(self):
        c, x = self.written()
        def save(**body):
            return self.do(c, 'save', id=x['id'], rev=self.sql('SELECT rev FROM ho_sheets WHERE id=?', x['id'])[0][0], body={**BODY, **body})
        for bad in ({'tips': '010203-3123456'}, {'tips': 'x' * 3001}, {'left': [{'what': 'x'}] * 41}, {'year': [{'when': '13월', 'what': 'x'}]}, {'who': 'x'}, {'left': [{'what': 5}]}, {'more': 1}):
            self.assertEqual(save(**bad)[0], 400, bad)
        self.assertTrue(self.ok(save(tips='급하면 010-0000-0000'))['phone'])
        self.assertFalse(self.ok(save(tips='내선 201, 접수 2027-0301-12'))['phone'])
        self.assertEqual(self.ok(save(left=[{'what': ' ', 'until': '', 'state': ''}], year=[{'when': '수시', 'what': '', 'tip': ''}]))['sheet']['body']['left'], [])
        self.assertEqual(self.do(c, 'save', id=x['id'], rev=99, body=BODY)[0], 409)
        self.assertEqual(self.do(c, 'add', duty=self.duties['예산·회계']['id'])[0], 403)
        self.assertEqual(self.client().post('/api/handover/save', {'id': x['id']})[0], 401)
        # what the form offers to start from
        y = self.ok(c.get('/api/handover/sheet?id=' + x['id']))
        self.assertEqual([e['title'] for e in y['examples'] if e['fits']], ['정보화 기기'])
        self.assertTrue(all(r['when'] in y['when'] for e in y['examples'] for r in e['rows']))
        status, blob = c.get('/api/handover/export.xlsx?id=' + x['id'])
        self.assertEqual(status, 200)

    # ------------------------------------------------------------ the year
    def test_the_year_from_december_to_february(self):
        _, x = self.written(sid='T005')                            # done early: not asked again
        self.at(date(2027, 12, 15), 7)
        self.a.get('/api/handover/list')
        self.assertEqual(self.news('T001'), [])                    # not before eight
        self.at(date(2027, 12, 17))                                # the server was off on the day itself
        self.a.get('/api/handover/list')
        self.assertEqual(len(self.news('T001', 'ask')), 1)
        self.assertIn('1월 31일(월)까지', self.news('T001', 'ask')[0][1])
        self.assertEqual(self.news('T005'), [])
        self.assertEqual(len(self.sheets(self.a)), sum(bool(d['staffId']) for d in self.duties.values()))
        self.sql('DELETE FROM rm_news')
        self.a.get('/api/handover/list')
        self.assertEqual(self.sql('SELECT * FROM rm_news'), [])    # once a year
        c = self.teacher('T001')
        mine = self.sheets(c)['교육과정 편성·운영']
        self.assertEqual((mine['status'], mine['role']), ('asked', 'own'))
        self.ok(self.do(c, 'save', id=mine['id'], rev=mine['rev'], body=BODY, done=True))
        self.at(date(2028, 1, 28))
        self.a.get('/api/handover/list')
        self.assertEqual((self.news('T001'), len(self.news('T002', 'ask'))), ([], 1))
        # changing the table tells nobody
        self.sql('DELETE FROM rm_news')
        self.give_duty('교육과정 편성·운영', 'T007')
        self.give_duty('학적·성적 관리', 'T008')
        self.assertEqual(self.sql('SELECT * FROM rm_news'), [])
        self.at(date(2028, 2, 20))
        listed = self.ok(self.a.get('/api/handover/list'))
        self.assertIn('김가람', self.news('T007', 'give')[0][1])
        self.assertIn('아직 적지 않음', self.news('T008', 'give')[0][1])
        self.assertIn('조새봄', self.news('T001', 'next')[0][1])
        self.assertEqual(self.news('T003'), [])
        self.assertEqual((listed['days']['ask'], listed['days']['asked'], listed['untold']), ('2028-12-15', False, 0))
        b = self.teacher('T007')
        self.assertTrue(self.sheets(b)['교육과정 편성·운영']['told'])
        self.ok(self.do(b, 'take', id=mine['id']))
        self.assertEqual(self.news('T007', 'give'), [])            # nothing left to open
        # a year on: what was open then is gone, the rest is there to be corrected
        self.at(date(2028, 12, 15))
        again = self.sheets(b)['교육과정 편성·운영']
        self.assertEqual((again['status'], again['role'], again['writer']), ('asked', 'own', '조새봄'))
        body = self.ok(b.get('/api/handover/sheet?id=' + again['id']))['body']
        self.assertEqual((body['left'], len(body['year'])), ([], 2))

    def switched_on(self, day):
        """A server that is switched on for the first time on that day."""
        self.at(day)
        self.sql("DELETE FROM settings WHERE key='handover'")
        db = sqlite3.connect(self.db_path, timeout=10)
        self.server_mod.handover.initialize(db)
        db.commit()
        db.close()
        return self.ok(self.a.get('/api/handover/list'))['days']

    def test_a_school_that_starts_in_the_winter_is_asked_for_days(self):
        for day in (date(2027, 12, 15), date(2027, 3, 1), date(2027, 10, 4)):
            self.assertIsNone(self.switched_on(day)['offer'], day)
        self.sql('DELETE FROM rm_news')                                 # the first of them was the day itself
        for day in [date(2027, 12, 16), date(2027, 12, 31), date(2028, 1, 14), date(2028, 2, 14), date(2028, 2, 29)]:
            d = self.switched_on(day)
            self.assertEqual(d['ask'], '2028-12-15')
            self.assertLess(date.fromisoformat(d['offer']['ask']).weekday(), 5)
            self.ok(self.do(self.a, 'days', on=True, **d['offer']))      # what is offered is always accepted
        d = self.switched_on(date(2028, 1, 14))                                # a Friday
        self.assertEqual(d['offer'], {'ask': '2028-01-17', 'close': '2028-01-31', 'give': '2028-02-20'})
        self.at(date(2028, 1, 20))
        self.a.get('/api/handover/list')
        self.assertEqual(self.sql('SELECT * FROM rm_news'), [])          # nobody is told before the administrator agrees
        d = self.ok(self.do(self.a, 'days', on=True, ask='2028-01-21', close='2028-02-04', give='2028-02-18'))['list']['days']
        self.assertEqual((d['offer'], d['once']), (None, True))
        self.at(date(2028, 1, 21))
        self.a.get('/api/handover/list')
        self.assertTrue(self.news('T001', 'ask'))
        self.ok(self.do(self.a, 'days', on=True, ask='2028-01-21', close='2028-02-07', give='2028-02-18'))
        self.at(date(2028, 2, 18))
        d = self.ok(self.a.get('/api/handover/list'))['days']
        self.assertEqual((d['ask'], d['close'], d['give'], d['once'], d['offer'], d['asked']), ('2028-12-15', '2029-01-31', '2029-02-20', False, None, False))

    def test_a_school_may_leave_the_first_winter_out(self):
        d = self.switched_on(date(2028, 1, 14))
        d = self.ok(self.do(self.a, 'days', on=True, ask=d['ask'], close=d['close'], give=d['give']))['list']['days']
        self.assertEqual((d['offer'], d['once'], d['ask']), (None, False, '2028-12-15'))
        self.switched_on(date(2028, 1, 14))                                    # never answered: it is quiet again in spring
        self.at(date(2028, 3, 2))
        self.assertIsNone(self.ok(self.a.get('/api/handover/list'))['days']['offer'])
        self.at(date(2028, 12, 10))
        self.assertIsNone(self.ok(self.a.get('/api/handover/list'))['days']['offer'])

    def test_the_days_are_the_schools_own(self):
        for bad in ({'ask': '2027-11-01', 'close': '2028-01-10', 'give': '2028-02-20'}, {'ask': '2028-01-10', 'close': '2028-01-05', 'give': '2028-02-20'}, {'ask': '2027-12-10', 'close': '2028-01-10', 'give': '2029-01-10'},
                    {'ask': '어제', 'close': '2028-01-10', 'give': '2028-02-20'}, {'ask': '2027-12-10', 'close': '2027-12-10', 'give': '2027-12-10'}):
            self.assertEqual(self.do(self.a, 'days', on=True, **bad)[0], 400, bad)
        good = {'ask': '2027-12-10', 'close': '2028-01-10', 'give': '2028-02-10'}
        self.assertEqual(self.do(self.teacher('T001'), 'days', on=True, **good)[0], 403)
        self.assertNotIn('days', self.ok(self.teacher('T001').get('/api/handover/list')))
        self.ok(self.do(self.a, 'days', on=True, **good))
        self.at(date(2027, 12, 10))
        self.a.get('/api/handover/list')
        self.assertTrue(self.news('T001', 'ask'))
        self.assertEqual(self.do(self.a, 'days', on=True, **{**good, 'ask': '2027-12-20'})[0], 400)      # already sent
        self.ok(self.do(self.a, 'days', on=False))
        self.sql('DELETE FROM rm_news')
        self.at(date(2028, 2, 12))
        out = self.ok(self.a.get('/api/handover/list'))
        self.assertEqual((self.sql('SELECT * FROM rm_news'), out['days']['on'], out['days']['ask']), ([], False, '2028-12-10'))

    def test_one_person_in_the_middle_of_the_year(self):
        self.at(date(2027, 6, 1))
        self.assertEqual(self.do(self.teacher('T001'), 'request', staffId='T005')[0], 403)
        self.assertEqual(self.ok(self.do(self.a, 'request', staffId='T005'))['told'], 1)
        self.assertEqual((len(self.news('T005', 'ask')), self.news('T001')), (1, []))
        self.assertEqual(self.do(self.a, 'request', staffId='T009')[0], 400)
        c, sid = self.teacher('T005'), self.sheets(self.a)['정보화 기기·네트워크']['id']
        self.ok(self.do(c, 'save', id=sid, rev=1, body=BODY, done=True))
        self.assertEqual(self.news('T005'), [])
        part = {'what': 'duty', 'id': self.duties['정보화 기기·네트워크']['id'], 'to': 'T006'}
        self.ok(self.a.post('/api/staff/admin/handover', {'staffId': 'T005', 'parts': [part]}))
        note = self.sql("SELECT note FROM rm_news WHERE staff_id='T006' AND tag='hand:T005'")[0][0]
        self.assertIn('인수인계 장이 있습니다: 정보화 기기·네트워크', note)
        self.assertTrue(self.sheets(self.teacher('T006'))['정보화 기기·네트워크']['told'])

    # ------------------------------------------------------------ work that is cut up or joined
    def test_two_sheets_of_one_duty_go_two_ways(self):
        c, one = self.written(name='선도')
        _, two = self.written(name='배움터지킴이')
        to = self.duties['학교폭력 예방']['id']                                   # T004
        x = self.ok(self.do(c, 'move', id=one['id'], rev=one['rev'], to=to))['sheet']
        self.assertEqual((x['holder'], x['role'], x['dutyTitle']), ('최라온', 'own', '학교폭력 예방'))
        self.assertEqual(set(self.sheets(self.teacher('T004'))), {'선도'})
        self.assertEqual(self.do(self.teacher('T004'), 'move', id=two['id'], rev=two['rev'], to=to)[0], 404)
        self.assertEqual(self.do(self.teacher('T004'), 'move', id=one['id'], rev=x['rev'], to=to)[0], 403)      # not taken yet
        self.ok(self.do(self.a, 'move', id=two['id'], rev=two['rev'], to=self.duties['생활지도 총괄']['id']))
        self.assertEqual(set(self.sheets(self.teacher('T003'))), {'배움터지킴이'})
        self.assertEqual(self.do(c, 'move', id=one['id'], rev=x['rev'], to='nothing')[0], 400)
        self.assertEqual(self.ok(self.do(self.a, 'tell'))['told'], 2)
        self.assertTrue(self.news('T003', 'give') and self.news('T004', 'give'))

    def test_one_sheet_is_cut_in_two(self):
        c, x = self.written()
        self.assertEqual(self.do(c, 'split', id=x['id'], rev=x['rev'], title='수요', rows={'year': [5]})[0], 400)
        self.assertEqual(self.do(c, 'split', id=x['id'], rev=x['rev'], title='수요', rows={})[0], 400)
        y = self.ok(self.do(c, 'split', id=x['id'], rev=x['rev'], title='수요', rows={'year': [1]}, to=self.duties['물품 구매']['id']))['sheet']
        rest = self.ok(c.get('/api/handover/sheet?id=' + x['id']))
        self.assertEqual(([r['when'] for r in y['body']['year']], [r['when'] for r in rest['body']['year']]), (['9월'], ['3월']))
        self.assertEqual((y['holder'], y['body']['tips'], y['body']['left'], len(rest['body']['left'])), ('한여름', '천천히 하세요.', [], 1))

    def test_a_duty_or_a_teacher_that_goes_leaves_the_sheet(self):
        c, x = self.written()
        self.ok(self.a.post('/api/staff/admin/delete', {'kind': 'duty', 'id': self.duties['정보화 기기·네트워크']['id']}))
        seen = self.sheets(self.a)['정보화 기기·네트워크']
        self.assertEqual((seen['duty'], seen['holder']), ('', ''))
        self.ok(self.do(c, 'move', id=x['id'], rev=x['rev'], to=self.duties['예산·회계']['id']))
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        self.server_mod.handover.release(con, 'T005', 'T005#x')
        con.commit()
        con.close()
        self.assertEqual(c.get('/api/handover/sheet?id=' + x['id'])[0], 404)
        self.assertEqual(self.sheets(self.a)['정보화 기기·네트워크']['writer'], '정마루')
        self.ok(self.do(self.teacher('T010'), 'take', id=x['id']))

    # ------------------------------------------------------------ this year's table and the next one
    def table(self, change):
        """This year's file as downloaded, changed by the test: [[업무, 부서, 담당자, 메모, 올해 업무]]."""
        status, _ = self.a.get('/api/handover/next.xlsx')
        self.assertEqual(status, 200)
        people = {p['id']: p for p in self.a.get('/api/staff/data')[1]['staff']}
        rows = [[d['title'], d['team'], people[d['staffId']]['name'] if d['staffId'] else '', d['note'], d['title']] for d in self.duties.values()]
        rows = change(rows)
        blob = self.server_mod.devices.write_xlsx([{'name': '업무분장', 'rows': [['업무', '부서', '담당자', '메모', '올해 업무'], *rows]}])
        return self.do(self.a, 'next-upload', file=base64.b64encode(blob).decode())

    def test_the_downloaded_file_changes_nothing(self):
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        blob = self.server_mod.handover.dutynext.form(con)
        con.close()
        out = self.ok(self.do(self.a, 'next-upload', file=base64.b64encode(blob).decode()))['next']
        self.assertEqual((out['changed'], out['gone'], out['same']), ([], [], len(self.duties)))
        self.assertEqual(self.teacher('T001').get('/api/handover/next')[0], 403)

    def test_only_what_differs_and_the_sheets_go_along(self):
        """올해는 한 사람이 선도와 배움터지킴이를 맡고, 내년에는 선도는 학폭 담당이, 배움터지킴이는 부장이 맡는다."""
        self.ok(self.a.post('/api/staff/admin/save', {'kind': 'duty', 'item': {'title': '선도·배움터지킴이', 'team': '학생안전부', 'staffId': 'T018'}}))
        self.duties = {d['title']: d for d in self.a.get('/api/staff/data')[1]['duties']}
        c, one = self.written('선도·배움터지킴이', 'T018', '선도')
        _, two = self.written('선도·배움터지킴이', 'T018', '배움터지킴이')
        _, mixed = self.written('선도·배움터지킴이', 'T018', '섞인 장')
        keep = self.duties['예산·회계']['id']

        def change(rows):
            rows = [r for r in rows if r[0] not in ('선도·배움터지킴이', '학교폭력 예방', '방과후 학교')]
            for r in rows:
                if r[0] == '예산·회계':
                    r[2] = '한여름'
            return rows + [['학폭·선도', '학생안전부', '최라온', '', '학교폭력 예방; 선도·배움터지킴이'], ['배움터지킴이', '학생안전부', '박다온', '', ''], ['늘봄', '교무기획부', '새로온이', '', '']]
        out = self.ok(self.table(change))['next']
        kinds = {x['title']: x['kind'] for x in out['changed']}
        self.assertEqual(kinds, {'예산·회계': 'who', '학폭·선도': 'join', '배움터지킴이': 'cut', '늘봄': 'new'})
        self.assertEqual([x['title'] for x in out['changed'] if x['guess']], ['배움터지킴이'])
        self.assertEqual([g['title'] for g in out['gone']], ['방과후 학교'])
        self.assertEqual({x['title']: x['unknown'] for x in out['changed']}['늘봄'], '새로온이')
        # the line without 「올해 업무」 was tied by its name, the administrator agrees, and the sheets find their way
        old = next(x['id'] for x in out['old'] if x['title'] == '선도·배움터지킴이')
        key = {r['title']: r['key'] for r in out['rows']}
        out = self.ok(self.do(self.a, 'next-set', key=key['배움터지킴이'], was=[old]))['next']
        self.assertEqual({s['title']: s['to'] for s in out['sheets']}, {'선도': key['학폭·선도'], '배움터지킴이': key['배움터지킴이'], '섞인 장': ''})
        self.assertEqual(self.do(self.a, 'next-set', sheet=mixed['id'], to='n99')[0], 400)
        self.ok(self.do(self.a, 'next-set', sheet=mixed['id'], to=key['배움터지킴이']))
        self.assertEqual({d['title'] for d in self.a.get('/api/staff/data')[1]['duties']}, set(self.duties))      # nothing yet
        self.ok(self.a.post('/api/staff/admin/save', {'kind': 'duty', 'item': {'title': '나중에 더한 업무', 'staffId': 'T001'}}))
        # the day comes
        self.at(date(2028, 2, 20))
        self.a.get('/api/handover/list')
        now = {d['title']: d for d in self.a.get('/api/staff/data')[1]['duties']}
        self.assertEqual((now['예산·회계']['id'], now['예산·회계']['staffId'], now['예산·회계']['year']), (keep, 'T011', '2028'))
        self.assertNotIn('선도·배움터지킴이', now)
        self.assertIn('나중에 더한 업무', now)                 # it was not in the file, so the file says nothing about it
        self.assertEqual((now['늘봄']['staffId'], now['늘봄']['note']), ('', '담당 새로온이'))
        self.assertEqual(set(self.sheets(self.teacher('T004'))), {'선도'})
        self.assertEqual(set(self.sheets(self.teacher('T003'))), {'배움터지킴이', '섞인 장'})
        self.assertIn('오하람', self.news('T004', 'give')[0][1])
        self.assertIn('박다온', self.news('T018', 'next')[0][1])
        self.assertFalse(self.ok(self.a.get('/api/handover/next'))['ready'])

    def test_a_table_made_after_the_day_waits_for_the_administrator(self):
        self.at(date(2028, 2, 25))
        self.days(ask='2028-12-15', close='2029-01-31', give='2029-02-20')
        self.assertEqual(self.ok(self.table(lambda rows: rows[:3]))['next']['auto'], '')
        self.at(date(2029, 2, 20))
        self.a = self.admin()
        self.a.get('/api/handover/list')
        self.assertEqual(len(self.a.get('/api/staff/data')[1]['duties']), len(self.duties))
        self.assertTrue(self.ok(self.a.get('/api/handover/next'))['ready'])

    def test_a_guess_is_marked_and_two_of_one_name_stay_apart(self):
        self.ok(self.a.post('/api/staff/admin/save', {'kind': 'duty', 'item': {'title': '물품 구매', 'staffId': 'T001'}}))
        self.duties = {d['id']: d for d in self.a.get('/api/staff/data')[1]['duties']}

        def change(rows):
            for r in rows:
                r[4] = ''
                if r[0] == '전자칠판·프린터 관리':
                    r[0] = '프린터'
            return rows
        out = self.ok(self.table(change))['next']
        self.assertEqual([(x['title'], x['kind'], x['guess'], x['was'][0]['title']) for x in out['changed']], [('프린터', 'name', True, '전자칠판·프린터 관리')])
        self.assertEqual((out['gone'], out['same']), ([], len(self.duties) - 1))
        for bad in (b'x', self.server_mod.devices.write_xlsx([{'name': 'a', 'rows': [['이름'], ['x']]}])):
            self.assertEqual(self.do(self.a, 'next-upload', file=base64.b64encode(bad).decode())[0], 400)
        self.assertEqual(self.do(self.a, 'next-upload', file='!!')[0], 400)
        self.ok(self.do(self.a, 'next-apply'))
        self.assertEqual({d['id'] for d in self.a.get('/api/staff/data')[1]['duties']}, set(self.duties))
        self.assertEqual(self.do(self.a, 'next-apply')[0], 409)

    def test_the_file_is_a_real_workbook(self):
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        blob = self.server_mod.handover.dutynext.form(con)
        con.close()
        rows = self.server_mod.devices.read_xlsx(blob)
        self.assertEqual(rows[0], ['업무', '부서', '담당자', '메모', '올해 업무'])
        self.assertIn('이나래(교무기획부)', [r[2] for r in rows])          # two teachers of one name
        self.assertIsNone(zipfile.ZipFile(io.BytesIO(blob)).testzip())


if __name__ == '__main__':
    unittest.main()
