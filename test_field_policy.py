"""Check historical eligibility, independent calibration, decisions and accounting."""

from datetime import date, timedelta
from decimal import Decimal
import json
from pathlib import Path
import unittest

import field_policy as policy


ROOT = Path(__file__).resolve().parent


def sample(count=50, days=1):
    base = date(2020, 1, 1)
    return [dict(start=(base + timedelta(days=i)).isoformat(),
                 target=(base + timedelta(days=i + days - 1)).isoformat(),
                 days=days, actual=400, hold=401, median=402, ridge=403)
            for i in range(count)]


class FieldPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = json.loads((ROOT / "results.json").read_bytes())["rows"]
        cls.records = policy.evaluate(cls.rows)

    def test_byte_for_byte_reproduction_and_input_order(self):
        saved = (ROOT / "policy.csv").read_bytes()
        self.assertTrue(policy.csv_text(self.records).encode("utf-8") == saved)
        self.assertTrue(policy.evaluate(reversed(self.rows)) == self.records)

    def test_historical_cutoff_and_choice_for_every_real_row(self):
        # A second implementation scans the prefix directly, with decimal arithmetic.
        day = date.fromisoformat
        for row, picked in zip(self.rows, self.records):
            before = day(row["start"]) - timedelta(days=1)
            eligible = [r for r in self.rows if r["days"] == row["days"]
                        and day(r["target"]) < before and r["actual"] is not None]
            self.assertEqual(picked["history_n"], len(eligible))
            if len(eligible) < 48:
                self.assertEqual(picked["reason"], "insufficient_history")
                continue
            def error(r, name):
                return abs(Decimal(str(r["actual"])) - Decimal(str(r[name])))
            expected = min(("hold", "median", "ridge"),
                           key=lambda m: sum(error(r, m) for r in eligible[-48:-20]))
            width = sorted(error(r, expected) for r in eligible[-20:])[17]
            self.assertEqual((picked["model"], picked["q90_ppm"]), (expected, float(width)))
            self.assertEqual(picked["cal_to"], eligible[-1]["target"])
            self.assertEqual(picked["fit_from"], eligible[-48]["target"])

    def test_recovery_on_start_day_is_still_unavailable(self):
        for days in (1, 3, 7):
            seq = policy.evaluate(sample(49 + days, days))
            self.assertEqual(seq[-2]["history_n"], 47)
            self.assertEqual(seq[-2]["decision"], "review")
            self.assertEqual(seq[-1]["history_n"], 48)
            self.assertEqual(seq[-1]["decision"], "auto")

    def test_different_durations_never_supply_missing_history(self):
        seq = policy.evaluate(sample(60, 1) + sample(48, 3))
        self.assertTrue(all(r["model"] is None for r in seq if r["days"] == 3))

    def test_missing_truth_never_counts_as_zero(self):
        rows = sample()
        rows[0]["actual"] = None
        self.assertEqual(policy.evaluate(rows)[-1]["history_n"], 47)
        rows = sample()
        rows[-1]["actual"] = None
        seq = policy.evaluate(rows)
        self.assertEqual(seq[-1]["decision"], "auto")
        self.assertIsNone(seq[-1]["cost"])
        stats = policy.summary(seq)["all"]
        self.assertIsNone(stats["cost"])
        self.assertEqual((stats["auto_scored"], stats["interval_n"]), (0, 0))

    def test_current_truth_does_not_change_current_decision(self):
        rows = sample()
        original = policy.evaluate(rows)[-1]
        rows[-1]["actual"] = 417
        changed = policy.evaluate(rows)[-1]
        for key in policy.FIELDS[:policy.FIELDS.index("actual")]:
            self.assertEqual(original[key], changed[key])
        self.assertEqual((original["cost"], changed["cost"]), (0, 5))

    def test_future_data_and_interpolation_are_irrelevant(self):
        rows = sample(65, 7)
        before = policy.evaluate(rows)
        for row in rows:
            row["linear"] = row["actual"]
        self.assertEqual(before, policy.evaluate(rows))
        for row in rows[-8:]:
            row.update(actual=434, hold=434, ridge=434)
        self.assertEqual(before[:-8], policy.evaluate(rows)[:-8])

    def test_fit_and_calibration_are_disjoint(self):
        rows = sample()
        for i in range(20):
            rows[i + 28].update(hold=400 + (i + 1) / 10, median=400)
        point = policy.evaluate(rows)[-1]
        self.assertEqual(point["model"], "hold")
        self.assertEqual(point["q90_ppm"], 1.8)
        self.assertEqual(point["reason"], "wide_interval")
        self.assertEqual(point["cost"], 1)

    def test_exact_tie_order_and_six_decimal_boundary(self):
        rows = [dict(r, median=401, ridge=401) for r in sample()]
        point = policy.evaluate(rows, 1.0)[-1]
        self.assertEqual((point["model"], point["decision"]), ("hold", "auto"))
        self.assertTrue(point["covered"])
        self.assertFalse(point["over_budget"])
        self.assertEqual(policy.evaluate(rows, 0.999999)[-1]["decision"], "review")
        rows[-1]["hold"] = 401.000001
        self.assertEqual(policy.evaluate(rows, 1.0)[-1]["cost"], 5)

    def test_zero_budget_and_undefined_rates(self):
        stats = policy.summary(policy.evaluate(sample(), 0))
        self.assertIsNone(stats["all"]["auto_error_rate"])
        self.assertEqual(stats["all"]["cost"], 50)
        self.assertIsNone(stats["7"]["interval_coverage"])
        self.assertIsNone(stats["3"]["auto_share"])

    def test_invalid_dates_duplicates_and_numbers(self):
        rows = sample(1)
        for data in ([], rows * 2, [dict(rows[0], days=True)], [dict(rows[0], days=2)],
                     [dict(rows[0], target="2020-02-02")], [dict(rows[0], actual="400")],
                     [dict(rows[0], start="2020-02-30")], [dict(rows[0], ridge=float("inf"))]):
            with self.subTest(data=data), self.assertRaises(ValueError):
                policy.evaluate(data)
        for budget in (-1, True, 1.0000001, float("nan")):
            with self.assertRaises(ValueError):
                policy.evaluate(rows, budget)

    def test_automatic_baselines_include_cold_start_and_exclude_linear(self):
        result = policy.automatic_baselines(self.rows)
        self.assertEqual(set(result), {"hold", "median", "ridge"})
        for model, expected in (("hold", 59), ("median", 69), ("ridge", 53)):
            self.assertEqual(result[model], dict(n=580, scored=580, misses=expected,
                                                 cost=expected * 5))
        self.assertEqual(policy.automatic_baselines(sample())["hold"]["misses"], 0)
        self.assertIsNone(policy.automatic_baselines([dict(sample()[0], actual=None)])
                          ["ridge"]["cost"])

    def test_cost_and_coverage_denominators(self):
        stats = policy.summary(self.records)
        for group in stats.values():
            self.assertEqual(group["n"], group["auto"] + group["wide"] + group["cold"])
            self.assertEqual(group["cost"], group["review"] + 5 * group["auto_misses"])
            self.assertEqual(group["interval_n"], group["ready"])
        overall = stats["all"]
        self.assertEqual((overall["n"], overall["review"], overall["auto_misses"],
                          overall["covered"], overall["cost"]), (580, 254, 28, 358, 394))


if __name__ == "__main__":
    unittest.main()
