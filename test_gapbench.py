"""Boundary cases and independent checks for the rolling-origin evaluator."""
import contextlib
from datetime import date, timedelta
from io import StringIO
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import gapbench as gb


def series(n=70):
    return [(date(2020, 1, 1) + timedelta(days=i), 400.0 + i) for i in range(n)]


def constant(history, horizon):
    return {key: history[-1][1] for key in gb.ONLINE}


class InputTests(unittest.TestCase):
    def read(self, raw):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "samples.csv"
            path.write_bytes(raw.encode("utf-8"))
            return gb.read_observations(path)

    def test_real_calendar_dates_and_gaps(self):
        data = self.read("\ufeffday,co2_ppm\r\n2020-02-29,401.1\r\n2020-03-02,4.02e2\r\n")
        self.assertEqual(data, [(date(2020, 2, 29), 401.1), (date(2020, 3, 2), 402.)])

    def test_wrong_header_or_field_count(self):
        for value in ("", "day,co2_ppm\n", "co2_ppm,day\n410,2020-01-01",
                      "day,co2_ppm\n2020-01-01", "day,co2_ppm\n2020-01-01,410,x"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.read(value)

    def test_invalid_dates_and_noncanonical_dates(self):
        for day in ("2020-02-30", "2019-02-29", "2020-13-01", "20200310",
                    "2020-W10-1", "2020-01-01T12:00", "2020-1-1", ""):
            with self.subTest(day=day), self.assertRaises(ValueError):
                self.read(f"day,co2_ppm\n{day},410")

    def test_duplicates_and_out_of_order_dates(self):
        for day in ("2020-02-20", "2020-02-19"):
            with self.subTest(day=day), self.assertRaises(ValueError):
                self.read(f"day,co2_ppm\n2020-02-20,400\n{day},401")

    def test_nonfinite_and_nonpositive(self):
        for value in ("0", "-0.0", "-999.99", "NaN", "inf", "-Infinity",
                      "1e999", "", "  ", "None", "4_00", "1e-999"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.read(f"day,co2_ppm\n2020-03-01,{value}")


class WindowTests(unittest.TestCase):
    def test_sixty_observations_before_start(self):
        # 59 observations + target + recovery is too short.
        self.assertEqual(gb.evaluate(series(61), constant)["rows"], [])
        data = series(62)
        row, = gb.evaluate(data, constant)["rows"]
        self.assertEqual(row["start"], data[60][0].isoformat())
        self.assertEqual(row["target"], row["start"])
        self.assertEqual(row["actual"], data[60][1])
        self.assertEqual(row["hold"], data[59][1])

    def test_sparse_history_counted_by_observations(self):
        data = series(64)
        del data[10:12]
        row, = gb.evaluate(data, constant)["rows"]
        self.assertEqual(row["start"], data[60][0].isoformat())
        self.assertEqual(row["actual"], 462.0)

    def test_natural_gap_before_within_or_just_after_window_excluded(self):
        data = series(80)
        start = data[65][0].isoformat()
        for days in gb.HORIZONS:
            for offset in range(-1, days+1):
                observed = data.copy()
                del observed[65+offset]
                rows = gb.evaluate(observed, constant)["rows"]
                with self.subTest(days=days, offset=offset):
                    self.assertFalse(any(row["start"] == start and row["days"] == days
                                         for row in rows))

    def test_last_masked_day_and_retrospective_weights(self):
        data = series(68)
        data[-1] = (data[-1][0], 539.0)
        rows = gb.evaluate(data, constant)["rows"]
        seven, = [row for row in rows if row["days"] == 7]
        self.assertEqual(seven["actual"], 466.0)
        self.assertEqual(seven["linear"], 529.0)
        self.assertEqual(seven["target"], data[66][0].isoformat())
        self.assertEqual(seven["start"], data[60][0].isoformat())

    def test_forecast_receives_only_a_fresh_prefix(self):
        data = series(70)
        original = data.copy()
        calls = []

        def spy(history, days):
            self.assertEqual(history, original[:len(history)])
            calls.append((len(history), days))
            output = constant(history, days)
            history.clear()  # No mutation of the source or any other origin.
            return output

        result = gb.evaluate(data, spy)
        expected = [(i, h) for i in range(60, len(data)) for h in (1, 3, 7)
                    if i+h < len(data)]
        self.assertEqual(calls, expected)
        self.assertEqual(data, original)
        self.assertEqual(len(result["rows"]), len(expected))

    def test_changing_entire_future_leaves_live_predictions_unchanged(self):
        data = series(68)
        changed = data[:60] + [(day, val+20.0) for day, val in data[60:]]
        a, b = [gb.evaluate(obs)["rows"][:3] for obs in (data, changed)]
        self.assertEqual([r["days"] for r in a], [1, 3, 7])
        for before, after in zip(a, b):
            for method in gb.ONLINE:
                self.assertEqual(before[method], after[method])
            self.assertNotEqual(before["linear"], after["linear"])
            self.assertNotEqual(before["actual"], after["actual"])

    def test_invalid_model_outputs(self):
        for x in (False, math.nan, math.inf, None):
            def broken(history, days):
                return dict(hold=0.0, median=1.0, ridge=x)
            with self.subTest(x=x), self.assertRaises(ValueError):
                gb.evaluate(series(62), broken)

    def test_signed_residuals_and_empty_groups(self):
        rows = [dict(days=1, actual=10., **dict.fromkeys(gb.METHODS, pred))
                for pred in (7., 11.)]
        summary = gb.summarize(rows)
        self.assertEqual(summary["1"]["hold"], dict(mae=2., rmse=round(math.sqrt(5), 6), bias=-1.))
        self.assertEqual(summary["7"]["n"], 0)
        self.assertIsNone(summary["7"]["ridge"]["mae"])


class SnapshotTests(unittest.TestCase):
    def test_independent_calendar_enumeration(self):
        data = dict(gb.read_observations())
        self.assertEqual(len(data), 336)
        stored = json.loads(gb.RESULTS.read_bytes())
        self.assertEqual([stored["summary"][str(h)]["n"] for h in (1, 3, 7)], [236, 201, 143])
        expected = []
        for offset in range(366):
            start = date(2020, 1, 1) + timedelta(days=offset)
            if sum(day < start for day in data) < 60:
                continue
            for days in (1, 3, 7):
                if all(start+timedelta(days=k) in data for k in range(-1, days+1)):
                    target = start+timedelta(days=days-1)
                    expected.append((str(start), str(target), days, data[target]))
        self.assertEqual([(r["start"], r["target"], r["days"], r["actual"])
                          for r in stored["rows"]], expected)

    def test_byte_replay_preserves_source(self):
        original = gb.DATA.read_bytes()
        with contextlib.redirect_stdout(StringIO()):
            self.assertEqual(gb.main(["--check"]), 0)
        self.assertEqual(gb.DATA.read_bytes(), original)

    def test_check_rejects_changed_or_missing_output_without_repair(self):
        with TemporaryDirectory() as folder, patch.object(gb, "build", return_value={"rows": []}), \
                patch.object(gb, "RESULTS", Path(folder) / "result.json"), \
                contextlib.redirect_stderr(StringIO()):
            self.assertEqual(gb.main(["--check"]), 2)
            gb.RESULTS.write_bytes(b"changed")
            self.assertEqual(gb.main(["--check"]), 1)
            self.assertEqual(gb.RESULTS.read_bytes(), b"changed")


if __name__ == "__main__":
    unittest.main()
