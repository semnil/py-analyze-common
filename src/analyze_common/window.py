"""Setup of the consumer's process and window for one OS; each function does nothing on the other OSes."""

import atexit
import faulthandler
import sys

_QUIT_LIMIT_SEC = 5
_SPI_GETWORKAREA = 0x0030
_DPI_AT_100_PERCENT = 96


def set_app_user_model_id(app_id: str) -> None:
    """Set the process's AppUserModelID, by which the Windows taskbar groups windows and takes the icon embedded in
    the EXE (without it, the Python runtime's default ID is used and the taskbar shows no app icon)."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)


def centered_window_position(width: int, height: int) -> tuple[int | None, int | None]:
    """Return the ``x`` and ``y`` of ``webview.create_window()`` that put a window of ``width`` x ``height`` in the
    middle of the primary display's work area (the display without the taskbar) on Windows, and ``(None, None)`` on
    the other OSes, where pywebview places the window.

    All four values are in pixels at a display scale of 100%, the unit ``create_window()`` takes them in. The work
    area is taken in the unit the process sees it in, so a process that is not DPI aware and a system DPI aware one
    get the same position. A window wider or taller than the work area starts at the work area's left or top edge.
    When Windows does not give the work area, the cause is reported on stderr and the result is ``(None, None)``.
    """
    if sys.platform != "win32":
        return None, None
    import ctypes

    class Rect(ctypes.Structure):
        _fields_ = [(name, ctypes.c_long) for name in ("left", "top", "right", "bottom")]

    user32 = ctypes.windll.user32
    work = Rect()
    if not user32.SystemParametersInfoW(_SPI_GETWORKAREA, 0, ctypes.byref(work), 0):
        print("Could not read the work area of the display; the window opens where pywebview puts it",
              file=sys.stderr)
        return None, None
    scale = user32.GetDpiForSystem() / _DPI_AT_100_PERCENT
    x = work.left / scale + max(0, ((work.right - work.left) / scale - width) / 2)
    y = work.top / scale + max(0, ((work.bottom - work.top) / scale - height) / 2)
    return int(x), int(y)


def run_atexit_on_app_quit() -> None:
    """Run the atexit functions when the app quits on macOS, as they run when the last window closes.

    Quit (the app menu's item, Cmd+Q, logging out) goes through NSApplication's terminate:, which ends the process
    with C's exit() and leaves the interpreter unfinished, so without this nothing registered with atexit runs, and
    neither do the finalizers of a TemporaryDirectory still in use. The functions run on the main thread just before
    exit(). A process still running ``_QUIT_LIMIT_SEC`` seconds after that starts writes every thread's stack to file
    descriptor 2 and ends with exit code 1, also when a thread holds the GIL. On a failure to watch for Quit, the cause
    is reported on stderr and Quit works as it did without this.
    """
    if sys.platform != "darwin":
        return
    try:
        import AppKit
        import Foundation

        Foundation.NSNotificationCenter.defaultCenter().addObserverForName_object_queue_usingBlock_(
            AppKit.NSApplicationWillTerminateNotification, None, None, _finish_quit)
    except Exception as err:
        print(f"Could not watch for the app quitting: {err!r}", file=sys.stderr)


def _finish_quit(_notification) -> None:
    faulthandler.dump_traceback_later(_QUIT_LIMIT_SEC, file=2, exit=True)
    atexit._run_exitfuncs()
