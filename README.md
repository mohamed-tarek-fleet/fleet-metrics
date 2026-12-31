# fleet-metrics

[![tests](https://github.com/mohamed-tarek-fleet/fleet-metrics/actions/workflows/tests.yml/badge.svg)](https://github.com/mohamed-tarek-fleet/fleet-metrics/actions/workflows/tests.yml)

Small, dependency-free Python for the questions a fleet manager asks every
month: how far did each vehicle actually go, what did a kilometre cost, what is
due for service, and which papers are about to lapse.

The point of the repo is not the arithmetic. It is the audit that sits in front
of it. Odometer logs arrive with repeated readings, typed-in mistakes, duplicate
receipts and stretches where the odometer simply stops moving. A spreadsheet
that subtracts the first reading from the last turns all of that into
kilometres that were never driven.

In the bundled demo data one stray digit in the newest reading makes a vehicle
look like it covered **317,523 km** instead of **17,523 km**, and it drags the
fleet's cost per kilometre down with it. The audit drops that reading, says why,
and the numbers land where they belong.

## Run it

```bash
python3 demo.py                 # full report on synthetic data
python3 -m unittest -v          # 42 tests
```

Python 3.10 or newer. No third-party packages, no build step.

## What the demo prints

```
Distance (odometer audit)
=========================
vehicle    readings  last-first  audited  error km  error %
---------  --------  ----------  -------  --------  -------
VAN-01     61        17,159      17,159   0         0.0%
VAN-02     62        17,362      17,362   0         0.0%
PICKUP-03  61        317,523     17,523   300,000   94.5%
fleet                            52,044

Rejected readings
=================
vehicle  day         kind       why
-------  ----------  ---------  ---------------------------------------------
VAN-01   2025-04-15  backwards  11,037 is below the previous 110,083
VAN-02   2025-06-04  stuck      odometer held at 78,138 for 3 consecutive entries
PICKUP-03 2025-08-27 jump       300,000 km in 1 day(s) is not plausible

Fuel
====
vehicle    fills  litres   fuel cost  km       L/100km  cost/L
---------  -----  -------  ---------  ------  -------  ------
VAN-01     62     2,157.8  29,669.76  17,159  12.6     13.75
VAN-02     59     2,799.1  38,487.62  17,362  16.1     13.75
PICKUP-03  61     3,393.9  46,666.13  17,523  19.4     13.75
```

The report also prints fuel intervals that fall outside a plausible band, a
cost-per-kilometre table, maintenance due by kilometres and by date, and permit
expiry buckets.

## The rules it encodes

**Distance is the sum of audited steps, not last minus first.** Each reading is
checked against the last accepted one. Four things get rejected or flagged:

| kind | what it is | what happens |
| --- | --- | --- |
| `backwards` | a reading below one already accepted: dropped digit, reset odometer | dropped |
| `jump` | a step implying more than 1,500 km/day | dropped |
| `duplicate` | a second reading on a day that already has that exact value | dropped |
| `stuck` | the same value across three or more entries | kept, flagged |

A stuck odometer does not inflate distance, but it poisons everything computed
per kilometre: litres bought during that stretch land on kilometres that were
never recorded, and the interval looks impossibly expensive or cheap. Flagging
it is how you stop averaging that into the fleet total.

**Two cost-per-kilometre numbers, kept apart.** Spend for the period over
kilometres for the period is the honest running cost. All spend over the whole
odometer is the number that makes a bad month disappear into history. The
report shows both, labelled, because they get quoted interchangeably.

**Fuel intervals outside 3-60 L/100 km are reported, not averaged.** A single
transposed odometer value on a receipt creates a 40,000 km interval at 0.1
L/100 km. Showing it beats smoothing it.

**Maintenance is due at whichever comes first, kilometres or date.** A rule with
no service record reports `no record` rather than `ok`, so a missing history
never reads as a pass.

## Using it on your own data

The functions take plain dataclasses, so any source fits: a CSV export, a
spreadsheet, an app database.

```python
from datetime import date
from fleet_metrics import Reading, Fill, distance_summary, fuel_summary

readings = [Reading("VAN-01", date(2025, 1, 1), 60_000),
            Reading("VAN-01", date(2025, 1, 8), 60_480)]

summary = distance_summary(readings, "VAN-01")
print(summary.clean_km, summary.anomalies)

fuel = fuel_summary([Fill("VAN-01", date(2025, 1, 8), 58.0, 797.50)], "VAN-01",
                    summary.clean_km)
print(fuel.l_per_100km)
```

## Layout

| file | what it holds |
| --- | --- |
| `fleet_metrics.py` | audit, distance, fuel, cost per km, maintenance, expiry, table rendering |
| `sample_data.py` | seeded synthetic fleet, with the mistakes planted on purpose |
| `demo.py` | the report |
| `test_fleet_metrics.py` | 25 tests, standard library `unittest` |
| `test_edge_cases.py` | 10 more: shuffled logs, empty logs, reset odometers, band edges, narrowed due-soon windows |
| `test_demo_smoke.py` | 3: the demo runs and prints every section |
| `test_audit_limits.py` | 4: the stuck and km-per-day thresholds, and their boundaries |

## About the data

Everything here is generated from a fixed seed by `sample_data.py`. No real
vehicle, plate, driver, supplier or company appears anywhere in this repo, and
none of the numbers came from a real fleet. That is deliberate: the tooling is
the thing worth sharing.

Amounts carry no currency. Feed it whatever you use.

## Next

- Loaders for CSV and Excel exports, so the demo data can be swapped for a file.
- A `--since` window so a report can cover a month instead of a whole log.
- Service intervals per vehicle class rather than one global rule set.

## License

MIT. See `LICENSE`.
