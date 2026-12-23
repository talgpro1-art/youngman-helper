"""Offline reference calculation for an option. No connection or input files.

Use synthetic examples here. Only a reviewed aggregate may enter the UI.
The upstream eligibility flag includes combinations available at order time,
regardless of whether the buyer actually ordered a prerequisite.
"""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date
from typing import Iterable

from option_cards import Selection


@dataclass(frozen=True)
class Delivery:
    vehicle_key: str
    delivered_on: date | None  # Actual handover only. No registration or scheduled dates.
    generation: str
    powertrain: str
    trim: str
    option: str
    orderable: bool | None
    standard: bool | None
    selected: bool | None  # Unknown final equipment must never be treated as False.


def summarize(
    rows: Iterable[Delivery], *, through: date, generation: str, powertrain: str,
    trims: tuple[str, ...], option: str,
) -> Selection:
    """Count distinct deliveries in (one calendar year ago, through], inclusive of today."""
    year = through.year - 1
    cutoff = through.replace(year=year, day=min(through.day, monthrange(year, through.month)[1]))
    by_vehicle: dict[str, Delivery | None] = {}
    for row in rows:
        if not row.vehicle_key.strip() or row.option != option or row.delivered_on is None:
            continue
        if not cutoff < row.delivered_on <= through:
            continue
        # Identical copies count once. Inconsistent final records need upstream review.
        if by_vehicle.setdefault(row.vehicle_key, row) != row:
            by_vehicle[row.vehicle_key] = None

    eligible = selected = 0
    for row in by_vehicle.values():
        if not row or row.generation != generation or row.powertrain != powertrain or row.trim not in trims:
            continue
        if row.orderable is not True or row.standard is not False or type(row.selected) is not bool:
            continue
        eligible += 1
        selected += int(row.selected)
    return Selection(eligible, selected)
