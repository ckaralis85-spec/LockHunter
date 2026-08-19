"""Lock Hunter — the package.

The application lived for a long time in one 21,870-line lock_hunter.py. It
is being moved here module by module; each phase of that move is a separate
commit, and after every one the whole test estate is expected to be green.

Two rules hold throughout:

  * **This package never imports the root lock_hunter.py.** That file is a
    thin entry point which imports the package, so an import in the other
    direction would be a cycle.
  * **Nothing outside lockhunter/gui/ may import tkinter.** tests/
    test_layering.py enforces this.

There is deliberately no __main__.py yet. `python -m lockhunter` would have
to reach back into the root lock_hunter.py to find the application, and
tests/test_layering.py forbids that — the package must never import the shim.
It comes back in the phase that moves the GUI entry point in here.

Importing this package is deliberately cheap and headless — it must not pull
in the GUI, because the build helpers (--write-version-file, --extract-icon)
run on machines with no Tk and must keep working.
"""

from lockhunter.version import VERSION

__all__ = ["VERSION"]
