from datetime import date
import unittest

from estimate import as_of
from gapbench import read_observations


class EstimateTests(unittest.TestCase):
    def setUp(self):
        self.data = read_observations()

    def test_prefix_matches_full_file(self):
        when = self.data[59][0]
        full = as_of(self.data, when)
        self.assertEqual(as_of(self.data[:60], when), full)
        self.assertEqual(full['history_n'], 60)
        self.assertEqual(full['forecasts'][0]['target'], '2020-03-04')

    def test_no_recovery_required(self):
        given = list(self.data)
        report = as_of(given, date(2020, 12, 31))
        self.assertEqual(report['forecasts'][-1]['target'], '2021-01-07')
        self.assertEqual(report['kind'], 'estimate')
        for row in report['forecasts']:
            self.assertEqual(set(row), {'days', 'target', 'ridge', 'median', 'hold'})
        self.assertEqual(given, self.data)

    def test_origin_must_be_measured(self):
        with self.assertRaisesRegex(ValueError, 'No measurement'):
            as_of(self.data, date(2021, 1, 1))

    def test_short_history_fails_explicitly(self):
        with self.assertRaisesRegex(ValueError, 'At least'):
            as_of(self.data, self.data[58][0])
