"""Edge cases the main suite leaves open.

Run with: python3 -m unittest -v
"""

from __future__ import annotations

import unittest
from datetime import date, timedelta

from fleet_metrics import (
    Fill,
    MaintenanceRule,
    Reading,
    ServiceRecord,
    audit_readings,
    distance_summary,
    expiry_status,
    implausible_intervals,
    interval_economy,
    latest_odometer,
    maintenance_status,
)

D = date(2025, 1, 1)


def days(n: int) -> date:
    return D + timedelta(days=n)


class AuditOrderTest(unittest.TestCase):
    def test_input_order_does_not_change_the_verdict(self):
        shuffled = [
            Reading("A", days(2), 10_800),
            Reading("A", days(0), 10_000),
            Reading("A", days(1), 10_400),
        ]
        accepted, anomalies = audit_readings(shuffled)
        self.assertEqual([r.odometer_km for r in accepted], [10_000, 10_400, 10_800])
        self.assertEqual(anomalies, [])

    def test_empty_log_is_not_an_error(self):
        accepted, anomalies = audit_readings([])
        self.assertEqual(accepted, [])
        self.assertEqual(anomalies, [])

    def test_two_identical_entries_are_not_yet_stuck(self):
        readings = [
            Reading("A", days(0), 10_000),
            Reading("A", days(1), 10_000),
            Reading("A", days(2), 10_200),
        ]
        accepted, anomalies = audit_readings(readings)
        self.assertEqual(len(accepted), 3)
        self.assertEqual([a for a in anomalies if a.kind == "stuck"], [])


class DistanceEdgeTest(unittest.TestCase):
    def test_vehicle_with_no_readings(self):
        summary = distance_summary([Reading("B", days(0), 10_000)], "A")
        self.assertEqual(summary.naive_km, 0)
        self.assertEqual(summary.clean_km, 0)
        self.assertEqual(summary.accepted_readings, 0)
        self.assertIsNone(latest_odometer([Reading("B", days(0), 10_000)], "A"))

    def test_flat_log_does_not_divide_by_zero(self):
        readings = [Reading("A", days(i), 10_000) for i in range(3)]
        summary = distance_summary(readings, "A")
        self.assertEqual(summary.naive_km, 0)
        self.assertEqual(summary.clean_km, 0)
        self.assertEqual(summary.inflation_pct, 0.0)


class IntervalEdgeTest(unittest.TestCase):
    def test_reset_and_missing_odometer_are_skipped(self):
        fills = [
            Fill("A", days(0), 40.0, 550.0, 10_000),
            Fill("A", days(2), 30.0, 400.0, None),   # no odometer on the receipt
            Fill("A", days(3), 40.0, 550.0, 9_000),  # odometer reset
            Fill("A", days(6), 40.0, 550.0, 10_500),
        ]
        economy = interval_economy(fills)
        self.assertEqual(len(economy), 1)
        fill, value = economy[0]
        self.assertEqual(fill.day, days(6))
        self.assertEqual(value, 2.7)

    def test_band_edges_are_not_flagged(self):
        fills = [
            Fill("A", days(0), 1.0, 13.75, 1_000),
            Fill("A", days(1), 30.0, 400.0, 2_000),   # exactly 3.0 L/100 km
            Fill("A", days(2), 60.0, 800.0, 2_100),   # exactly 60.0 L/100 km
        ]
        self.assertEqual(implausible_intervals(fills), [])


class MaintenanceEdgeTest(unittest.TestCase):
    def test_date_only_rule_has_no_kilometre_limit(self):
        rules = (MaintenanceRule("insurance renewal", every_days=365),)
        records = {"insurance renewal": ServiceRecord("insurance renewal", days(0), 100_000)}
        item = maintenance_status("A", 140_000, records, rules, days(300))[0]
        self.assertIsNone(item.due_km)
        self.assertIsNone(item.km_remaining)
        self.assertEqual(item.days_remaining, 65)
        self.assertEqual(item.status, "ok")

    def test_due_soon_window_can_be_narrowed(self):
        rules = (MaintenanceRule("engine oil", every_km=10_000, every_days=180),)
        records = {"engine oil": ServiceRecord("engine oil", days(0), 100_000)}
        default = maintenance_status("A", 109_600, records, rules, days(30))[0]
        narrow = maintenance_status(
            "A", 109_600, records, rules, days(30), due_soon_km=100
        )[0]
        self.assertEqual(default.status, "due soon")
        self.assertEqual(narrow.status, "ok")


class ExpiryEdgeTest(unittest.TestCase):
    def test_warn_window_boundary(self):
        today = days(0)
        self.assertEqual(expiry_status(days(30), today), "expiring")
        self.assertEqual(expiry_status(days(31), today), "valid")


if __name__ == "__main__":
    unittest.main()
