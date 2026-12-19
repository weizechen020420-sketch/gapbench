"""Analytic and calendar-based checks for the three GapBench forecasts."""
import csv
from datetime import date, datetime, timedelta
from pathlib import Path
import unittest
from unittest.mock import patch

import models


def history(days):
    base = date(2020, 1, 1)
    return [(base + timedelta(days=d), 400.0 + (d * 7 % 23) / 4) for d in days]


class ForecastTests(unittest.TestCase):
    def test_minimum_window_and_observation_median(self):
        past = history([*range(55), 58, 67, 69, 80, 91])
        last = (1, 2, 3, 99, 5, 6, 7)
        past[-7:] = [(day, value) for (day, _), value in zip(past[-7:], last)]
        copy = past[:]
        result = models.forecast(past, 7)
        self.assertEqual(past, copy)
        self.assertEqual(set(result), {"hold", "median", "ridge"})
        self.assertTrue(all(type(x) is float for x in result.values()))
        self.assertEqual(result["hold"], 7.0)
        self.assertEqual(result["median"], 5.0)
        with self.assertRaises(ValueError):
            models.forecast(past[:-1], 7)

    def test_invalid_horizon_or_measurement(self):
        past = history(range(60))
        for horizon in (0, 2, 3.0, 8, True, "7", None):
            with self.subTest(horizon=horizon), self.assertRaises(ValueError):
                models.forecast(past, horizon)
        for value in (True, float("nan"), float("inf"), "400", None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                models.forecast(past[:-1] + [(past[-1][0], value)], 1)

    def test_ambiguous_or_invalid_days(self):
        past = history(range(60))
        for invalid in (past[::-1], past + [past[-1]], past + [(datetime(2022, 1, 1), 1)],
                        past + [("2022-01-01", 1)], past + [(date(2022, 1, 1),)]):
            with self.assertRaises(ValueError):
                models.forecast(invalid, 3)

    def test_calendar_pairs_skip_unobserved_endpoint(self):
        days = list(range(16)) + [17, 18, 20]
        observed = [(days[i], days[j]) for i, j in models._pairs(days, 3)]
        self.assertEqual(observed, [(14, 17), (15, 18), (17, 20)])

    def test_feature_values_are_causal_and_use_day_spans(self):
        days = list(range(13)) + [16, 17, 21]
        values = list(range(14)) + [1e6, -1e6]
        expected = (0.25, 3, 1.0, 6 / 9)
        self.assertEqual(models._features(days, values, 13), expected)
        self.assertEqual(models._features(days[:14], values[:14], 13), expected)

    def test_each_horizon_fits_once_to_direct_changes(self):
        past = history([d for d in range(90) if d % 8 != 4])
        observed = dict(past)
        for horizon in (1, 3, 7):
            step = timedelta(days=horizon)
            expected = [observed[d + step] - y for d, y in past[13:] if d + step in observed]
            with patch.object(models, "_ridge", return_value=1.25) as fit:
                output = models.forecast(past, horizon)
            fit.assert_called_once()
            rows, targets, query = fit.call_args.args
            self.assertEqual(targets, expected)
            self.assertEqual(len(rows), len(expected))
            self.assertEqual(len(query), 4)
            self.assertEqual(output["ridge"], past[-1][1] + 1.25)

    def test_constant_level(self):
        past = [(d, 410.0) for d, _ in history(range(60))]
        for horizon in (1, 3, 7):
            self.assertEqual(models.forecast(past, horizon),
                             {"hold": 410.0, "median": 410.0, "ridge": 410.0})

    def test_unpenalized_change_on_irregular_linear_path(self):
        base = date(2019, 12, 1)
        past = [(base + timedelta(days=d), 400 + d / 4) for d in range(100)
                if d not in (3, 4, 8, 32, 34, 77, 98)]
        for horizon in (1, 3, 7):
            self.assertAlmostEqual(models.forecast(past, horizon)["ridge"],
                                   400 + (99 + horizon) / 4, places=11)

    def test_no_match_falls_back_to_hold(self):
        past = history(range(0, 600, 10))
        for horizon in (1, 3, 7):
            self.assertEqual(models.forecast(past, horizon)["ridge"], past[-1][1])

    def test_one_pair_fits_intercept_only(self):
        past = history([*range(0, 600, 10), 593])
        expected = past[-1][1] + (past[-1][1] - past[-2][1])
        self.assertEqual(models.forecast(past, 3)["ridge"], expected)

    def test_closed_form_with_constant_column_and_rescaling(self):
        # Standardized training inputs are -1 and 1. Target mean = 3, slope = 2/1.1.
        result = models._ridge([(8, 1), (12, 1)], [1, 5], (14, 9999))
        self.assertAlmostEqual(result, 3 + 4 / 1.1, places=12)

    def test_collinear_features_are_regularized(self):
        # Duplicate predictors share the fitted slope equally.
        result = models._ridge([(-1, -1), (1, 1)], [1, 5], (2, 2))
        self.assertAlmostEqual(result, 3 + 8 / 2.1, places=12)

    def test_large_baseline_and_no_state_between_calls(self):
        past = history(range(60))
        original = models.forecast(past, 3)
        offset = 2 ** 29
        shifted = models.forecast([(d, y + offset) for d, y in past], 3)
        for name, value in original.items():
            self.assertEqual(shifted[name], value + offset)
        models.forecast(past + [(date(2020, 3, 2), 1000.0)], 3)
        self.assertEqual(models.forecast(past, 3), original)

    def test_documented_first_sixty_observations(self):
        with Path(__file__).with_name("noaa_mlo_daily_2020.csv").open(encoding="utf-8") as f:
            data = csv.DictReader(f)
            past = [(date.fromisoformat(r["day"]), float(r["co2_ppm"]))
                    for _, r in zip(range(60), data)]
        self.assertEqual(past[-1][0], date(2020, 3, 3))
        for horizon, count, estimate in ((1, 45, 414.356681), (3, 43, 414.411622), (7, 39, 414.092199)):
            days = [d.toordinal() for d, _ in past]
            self.assertEqual(len(list(models._pairs(days, horizon))), count)
            result = models.forecast(past, horizon)
            self.assertEqual((result["hold"], result["median"]), (414.19, 413.92))
            self.assertAlmostEqual(result["ridge"], estimate, places=6)


if __name__ == "__main__":
    unittest.main()
