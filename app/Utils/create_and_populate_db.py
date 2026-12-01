"""Legacy entrypoint — re-exports the dual-cadence orchestrator.

Prefer::

    python main.py --cadence monthly|yearly --month YYYY-MM
"""

from __future__ import annotations

from app.orchestrator import build_parser, main, run_pipeline

__all__ = ["build_parser", "main", "run_pipeline"]


if __name__ == "__main__":
    raise SystemExit(main())
