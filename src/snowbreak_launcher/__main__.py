from __future__ import annotations

import os
import sys


def main() -> int:
    smoke_test = "--smoke-test" in sys.argv
    if smoke_test:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"

    if "--apply-update" in sys.argv:
        from snowbreak_launcher.self_update import apply_self_update_from_args

        return apply_self_update_from_args(sys.argv[1:])

    try:
        from snowbreak_launcher.app import SnowbreakLauncherApp, create_application, _asset_path
    except ModuleNotFoundError as exc:
        if exc.name == "PySide6":
            print("PySide6 is not installed yet. Run: python -m pip install -r requirements.txt")
            return 1
        raise

    qt_app = create_application(sys.argv)
    if smoke_test:
        from PySide6.QtGui import QPixmap

        return int(QPixmap(str(_asset_path("images", "background.png"))).isNull())
    window = SnowbreakLauncherApp()
    window.show()
    return qt_app.exec()


if __name__ == "__main__":
    sys.exit(main())
