"""Tests for fleet_metrics. Run with: python3 -m unittest -v"""

from __future__ import annotations

import unittest
from datetime import date, timedelta

import sample_data
from fleet_metrics import (
    Expense,
    Fill,
    MaintenanceRule,
    Reading,
    ServiceRecord,
    audit_readings,
    distance_summary,
    expiry_status,
    fuel_summary,
    implausible_intervals,
    latest_odometer,
    maintenance_status,
    period_vs_lifetime,
)

D = date(2025, 1, 1)


def days(n: int) -> date:
    return D + timedelta(days=n)


class AuditTest(unittest.TestCase):
    def test_clean_log_is_kept_whole(self):
        readings = [Reading("A", days(i), 1_000 + i * 100) for i in range(5)]
        accepted, anomalies = audit_readings(readings)
        self.assertEqual(len(accepted), 5)
        self.assertEqual(anomalies, [])

    def test_backwards_reading_is_dropped(self):
        readings = [
            Reading("A", days(0), 10_000),
            Reading("A", days(1), 10_400),
            Reading("A", days(2), 1_040),  # dropped digit
            Reading("A", days(3), 10_800),
        ]
        accepted, anomalies = audit_readings(readings)
        self.assertEqual([r.odometer_km for r in accepted], [10_000, 10_400, 10_800])
        self.assertEqual(anomalies[0].kind, "backwards")

    def test_implausible_jump_is_dropped(self):
        readings = [
            Reading("A", days(0), 10_000),
            Reading("A", days(1), 10_300),
            Reading("A", days(1), 310_300),  # extra digits, same day
        ]
        accepted, anomalies = audit_readings(readings)
        self.assertEqual([r.odometer_km for r in accepted], [10_000, 10_300])
        self.assertEqual(anomalies[0].kind, "jump")

    def test_two_readings_on_one_day_are_fine_when_plausible(self):
        readings = [
            Reading("A", days(0), 10_000),
            Reading("A", days(1), 10_200),
            Reading("A", days(1), 10_450),
        ]
        accepted, anomalies = audit_readings(readings)
        self.assertEqual(len(accepted), 3)
        self.assertEqual(anomalies, [])

    def test_duplicate_reading_is_dropped(self):
        readings = [
            Reading("A", days(0), 10_000),
            Reading("A", days(1), 10_400),
            Reading("A", days(1), 10_400),
        ]
        accepted, anomalies = audit_readings(readings)
        self.assertEqual(len(accepted), 2)
        self.assertEqual(anomalies[0].kind, "duplicate")

    def test_stuck_odometer_is_flagged_once(self):
        readings = [Reading("A", days(0), 10_000)]
        readings += [Reading("A", days(i), 10_000) for i in range(1, 6)]
        accepted, anomalies = audit_readings(readings)
        stuck = [a for a in anomalies if a.kind == "stuck"]
        self.assertEqual(len(stuck), 1)
        self.assertEqual(len(accepted), 6)

    def test_vehicles_are_audited_separately(self):
        readings = [
            Reading("A", days(0), 50_000),
            Reading("B", days(0), 10_000),
            Reading("A", days(1), 50_400),
            Reading("B", days(1), 10_300),
        ]
        accepted, anomalies = audit_readings(readings)
        self.assertEqual(len(accepted), 4)
        self.assertEqual(anomalies, [])


class DistanceTest(unittest.TestCase):
    def test_naive_and_clean_differ_on_a_bad_last_reading(self):
        readings = [Reading("A", days(i), 10_000 + i * 200) for i in range(5)]
        readings.append(Reading("A", days(4), 210_000))
        summary = distance_summary(readings, "A")
        self.assertEqual(summary.clean_km, 800)
        self.assertEqual(summary.naive_km, 200_000)
        self.assertGreater(summary.inflation_pct, 90)

    def test_distance_is_the_sum_of_steps(self):
        readings = [
            Reading("A", days(0), 10_000),
            Reading("A", days(1), 10_250),
            Reading("A", days(2), 10_900),
        ]
        self.assertEqual(distance_summary(readings, "A").clean_km, 900)

    def test_single_reading_has_no_distance(self):
        summary = distance_summary([Reading("A", days(0), 10_000)], "A")
        self.assertEqual(summary.clean_km, 0)

    def test_latest_odometer_ignores_the_typo(self):
        readings = [
            Reading("A", days(0), 10_000),
            Reading("A", days(1), 10_500),
            Reading("A", days(2), 905_000),
        ]
        self.assertEqual(latest_odometer(readings, "A"), 10_500)


class FuelTest(unittest.TestCase):
    def test_economy_from_distance(self):
        fills = [Fill("A", days(0), 30.0, 400.0), Fill("A", days(3), 30.0, 400.0)]
        summary = fuel_summary(fills, "A", 500)
        self.assertEqual(summary.liters, 60.0)
        self.assertEqual(summary.l_per_100km, 12.0)
        self.assertEqual(summary.cost_per_liter, 13.33)

    def test_zero_distance_has_no_economy(self):
        summary = fuel_summary([Fill("A", days(0), 30.0, 400.0)], "A", 0)
        self.assertIsNone(summary.l_per_100km)

    def test_implausible_interval_is_reported(self):
        fills = [
            Fill("A", days(0), 40.0, 550.0, 10_000),
            Fill("A", days(3), 40.0, 550.0, 10_300),
            Fill("A", days(6), 40.0, 550.0, 50_300),  # typo on the receipt
        ]
        suspect = implausible_intervals(fills)
        self.assertEqual(len(suspect), 1)
        self.assertEqual(suspect[0][0].day, days(6))


class CostTest(unittest.TestCase):
    def test_period_and_lifetime_differ(self):
        period, lifetime = period_vs_lifetime(9_000, 2_000, 9_000, 90_000)
        self.assertEqual(period.value, 4.5)
        self.assertEqual(lifetime.value, 0.1)

    def test_no_distance_has_no_cost(self):
        period, _ = period_vs_lifetime(9_000, 0, 9_000, 0)
        self.assertIsNone(period.value)


class MaintenanceTest(unittest.TestCase):
    rules = (MaintenanceRule("engine oil", every_km=10_000, every_days=180),)

    def test_overdue_by_kilometres(self):
        records = {"engine oil": ServiceRecord("engine oil", days(0), 100_000)}
        item = maintenance_status("A", 111_000, records, self.rules, days(30))[0]
        self.assertEqual(item.status, "overdue")
        self.assertEqual(item.km_remaining, -1_000)

    def test_due_soon_by_kilometres(self):
        records = {"engine oil": ServiceRecord("engine oil", days(0), 100_000)}
        item = maintenance_status("A", 109_700, records, self.rules, days(30))[0]
        self.assertEqual(item.status, "due soon")

    def test_overdue_by_date(self):
        records = {"engine oil": ServiceRecord("engine oil", days(0), 100_000)}
        item = maintenance_status("A", 100_100, records, self.rules, days(200))[0]
        self.assertEqual(item.status, "overdue")
        self.assertEqual(item.days_remaining, -20)

    def test_no_record_is_not_a_pass(self):
        item = maintenance_status("A", 100_000, {}, self.rules, days(0))[0]
        self.assertEqual(item.status, "no record")


class ExpiryTest(unittest.TestCase):
    def test_buckets(self):
        today = days(0)
        self.assertEqual(expiry_status(days(-1), today), "expired")
        self.assertEqual(expiry_status(days(10), today), "expiring")
        self.assertEqual(expiry_status(days(90), today), "valid")


class SampleDataTest(unittest.TestCase):
    """The demo data must stay fake, stable and rich enough to be interesting."""

    def test_seed_is_reproducible(self):
        first = sample_data.build()
        second = sample_data.build()
        self.assertEqual(first[0], second[0])
        self.assertEqual(first[1], second[1])

    def test_every_vehicle_has_readings_and_fills(self):
        readings, fills, _, _, _ = sample_data.build()
        for vehicle in sample_data.VEHICLES:
            self.assertTrue(any(r.vehicle == vehicle for r in readings))
            self.assertTrue(any(f.vehicle == vehicle for f in fills))

    def test_audit_finds_the_planted_mistakes(self):
        readings, _, _, _, _ = sample_data.build()
        _, anomalies = audit_readings(readings)
        kinds = {a.kind for a in anomalies}
        self.assertEqual(kinds, {"backwards", "jump", "stuck"})

    def test_no_real_looking_identifiers(self):
        readings, fills, expenses, _, _ = sample_data.build()
        for record in [*readings, *fills, *expenses]:
            self.assertIn(record.vehicle, sample_data.VEHICLES)
        for expense in expenses:
            self.assertIsInstance(expense, Expense)


if __name__ == "__main__":
    unittest.main()
