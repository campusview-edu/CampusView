"""Automatic test for printing the 시수 점검 Excel file (the feature itself is tested in test_planning.py).

Fictional data only. Standard library only:  python -m unittest discover -s tests -v
"""
import io
import unittest
import zipfile

from test_staff import REPO, load

tt = load('campus_timetable_for_hours_test', REPO / 'app/server/timetable.py')
hours = load('campus_hours_for_tests', REPO / 'app/server/hours.py')
hours.tt = tt      # the server hands this over when it starts
PAGE = '<pageSetup paperSize="9" orientation="portrait" fitToWidth="1" fitToHeight="0"/>'


class Printing(unittest.TestCase):
    def test_every_sheet_prints_one_a4_page_wide_with_headings(self):
        blob = hours.export_xlsx({
            'settings': {'from': '2027-03-02', 'to': '2027-07-16'}, 'today': '2027-03-08', 'weekdays': 5,
            'rows': [{'cls': '1-1', 'subject': '국어', 'weekly': 4, 'done': 3, 'left': 60, 'total': 63, 'target': 68, 'diff': -5, 'auto': True}],
            'days': [{'grade': 1, 'schoolDays': 95, 'lessonDays': 90, 'noLesson': 5, 'byWeekday': [18] * 5}],
            'teachers': [{'name': '김가람', 'done': 3, 'left': 60, 'total': 63, 'covers': 2}]})
        z = zipfile.ZipFile(io.BytesIO(blob))
        book = z.read('xl/workbook.xml').decode()
        for i, (name, last) in enumerate((('학급별 시수', 'I'), ('수업일', 'I'), ('교사별 시수', 'E')), 1):
            xml = z.read(f'xl/worksheets/sheet{i}.xml').decode()
            self.assertIn('<pageSetUpPr fitToPage="1"/>', xml, name)
            self.assertIn(PAGE, xml, name)
            self.assertIn(f'<mergeCell ref="A1:{last}1"/>', xml, name)
            self.assertIn(f"'{name}'!$1:$2</definedName>", book)
        self.assertEqual(tt.read_workbook(blob)[0]['rows'][2][:3], ['1-1', '국어', '4'])
        self.assertEqual(tt.read_workbook(blob)[2]['rows'][1:3], [['교사', '한 수업', '남은 수업', '합계', '그중 보강'], ['김가람', '3', '60', '63', '2']])


if __name__ == '__main__':
    unittest.main()
