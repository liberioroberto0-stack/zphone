import sys

if __name__ == "__main__":
    args = sys.argv[1:]
    if sys.platform == "win32" or "--qt" in args:
        from .qt_ui.app_qt import main_qt

        raise SystemExit(main_qt(args))
    from .app import main

    raise SystemExit(main(args))
