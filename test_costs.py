import json
from pathlib import Path
import unittest

from costs import compare


class ExampleCostTests(unittest.TestCase):
    def setUp(self):
        self.rows = json.loads(Path(__file__).with_name('results.json').read_bytes())['rows']

    def test_all_arms_have_same_evaluation_population(self):
        scores = compare(self.rows)
        self.assertEqual(scores['review_all']['reviews'], 580)
        self.assertEqual(scores['ridge']['misses'], 53)
        self.assertEqual(scores['selective'], {'reviews': 254, 'misses': 28, 'cost': 394})

    def test_cost_crossings_at_integer_penalties(self):
        for penalty, winner in [(10, 'ridge'), (11, 'selective'), (12, 'review_all')]:
            strategies = compare(self.rows, penalty)
            self.assertEqual(min(strategies, key=lambda k: strategies[k]['cost']), winner)

    def test_exact_threshold_excluded(self):
        sample = dict(self.rows[0], actual=411.59, hold=412.59, ridge=410.589999)
        results = compare([sample])
        self.assertEqual(results['hold']['misses'], 0)
        self.assertEqual(results['ridge']['misses'], 1)

    def test_no_missing_truth_or_negative_penalty(self):
        with self.assertRaises(ValueError):
            compare([dict(self.rows[0], actual=None)])
        with self.assertRaises(ValueError):
            compare(self.rows, -1)
