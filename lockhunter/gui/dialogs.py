"""Dialogs that have to run before — or instead of — the main window.

tkinter is imported inside the function, not at module level: this module is
reached by the import guard in lock_hunter.py, which also runs on the build
machine where the two argv helpers must work with no Tk installed."""
from lockhunter.services.updates import _version_tuple
from lockhunter.version import VERSION



def _single_instance_notice(running):
    """v6.2.11 (review B4): a launcher that found a DIFFERENT version already
    running tells the user (the running copy has just been brought to the
    front by the knock). `running` is its version, "" when it is older than
    v6.2.11. Best effort — any failure just exits quietly as before."""
    try:
        import tkinter as _tk
        from tkinter import messagebox as _mb
        mine = _version_tuple(VERSION)
        if running:
            theirs = _version_tuple(running)
            if theirs > mine:
                msg = (f"Lock Hunter v{running} is already running — it has "
                       f"been brought to the front.\n\nThat copy is NEWER "
                       f"than the v{VERSION} you just started, so there is "
                       f"nothing to do; you can delete this older copy.")
            else:
                msg = (f"Lock Hunter v{running} is still running — it has "
                       f"been brought to the front — so this v{VERSION} "
                       f"exited.\n\nTo switch to v{VERSION}: right-click the "
                       f"Lock Hunter tray icon → Exit (or close the old "
                       f"window for real), then start v{VERSION} again.")
        else:
            msg = (f"An older Lock Hunter (before v6.2.11) is still running "
                   f"— it has been brought to the front — so this "
                   f"v{VERSION} exited.\n\nTo switch to v{VERSION}: "
                   f"right-click the Lock Hunter tray icon → Exit (or close "
                   f"the old window for real), then start v{VERSION} again.")
        _root = _tk.Tk()
        _root.withdraw()
        try:
            # the knock has just raised the OTHER window (with a topmost
            # pulse) — keep this box on top of it or it can vanish behind
            _root.attributes("-topmost", True)
        except Exception:
            pass
        _mb.showinfo("Lock Hunter is already running", msg, parent=_root)
        _root.destroy()
    except Exception:
        pass
