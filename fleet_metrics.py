"""Fleet metrics: distance, fuel economy, cost per kilometre, maintenance due.

Standard library only. Records are plain dataclasses, so the same functions
work whether the numbers come from a fuel-card export, a spreadsheet or an app.

The interesting part is not the arithmetic, it is the data hygiene. Odometer
logs from real fleets arrive with repeated readings, typed-in mistakes and
duplicate fuel receipts. Taking the last reading minus the first quietly turns
all of that into fake kilometres, so every distance here is built from audited
readings and reports what it had to throw away.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Iterable, Sequence

DEFAULT_DUE_SOON_KM = 500
DEFAULT_DUE_SOON_DAYS = 14
DEFAULT_EXPIRY_WARN_DAYS = 30


# --------------------------------------------------------------------------
# Records
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Reading:
    """One odometer reading for one vehicle."""

    vehicle: str
    day: date
    odometer_km: int
    source: str = "log"


@dataclass(frozen=True)
class Fill:
    """One fuel purchase."""

    vehicle: str
    day: date
    liters: float
    cost: float
    odometer_km: int | None = None


@dataclass(frozen=True)
class Expense:
    """One expense that is not fuel (service, tyres, road fees, ...)."""

    vehicle: str
    day: date
    amount: float
    category: str


@dataclass(frozen=True)
class Anomaly:
    vehicle: str
    day: date
    kind: str  # "backwards" | "duplicate" | "stuck"
    detail: str


# --------------------------------------------------------------------------
# Odometer audit
# --------------------------------------------------------------------------

@dataclass
class DistanceSummary:
    vehicle: str
    naive_km: int
    clean_km: int
    accepted_readings: int
    anomalies: list[Anomaly] = field(default_factory=list)

    @property
    def inflation_km(self) -> int:
        return self.naive_km - self.clean_km

    @property
    def inflation_pct(self) -> float:
        if self.naive_km == 0:
            return 0.0
        return round(100.0 * self.inflation_km / self.naive_km, 1)


def audit_readings(
    readings: Iterable[Reading],
    *,
    stuck_run: int = 3,
    max_km_per_day: float = 1500.0,
) -> tuple[list[Reading], list[Anomaly]]:
    """Return the readings that can be trusted, plus what was dropped and why.

    Four failure modes are handled, all seen in real logs:

    * a reading lower than one already accepted (typo, missing digit, or a
      reset odometer) is flagged ``backwards`` and dropped;
    * a step that implies more than ``max_km_per_day`` since the previous
      accepted reading is flagged ``jump`` and dropped, because one stray digit
      turns into hundreds of thousands of phantom kilometres;
    * the same odometer value repeated across ``stuck_run`` or more consecutive
      entries is flagged ``stuck``: the distance is fine, but that stretch
      carries no information and its fuel numbers cannot be trusted;
    * an entry on a day that already has the same odometer is flagged
      ``duplicate`` and dropped (double-entered receipt).
    """

    ordered = sorted(readings, key=lambda r: (r.vehicle, r.day, r.odometer_km))
    accepted: list[Reading] = []
    anomalies: list[Anomaly] = []
    seen_days: dict[tuple[str, date], int] = {}

    for reading in ordered:
        key = (reading.vehicle, reading.day)
        if key in seen_days and seen_days[key] == reading.odometer_km:
            anomalies.append(
                Anomaly(reading.vehicle, reading.day, "duplicate",
                        f"odometer {reading.odometer_km:,} already recorded that day")
            )
            continue

        same_vehicle = [r for r in accepted if r.vehicle == reading.vehicle]
        if same_vehicle and reading.odometer_km < same_vehicle[-1].odometer_km:
            anomalies.append(
                Anomaly(reading.vehicle, reading.day, "backwards",
                        f"{reading.odometer_km:,} is below the previous "
                        f"{same_vehicle[-1].odometer_km:,}")
            )
            continue

        if same_vehicle:
            previous = same_vehicle[-1]
            days = max((reading.day - previous.day).days, 1)
            km_per_day = (reading.odometer_km - previous.odometer_km) / days
            if km_per_day > max_km_per_day:
                anomalies.append(
                    Anomaly(reading.vehicle, reading.day, "jump",
                            f"{reading.odometer_km - previous.odometer_km:,} km "
                            f"in {days} day(s) is not plausible")
                )
                continue

        if same_vehicle and reading.odometer_km == same_vehicle[-1].odometer_km:
            streak = 1
            for previous in reversed(same_vehicle[:-1]):
                if previous.odometer_km == reading.odometer_km:
                    streak += 1
                else:
                    break
            already_flagged = any(
                a.kind == "stuck" and a.vehicle == reading.vehicle
                for a in anomalies
            )
            if streak >= stuck_run and not already_flagged:
                anomalies.append(
                    Anomaly(reading.vehicle, reading.day, "stuck",
                            f"odometer held at {reading.odometer_km:,} for "
                            f"{streak} consecutive entries")
                )

        seen_days[key] = reading.odometer_km
        accepted.append(reading)

    return accepted, anomalies


def latest_odometer(readings: Sequence[Reading], vehicle: str) -> int | None:
    """The newest reading that survived the audit.

    Never take ``max()`` over the raw log: one stray digit wins that contest.
    """

    accepted, _ = audit_readings([r for r in readings if r.vehicle == vehicle])
    return accepted[-1].odometer_km if accepted else None


def distance_summary(readings: Sequence[Reading], vehicle: str) -> DistanceSummary:
    """Distance for one vehicle, computed two ways.

    ``naive_km`` is last reading minus first, the number a spreadsheet formula
    gives. ``clean_km`` adds up the positive steps between audited readings,
    which is what the vehicle actually covered.
    """

    mine = [r for r in readings if r.vehicle == vehicle]
    if not mine:
        return DistanceSummary(vehicle, 0, 0, 0, [])

    # What a spreadsheet does: last reading minus first, no questions asked.
    raw = sorted(mine, key=lambda r: r.day)
    naive = raw[-1].odometer_km - raw[0].odometer_km

    accepted, anomalies = audit_readings(mine)
    if len(accepted) < 2:
        return DistanceSummary(vehicle, naive, 0, len(accepted), anomalies)

    clean = sum(
        b.odometer_km - a.odometer_km
        for a, b in zip(accepted, accepted[1:])
        if b.odometer_km > a.odometer_km
    )
    return DistanceSummary(vehicle, naive, clean, len(accepted), anomalies)


# --------------------------------------------------------------------------
# Fuel
# --------------------------------------------------------------------------

@dataclass
class FuelSummary:
    vehicle: str
    fills: int
    liters: float
    cost: float
    distance_km: int

    @property
    def l_per_100km(self) -> float | None:
        if self.distance_km <= 0:
            return None
        return round(100.0 * self.liters / self.distance_km, 1)

    @property
    def cost_per_liter(self) -> float | None:
        if self.liters <= 0:
            return None
        return round(self.cost / self.liters, 2)


def fuel_summary(fills: Sequence[Fill], vehicle: str, distance_km: int) -> FuelSummary:
    mine = [f for f in fills if f.vehicle == vehicle]
    return FuelSummary(
        vehicle=vehicle,
        fills=len(mine),
        liters=round(sum(f.liters for f in mine), 1),
        cost=round(sum(f.cost for f in mine), 2),
        distance_km=distance_km,
    )


def interval_economy(
    fills: Sequence[Fill],
    *,
    min_l_per_100km: float = 3.0,
    max_l_per_100km: float = 60.0,
) -> list[tuple[Fill, float]]:
    """L/100 km between consecutive fills that carry an odometer value.

    Intervals outside the plausible band are returned too, so a report can
    show them as suspect instead of averaging them into the total.
    """

    with_odo = sorted(
        (f for f in fills if f.odometer_km is not None),
        key=lambda f: (f.vehicle, f.day),
    )
    out: list[tuple[Fill, float]] = []
    previous: dict[str, Fill] = {}
    for fill in with_odo:
        prev = previous.get(fill.vehicle)
        previous[fill.vehicle] = fill
        if prev is None or prev.odometer_km is None:
            continue
        km = fill.odometer_km - prev.odometer_km
        if km <= 0 or fill.liters <= 0:
            continue
        out.append((fill, round(100.0 * fill.liters / km, 1)))
    return out


def implausible_intervals(
    fills: Sequence[Fill],
    *,
    min_l_per_100km: float = 3.0,
    max_l_per_100km: float = 60.0,
) -> list[tuple[Fill, float]]:
    return [
        (fill, value)
        for fill, value in interval_economy(fills)
        if value < min_l_per_100km or value > max_l_per_100km
    ]


# --------------------------------------------------------------------------
# Cost per kilometre
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class CostPerKm:
    label: str
    spend: float
    distance_km: int

    @property
    def value(self) -> float | None:
        if self.distance_km <= 0:
            return None
        return round(self.spend / self.distance_km, 2)


def cost_per_km(label: str, spend: float, distance_km: int) -> CostPerKm:
    return CostPerKm(label=label, spend=round(spend, 2), distance_km=distance_km)


def period_vs_lifetime(
    period_spend: float,
    period_km: int,
    lifetime_spend: float,
    lifetime_km: int,
) -> tuple[CostPerKm, CostPerKm]:
    """The two numbers that get confused in fleet reports.

    ``period`` divides this period's spend by this period's kilometres, which
    is the honest running cost. ``lifetime`` divides all recorded spend by all
    recorded kilometres and moves slowly, so it hides a bad month.
    """

    return (
        cost_per_km("period", period_spend, period_km),
        cost_per_km("lifetime", lifetime_spend, lifetime_km),
    )


# --------------------------------------------------------------------------
# Maintenance and document expiry
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class MaintenanceRule:
    name: str
    every_km: int | None = None
    every_days: int | None = None


@dataclass(frozen=True)
class ServiceRecord:
    name: str
    day: date
    odometer_km: int


@dataclass
class MaintenanceItem:
    vehicle: str
    name: str
    due_km: int | None
    km_remaining: int | None
    due_day: date | None
    days_remaining: int | None
    status: str  # "overdue" | "due soon" | "ok"


def maintenance_status(
    vehicle: str,
    odometer_km: int,
    last_service: dict[str, ServiceRecord],
    rules: Sequence[MaintenanceRule],
    today: date,
    *,
    due_soon_km: int = DEFAULT_DUE_SOON_KM,
    due_soon_days: int = DEFAULT_DUE_SOON_DAYS,
) -> list[MaintenanceItem]:
    """For each rule, when it is next due by kilometres and by date.

    Whichever limit lands first wins, which is how a service interval works in
    practice: 10,000 km or 6 months.
    """

    items: list[MaintenanceItem] = []
    for rule in rules:
        record = last_service.get(rule.name)
        due_km = km_remaining = due_day = days_remaining = None

        if rule.every_km is not None and record is not None:
            due_km = record.odometer_km + rule.every_km
            km_remaining = due_km - odometer_km
        if rule.every_days is not None and record is not None:
            due_day = record.day + timedelta(days=rule.every_days)
            days_remaining = (due_day - today).days

        checks = []
        if km_remaining is not None:
            checks.append(km_remaining <= 0 or km_remaining <= due_soon_km)
            overdue = km_remaining <= 0
        else:
            overdue = False
        if days_remaining is not None:
            checks.append(days_remaining <= 0 or days_remaining <= due_soon_days)
            overdue = overdue or days_remaining <= 0
        if record is None:
            status = "no record"
        elif overdue:
            status = "overdue"
        elif any(checks):
            status = "due soon"
        else:
            status = "ok"

        items.append(
            MaintenanceItem(vehicle, rule.name, due_km, km_remaining,
                            due_day, days_remaining, status)
        )
    return items


def expiry_status(day: date, today: date, *, warn_days: int = DEFAULT_EXPIRY_WARN_DAYS) -> str:
    """Bucket for a licence, permit or insurance expiry date."""

    remaining = (day - today).days
    if remaining < 0:
        return "expired"
    if remaining <= warn_days:
        return "expiring"
    return "valid"


# --------------------------------------------------------------------------
# Plain-text rendering
# --------------------------------------------------------------------------

def format_table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    cells = [[str(c) for c in row] for row in rows]
    widths = [len(h) for h in headers]
    for row in cells:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))
    line = "  ".join(h.ljust(w) for h, w in zip(headers, widths))
    rule = "  ".join("-" * w for w in widths)
    body = [
        "  ".join(cell.ljust(w) for cell, w in zip(row, widths))
        for row in cells
    ]
    return "\n".join([line, rule, *body])
