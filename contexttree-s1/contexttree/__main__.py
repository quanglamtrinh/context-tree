from __future__ import annotations

import os
import signal
import sys
import traceback

from PyQt5 import QtCore, QtWidgets

from .ledger import load_ledger
from .project import load
from .runtime import STATE, Runtime
from .ui import Workspace


def report_and_abort(kind, value, trace) -> None:
    """An unhandled error in an event handler still stops the application, but states its cause first."""
    traceback.print_exception(kind, value, trace)
    sys.stderr.flush()
    os.abort()


def main() -> int:
    sys.excepthook = report_and_abort
    app = QtWidgets.QApplication(sys.argv[:1])
    app.setApplicationName("ContextTree")
    timer = QtCore.QTimer()
    timer.timeout.connect(lambda: None)
    timer.start(250)
    signal.signal(signal.SIGTERM, lambda *_: app.closeAllWindows())
    signal.signal(signal.SIGINT, lambda *_: app.closeAllWindows())
    runtime = None
    try:
        project = load(STATE / "project.json")
        ledger = load_ledger(STATE / "ledger.json")
        runtime = Runtime()
        runtime.start()
        window = Workspace(runtime, project, ledger)
    except (OSError, ValueError, RuntimeError) as error:
        if runtime:
            runtime.close()
        print(f"ContextTree could not start: {error}", file=sys.stderr, flush=True)
        return 2
    window.show()
    if sys.argv[1:] in (
            ["--smoke-native"], ["--smoke-hosted"], ["--smoke-full"], ["--smoke-restart"],
            ["--smoke-composer"], ["--smoke-composer-restart"],
            ["--smoke-s1"], ["--smoke-s1-crash"], ["--smoke-s1-restart"], ["--smoke-wp6"], ["--smoke-model-pin"],
            ["--smoke-cw"], ["--smoke-cw-restart"], ["--smoke-s2"], ["--smoke-s2-restart"], ["--smoke-s2-nav"],
            ["--smoke-s2-update"], ["--smoke-s2-update-restart"], ["--smoke-s2r"], ["--smoke-s2r-restart"],
            ["--smoke-s2r-hooks"], ["--smoke-s2r-review"]):
        sys.path.insert(0, "/app/tests")
        from smoke import start_smoke
        start_smoke(app, window, sys.argv[1])
    elif sys.argv[1:]:
        window.close()
        print("Usage: bash run.sh (see tests/run-smoke.sh for automation)", file=sys.stderr)
        return 2
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
