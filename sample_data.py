"""Synthetic fleet data for the demo.

Every vehicle, date and number here is generated from a fixed seed. Nothing in
this module comes from a real fleet, and nothing in it should be read as one.
The generator deliberately plants the mistakes real logs contain, so the demo
shows the audit doing its job instead of a clean textbook case.
"""

from __future__ import annotations

import random
from datetime import date, timedelta

from fleet_metrics import Expense, Fill, MaintenanceRule, Reading, ServiceRecord

VEHICLES = ("VAN-01", "VAN-02", "PICKUP-03")
START = date(2025, 1, 1)
DAYS = 240
FUEL_PRICE = 13.75  # any currency; the code never assumes one

MAINTENANCE_RULES = (
    MaintenanceRule("engine oil", every_km=10_000, every_days=180),
    MaintenanceRule("tyres", every_km=40_000),
    MaintenanceRule("brake check", every_km=20_000),
)

EXPENSE_SCHEDULE = {
    # vehicle: (category, day offset, amount)
    "VAN-01": [("service", 55, 4_200), ("tyres", 150, 9_800), ("road fees", 20, 1_150)],
    "VAN-02": [("service", 80, 3_750), ("battery", 170, 2_600), ("road fees", 35, 1_150)],
    "PICKUP-03": [("service", 40, 5_100), ("tyres", 190, 11_400), ("road fees", 25, 1_150)],
}


def build(seed: int = 7):
    """Return (readings, fills, expenses, services, permits) for the demo."""

    rng = random.Random(seed)
    readings: list[Reading] = []
    fills: list[Fill] = []
    services: dict[str, dict[str, ServiceRecord]] = {}
    permits: dict[str, date] = {}

    for index, vehicle in enumerate(VEHICLES):
        odometer = rng.randint(60_000, 130_000)
        liters_per_100km = 12.0 + 3.5 * index
        day = START
        service_records: dict[str, ServiceRecord] = {}

        while (day - START).days < DAYS:
            gap = rng.randint(3, 5)
            day = day + timedelta(days=gap)
            if (day - START).days >= DAYS:
                break

            km = rng.randint(180, 420)
            odometer += km
            liters = round(km * liters_per_100km / 100 * rng.uniform(0.92, 1.08), 1)
            fills.append(
                Fill(vehicle, day, liters, round(liters * FUEL_PRICE, 2), odometer)
            )
            readings.append(Reading(vehicle, day, odometer, "fuel card"))

            offset = (day - START).days
            if offset >= 60 + index * 20 and "engine oil" not in service_records:
                service_records["engine oil"] = ServiceRecord(
                    "engine oil", day, odometer
                )
            if offset >= 120 + index * 10 and "brake check" not in service_records:
                service_records["brake check"] = ServiceRecord(
                    "brake check", day, odometer
                )
            if offset >= 185 + index * 5 and "tyres" not in service_records:
                service_records["tyres"] = ServiceRecord("tyres", day, odometer)

        services[vehicle] = service_records
        permits[vehicle] = START + timedelta(days=DAYS + 20 + index * 150)

    _plant_mistakes(rng, readings, fills)
    expenses = _expenses()
    return readings, fills, expenses, services, permits


def _plant_mistakes(rng: random.Random, readings: list[Reading], fills: list[Fill]) -> None:
    """Add the three mistakes every real odometer log has."""

    # 1. A transposed digit, mid-log: a reading below the one before it.
    target = next(r for r in readings if r.vehicle == "VAN-01" and (r.day - START).days > 100)
    readings.append(Reading("VAN-01", target.day, target.odometer_km // 10,
                            "fuel card"))

    # 2. An odometer that stops moving for a stretch, with fills still coming in.
    stuck = next(r for r in readings if r.vehicle == "VAN-02" and (r.day - START).days > 150)
    for offset in (1, 2, 3, 4):
        readings.append(
            Reading("VAN-02", stuck.day + timedelta(days=offset), stuck.odometer_km,
                    "fuel card")
        )

    # 3. A double-entered receipt: same day, same litres, same odometer.
    duplicate = next(f for f in fills if f.vehicle == "VAN-02" and (f.day - START).days > 60)
    fills.append(duplicate)

    # 4. A receipt with a transposed odometer value: the interval after it looks
    #    impossibly cheap per litre.
    wrong = next(f for f in fills if f.vehicle == "VAN-01" and (f.day - START).days > 130)
    fills.append(
        Fill(wrong.vehicle, wrong.day + timedelta(days=3), 52.0, 715.0,
             (wrong.odometer_km or 0) + 40_000)
    )

    # 5. One stray digit in the newest reading, the one a spreadsheet trusts most.
    last = max((r for r in readings if r.vehicle == "PICKUP-03"), key=lambda r: r.day)
    readings.append(Reading("PICKUP-03", last.day, last.odometer_km + 300_000, "fuel card"))


def _expenses() -> list[Expense]:
    out: list[Expense] = []
    for vehicle, items in EXPENSE_SCHEDULE.items():
        for category, offset, amount in items:
            out.append(Expense(vehicle, START + timedelta(days=offset), amount, category))
    return out
