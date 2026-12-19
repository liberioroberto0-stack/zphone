#!/usr/bin/env python3
"""ZPhone cross-platform launcher (GTK 4 on Linux, Qt 6 on Windows or --qt).

Usage:
  ./run.py             # Run native UI (GTK 4 on Linux, Qt 6 on Windows)
  ./run.py --demo      # Run in local demo mode
  ./run.py --minimized # Start minimized to system tray
  ./run.py --qt        # Force Qt 6 UI on Linux (requires PySide6)
"""

import sys


def main() -> int:
    args = sys.argv[1:]
    if sys.platform == "win32" or "--qt" in args:
        from zphone.qt_ui.app_qt import main_qt
        return main_qt(args)
    from zphone.app import main as main_gtk
    return main_gtk(args)


if __name__ == "__main__":
    raise SystemExit(main())
