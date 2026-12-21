"""Run the whole report on synthetic data.

    python3 demo.py

Prints the sections a fleet manager actually asks for: distance, fuel, running
cost, what is due for service, and what paperwork is about to lapse.
"""

from __future__ import annotations

from datetime import timedelta

import sample_data
from fleet_metrics import (
    distance_summary,
    expiry_status,
    format_table,
    fuel_summary,
    implausible_intervals,
    latest_odometer,
    maintenance_status,
    period_vs_lifetime,
)


def heading(text: str) -> None:
    print(f"\n{text}\n{'=' * len(text)}")


def main() -> None:
    readings, fills, expenses, services, permits = sample_data.build()
    today = sample_data.START + timedelta(days=sample_data.DAYS)
    vehicles = list(sample_data.VEHICLES)

    summaries = {v: distance_summary(readings, v) for v in vehicles}
    fuel = {v: fuel_summary(fills, v, summaries[v].clean_km) for v in vehicles}

    heading("Distance (odometer audit)")
    rows = []
    for vehicle in vehicles:
        s = summaries[vehicle]
        rows.append([
            vehicle,
            s.accepted_readings,
            f"{s.naive_km:,}",
            f"{s.clean_km:,}",
            f"{s.inflation_km:,}",
            f"{s.inflation_pct}%",
        ])
    total_clean = sum(s.clean_km for s in summaries.values())
    rows.append(["fleet", "", "", f"{total_clean:,}", "", ""])
    print(format_table(
        ["vehicle", "readings", "last-first", "audited", "error km", "error %"],
        rows,
    ))

    heading("Rejected readings")
    rows = []
    for vehicle in vehicles:
        for anomaly in summaries[vehicle].anomalies:
            rows.append([vehicle, anomaly.day.isoformat(), anomaly.kind, anomaly.detail])
    print(format_table(["vehicle", "day", "kind", "why"], rows) if rows else "none")

    heading("Fuel")
    rows = []
    for vehicle in vehicles:
        f = fuel[vehicle]
        rows.append([
            vehicle,
            f.fills,
            f"{f.liters:,.1f}",
            f"{f.cost:,.2f}",
            f"{f.distance_km:,}",
            f"{f.l_per_100km}" if f.l_per_100km is not None else "-",
            f"{f.cost_per_liter}" if f.cost_per_liter is not None else "-",
        ])
    print(format_table(
        ["vehicle", "fills", "litres", "fuel cost", "km", "L/100km", "cost/L"],
        rows,
    ))

    suspect = implausible_intervals(fills)
    heading("Fuel intervals outside the plausible band")
    if suspect:
        print(format_table(
            ["vehicle", "day", "L/100km"],
            [[fill.vehicle, fill.day.isoformat(), value] for fill, value in suspect],
        ))
    else:
        print("none")

    heading("Running cost per kilometre")
    rows = []
    for vehicle in vehicles:
        spend = fuel[vehicle].cost + sum(
            e.amount for e in expenses if e.vehicle == vehicle
        )
        period, lifetime = period_vs_lifetime(
            spend,
            summaries[vehicle].clean_km,
            spend,
            latest_odometer(readings, vehicle) or 0,
        )
        rows.append([
            vehicle,
            f"{spend:,.2f}",
            f"{period.distance_km:,}",
            f"{period.value}",
            f"{lifetime.distance_km:,}",
            f"{lifetime.value}",
        ])
    print(format_table(
        ["vehicle", "spend", "km in period", "cost/km (period)",
         "odometer", "cost/km (all-time)"],
        rows,
    ))
    print("\nThe all-time column divides this period's spend by the whole odometer,")
    print("which quietly spreads a bad month over every kilometre the vehicle ever")
    print("drove. It is the number that makes a fleet look cheaper than it is.")

    heading("Maintenance due")
    rows = []
    for vehicle in vehicles:
        odometer = latest_odometer(readings, vehicle) or 0
        for item in maintenance_status(
            vehicle,
            odometer,
            services[vehicle],
            sample_data.MAINTENANCE_RULES,
            today,
        ):
            rows.append([
                vehicle,
                item.name,
                f"{item.km_remaining:,}" if item.km_remaining is not None else "-",
                item.due_day.isoformat() if item.due_day else "-",
                f"{item.days_remaining}" if item.days_remaining is not None else "-",
                item.status,
            ])
    print(format_table(
        ["vehicle", "item", "km left", "due by", "days left", "status"],
        rows,
    ))

    heading("Permits and insurance")
    rows = [
        [vehicle, day.isoformat(), expiry_status(day, today)]
        for vehicle, day in permits.items()
    ]
    print(format_table(["vehicle", "expires", "status"], rows))


if __name__ == "__main__":
    main()
