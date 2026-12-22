"""명렬 (부서별 · 이름순 · 연령순): order, layout, privacy and access, with fictional people only."""
import base64
import http.client
import io
import json
import re
import unittest
import zipfile
from datetime import date
from urllib.parse import quote, urlencode

from test_staff import Base, INITIAL

KINDS = ('dept', 'name', 'age')
PRIVATE_KEYS = {'birth', 'birthDate', 'age', 'mobile', 'phone', 'address', 'emergency', 'training', 'id'}


def items(roster):
    return [i for p in roster['pages'] for b in p['blocks'] for i in b]


def names(roster):
    out = []
    for i in items(roster):
        if i['type'] == 'dept':
            out += [p['name'] for p in i['rows']]
        elif i['type'] == 'row':
            out.append(i['name'])
    return out


def keys_of(value):
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in keys_of(v)}
    if isinstance(value, list):
        return {k for v in value for k in keys_of(v)}
    return set()


def parts(blob):
    z = zipfile.ZipFile(io.BytesIO(blob))
    return {n: z.read(n).decode('utf-8') for n in z.namelist()}


def sheet(blob):
    return parts(blob)['xl/worksheets/sheet1.xml']


def texts(blob):
    return re.findall(r'<t xml:space="preserve">([^<]*)</t>', sheet(blob))


class RosterBase(Base):
    def setUp(self):
        super().setUp()
        self.boss = self.admin()

    def add(self, sid, name, **fields):
        item = {'id': sid, 'name': name, **fields}
        status, out = self.boss.post('/api/staff/admin/save', {'kind': 'staff', 'item': item})
        self.assertEqual(status, 200, out)

    def view(self, kind, client=None):
        status, out = (client or self.boss).get('/api/roster/view?kind=' + kind)
        self.assertEqual(status, 200, out)
        return out

    def xlsx(self, kind, client=None):
        status, blob = (client or self.boss).get('/api/roster/export.xlsx?kind=' + kind)
        self.assertEqual(status, 200, blob)
        return blob


class Order(RosterBase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        t = cls('run')
        t.httpd.store.attempts = {}
        t.boss = t.admin()
        t.add('P2', '교감샘플', position='교감', subject='', birthDate='1970-01-01')
        t.add('P1', '교장샘플', position='교장', birthDate='1968-01-01')
        t.add('P3', '실장샘플', position='행정실장', dept='행정실', birthDate='1980-01-01')
        t.add('N1', '가생일없음', dept='교무기획부', position='교사', subject='음악')
        t.add('D1', '김가람', dept='3학년부', position='교사', subject='미술', birthDate='1999-09-09')   # 동명이인
        t.add('L1', '아주긴이름을가진가상의선생님샘플', dept='이름이아주긴가상의부서명칭', position='교사', birthDate='1990-02-02')
        t.add('F1', '=HYPERLINK("x")', position='교사', birthDate='1995-05-05')
        t.add('X1', '퇴직샘플', active=False, position='교사', birthDate='1960-01-01')

    def test_all_three_list_the_same_active_people(self):
        active = [s for s in self.boss.get('/api/staff/data')[1]['staff'] if s.get('active') is not False]
        want = sorted(s['name'] for s in active)
        for kind in KINDS:
            roster = self.view(kind)
            self.assertEqual(sorted(names(roster)), want, kind)
            self.assertEqual(roster['total'], len(want))
            cells = texts(self.xlsx(kind))
            for name in set(want):
                if not name.startswith('='):
                    self.assertEqual(cells.count(name), want.count(name), (kind, name))
            self.assertNotIn('퇴직샘플', cells)

    def test_no_private_data_in_response_or_file(self):
        contacts = self.boss.get('/api/staff/private?part=contacts')[1]['contacts']
        private = [v for c in contacts.values() for k, v in c.items() if k in ('mobile', 'birthDate', 'emergency') and v]
        self.assertGreater(len(private), 40)
        for kind in KINDS:
            roster = self.view(kind)
            self.assertFalse(keys_of(roster) & PRIVATE_KEYS, kind)
            files = ''.join(parts(self.xlsx(kind)).values())
            body = json.dumps({**roster, 'date': ''}, ensure_ascii=False)     # 'date' is the day of printing
            for value in private:
                self.assertNotIn(value, body)
                self.assertNotIn(value, files)
            self.assertNotIn('생년월일', files)

    def test_pinned_groups_and_numbering(self):
        for kind in ('name', 'age'):
            got = items(self.view(kind))
            self.assertEqual([(i['no'], i['name']) for i in got[:3]],
                             [('교장', '교장샘플'), ('교감', '교감샘플'), ('행정실장', '실장샘플')])
            heads = [i for i in got if i['type'] == 'group' and not i['cont']]
            self.assertEqual([h['label'] for h in heads], ['교원', '행정직'])
            numbers = {}
            current = None
            for i in got[3:]:
                if i['type'] == 'group':
                    current = i['label']
                else:
                    numbers.setdefault(current, []).append(i)
            for h in heads:
                self.assertEqual([r['no'] for r in numbers[h['label']]], [str(n) for n in range(1, h['count'] + 1)])
        by_name = [i['name'] for i in items(self.view('name'))[4:] if i['type'] == 'row']
        teachers = by_name[:next(h['count'] for h in items(self.view('name')) if h['type'] == 'group')]
        self.assertEqual(teachers, sorted(teachers))

    def test_age_is_oldest_first_and_missing_dates_go_last(self):
        contacts = self.boss.get('/api/staff/private?part=contacts')[1]['contacts']
        data = self.boss.get('/api/staff/data')[1]['staff']
        born = {(s['name'], s.get('subject') or s.get('position', '')): contacts[s['id']].get('birthDate') for s in data}
        self.assertEqual(len(born), len(data))      # (이름, 과목) tells the 동명이인 apart
        roster = self.view('age')
        section, by_group = None, {}
        for i in items(roster):
            if i['type'] == 'group':
                section = i['label']
            elif i['type'] == 'row' and section:
                by_group.setdefault(section, []).append((i['name'], i['subject']))
        for group in by_group.values():
            dates = [born[n] or '9999' for n in group]
            self.assertEqual(dates, sorted(dates))
        self.assertEqual(by_group['교원'][-1][0], '가생일없음')
        self.assertEqual(roster['noBirthDate'], 1)
        self.assertNotIn('noBirthDate', self.view('name'))

    def test_subject_falls_back_to_position(self):
        rows = {i['name']: i for i in items(self.view('name')) if i['type'] == 'row'}
        self.assertEqual(rows['교감샘플']['subject'], '교감')
        self.assertEqual(rows['가생일없음']['subject'], '음악')

    def test_formula_like_names_stay_text(self):
        for kind in KINDS:
            xml = sheet(self.xlsx(kind))
            self.assertIn('t="inlineStr" s="6"><is><t xml:space="preserve">=HYPERLINK(&quot;x&quot;)', xml)
            self.assertNotIn('<f>', xml)

    def test_a4_landscape_page_setup(self):
        for kind in KINDS:
            xml = sheet(self.xlsx(kind))
            self.assertIn('<pageSetup paperSize="9" orientation="landscape"/>', xml)
            self.assertNotIn('fitToWidth', xml)

    def test_download_and_age_view_are_logged(self):
        self.view('age')
        self.xlsx('dept')
        log = [(l['action'], l['detail']) for l in self.logs()['access']]
        self.assertIn(('열람', '명렬(연령순)'), log)
        self.assertIn(('내려받기', '명렬 엑셀(부서별)'), log)

    def test_locked_vault_stops_only_the_age_roster(self):
        box = self.httpd.store.staff_vault
        self.httpd.store.staff_vault = None
        try:
            for path in ('view', 'export.xlsx'):
                status, out = self.boss.get(f'/api/roster/{path}?kind=age')
                self.assertEqual(status, 503)
                self.assertIn('연령순', out['error'])
            for kind in ('dept', 'name'):
                self.view(kind)
                self.xlsx(kind)
        finally:
            self.httpd.store.staff_vault = box


class Departments(RosterBase):
    def test_department_and_member_order(self):
        self.add('Z1', '하순번둘', dept='가상부', position='교사', rosterOrder=2)
        self.add('Z2', '가일반', dept='가상부', position='교사')
        self.add('Z3', '나부장', dept='가상부', position='부장')
        self.add('Z4', '파순번하나', dept='가상부', position='교사', rosterOrder=1)
        self.add('Z5', '부서없음샘플', position='교사')
        status, out = self.boss.get('/api/roster/settings')
        self.assertEqual(status, 200)
        new = {**out['settings'], 'deptOrder': ['행정실', '3학년부']}
        self.assertEqual(self.boss.post('/api/roster/settings', {'settings': new})[0], 200)
        blocks = items(self.view('dept'))
        labels = list(dict.fromkeys(i['label'] for i in blocks))
        self.assertEqual(labels[:2], ['행정실', '3학년부'])
        self.assertEqual(labels[2:-1], sorted(labels[2:-1]))
        self.assertEqual(labels[-1], '부서 미지정')
        mine = [p['name'] for i in blocks if i['label'] == '가상부' for p in i['rows']]
        self.assertEqual(mine, ['파순번하나', '하순번둘', '나부장', '가일반'])

    def test_split_department_repeats_its_label_and_pages_break(self):
        for n in range(60):
            self.add(f'B{n:02d}', f'대부서{n:02d}', dept='대규모부', position='교사')
        roster = self.view('dept')
        parts_ = [i for i in items(roster) if i['label'] == '대규모부']
        self.assertGreater(len(parts_), 1)
        self.assertEqual({p['count'] for p in parts_}, {60})
        self.assertEqual(sum(len(p['rows']) for p in parts_), 60)
        self.assertGreater(len(roster['pages']), 1)
        xml = sheet(self.xlsx('dept'))
        self.assertIn(f'manualBreakCount="{len(roster["pages"]) - 1}"', xml)
        self.assertEqual(sum(t == '대규모부(60명)' for t in texts(self.xlsx('dept'))), len(parts_))


class PrincipalsOnTop(RosterBase):
    def test_principal_and_vice_principal_lead_the_department_roster(self):
        self.add('P2', '교감샘플', position='교감')                                  # 부서 없음
        self.add('P1', '교장샘플', position='교장', dept='교무기획부')
        self.add('P4', '수석샘플', position='수석교감', dept='교무기획부')            # 똑같은 직위가 아니면 부서에
        settings = self.boss.get('/api/roster/settings')[1]['settings']
        self.assertEqual(self.boss.post('/api/roster/settings', {'settings': {**settings, 'deptOrder': ['행정실'], 'pinned': []}})[0], 200)
        roster = self.view('dept')
        blocks = items(roster)
        self.assertEqual([(i['label'], i['count'], [p['name'] for p in i['rows']]) for i in blocks[:2]],
                         [('교장', None, ['교장샘플']), ('교감', None, ['교감샘플'])])
        self.assertEqual(blocks[2]['label'], '행정실')
        everyone = names(roster)
        self.assertEqual((everyone.count('교장샘플'), everyone.count('교감샘플')), (1, 1))
        self.assertEqual(len(everyone), roster['total'])
        self.assertNotIn('부서 미지정', [i['label'] for i in blocks])
        mine = [i for i in blocks if i['label'] == '교무기획부']
        self.assertIn('수석샘플', [p['name'] for i in mine for p in i['rows']])
        self.assertEqual(mine[0]['count'], sum(len(i['rows']) for i in mine))
        blob = self.xlsx('dept')
        at = dict(re.findall(r'<c r="([A-C]\d+)"[^>]*><is><t xml:space="preserve">([^<]*)</t>', sheet(blob)))
        self.assertEqual([at['A3'], at['B3'], at['A4'], at['B4']], ['교장', '교장샘플', '교감', '교감샘플'])
        self.assertEqual(texts(blob).count('교장샘플'), 1)


class TwoVicePrincipals(RosterBase):
    def test_two_vice_principals_share_one_label(self):
        self.add('V1', '나교감', position='교감')
        self.add('V2', '가교감', position='교감', dept='행정실')
        first = items(self.view('dept'))[0]
        self.assertEqual((first['label'], [p['name'] for p in first['rows']]), ('교감', ['가교감', '나교감']))


class Layout(RosterBase):
    def test_pagination_keeps_everyone_and_uses_both_sides(self):
        roster = self.server_mod.roster
        for total in list(range(1, 130)) + [599, 600]:
            for split in (0, total // 3):
                secs = [{'type': 'group', 'label': g, 'count': n, 'rows': [{'type': 'row', 'name': f'{g}{i}'} for i in range(n)]}
                        for g, n in (('가', total - split), ('나', split)) if n]
                pages = roster.paginate(secs)
                got = []
                for page in pages:
                    self.assertEqual(len(page['blocks']), 2)
                    for block in page['blocks']:
                        lines = sum(1 for _ in block)
                        self.assertLessEqual(lines, roster.LINES)
                        if block:
                            self.assertNotEqual(block[-1]['type'], 'group')
                        got += [i['name'] for i in block if i['type'] == 'row']
                self.assertEqual(got, [r['name'] for s in secs for r in s['rows']], total)
                if sum(i['type'] == 'row' for b in pages[-1]['blocks'] for i in b) > 1:
                    self.assertTrue(all(pages[-1]['blocks']), (total, split))

    def test_other_sheets_keep_their_page_setup(self):
        xml = sheet(self.server_mod.timetable.write_xlsx([{'name': 's', 'rows': [['a']]}]))
        self.assertIn('<pageSetup orientation="landscape" fitToWidth="1" fitToHeight="0"/></worksheet>', xml)
        self.assertNotIn('pageMargins', xml)


class Access(RosterBase):
    def test_public_and_viewers_are_refused(self):
        client = self.client()
        for kind in KINDS:
            for path in ('view', 'export.xlsx'):
                self.assertEqual(client.get(f'/api/roster/{path}?kind={kind}')[0], 401)
        self.assertEqual(client.get('/api/roster/settings')[0], 401)
        self.assertEqual(client.post('/api/roster/settings', {'settings': {}})[0], 401)

    def test_staff_may_view_but_not_change_settings(self):
        self.set_initial()
        me, status, out = self.staff_login('T002', INITIAL, 'teacher-password-1')
        self.assertEqual(status, 200, out)
        for kind in KINDS:
            self.view(kind, me)
            self.xlsx(kind, me)
        self.assertNotIn('noBirthDate', self.view('age', me))
        self.assertEqual(me.get('/api/roster/settings')[0], 401)
        self.assertEqual(me.post('/api/roster/settings', {'settings': {}})[0], 401)

    def test_settings_need_csrf_and_valid_values(self):
        good = self.boss.get('/api/roster/settings')[1]['settings']
        self.assertEqual(self.boss.post('/api/roster/settings', {'settings': good}, csrf='wrong')[0], 403)
        group = lambda name, **kw: {'name': name, 'depts': [], 'positions': [], **kw}
        bad = [None, {}, {**good, 'extra': 1}, {**good, 'deptOrder': 'x'}, {**good, 'deptOrder': ['가', '가']},
               {**good, 'pinned': [1]}, {**good, 'pinned': ['가' * 41]}, {**good, 'groups': []},
               {**good, 'fallback': '없는직군'}, {**good, 'groups': [group('교원'), group('교원')]},
               {**good, 'groups': [group('교원', depts=['행정실']), group('행정직', depts=['행정실'])]}]
        for value in bad:
            self.assertEqual(self.boss.post('/api/roster/settings', {'settings': value})[0], 400, value)
        self.assertEqual(self.boss.get('/api/roster/settings')[1]['settings'], good)

    def test_unknown_kind_and_path(self):
        self.assertEqual(self.boss.get('/api/roster/view?kind=' + quote('x'))[0], 400)
        self.assertEqual(self.boss.get('/api/roster/nothing')[0], 404)


class Excel(RosterBase):
    def test_order_number_travels_through_the_staff_excel(self):
        devices = self.server_mod.devices
        upload = devices.write_xlsx([{'name': 's', 'rows': [['교직원코드', '이름', '명렬순서'], ['T001', '김가람', '3']]}])
        status, out = self.boss.post('/api/staff/admin/import', {'file': base64.b64encode(upload).decode(), 'apply': True})
        self.assertEqual(status, 200, out)
        rows = devices.read_xlsx(self.boss.get('/api/staff/admin/export.xlsx')[1])
        self.assertEqual(rows[0][-1], '명렬순서')
        self.assertEqual(next(r for r in rows if r[0] == 'T001')[-1], '3')
        bad = devices.write_xlsx([{'name': 's', 'rows': [['교직원코드', '이름', '명렬순서'], ['T001', '김가람', '-1']]}])
        status, out = self.boss.post('/api/staff/admin/import', {'file': base64.b64encode(bad).decode(), 'apply': True})
        self.assertEqual(status, 400)
        self.assertIn('명렬순서', out['error'])


def boxes(roster):
    return roster['top'] + [b for page in roster['pages'] for row in page['rows'] for b in row]


class Training(RosterBase):
    def sheet_for(self, **query):
        status, blob = self.boss.get('/api/roster/export.xlsx?' + urlencode({'kind': 'train', **query}))
        self.assertEqual(status, 200, blob)
        return blob

    def test_same_people_and_order_as_the_department_roster(self):
        self.add('P1', '교장샘플', position='교장')
        self.assertEqual(self.view('train')['pages'], self.view('dept')['pages'])
        cells = texts(self.sheet_for(name='개인정보 보호', date='2026-03-05'))
        self.assertEqual(cells[:5], ['개인정보 보호 연수', '2026. 03. 05.(목)', '부서', '성명', '서명'])
        self.assertIn('교장샘플', cells)

    def test_heading_is_not_doubled_and_date_may_be_blank(self):
        year = date.today().year
        self.assertEqual(texts(self.sheet_for(name='직무연수'))[:2], ['직무연수', f'{year}.    .    .(   )'])
        self.assertEqual(texts(self.sheet_for())[0], '연수')
        self.assertIn('<pageSetup paperSize="9" orientation="landscape"/>', sheet(self.sheet_for()))
        for bad in ({'date': '2026-02-30'}, {'date': '3월'}, {'name': '가' * 61}):
            self.assertEqual(self.boss.get('/api/roster/export.xlsx?' + urlencode({'kind': 'train', **bad}))[0], 400, bad)

    def test_heading_is_not_stored_and_no_mobile_is_included(self):
        files = ''.join(parts(self.sheet_for(name='비밀제목')).values())
        self.assertNotIn('010-', files)
        self.assertNotIn('010-', json.dumps(self.view('train'), ensure_ascii=False))
        log = self.logs()
        self.assertIn('명렬 엑셀(연수용)', [l['detail'] for l in log['access']])
        self.assertNotIn('비밀제목', json.dumps(log, ensure_ascii=False))


class Contacts(RosterBase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        t = cls('run')
        t.httpd.store.attempts = {}
        t.boss = t.admin()
        t.add('P1', '교장샘플', position='교장', mobile='010-9000-0001', birthDate='1965-05-05', emergency='비상메모샘플')
        t.add('N1', '번호없음', dept='행정실', position='주무관')
        t.add('X1', '퇴직샘플', active=False, mobile='010-9000-0009')

    def test_chart_has_everyone_once_in_department_order(self):
        settings = self.boss.get('/api/roster/settings')[1]['settings']
        self.assertEqual(self.boss.post('/api/roster/settings', {'settings': {**settings, 'deptOrder': ['행정실']}})[0], 200)
        roster = self.view('contacts')
        self.assertEqual([b['label'] for b in roster['top']], ['교장'])     # 교감이 없으면 칸도 없습니다
        got = [p['name'] for b in boxes(roster) for p in b['rows']]
        self.assertEqual(sorted(got), sorted(names(self.view('dept'))))
        self.assertEqual(roster['total'], len(got))
        labels = [b['label'] for b in boxes(roster)][1:]
        self.assertEqual(labels[0], '행정실')
        dept = []                       # 부서별 cuts a department between its two blocks; join the parts
        for i in items(self.view('dept')):
            if dept and dept[-1][0] == i['label']:
                dept[-1][1].extend(p['name'] for p in i['rows'])
            else:
                dept.append((i['label'], [p['name'] for p in i['rows']]))
        self.assertEqual([(b['label'], [p['name'] for p in b['rows']]) for b in boxes(roster)], dept)
        mobiles = {p['name']: p['mobile'] for b in boxes(roster) for p in b['rows']}
        self.assertEqual((mobiles['교장샘플'], mobiles['번호없음']), ('010-9000-0001', ''))

    def test_only_mobile_numbers_are_added(self):
        roster = self.view('contacts')
        self.assertFalse(keys_of(roster) & (PRIVATE_KEYS - {'mobile'}))
        blob = self.xlsx('contacts')
        everything = json.dumps(roster, ensure_ascii=False) + ''.join(parts(blob).values())
        for value in ('1965-05-05', '비상메모샘플', '010-9000-0009', '퇴직샘플', '1975-03-14'):
            self.assertNotIn(value, everything)
        self.assertIn('010-9000-0001', texts(blob))
        xml = sheet(blob)
        self.assertIn('orientation="portrait"', xml)
        self.assertEqual(texts(blob).count('│'), 1)
        for kind in ('dept', 'name', 'age', 'train'):
            other = json.dumps(self.view(kind), ensure_ascii=False) + ''.join(parts(self.xlsx(kind)).values())
            self.assertNotIn('010-', other, kind)

    def test_school_box_omits_empty_fields(self):
        school = {'address': '샘플시 샘플로 1', 'phone': '000-000-0000', 'fax': ''}
        self.assertEqual(self.boss.post('/api/staff/admin/school', {'school': school})[0], 200)
        roster = self.view('contacts')
        self.assertEqual(roster['contact'], [['주소', '샘플시 샘플로 1'], ['전화', '000-000-0000']])
        cells = texts(self.xlsx('contacts'))
        self.assertIn('주소  샘플시 샘플로 1', cells)
        self.assertFalse(any(c.startswith('팩스') for c in cells))

    def test_access_is_limited_logged_and_not_cached(self):
        public = self.client()
        for path in ('view', 'export.xlsx'):
            self.assertEqual(public.get(f'/api/roster/{path}?kind=contacts')[0], 401)
            conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
            conn.request('GET', f'/api/roster/{path}?kind=contacts',
                         headers={'Cookie': '; '.join(f'{k}={v}' for k, v in self.boss.cookies.items())})
            res = conn.getresponse()
            self.assertEqual((res.status, res.getheader('Cache-Control')), (200, 'no-store'))
            res.read()
            conn.close()
        self.set_initial()
        me, status, out = self.staff_login('T002', INITIAL, 'teacher-password-1')
        self.assertEqual(status, 200, out)
        self.view('contacts', me)
        self.xlsx('contacts', me)
        log = [(l['who'], l['action'], l['detail']) for l in self.logs()['access']]
        for entry in (('T002', '열람', '명렬(비상연락망)'), ('T002', '내려받기', '명렬 엑셀(비상연락망)'), ('(비로그인)', '거부', '비상연락망')):
            self.assertIn(entry, log)

    def test_duplicate_kind_query_still_logs_denied_contacts_access(self):
        public = self.client()
        denied = lambda: sum(1 for l in self.logs()['access'] if (l['who'], l['action'], l['detail']) == ('(비로그인)', '거부', '비상연락망'))
        before = denied()
        self.assertEqual(public.get('/api/roster/view?kind=contacts&kind=x')[0], 401)
        self.assertEqual(denied(), before + 1)

    def test_locked_vault(self):
        box = self.httpd.store.staff_vault
        self.httpd.store.staff_vault = None
        try:
            for path in ('view', 'export.xlsx'):
                status, out = self.boss.get(f'/api/roster/{path}?kind=contacts')
                self.assertEqual(status, 503)
                self.assertIn('비상연락망', out['error'])
            self.view('train')
        finally:
            self.httpd.store.staff_vault = box


class LongContacts(RosterBase):
    def test_long_names_and_departments_wrap_in_excel(self):
        name, dept = '가' * 20, '나' * 30
        self.add('L1', name, dept=dept)
        xml = sheet(self.xlsx('contacts'))
        for text, style in ((name, 2), (dept, 1)):
            at = re.search(rf'<row r="(\d+)" ht="(\d+)"[^>]*>(?:(?!</row>).)*?s="{style}"><is><t xml:space="preserve">{text}<', xml)
            self.assertIsNotNone(at, text)
            self.assertGreater(int(at.group(2)), 30)

    def test_label_lines_accounts_for_continued_suffix(self):
        label_lines = self.server_mod.roster.label_lines
        self.assertEqual(label_lines('교무기획부'), 1)
        self.assertEqual(label_lines('a' * 17), 1)
        self.assertEqual(label_lines('가' * 9 + '1'), 2)
        self.assertEqual(label_lines('가' * 10), 2)


class ManyContacts(RosterBase):
    def test_pages_break_without_losing_anyone(self):
        for n in range(230):
            self.add(f'C{n:03d}', f'연락{n:03d}', dept=f'부서{n % 9}' if n < 180 else '큰부서', position='교사')
        roster = self.view('contacts')
        everyone = [p['name'] for b in boxes(roster) for p in b['rows']]
        self.assertEqual(sorted(everyone), sorted(names(self.view('dept'))))
        self.assertGreater(len(roster['pages']), 1)
        big = [b for b in boxes(roster) if b['label'] == '큰부서']
        self.assertEqual([b['cont'] for b in big], [False, True])
        contacts = self.server_mod.roster
        for page in roster['pages']:
            self.assertLessEqual(sum(1 + max(contacts.box_lines(b) for b in row) for row in page['rows']), contacts.CONTACT_LINES)
        blob = self.xlsx('contacts')
        self.assertIn(f'manualBreakCount="{len(roster["pages"]) - 1}"', sheet(blob))
        cells = texts(blob)
        self.assertTrue(all(name in cells for name in everyone))


if __name__ == '__main__':
    unittest.main()
