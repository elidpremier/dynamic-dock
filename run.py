#!/usr/bin/env python3
"""Lanceur utilisé par l'installateur (le paquet est copié à côté)."""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for candidate in (HERE, HERE / "src", HERE / "lib"):
    if (candidate / "dynamic_dock").is_dir():
        sys.path.insert(0, str(candidate))
        break

from dynamic_dock.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
