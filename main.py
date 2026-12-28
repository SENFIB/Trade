"""ESMAIRO Trade — launcher (CLI first, GUI on demand).

Headless tools (no window, no Qt needed)::

    python main.py --smoke                      # full pipeline self-test
    python main.py --analyze-csv data.csv --timeframe 15m
    python main.py --version

Desktop app::

    python main.py
"""

from __future__ import annotations

import sys

CLI_FLAGS = {"--smoke", "--analyze-csv", "--version", "-h", "--help"}


def main() -> int:
    argv = sys.argv[1:]
    if any(a in CLI_FLAGS or a.startswith("--analyze-csv=") for a in argv):
        from esmairot.cli import main as cli_main

        return cli_main(argv)
    try:
        from app.main import main as run
    except ImportError as exc:
        print(f"ESMAIRO Trade failed to start: {exc}", file=sys.stderr)
        print("Install dependencies first:  pip install -r requirements.txt",
              file=sys.stderr)
        return 1
    except Exception as exc:  # Qt platform plugins may be missing on servers
        print(f"ESMAIRO Trade cannot open a window here: {exc}", file=sys.stderr)
        print("Headless tools still work:  python main.py --smoke",
              file=sys.stderr)
        return 1
    return run()


if __name__ == "__main__":
    sys.exit(main())
