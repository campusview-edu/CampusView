"""Automatic tests for stage 2 (timetable import, view and export).

Only the fictional sample school and made-up timetables are used. The test workbooks are built here in
the shapes schools export (class blocks, teacher blocks, the weekly sheet, the standard list).
Standard library only:  python -m unittest discover -s tests -v
"""
import base64
import io
import json
import re
import shutil
import sqlite3
import unittest
import zipfile
from datetime import date

from test_staff import REPO, Base, INITIAL, load, stage

tt = load('campus_timetable_for_tests', REPO / 'app/server/timetable.py')
DAYS = ['월', '화', '수', '목', '금']


def stage_with_timetable(tmp):
    stage(tmp)
    shutil.copy(REPO / 'schools/sample/timetable-seed.json', tmp / 'server')


def workbook(*sheets):
    """sheets: (name, rows, merges) -> xlsx bytes"""
    return tt.write_xlsx([{'name': n, 'rows': rows, 'merges': merges} for n, rows, merges in sheets])


def b64(blob):
    return base64.b64encode(blob).decode()


def sheets_of(blob):
    return tt.read_workbook(blob)


class TimetableBase(Base):
    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path
        cls.tmp = Path(tempfile.mkdtemp(prefix='campusview-tt-test-'))
        stage_with_timetable(cls.tmp)
        cls.start()

    @classmethod
    def start(cls):
        """These tests look at the contents as a visitor, so the sample school is opened to everyone (the default is staff only)."""
        super().start()
        cls.server_mod.timetable.TODAY = date(2027, 3, 9)
        with cls.httpd.store.connect() as db:
            wanted = {**cls.server_mod.timetable.settings(db), 'visibility': 'all'}
            db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (cls.server_mod.timetable.KEY, json.dumps(wanted, ensure_ascii=False)))
            db.commit()

    def manage(self, c=None):
        c = c or self.admin()
        status, out = c.get('/api/timetable/manage')
        self.assertEqual(status, 200, out)
        return out

    def upload(self, c, blob, name='시간표.xlsx', source='NEIS 내보내기'):
        return c.post('/api/timetable/import', {'fileName': name, 'file': b64(blob), 'source': source})

    def standard_rows(self):
        status, out = self.client().get('/api/timetable/standard')
        self.assertEqual(status, 200, out)
        return out


# ------------------------------------------------------------------ reading layouts (no server)
class Layouts(unittest.TestCase):
    def class_blocks(self):
        rows = [['', '', '', '', '', ''], ['1학년 1반', '월', '화', '수', '목', '금']]
        for p in range(1, 5):
            rows.append([f'{p}교시', '국어\n김가람', '수학\n이나래', 'A_사문\n조새봄', '', '자율'])
        rows += [[], ['1-2', '월', '화', '수', '목', '금']]
        for p in range(1, 5):
            rows.append([str(p), '영어 최라온', '과학(강바다)', '', '체육\n박다온', '공강'])
        return rows

    def test_class_blocks(self):
        found = tt.parse_sheets([{'name': '학급', 'rows': self.class_blocks()}])
        self.assertEqual(found['layouts'], ['학급 묶음'])
        lessons = [s for s in found['slots'] if s['teacher']]
        self.assertEqual(len(lessons), 4 * 3 + 4 * 3)
        a = [s for s in lessons if s['block']]
        self.assertTrue(all(s['subject'] == '사문' and s['block'] == 'A' and s['kind'] == '블록' for s in a))
        self.assertIn({'day': 0, 'period': 1, 'grade': 1, 'cls': '1-2', 'teacher': '최라온', 'subject': '영어', 'block': '', 'kind': '수업'}, lessons)
        fixed = [s for s in found['slots'] if s['kind'] == '창체']
        self.assertEqual(len(fixed), 4)
        self.assertTrue(all(s['cls'] == '1-1' and not s['teacher'] for s in fixed))

    def test_merged_head_cells_are_filled(self):
        rows = [['1학년 1반', '', '', '', '', ''], ['', '월', '화', '수', '목', '금']]
        rows += [[f'{p}교시', '국어\n김가람', '', '', '', ''] for p in range(1, 4)]
        blob = workbook(('학급', rows, ['A1:A2']))
        found = tt.parse_sheets(sheets_of(blob))
        self.assertEqual(len(found['slots']), 3)

    def test_teacher_blocks_with_hours(self):
        rows = [['김가람(3)', '월', '화', '수', '목', '금']]
        rows += [[f'{p}교시({p + 7:02d}:40)', '103\n국어', '1-2 국어', '', '연수', ''] for p in range(1, 4)]
        rows[1][3] = '창체'
        found = tt.parse_sheets([{'name': '교사', 'rows': rows}])
        self.assertEqual(found['layouts'], ['교사 묶음'])
        self.assertEqual(len(found['slots']), 6)
        self.assertEqual(found['periods']['1'], '08:40')
        self.assertTrue(any('시수는 3시간' in w for w in found['warnings']))
        self.assertTrue(any('반을 알아보지 못한 칸 3개' in w for w in found['warnings']))

    def matrix(self, two_rows=False):
        rows = [['교사'] + [d for d in DAYS for _ in range(4)], [''] + [str(p) for _ in DAYS for p in range(1, 5)]]
        if not two_rows:
            rows.append(['김가람'] + ['103 국어', '', '1-2 국어', ''] * 5)
            rows.append(['조새봄'] + ['', '3-1·3-2 A_사문', '', '창체'] * 5)
        else:
            rows.append(['김가람'] + ['국어', '', 'A', ''] * 5)
            rows.append(['김가람'] + ['1-3', '', '3-1,3-2', ''] * 5)
        rows.append(['[고정] 2학년'] + ['', '', '', '동아리'] * 5)
        return rows

    def test_weekly_sheet(self):
        found = tt.parse_sheets([{'name': '주간', 'rows': self.matrix()}])
        self.assertEqual(found['layouts'], ['주간 시간표'])
        kim = [s for s in found['slots'] if s['teacher'] == '김가람']
        self.assertEqual(len(kim), 10)
        cho = [s for s in found['slots'] if s['teacher'] == '조새봄']
        self.assertEqual({s['cls'] for s in cho}, {'3-1', '3-2'})
        self.assertTrue(all(s['block'] == 'A' and s['subject'] == '사문' for s in cho))
        fixed = [s for s in found['slots'] if s['kind'] in ('창체', '동아리')]
        self.assertEqual(sorted({(s['kind'], s['grade']) for s in fixed}), [('동아리', 2), ('창체', 0)])

    def test_weekly_sheet_two_rows(self):
        found = tt.parse_sheets([{'name': '주간', 'rows': self.matrix(two_rows=True)}])
        kim = [s for s in found['slots'] if s['teacher'] == '김가람']
        self.assertEqual(len(kim), 5 + 10)
        self.assertTrue(all(s['block'] == 'A' for s in kim if s['cls'].startswith('3-')))

    def test_standard_list(self):
        rows = [['교사', '요일', '교시', '반', '과목', '블록', '구분'],
                ['김가람', '월', '1', '1-1', '국어', '', '수업'],
                ['조새봄', '화', '3', '3-1', '사문', 'A', '블록'],
                ['', '금', '6', '1학년', '창체', '', '창체'],
                ['김가람', '수', '2', '1-1', '공강', '', '공강']]
        found = tt.parse_sheets([{'name': '목록', 'rows': rows}])
        self.assertEqual(found['layouts'], ['표준 목록'])
        self.assertEqual(len(found['slots']), 3)

    def test_clashing_sheet_is_skipped(self):
        a = [['교사', '요일', '교시', '반', '과목'], ['김가람', '월', '1', '1-1', '국어'], ['김가람', '월', '2', '1-2', '국어']]
        b = [['교사', '요일', '교시', '반', '과목'], ['윤아라', '월', '1', '1-1', '국어']]
        found = tt.parse_sheets([{'name': '확정', 'rows': a}, {'name': '옛 시간표', 'rows': b}])
        self.assertEqual(found['sheets'], ['확정'])
        self.assertTrue(any('옛 시간표' in w for w in found['warnings']))

    def test_duplicate_sheets_are_merged_once(self):
        a = [['교사', '요일', '교시', '반', '과목'], ['김가람', '월', '1', '1-1', '국어']]
        found = tt.parse_sheets([{'name': '1', 'rows': a}, {'name': '2', 'rows': a}])
        self.assertEqual(len(found['slots']), 1)

    def test_nothing_readable(self):
        with self.assertRaises(ValueError):
            tt.parse_sheets([{'name': 'x', 'rows': [['메모'], ['아무것도 없음']]}])

    def test_bad_files_are_refused(self):
        with self.assertRaises(ValueError):
            tt.read_workbook(b'not a zip file')
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as z:
            z.writestr('xl/workbook.xml', '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><workbook/>')
        with self.assertRaises(ValueError):
            tt.read_workbook(buf.getvalue())


# ------------------------------------------------------------------ the server
class SampleTimetable(TimetableBase):
    def test_sample_is_current_and_same_names_are_told_apart(self):
        status, data = self.client().get('/api/timetable/data')
        self.assertEqual(status, 200)
        self.assertEqual(data['version']['status'], 'current')
        self.assertEqual(data['version']['baseDate'], '2027-03-02')
        slots = data['slots']
        self.assertEqual(len(slots), 318)
        nara = {(s['s'], s['tid']) for s in slots if s['t'] == '이나래'}
        self.assertEqual(nara, {('수학', 'T002'), ('음악', 'T012')})
        self.assertTrue(all(s['tid'] for s in slots if s['t']), 'every sample teacher is in the staff list')
        rooms = {r['id']: r['name'] for r in data['rooms']}
        self.assertTrue(all(rooms[s['r']] == '과학실' for s in slots if s['s'] == '과학'))
        self.assertTrue(all(rooms[s['r']] == '1-1 교실' for s in slots if s['c'] == '1-1' and s['s'] == '국어'))
        self.assertTrue(all(not s['r'] for s in slots if s['k'] == '블록' and s['s'] != '지구과학'), 'a moving class has no room of its own')
        self.assertTrue(all(rooms[s['r']] == '과학실' for s in slots if s['s'] == '지구과학'), 'a subject rule still applies')

    def test_sample_has_no_clashes(self):
        out = self.manage()
        self.assertIsNone(out['draft'])
        self.assertEqual(out['current']['label'], '샘플고 기본 시간표(가상)')

    def test_standard_list_and_not_modified(self):
        out = self.standard_rows()
        self.assertEqual(out['columns'], ['교사', '요일', '교시', '반', '과목', '블록', '구분'])
        self.assertEqual(len(out['rows']), 318)
        status, _ = self.client().get(f'/api/timetable/standard?rev={out["rev"]}')
        self.assertEqual(status, 304)

    def test_export_has_every_sheet(self):
        c = self.client()
        status, body = c.get('/api/timetable/export.xlsx')
        self.assertEqual(status, 200)
        sheets = {s['name']: s['rows'] for s in sheets_of(body)}
        self.assertEqual(list(sheets), ['전체판', '학급별', '교사별', '교실별', '표준 목록'])
        self.assertTrue(sheets['전체판'][0][0].startswith('[CampusView 편집용]'))
        self.assertTrue(all(sheets[n][0][0].startswith('[CampusView 보기용]') for n in ('학급별', '교사별', '교실별', '표준 목록')))
        self.assertIn('교실: 과학실', [r[0] for r in sheets['교실별'] if r])

    def test_export_prints_one_page_wide_with_whole_timetables(self):
        status, body = self.client().get('/api/timetable/export.xlsx')
        self.assertEqual(status, 200)
        z = zipfile.ZipFile(io.BytesIO(body))
        book = z.read('xl/workbook.xml').decode()
        for i, (name, titles) in enumerate((('전체판', 3), ('학급별', 2), ('교사별', 2), ('교실별', 2), ('표준 목록', 2))):
            self.assertIn(f'localSheetId="{i}">\'{name}\'!{"$A:$A," + chr(39) + name + chr(39) + "!" if name == "전체판" else ""}$1:${titles}</definedName>', book)
        rows = {s['name']: s['rows'] for s in sheets_of(body)}
        for i, name in list(enumerate(rows, 1))[1:]:
            xml = z.read(f'xl/worksheets/sheet{i}.xml').decode()
            self.assertIn('<sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>', xml, name)   # without it Excel ignores fitToWidth
            self.assertIn(f'<pageSetup paperSize="9" orientation="portrait" fitToWidth="1" fitToHeight="0"/>', xml)
            breaks = [int(b) for b in re.findall(r'<brk id="(\d+)"', xml)]
            if name in ('학급별', '교사별', '교실별'):
                self.assertTrue(breaks, name)
                for b in breaks:
                    self.assertEqual(rows[name][b][1], '월', 'a new page starts at the heading of a timetable')

    def test_whole_board_prints_whole_days_side_by_side(self):
        body = self.client().get('/api/timetable/export.xlsx')[1]
        xml = zipfile.ZipFile(io.BytesIO(body)).read('xl/worksheets/sheet1.xml').decode()
        rows = sheets_of(body)[0]['rows']
        self.assertNotIn('fitTo', xml)       # Excel ignores the scale and the column breaks when fitting to a page
        scale = int(re.search(r'<pageSetup paperSize="9" scale="(\d+)" pageOrder="overThenDown" orientation="landscape"/>', xml).group(1))
        self.assertGreaterEqual(scale, 75)
        at = [int(c) for c in re.findall(r'<brk id="(\d+)" max="1048575"', xml)]
        self.assertEqual([rows[1][c] for c in at], ['목'])
        self.assertEqual([rows[2][c] for c in at], ['1'], 'a page starts at the first period of a day')
        self.assertEqual(rows[0][0], '[CampusView 편집용]')
        self.assertTrue(all('기준일' in rows[0][c] for c in [1] + at), 'every page says which version it is')

    def test_day_pages(self):
        for counts in ([7] * 5, [8] * 5, [8] * 6, [5] * 5, [4] * 5, [12] * 6):
            groups, scale = tt._day_pages(counts, 12, 7, 5)
            self.assertEqual(sum(groups), len(counts))
            self.assertTrue(75 <= scale <= 100, (counts, groups, scale))
            self.assertLessEqual((12 + 7 * counts[0] * groups[0]) * 5.55 * scale / 100, 786)
        self.assertEqual(tt._day_pages([7] * 5, 12, 7, 5)[0], [3, 2])
        self.assertEqual(tt._day_pages([4] * 5, 12, 7, 5)[0], [5])

    def test_rows_grow_with_their_text(self):
        self.assertEqual(tt._lines('1-1\n국어', 7), 2)
        self.assertEqual(tt._lines('3-1 과학 강바다\n3-2 A_지구과학 서도윤', 16), 3)
        self.assertEqual(tt._row_height([('', 1), ('국어', 2)], [10, 16]), 30)
        self.assertGreater(tt._row_height([('', 1), ('가\n나\n다\n라', 2)], [10, 16]), 4 * 14)


class LateRoster(TimetableBase):
    def test_a_teacher_who_joins_the_roster_later_finds_their_lessons(self):
        a = self.admin()
        rows = [['교사', '요일', '교시', '반', '과목'], ['김가람', '월', '1', '1-1', '국어'], ['고은결', '월', '1', '1-2', '한문'], ['도하나', '월', '2', '1-2', '일본어']]
        draft = self.upload(a, workbook(('목록', rows, [])))[1]['draft']
        self.assertEqual(draft['unknownTeachers'], ['고은결', '도하나'])

        def linked():
            with self.httpd.store.connect() as db:
                return {r['teacher']: r['teacher_id'] for r in db.execute('SELECT teacher, teacher_id FROM tt_slots WHERE version_id=?', (draft['version']['id'],))}

        def join(name, subject):
            status, out = a.post('/api/staff/admin/save', {'kind': 'staff', 'item': {'name': name, 'subject': subject}})
            self.assertEqual(status, 200, out)
            return out['id']
        first = join('고은결', '한문')                      # between the upload and the confirmation
        status, out = a.post('/api/timetable/confirm', {'versionId': draft['version']['id'], 'baseDate': '2027-03-02', 'label': '새 학기'})
        self.assertEqual(status, 200, out)
        self.assertEqual(linked(), {'김가람': 'T001', '고은결': first, '도하나': ''})
        with self.httpd.store.connect() as db:
            self.assertTrue(db.execute("SELECT 1 FROM rm_news WHERE tag='timetable' AND staff_id=?", (first,)).fetchone())
        second = join('도하나', '일본어')                   # after the confirmation
        self.assertEqual(linked(), {'김가람': 'T001', '고은결': first, '도하나': second})
        # someone who left does not hand their lessons to the next person of that name
        self.assertEqual(a.post('/api/staff/admin/delete', {'kind': 'staff', 'id': second})[0], 200)
        join('도하나', '체육')
        self.assertEqual(linked()['도하나'], '')


class ImportFlow(TimetableBase):
    def export(self):
        status, body = self.client().get('/api/timetable/export.xlsx')
        self.assertEqual(status, 200)
        return body

    def edit_sheet(self, blob, change):
        """Change the 전체판 of an exported workbook and keep only that sheet."""
        rows = {s['name']: s['rows'] for s in sheets_of(blob)}['전체판']
        change(rows)
        return workbook(('전체판', rows, []))

    def test_round_trip_and_confirm(self):
        a = self.admin()
        status, out = self.upload(a, self.export(), source='고친 엑셀')
        self.assertEqual(status, 200, out)
        draft = out['draft']
        self.assertEqual(draft['layouts'] if 'layouts' in draft else draft['version']['layouts'], ['주간 시간표'])
        self.assertEqual(draft['slotCount'], 318)
        self.assertEqual(draft['diff']['count'], 0, draft['diff']['changes'][:5])
        self.assertTrue(draft['canConfirm'], draft['blockers'])
        # a real change: 김가람 moves one lesson to a free period
        def move(rows):
            r = next(i for i, row in enumerate(rows) if row and row[0] == '김가람')
            filled = next(i for i in range(1, len(rows[r])) if rows[r][i] and '\n' in rows[r][i])
            free = next(i for i in range(1, len(rows[r])) if not rows[r][i] and rows[2][i] and int(rows[2][i]) <= 6
                        and not any(rows[k][i] and rows[r][filled].split('\n')[0] in rows[k][i] for k in range(3, len(rows))))
            rows[r][free], rows[r][filled] = rows[r][filled], ''
        status, out = self.upload(a, self.edit_sheet(self.export(), move), source='고친 엑셀')
        self.assertEqual(status, 200, out)
        draft = out['draft']
        self.assertTrue(draft['canConfirm'], draft['blockers'])
        self.assertEqual(draft['diff']['count'], 2)
        self.assertEqual(draft['diff']['teachers'][0]['name'], '김가람')
        vid = draft['version']['id']
        status, out = a.post('/api/timetable/confirm', {'versionId': vid, 'baseDate': '2027-03-09', 'label': '3월 2주 시간표'})
        self.assertEqual(status, 200, out)
        db = sqlite3.connect(self.db_path)
        told = db.execute("SELECT staff_id, title, note FROM rm_news WHERE tag='timetable'").fetchall()
        db.close()
        self.assertEqual([(who, title) for who, title, _ in told], [('T001', '내 시간표가 바뀌었습니다')], 'only the teacher whose lessons changed')
        self.assertIn('3월 9일부터', told[0][2])
        data = self.client().get('/api/timetable/data')[1]
        self.assertEqual(data['version']['id'], vid)
        self.assertEqual(len(data['changed']['class']), 2)
        self.assertEqual(len([k for k in data['changed']['teacher'] if k.startswith('T001|')]), 2)
        self.assertEqual(self.standard_rows()['rev'], vid)
        versions = self.manage()['versions']
        self.assertEqual([v['status'] for v in versions[:2]], ['current', 'past'])
        self.assertTrue(any(l['action'] == '확정' for l in self.manage()['log']))

    def test_clash_blocks_confirm(self):
        a = self.admin()
        rows = [['교사', '요일', '교시', '반', '과목'], ['김가람', '월', '1', '1-1', '국어'], ['윤아라', '월', '1', '1-1', '국어'],
                ['조새봄', '화', '2', '1-1', '사회'], ['조새봄', '화', '2', '1-2', '사회']]
        status, out = self.upload(a, workbook(('목록', rows, [])))
        self.assertEqual(status, 200, out)
        self.assertEqual(out['draft']['clashCount'], 2)
        self.assertFalse(out['draft']['canConfirm'])
        status, out = a.post('/api/timetable/confirm', {'versionId': out['draft']['version']['id'], 'baseDate': '2027-03-02'})
        self.assertEqual(status, 409)
        self.assertEqual(self.client().get('/api/timetable/data')[1]['version']['status'], 'current')

    def test_periods_outside_settings_and_fix(self):
        a = self.admin()
        before = self.manage()['settings']
        rows = [['교사', '요일', '교시', '반', '과목'], ['김가람', '수', '7', '1-1', '국어']]
        draft = self.upload(a, workbook(('목록', rows, [])))[1]['draft']
        self.assertEqual(draft['outsideCount'], 1)
        self.assertFalse(draft['canConfirm'])
        self.assertEqual(draft['suggestedPeriods']['1'][2], 7)
        periods = dict(before['periods'])
        periods['1'] = [7, 7, 7, 7, 7, 0]
        status, out = a.post('/api/timetable/settings', {'settings': {'periods': periods}})
        self.assertEqual(status, 200, out)
        self.assertTrue(self.manage()['draft']['canConfirm'])
        a.post('/api/timetable/settings', {'settings': {'periods': before['periods']}})
        a.post('/api/timetable/discard', {'versionId': draft['version']['id']})
        self.assertIsNone(self.manage()['draft'])

    def test_same_name_needs_a_choice(self):
        a = self.admin()
        rows = [['교사', '요일', '교시', '반', '과목'], ['이나래', '월', '1', '1-1', '진로'], ['외부강사', '월', '2', '1-1', '진로'],
                ['이나래', '월', '2', '9-9', '수학']]
        draft = self.upload(a, workbook(('목록', rows, [])))[1]['draft']
        self.assertEqual(sorted(c['id'] for c in draft['ambiguous']['이나래']), ['T002', 'T012'])
        self.assertEqual(draft['unknownTeachers'], ['외부강사'])
        self.assertEqual(draft['missingClasses'], ['9-9'])
        self.assertFalse(draft['canConfirm'])
        status, out = a.post('/api/timetable/names', {'versionId': draft['version']['id'], 'names': {'이나래': 'T012'}})
        self.assertEqual(status, 200, out)
        self.assertTrue(out['draft']['canConfirm'], out['draft']['blockers'])
        status, _ = a.post('/api/timetable/names', {'versionId': draft['version']['id'], 'names': {'이나래': 'X999'}})
        self.assertEqual(status, 400)
        a.post('/api/timetable/discard', {'versionId': draft['version']['id']})

    def test_new_import_replaces_the_draft(self):
        a = self.admin()
        rows = [['교사', '요일', '교시', '반', '과목'], ['김가람', '월', '1', '1-1', '국어']]
        first = self.upload(a, workbook(('목록', rows, [])))[1]['draft']['version']['id']
        second = self.upload(a, workbook(('목록', rows, [])))[1]['draft']['version']['id']
        self.assertNotEqual(first, second)
        status, _ = a.post('/api/timetable/confirm', {'versionId': first, 'baseDate': '2027-03-02'})
        self.assertEqual(status, 404)
        a.post('/api/timetable/discard', {'versionId': second})

    def test_bad_upload(self):
        a = self.admin()
        status, out = a.post('/api/timetable/import', {'fileName': 'x.xls', 'file': b64(b'\xd0\xcf\x11\xe0 old excel'), 'source': 'NEIS 내보내기'})
        self.assertEqual(status, 400)
        self.assertIn('xlsx', out['error'])
        status, _ = a.post('/api/timetable/import', {'fileName': 'x.xlsx', 'file': '!!!', 'source': 'NEIS 내보내기'})
        self.assertEqual(status, 400)
        status, _ = a.post('/api/timetable/import', {'fileName': 'x.xlsx', 'file': b64(b'x'), 'source': '아무거나'})
        self.assertEqual(status, 400)


class Permissions(TimetableBase):
    def test_public_cannot_manage(self):
        c = self.client()
        self.assertEqual(c.get('/api/timetable/manage')[0], 401)
        self.assertEqual(c.post('/api/timetable/discard', {'versionId': 1}, csrf='x')[0], 401)

    def test_officer_can_import_but_not_choose_officers(self):
        self.set_initial()
        teacher, status, _ = self.staff_login('T005', INITIAL, new='officer-password')
        self.assertEqual(status, 200)
        self.assertEqual(teacher.get('/api/timetable/manage')[0], 403)
        rows = [['교사', '요일', '교시', '반', '과목'], ['김가람', '월', '1', '1-1', '국어']]
        self.assertEqual(teacher.post('/api/timetable/import', {'fileName': 'a.xlsx', 'file': b64(workbook(('목록', rows, []))), 'source': '기타'})[0], 403)
        a = self.admin()
        self.assertEqual(a.post('/api/timetable/settings', {'settings': {'managers': ['T005']}})[0], 200)
        self.assertEqual(a.post('/api/timetable/settings', {'settings': {'managers': ['NOPE']}})[0], 400)
        out = teacher.get('/api/timetable/manage')[1]
        self.assertFalse(out['isAdmin'])
        status, out = teacher.post('/api/timetable/import', {'fileName': 'a.xlsx', 'file': b64(workbook(('목록', rows, []))), 'source': '기타'})
        self.assertEqual(status, 200, out)
        self.assertIn('정마루(T005)', out['draft']['version']['createdBy'])
        self.assertEqual(teacher.post('/api/timetable/discard', {'versionId': out['draft']['version']['id']}, csrf='wrong')[0], 403)
        self.assertEqual(teacher.post('/api/timetable/settings', {'settings': {'managers': ['T005', 'T001']}})[0], 403)
        self.assertEqual(teacher.post('/api/timetable/settings', {'settings': {'length': 45}})[0], 200)
        self.assertEqual(teacher.post('/api/timetable/discard', {'versionId': out['draft']['version']['id']})[0], 200)
        a.post('/api/timetable/settings', {'settings': {'managers': [], 'length': 50}})

    def test_visibility_staff_only(self):
        self.assertEqual(self.server_mod.timetable.default_settings()['visibility'], 'staff', 'a new school shows timetables to staff only')
        a = self.admin()
        self.assertEqual(a.post('/api/timetable/settings', {'settings': {'visibility': 'staff'}})[0], 200)
        try:
            out = self.client().get('/api/timetable/data')[1]
            self.assertTrue(out['hidden'])
            self.assertNotIn('slots', out)
            self.assertEqual(self.client().get('/api/timetable/standard')[0], 401)
            self.assertEqual(self.client().get('/api/timetable/export.xlsx')[0], 401)
            self.assertFalse(a.get('/api/timetable/data')[1]['hidden'])
        finally:
            a.post('/api/timetable/settings', {'settings': {'visibility': 'all'}})

    def test_settings_are_checked(self):
        a = self.admin()
        for bad in ({'days': 7}, {'periods': {'1': [7, 7]}}, {'times': ['8시']}, {'subjectRooms': [{'subject': '과학', 'roomId': 'zzz'}]},
                    {'unknown': 1}, {'visibility': 'everyone'}):
            self.assertEqual(a.post('/api/timetable/settings', {'settings': bad})[0], 400, bad)


class Screens(TimetableBase):
    def test_timetable_js_is_served_and_loaded_after_home(self):
        status, body = self.client().get('/timetable.js')
        self.assertEqual(status, 200)
        self.assertIn(b'CampusTimetable', body)
        html = (REPO / 'app/web/index.html').read_text(encoding='utf-8')
        self.assertGreater(html.index('timetable.js'), html.index('home.js'))

    def test_my_timetable_follows_staff_login(self):
        # 로그인·로그아웃 때 staff.js가 알리고, timetable.js가 그 선생님을 「내 시간표」로 열며 로그아웃하면 기억을 지웁니다.
        staff_js = (REPO / 'app/web/staff.js').read_text(encoding='utf-8')
        tt_js = (REPO / 'app/web/timetable.js').read_text(encoding='utf-8')
        for name in ('campus-staff-session', 'campus-staff-logout'):
            self.assertIn(name, staff_js)
            self.assertIn(name, tt_js)
        self.assertIn('staffLoginButton', staff_js)
        self.assertIn('staffLoginButton', tt_js)

    def test_printing_the_board_fits_the_paper(self):
        js = (REPO / 'app/web/timetable.js').read_text(encoding='utf-8')
        self.assertIn('.tt-wide table{width:100%;table-layout:fixed', js)
        self.assertIn('@page{size:A4 landscape', js)

    def test_build_packages_timetable(self):
        build = (REPO / 'build/build.ps1').read_text(encoding='utf-8')
        self.assertIn("'timetable.js'", build)
        self.assertIn('timetable-seed.json', build)

    def test_feature_switch(self):
        a = self.admin()
        self.assertEqual(a.post('/api/features', {'features': {'timetable': 'off'}})[0], 200)
        self.assertEqual(self.client().get('/api/features')[1]['features']['timetable'], 'off')
        self.assertEqual(len(self.client().get('/api/timetable/data')[1]['slots']), 318, 'turning it off keeps the data')
        a.post('/api/features', {'features': {'timetable': 'on'}})


if __name__ == '__main__':
    unittest.main()
