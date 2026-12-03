from __future__ import annotations

import ctypes
import os
import subprocess

from PyQt5 import QtCore, QtWidgets

from .runtime import STATE, stop_process


class X11:
    def __init__(self) -> None:
        self.lib = ctypes.CDLL("libX11.so.6")
        pointer, integer, window = ctypes.c_void_p, ctypes.c_int, ctypes.c_ulong
        self.lib.XOpenDisplay.argtypes, self.lib.XOpenDisplay.restype = [ctypes.c_char_p], pointer
        self.display = self.lib.XOpenDisplay(None)
        if not self.display:
            raise RuntimeError("The X11 terminal connection could not be opened.")
        self.lib.XQueryTree.argtypes = [pointer, window, ctypes.POINTER(window), ctypes.POINTER(window),
                                       ctypes.POINTER(ctypes.POINTER(window)), ctypes.POINTER(ctypes.c_uint)]
        self.lib.XFree.argtypes = [pointer]
        self.lib.XResizeWindow.argtypes = [pointer, window, ctypes.c_uint, ctypes.c_uint]
        self.lib.XSetInputFocus.argtypes = [pointer, window, integer, window]
        self.lib.XSync.argtypes = [pointer, integer]
        self.lib.XCloseDisplay.argtypes = [pointer]
        self.lib.XSetErrorHandler.argtypes = [pointer]
        self.lib.XSetErrorHandler.restype = pointer
        handler = ctypes.CFUNCTYPE(integer, pointer, pointer)

        def x_error(display, event):
            if display == self.display:
                # The native child can vanish between querying its ID and resizing or focusing it.
                print("Embedded terminal window changed before an X11 request completed.", flush=True)
                return 0
            return handler(self.previous_handler)(display, event) if self.previous_handler else 0

        self.error_handler = handler(x_error)
        self.previous_handler = self.lib.XSetErrorHandler(ctypes.cast(self.error_handler, pointer))

    def child(self, parent: int) -> int | None:
        root, owner = ctypes.c_ulong(), ctypes.c_ulong()
        children = ctypes.POINTER(ctypes.c_ulong)()
        count = ctypes.c_uint()
        ok = self.lib.XQueryTree(self.display, parent, ctypes.byref(root), ctypes.byref(owner),
                                  ctypes.byref(children), ctypes.byref(count))
        try:
            return int(children[0]) if ok and count.value == 1 else None
        finally:
            if children:
                self.lib.XFree(children)

    def resize(self, parent: int, width: int, height: int) -> None:
        child = self.child(parent)
        if child:
            self.lib.XResizeWindow(self.display, child, max(width, 10), max(height, 10))
            self.lib.XSync(self.display, 0)

    def focus(self, parent: int) -> None:
        child = self.child(parent)
        if child:
            self.lib.XSetInputFocus(self.display, child, 2, 0)
            self.lib.XSync(self.display, 0)

    def close(self) -> None:
        self.lib.XCloseDisplay(self.display)
        self.lib.XSetErrorHandler(self.previous_handler)


class TerminalPane(QtWidgets.QWidget):
    def __init__(self, x11: X11, parent: QtWidgets.QWidget):
        super().__init__(parent)
        self.x11 = x11
        self.setAttribute(QtCore.Qt.WA_NativeWindow)
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        self.process: subprocess.Popen | None = None

    def start(self, command: list[str], node: str) -> None:
        parent_id = int(self.winId())
        env = {k: os.environ[k] for k in ("PATH", "DISPLAY", "XAUTHORITY", "HOME", "LANG")
               if k in os.environ}
        with (STATE / "logs" / f"terminal-{node}.log").open("ab") as log:
            self.process = subprocess.Popen(
                ["xterm", "-into", str(parent_id), "+lc", "-u8", "-fa", "monospace", "-fs", "11",
                 "-bg", "#111722", "-fg", "#e7ebf2", "-cr", "#a9d8ff", "+sb",
                 "-xrm", "XTerm*allowWindowOps: false",
                 "-xrm", "XTerm*allowTitleOps: false",
                 "-xrm", "XTerm*allowPasteControls: false",
                 "-xrm", "XTerm*selectToClipboard: true",
                 "-e", *command],
                env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        QtCore.QTimer.singleShot(500, self.sync_size)

    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def sync_size(self) -> None:
        if self.running() and self.isVisible():
            ratio = self.devicePixelRatioF()
            self.x11.resize(int(self.winId()), round(self.width() * ratio), round(self.height() * ratio))

    def resizeEvent(self, event: QtCore.QEvent) -> None:
        super().resizeEvent(event)
        self.sync_size()

    def focus_native(self) -> None:
        if self.running() and self.isVisible():
            self.x11.focus(int(self.winId()))

    def stop(self) -> None:
        stop_process(self.process)
