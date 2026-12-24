"""Production entry: validated monthly consultation edition, with no stale ranking fallback."""
from pathlib import Path
import runpy
from release_gate import use_monthly_edition

ROOT = Path(__file__).resolve().parent
if __name__ == '__main__':
    # The established automated ranking/price/news refresh remains authoritative.
    # A new or mismatched ranking switches to the maintained legacy UI until a
    # compatible, independently validated consultation snapshot is supplied.
    script = 'pilot_app.py' if use_monthly_edition(ROOT) else 'legacy_app.py'
    runpy.run_path(str(ROOT / script), run_name='__main__')
