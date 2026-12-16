#!/usr/bin/env python3
"""Verify a bundled desktop app stays alive through startup in an empty profile."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

exe = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory(prefix="virtdeck-frozen-") as directory:
    env = dict(os.environ, APPDATA=directory, XDG_CONFIG_HOME=directory,
               QT_QPA_PLATFORM="windows" if sys.platform == "win32" else "offscreen")
    process = subprocess.Popen([str(exe)], cwd=directory, env=env)
    try:
        try:
            code = process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            print("Bundled application survived startup for 10 seconds")
        else:
            raise SystemExit(f"Bundled application exited during startup: {code}")
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
            user32.FindWindowW.restype = wintypes.HWND
            window = user32.FindWindowW(None, "VirtDeck")
            if not window:
                raise SystemExit("Bundled app did not create its main window")
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND,
                                                       ctypes.POINTER(wintypes.DWORD)]
            user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
            if pid.value != process.pid:
                raise SystemExit("Main window belongs to another process")
            user32.IsWindowVisible.argtypes = [wintypes.HWND]
            if not user32.IsWindowVisible(window):
                raise SystemExit("Bundled app main window is not visible")
            result = ctypes.c_size_t()
            user32.SendMessageTimeoutW.argtypes = [
                wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
                wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
            if not user32.SendMessageTimeoutW(window, 0, 0, 0, 2, 3000,
                                              ctypes.byref(result)):
                raise SystemExit("Bundled app main window is unresponsive")
            # WM_CLOSE intentionally minimizes to the tray. Use the app's
            # Ctrl+Q action to exercise its actual exit path instead.
            user32.SetForegroundWindow.argtypes = [wintypes.HWND]
            if not user32.SetForegroundWindow(window):
                raise SystemExit("Could not focus bundled app for Ctrl+Q")
            user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE,
                                          wintypes.DWORD, ctypes.c_size_t]
            user32.keybd_event(0x11, 0, 0, 0)  # Ctrl down
            user32.keybd_event(0x51, 0, 0, 0)  # Q down
            user32.keybd_event(0x51, 0, 2, 0)  # Q up
            user32.keybd_event(0x11, 0, 2, 0)  # Ctrl up
            if process.wait(timeout=15) != 0:
                raise SystemExit("Bundled app failed during normal shutdown")
            print("Bundled main window is visible, responsive, and closes normally")
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
