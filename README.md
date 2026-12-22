# GapBench · Sensor forecasts during outages

For a one-day gap in daily CO₂ readings, ridge regression gave the lowest average error of the three live methods. For three or seven days, the median of the last seven observations worked better.

GapBench scores the last day of each simulated outage. Interpolation gets a lower error at every gap length, but it needs a reading taken after service resumes. The table keeps it in a separate column for retrospective comparison.

[Explore 580 cases](https://weizechen020420-sketch.github.io/gapbench/) · [Public data and attribution](DATA.md) · [Model equations](models.md) · [Evaluation design](evaluation.md) · [Review policy](policy.md)

**中文导读**　用 336 条公开日均观测模拟停测 1、3、7 天。打开演示页，先选 1 天，查看 2020 年 7 月 31 日。再切换到 7 天，比较不同方法的误差。原始记录里本来缺少的 30 天保持空白。580 个窗口有重叠，不能等同于 580 次独立事故。

## Forecast errors

Mean absolute error in ppm, lower is better. Each forecast uses at least 60 earlier observations. The three live methods see the same data through the day before each outage. The last column uses a future reading as a retrospective reference.

| Days hidden | Windows | Last value | Last 7 observations, median | Direct ridge | Later interpolation |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 236 | 0.360720 | 0.437415 | **0.350414** | 0.296780 |
| 3 | 201 | 0.518856 | **0.497612** | 0.519983 | 0.345050 |
| 7 | 143 | 0.512587 | **0.503497** | 0.528961 | 0.323584 |

For the one-day gap on 31 July the preceding measurement is 414.13 ppm. The ridge model estimates 414.122310 ppm. The recorded mean is 411.59 ppm. Even the retrospective estimate, 413.83 ppm, misses the drop. A small average error can hide an individual miss of more than 2 ppm.

## When should the system ask for a review?

The [decision log](policy.csv) records what was known at each forecast origin. A rolling rule selects a method on earlier windows and estimates its error on a later calibration block. It sends 254 of 580 windows to review under an illustrative 1 ppm budget. Of the 326 remaining estimates, 28 miss by more than 1 ppm.

The empirical interval covers 358 of the 425 eligible targets (84.24%). The nominal 90th percentile is a historical statistic. It does not guarantee future coverage. The other 155 cases lack enough history. No automatic estimate replaces a measured value.

### How much is avoiding one miss worth?

Assign one point to a review and five points to an automatic estimate off by more than 1 ppm. Lower total cost wins. The calculation assumes reviews resolve the case at a fixed cost, without measuring reviewer accuracy or delay.

| Strategy | Reviews | Released misses | Cost |
| --- | ---: | ---: | ---: |
| Always use ridge | 0 | 53 | 265 |
| Always use the last value | 0 | 59 | 295 |
| Always use the seven-observation median | 0 | 69 | 345 |
| Selective review | 254 | 28 | 394 |
| Review every case | 580 | 0 | 580 |

The selective rule trades 254 reviews for 25 fewer misses compared with ridge. If the cost of one miss is *p*, selective review costs 254 + 28*p*, compared with 53*p* for ridge and 580 for all review. It wins among the five fixed policies only when **10.16 < p < 326/28** (upper boundary about 11.643). Try `python3 -B costs.py --penalty 11` and change 11 to 5 or 12. These are scenario comparisons on historical observations. The price choice and resulting ranking need a separate assessment before deployment.

The windows cover 236 distinct target dates. Requiring an observed recovery day excludes another 49 windows that a purely real-time evaluation could have scored.

## Reproduce offline

Use Python 3.10+ with only the standard library. The [verifier](verify.py) runs 55 tests, checks the input snapshot and reproduces the saved JSON, policy CSV and offline dashboard.

```sh
python3 -B verify.py
python3 -B estimate.py --as-of 2020-07-30
python3 -B field_policy.py --budget 0.75
```

[estimate.py](estimate.py) accepts another sorted CSV with the header `day,co2_ppm`. Use `--input your-file.csv` with unique ISO dates and positive finite readings. The chosen forecast origin must have an observation. Omitting `--as-of` uses the latest measurement. The output contains only estimates for days 1, 3 and 7. It does not need a recovery reading. The interactive report remains tied to the frozen 2020 example.

## Scope

Measurements come from [NOAA GML’s Mauna Loa trend data](https://gml.noaa.gov/ccgg/trends/data.html), credited to Xin Lan (NOAA/GML) and Ralph Keeling (Scripps Institution of Oceanography). The simulated gaps and review decisions are independent exercises. Selecting complete evaluation windows can favor easier periods. A single site and year cannot establish performance on different sensors or locations.
