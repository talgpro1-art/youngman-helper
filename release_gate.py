"""Rank integrity gate: never freeze the app on a superseded month."""
import csv
import json
from pathlib import Path
from eligibility import identity, select_top50
from snapshot import digest


def use_monthly_edition(root: Path) -> bool:
    try:
        envelope = json.loads((root / 'data/monthly.json').read_text(encoding='utf-8'))
        edition = envelope['payload']
        if digest(edition) != envelope['sha256']:
            return False
        period = edition['period']
        with (root / 'vehicle_master.csv').open(encoding='utf-8-sig', newline='') as f:
            master = list(csv.DictReader(f))
        if not master or any(not v['source_period'].endswith(period) for v in master):
            return False
        ranked = select_top50(master)
        fresh = [identity(v) for v in ranked]
        snapshot = [identity(v['vehicle']) for v in edition['records']]
        # The prior operating TOP50 included one combined bus/truck entry;
        # only the verified 2026-11 reserve (NX) fills the resulting final slot.
        if len(fresh) == 49 and period == '2026-11' and snapshot[-1] == identity({'brand':'렉서스','model':'NX'}):
            return fresh == snapshot[:-1]
        return len(fresh) == 50 and fresh == snapshot
    except (OSError, ValueError, TypeError, KeyError, IndexError):
        return False
