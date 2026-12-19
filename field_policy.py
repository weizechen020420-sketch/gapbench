"""Historical model choice, empirical error bands and review routing for GapBench."""

import argparse
from bisect import bisect_left
from collections import Counter
import csv
from datetime import date
from decimal import Decimal
import io
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parent
MODELS = ("hold", "median", "ridge")
DURATIONS = (1, 3, 7)
FIT = 28
CAL = 20
RANK = (90 * CAL + 99) // 100  # one-based empirical 90th percentile
REVIEW_COST = 1
MISS_COST = 5
DEFAULT_BUDGET = 1.0
SCALE = 1_000_000  # Exact comparisons at the six-decimal precision of results.json
FIELDS = (
    "start", "target", "days", "history_n", "fit_from", "fit_to", "cal_from", "cal_to",
    "hold_mae", "median_mae", "ridge_mae", "model", "prediction", "q90_ppm", "lower",
    "upper", "budget_ppm", "decision", "reason", "actual", "abs_error", "covered",
    "over_budget", "cost",
)


def _micro(value):
    if type(value) not in (float, int):
        raise ValueError("expected a number in ppm")
    scaled = Decimal(str(value)) * SCALE
    if not scaled.is_finite() or scaled != scaled.to_integral_value():
        raise ValueError("expected finite ppm with at most six decimal places")
    return int(scaled)


def _ordinal(stamp):
    if not isinstance(stamp, str):
        raise ValueError("date must be YYYY-MM-DD")
    day = date.fromisoformat(stamp)
    if day.isoformat() != stamp:
        raise ValueError("date must be YYYY-MM-DD")
    return day.toordinal()


def _prepare(rows):
    parsed, keys = [], set()
    for row in rows:
        if not isinstance(row, dict) or not {"start", "target", "days", "actual", *MODELS} <= row.keys():
            raise ValueError("missing required result fields")
        start, target, days = row["start"], row["target"], row["days"]
        if type(days) is not int or days not in DURATIONS:
            raise ValueError("expected 1, 3 or 7 days")
        if _ordinal(target) - _ordinal(start) != days - 1:
            raise ValueError("inconsistent start, target or duration")
        if (start, days) in keys:
            raise ValueError("duplicate gap")
        keys.add((start, days))
        parsed.append(dict(start=start, target=target, days=days,
                           actual=None if row["actual"] is None else _micro(row["actual"]),
                           **{m: _micro(row[m]) for m in MODELS}))
    if not parsed:
        raise ValueError("no results")
    return sorted(parsed, key=lambda r: (r["start"], r["days"]))


def _choose(history):
    # The two blocks are disjoint in target dates. Their simulated gaps can overlap.
    fit, cal = history[:FIT], history[FIT:]
    totals = {m: sum(abs(r[m] - r["actual"]) for r in fit) for m in MODELS}
    model = min(MODELS, key=totals.get)
    width = sorted(abs(r[model] - r["actual"]) for r in cal)[RANK - 1]
    return model, width, dict(
        fit_from=fit[0]["target"], fit_to=fit[-1]["target"],
        cal_from=cal[0]["target"], cal_to=cal[-1]["target"],
        **{m + "_mae": round(totals[m] / (FIT * SCALE), 9) for m in MODELS})


def evaluate(rows, budget=DEFAULT_BUDGET) -> list[dict]:
    """Use only published residuals of the same duration, then score the decision."""
    limit = _micro(budget)
    if limit < 0:
        raise ValueError("budget cannot be negative")
    ordered = _prepare(rows)
    past = {d: [] for d in DURATIONS}
    available = {d: [] for d in DURATIONS}
    output = []
    for row in ordered:
        days = row["days"]
        # Window eligibility also requires the recovery observation at target + 1.
        # bisect_left excludes a recovery on the current start date.
        n = bisect_left(available[days], _ordinal(row["start"]))
        record = dict.fromkeys(FIELDS)
        record.update(start=row["start"], target=row["target"], days=days, history_n=n,
                      budget_ppm=limit / SCALE, decision="review",
                      reason="insufficient_history", cost=REVIEW_COST)
        if n >= FIT + CAL:
            model, width, detail = _choose(past[days][n - FIT - CAL:n])
            pred = row[model]
            auto = width <= limit
            record.update(detail, model=model, prediction=pred / SCALE,
                          q90_ppm=width / SCALE, lower=(pred - width) / SCALE,
                          upper=(pred + width) / SCALE, decision="auto" if auto else "review",
                          reason="within_budget" if auto else "wide_interval",
                          cost=None if auto else REVIEW_COST)
            # The current truth first enters the calculation after the route is fixed.
            if row["actual"] is not None:
                error = abs(pred - row["actual"])
                record.update(abs_error=error / SCALE, covered=error <= width,
                              over_budget=error > limit)
                if auto:
                    record["cost"] = MISS_COST if error > limit else 0
        if row["actual"] is not None:
            record["actual"] = row["actual"] / SCALE
            past[days].append(row)
            available[days].append(_ordinal(row["target"]) + 1)
        output.append(record)
    return output


def _ratio(total, n):
    return round(total / n, 6) if n else None


def _summary(group):
    ready = [r for r in group if r["model"]]
    scored = [r for r in ready if r["covered"] is not None]
    auto = [r for r in group if r["decision"] == "auto"]
    checked = [r for r in auto if r["over_budget"] is not None]
    misses = sum(r["over_budget"] for r in checked)
    hits = sum(r["covered"] for r in scored)
    error_sum = sum(_micro(r["abs_error"]) for r in checked)
    review = len(group) - len(auto)
    cost = None if len(checked) != len(auto) else review * REVIEW_COST + MISS_COST * misses
    return dict(n=len(group), ready=len(ready), auto=len(auto), review=review,
                cold=len(group) - len(ready), wide=len(ready) - len(auto),
                auto_share=_ratio(len(auto), len(group)), auto_scored=len(checked),
                auto_misses=misses, auto_mae=_ratio(error_sum, SCALE * len(checked)),
                auto_error_rate=_ratio(misses, len(checked)), interval_n=len(scored),
                covered=hits, interval_coverage=_ratio(hits, len(scored)),
                cost=cost, review_all_cost=len(group) * REVIEW_COST,
                models=dict(Counter(r["model"] for r in ready)))


def summary(records):
    result = {str(days): _summary([r for r in records if r["days"] == days])
              for days in DURATIONS}
    result["all"] = _summary(records)
    return result


def automatic_baselines(rows, budget=DEFAULT_BUDGET):
    """Compare fixed online methods over every window, including the cold start."""
    limit = _micro(budget)
    if limit < 0:
        raise ValueError("budget cannot be negative")
    data = _prepare(rows)
    scored = [r for r in data if r["actual"] is not None]
    baselines = {}
    for model in MODELS:
        misses = sum(abs(r[model] - r["actual"]) > limit for r in scored)
        total = MISS_COST * misses if len(scored) == len(data) else None
        baselines[model] = dict(n=len(data), scored=len(scored), misses=misses, cost=total)
    return baselines


def csv_text(records) -> str:
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    return buf.getvalue()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget", type=float, default=DEFAULT_BUDGET, metavar="PPM",
                        help="maximum permitted empirical half-width, default 1 ppm")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--baselines", action="store_true",
                      help="show costs for fully automatic online methods")
    mode.add_argument("--csv", action="store_true", help="write decision details to stdout")
    mode.add_argument("--check", action="store_true", help="verify the default CSV byte for byte")
    args = parser.parse_args(argv)
    if args.check and args.budget != DEFAULT_BUDGET:
        parser.error("--check requires the default budget")
    try:
        data = json.loads((ROOT / "results.json").read_bytes())
        if args.baselines:
            print(json.dumps(automatic_baselines(data["rows"], args.budget), indent=2))
            return 0
        records = evaluate(data["rows"], args.budget)
        if args.check:
            if (ROOT / "policy.csv").read_bytes() != csv_text(records).encode("utf-8"):
                print("policy.csv differs from the recalculated audit", file=sys.stderr)
                return 1
            print(f"PASS | {len(records)} decisions match policy.csv")
        elif args.csv:
            sys.stdout.buffer.write(csv_text(records).encode("utf-8"))
        else:
            print(json.dumps(summary(records), indent=2, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"field_policy: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
