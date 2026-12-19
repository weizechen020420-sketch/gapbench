import unittest
from datetime import date
from source_check import check, extract, FROZEN


class SourceTests(unittest.TestCase):
    def test_leap_year_gaps(self):
        missing = check(FROZEN.read_bytes())
        self.assertEqual(len(missing), 30)
        self.assertIn(date(2020, 1, 2), missing)

    def test_single_byte_controls_identity(self):
        with self.assertRaises(ValueError):
            check(FROZEN.read_bytes().replace(b'412.85', b'412.86', 1))

    def test_no_imputation_during_extract(self):
        rows = ['# metadata', '2021 1 1 2021.0000 411.00', '2020 1 3 2020.0055 413.21',
                '2020 1 1 2020.0000 412.85']
        self.assertEqual(extract(rows), b'day,co2_ppm\n2020-01-01,412.85\n2020-01-03,413.21\n')

    def test_reject_bad_dates_values_and_duplicates(self):
        for data in [[], ['2020 2 30 2020.1611 410.55'], ['2020 1 3 2020.0055 -999.99'],
                     ['2020 1 3 2020.0055 NaN'], ['2020 1 3 2020.0055 413.21'] * 2]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                extract(data)
