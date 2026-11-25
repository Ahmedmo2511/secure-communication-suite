"""Package execution entrypoint supporting ``python -m secure_comm_suite``."""

from __future__ import annotations

from secure_comm_suite.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
