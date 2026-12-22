"""Thin root entrypoint delegating to delivery_sla.cli.main."""

from __future__ import annotations

import sys

from delivery_sla.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
