"""Automatic test for printing the 시수표 Excel file (the feature itself is tested in test_planning.py).

Fictional data only. Standard library only:  python -m unittest discover -s tests -v
"""
import io
import unittest
import zipfile

from test_staff import REPO, load

tt = load('campus_timetable_for_maker_test', REPO / 'app/server/timetable.py')
maker = load('campus_maker_for_tests', REPO / 'app/server/maker.py')
maker.tt = tt      # the server hands this over when it starts
PAGE = '<pageSetup paperSize="9" orientation="portrait" fitToWidth="1" fitToHeight="0"/>'


class Printing(unittest.TestCase):
    def test_template_prints_one_a4_page_wide_and_reads_back(self):
        row = {'classes': ['1-1', '1-2'], 'subject': '국어', 'teacher': '김가람', 'hours': 4, 'run': 1, 'group': 'A'}
        blob = maker.template({'rows': [row]})
        z = zipfile.ZipFile(io.BytesIO(blob))
        xml = z.read('xl/worksheets/sheet1.xml').decode()
        self.assertIn('<pageSetUpPr fitToPage="1"/>', xml)
        self.assertIn(PAGE, xml)
        self.assertIn('<mergeCell ref="A1:F1"/>', xml)
        self.assertIn("'시수표'!$1:$2</definedName>", z.read('xl/workbook.xml').decode())
        self.assertEqual(maker.read_rows(blob), [row])


if __name__ == '__main__':
    unittest.main()
