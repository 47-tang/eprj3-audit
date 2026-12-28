#!/usr/bin/env python3
"""Zero-config local entry point for eprj3-audit (no PYTHONPATH or pip install required)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from eprj3_audit.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
