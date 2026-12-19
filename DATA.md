# Where the measurements come from

The [frozen two-column extract](noaa_mlo_daily_2020.csv) contains 336 daily CO₂ means in parts per million for Mauna Loa in 2020. The extract comes from the [previous public telemetry project](https://github.com/weizechen020420-sketch/engineering-portfolio/blob/68c5b660f6b112b5f968dd1f43c8328d7ab4ffab/projects/telemetry-quality/fixtures/noaa_mlo_daily_2020.csv). All 336 date and value pairs were checked against the NOAA trend file dated 19 December 2026. The absent 30 calendar dates have no values here. The file alone cannot explain why those dates are missing.

## Credits

- [NOAA Global Monitoring Laboratory, Mauna Loa daily trend file](https://gml.noaa.gov/webdata/ccgg/trends/co2/co2_daily_mlo.txt). [Trend data reference](https://gml.noaa.gov/ccgg/trends/data.html) credits Xin Lan, NOAA/GML, and Ralph Keeling, Scripps Institution of Oceanography.
- [Underlying daily measurement catalog](https://gml.noaa.gov/data/dataset.php?item=mlo-co2-observatory-daily). G. Pétron et al. (2026), NOAA GML continuous atmospheric CO₂ measurement series, version 2026-08-11, [DOI 10.15138/yaf1-bk21](https://doi.org/10.15138/yaf1-bk21).

## Recheck the input

Run `python3 -B source_check.py` to verify the exact bytes of the CSV and list absent dates. To compare a separately downloaded NOAA daily trend file, use `python3 -B source_check.py --source co2_daily_mlo.txt`. This reads the year, month, day and fifth column. It never adds missing dates, overwrites the snapshot or substitutes another release. The live file can change over time.

The scheduled interruptions, model estimates, example review budget and error costs are part of this project. They carry no endorsement by the source organizations. The simulation does not establish the performance of a field device or a deployed forecasting service.
