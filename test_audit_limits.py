"""The audit's two thresholds, and the boundaries around them.

The default limits are a judgement call, not a law: a depot shuttle and a
long-haul truck do not move the same kilometres in a day. These tests pin the
knobs so a caller can tighten them without the audit silently changing shape.

Run with: python3 -m unittest -v
"""

from __future__ import annotations

import unittest
from datetime import date, timedelta

from fleet_metrics import Reading, audit_readings

D = date(2025, 1, 1)


def days(n: int) -> date:
    return D + timedelta(days=n)


class StuckRunTest(unittest.TestCase):
    def test_two_identical_entries_flag_when_stuck_run_is_two(self):
        readings = [Reading("A", days(0), 10_000), Reading("A", days(1), 10_000)]
        _, default_anomalies = audit_readings(readings)
        _, tight_anomalies = audit_readings(readings, stuck_run=2)
        self.assertEqual([a for a in default_anomalies if a.kind == "stuck"], [])
        self.assertEqual(len([a for a in tight_anomalies if a.kind == "stuck"]), 1)


class KmPerDayTest(unittest.TestCase):
    def test_limit_is_configurable(self):
        readings = [Reading("A", days(0), 10_000), Reading("A", days(1), 10_400)]
        _, default_anomalies = audit_readings(readings)
        accepted, tight_anomalies = audit_readings(readings, max_km_per_day=300)
        self.assertEqual(default_anomalies, [])
        self.assertEqual([r.odometer_km for r in accepted], [10_000])
        self.assertEqual(tight_anomalies[0].kind, "jump")

    def test_a_step_exactly_at_the_limit_is_kept(self):
        readings = [Reading("A", days(0), 10_000), Reading("A", days(1), 11_500)]
        accepted, anomalies = audit_readings(readings, max_km_per_day=1_500)
        self.assertEqual(len(accepted), 2)
        self.assertEqual(anomalies, [])

    def test_two_entries_on_one_day_count_as_one_day(self):
        # 1,600 km logged twice on the same day is not "800 km/day".
        readings = [Reading("A", days(0), 10_000), Reading("A", days(0), 11_600)]
        accepted, anomalies = audit_readings(readings)
        self.assertEqual([r.odometer_km for r in accepted], [10_000])
        self.assertEqual(anomalies[0].kind, "jump")


if __name__ == "__main__":
    unittest.main()
