"""Tests for single-sheet timetable Excel exports (학급별만 받기 / 교사별만 받기)."""
import http.client
import io
import unittest
import zipfile
from urllib.parse import quote

from test_staff import REPO
from test_timetable import TimetableBase, sheets_of, workbook


class SingleSheetExport(TimetableBase):
    def raw_get(self, path, cookies=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
        headers = {}
        if cookies:
            headers['Cookie'] = '; '.join(f'{k}={v}' for k, v in cookies.items())
        conn.request('GET', path, headers=headers)
        res = conn.getresponse()
        body = res.read()
        cd = res.getheader('Content-Disposition') or ''
        conn.close()
        return res.status, cd, body

    def test_class_and_teacher_single_sheet_downloads(self):
        status_full, cd_full, full_body = self.raw_get('/api/timetable/export.xlsx')
        self.assertEqual(status_full, 200)
        full_sheets = {s['name']: s['rows'] for s in sheets_of(full_body)}
        self.assertEqual(list(full_sheets), ['전체판', '학급별', '교사별', '교실별', '표준 목록'])
        self.assertIn(quote('시간표_2027-03-02_v1.xlsx'), cd_full)

        for param, expected_name in (('class', '학급별'), ('teacher', '교사별')):
            status, cd, body = self.raw_get(f'/api/timetable/export.xlsx?sheet={param}')
            self.assertEqual(status, 200)
            self.assertIn(quote(f'시간표_{expected_name}_2027-03-02_v1.xlsx'), cd)
            sheets = sheets_of(body)
            self.assertEqual([s['name'] for s in sheets], [expected_name])
            self.assertEqual(sheets[0]['rows'], full_sheets[expected_name])
            z = zipfile.ZipFile(io.BytesIO(body))
            book = z.read('xl/workbook.xml').decode()
            self.assertIn(f"localSheetId=\"0\">'{expected_name}'!$1:$2</definedName>", book)
            xml = z.read('xl/worksheets/sheet1.xml').decode()
            self.assertIn('<sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>', xml)
            self.assertIn('orientation="portrait"', xml)

    def test_unknown_sheet_param_is_rejected(self):
        c = self.client()
        for bad in ('board', 'room', 'list', 'all', '../etc'):
            status, out = c.get(f'/api/timetable/export.xlsx?sheet={bad}')
            self.assertEqual(status, 400, (bad, out))
            self.assertIn('시트', out['error'])

    def test_permissions_match_full_export(self):
        a = self.admin()
        self.assertEqual(a.post('/api/timetable/settings', {'settings': {'visibility': 'staff'}})[0], 200)
        try:
            c = self.client()
            for q in ('', '?sheet=class', '?sheet=teacher', '?sheet=unknown'):
                self.assertEqual(c.get('/api/timetable/export.xlsx' + q)[0], 401, q)
            self.assertEqual(a.get('/api/timetable/export.xlsx?sheet=class')[0], 200)
            self.assertEqual(a.get('/api/timetable/export.xlsx?sheet=teacher')[0], 200)
        finally:
            a.post('/api/timetable/settings', {'settings': {'visibility': 'all'}})

        # Draft export requires manage permission for single-sheet too
        rows = [['교사', '요일', '교시', '반', '과목'], ['김가람', '월', '1', '1-1', '국어']]
        draft_id = self.upload(a, workbook(('목록', rows, [])))[1]['draft']['version']['id']
        try:
            c = self.client()
            self.assertEqual(c.get(f'/api/timetable/export.xlsx?version={draft_id}&sheet=class')[0], 404)
            self.assertEqual(c.get(f'/api/timetable/export.xlsx?version={draft_id}&sheet=teacher')[0], 404)
            self.assertEqual(a.get(f'/api/timetable/export.xlsx?version={draft_id}&sheet=class')[0], 200)
            self.assertEqual(a.get(f'/api/timetable/export.xlsx?version={draft_id}&sheet=teacher')[0], 200)
        finally:
            a.post('/api/timetable/discard', {'versionId': draft_id})

    def test_reuploading_single_sheet_export_is_rejected_without_breaking_neis(self):
        a = self.admin()
        for param in ('class', 'teacher'):
            status, body = a.get(f'/api/timetable/export.xlsx?sheet={param}')
            self.assertEqual(status, 200)
            up_status, out = self.upload(a, body, name=f'reupload_{param}.xlsx', source='NEIS 내보내기')
            self.assertEqual(up_status, 400, (param, out))
            self.assertIn('보기용', out['error'])
            self.assertIn('전체판', out['error'])
        self.assertIsNone(self.manage(a)['draft'])

        # Real NEIS-style class-block export (no CampusView view mark) still imports normally
        neis_rows = [['1학년 1반', '월', '화', '수', '목', '금'],
                     ['1교시', '국어\n김가람', '수학\n이나래', '', '', ''],
                     ['2교시', '영어\n최라온', '', '', '', ''],
                     ['3교시', '과학\n강바다', '', '', '', '']]
        up_status, out = self.upload(a, workbook(('학급별', neis_rows, [])), name='neis.xlsx', source='NEIS 내보내기')
        self.assertEqual(up_status, 200, out)
        self.assertEqual(out['draft']['lessonCount'], 4)
        a.post('/api/timetable/discard', {'versionId': out['draft']['version']['id']})

    def test_ui_has_single_sheet_buttons(self):
        js = (REPO / 'app/web/timetable.js').read_text(encoding='utf-8')
        self.assertIn('data-dl="/api/timetable/export.xlsx?sheet=class">학급별만 받기</button>', js)
        self.assertIn('data-dl="/api/timetable/export.xlsx?sheet=teacher">교사별만 받기</button>', js)


if __name__ == '__main__':
    unittest.main()
