"""Causal point forecasts for a simulated monitor outage. Standard library only."""
from __future__ import annotations

from datetime import date
from math import fsum, hypot, isfinite, sqrt
from statistics import median

MIN_HISTORY = 60
HORIZONS = (1, 3, 7)
PENALTY = 0.10  # objective uses mean squared error, not the residual sum
MIN_SCALE = 1e-12
LOOKBACK = 14


def _unpack(history):
    if len(history) < MIN_HISTORY:
        raise ValueError(f"need at least {MIN_HISTORY} observations")
    days, values = [], []
    for row in history:
        if not isinstance(row, (tuple, list)) or len(row) != 2:
            raise ValueError("expected (date, value) pairs")
        day, value = row
        if type(day) is not date or (days and day.toordinal() <= days[-1]):
            raise ValueError("dates must be distinct and strictly increasing")
        if type(value) not in (float, int) or not isfinite(value):
            raise ValueError("expected a finite numeric observation")
        days.append(day.toordinal())
        values.append(float(value))
    return days, values


def _features(days, values, i):
    """All slices end on or before anchor i. Use elapsed days, not row counts."""
    recent = median(values[i-6:i+1])
    previous = median(values[i-13:i-6])
    return (
        (values[i] - values[i-1]) / (days[i] - days[i-1]),
        values[i] - recent,
        (recent - previous) / (days[i-3] - days[i-10]),
        6 / (days[i] - days[i-6]),
    )


def _pairs(days, horizon):
    """Match only known endpoints separated by exactly horizon calendar days."""
    lookup = {day: j for j, day in enumerate(days)}
    for i in range(LOOKBACK - 1, len(days)):
        j = lookup.get(days[i] + horizon)
        if j is not None:
            yield i, j


def _solve(matrix, rhs):
    """Cholesky factorization and two triangular solves for a positive definite matrix."""
    p = len(rhs)
    lower = [[0.0] * p for _ in range(p)]
    for i in range(p):
        for j in range(i + 1):
            residual = matrix[i][j] - fsum(lower[i][k] * lower[j][k] for k in range(j))
            lower[i][j] = sqrt(residual) if i == j else residual / lower[j][j]
    x = [0.0] * p
    for i in range(p):
        x[i] = (rhs[i] - fsum(lower[i][k] * x[k] for k in range(i))) / lower[i][i]
    for i in reversed(range(p)):
        x[i] = (x[i] - fsum(lower[k][i] * x[k] for k in range(i + 1, p))) / lower[i][i]
    return x


def _dot(a, b):
    return fsum(x * y for x, y in zip(a, b))


def _ridge(rows, targets, query):
    """Fit on complete training pairs only. Return the predicted change in ppm."""
    n = len(targets)
    intercept = fsum(targets) / n
    centered_y = [y - intercept for y in targets]
    columns, point = [], []
    for column, q in zip(zip(*rows), query):
        center = fsum(column) / n
        centered = [value - center for value in column]
        scale = hypot(*centered) / sqrt(n)
        if scale <= MIN_SCALE:
            continue
        columns.append([value / scale for value in centered])
        point.append((q - center) / scale)

    # Each column has mean square one. With at most four columns the
    # regularized matrix has eigenvalues between 0.10 and 4.10.
    gram = [[_dot(a, b) / n for b in columns] for a in columns]
    for j in range(len(columns)):
        gram[j][j] += PENALTY
    rhs = [_dot(column, centered_y) / n for column in columns]
    return intercept + _dot(_solve(gram, rhs), point)


def forecast(history: list[tuple[date, float]], horizon: int) -> dict[str, float]:
    """Estimate CO2 at the last observed date + horizon calendar days.

    The caller must truncate history at the day before the simulated outage.
    No external data, imputations, fitted state or intervening predictions are used.
    """
    if type(horizon) is not int or horizon not in HORIZONS:
        raise ValueError("horizon must be 1, 3 or 7 calendar days")
    days, values = _unpack(history)
    rows, targets = [], []
    for i, j in _pairs(days, horizon):
        rows.append(_features(days, values, i))
        targets.append(values[j] - values[i])
    change = 0.0  # With no matched dates, fall back to persistence.
    if rows:
        change = _ridge(rows, targets, _features(days, values, len(days) - 1))
    return {"hold": values[-1], "median": median(values[-7:]), "ridge": values[-1] + change}
