"""ESMAIRO Trade — launcher (backward compatible entry point).

Run the desktop app::

    python main.py

The application logic now lives in the ``app/`` package (UI) and the
``esmairot/`` package (engine). This file only bootstraps Qt.
"""

from __future__ import annotations

import sys


def main() -> int:
    try:
        from app.main import main as run
    except ImportError as exc:
        print(f"ESMAIRO Trade failed to start: {exc}", file=sys.stderr)
        print("Install dependencies first:  pip install -r requirements.txt",
              file=sys.stderr)
        return 1
    except Exception as exc:  # Qt platform plugins may be missing on servers
        print(f"ESMAIRO Trade cannot open a window here: {exc}", file=sys.stderr)
        print("The engine and tests still work headless:  python -m pytest tests/ -q",
              file=sys.stderr)
        return 1
    return run()


if __name__ == "__main__":
    sys.exit(main())
