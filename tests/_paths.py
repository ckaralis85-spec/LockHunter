"""Every path the suites need, resolved from the repository rather than
hard-coded to one machine.

The suites grew up outside a repo: each one carried absolute paths like
"/home/claude/lockhunter/lock_hunter.py" and wrote scratch files straight
into "/tmp". Neither works anywhere else, and "/tmp" does not exist at all on
Windows — which is the platform Lock Hunter actually ships on.

Import this instead:

    import _paths
    src = open(_paths.LOCK_HUNTER, encoding="utf-8").read()
    tmp = _paths.scratch("gallery.html")
"""
import os
import tempfile
import threading

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TESTS_DIR)

# --- the code under test --------------------------------------------------
LOCK_HUNTER = os.path.join(REPO_ROOT, "lock_hunter.py")
# The version number lives here and nowhere else; package_release.bat
# scrapes this file with `findstr /b /c:"VERSION = "`.
VERSION_FILE = os.path.join(REPO_ROOT, "lockhunter", "version.py")

# The phone page exists twice on purpose and the suites check they match:
#   PHONE_SRC    - the source of truth, also published to GitHub Pages
#   PHONE_SERVED - the copy the desktop app serves over the LAN, which
#                  _phone_page_bytes() reads and package_release.bat ships
PHONE_SRC = os.path.join(REPO_ROOT, "phonepage", "index.html")
PHONE_SERVED = os.path.join(REPO_ROOT, "lockhunter_phone.html")

# --- shipped documentation the suites assert on ---------------------------
RELEASE_DIR = REPO_ROOT

# --- test data ------------------------------------------------------------
FIXTURES = os.path.join(TESTS_DIR, "fixtures")
COVERAGE_LIST_FULL = os.path.join(TESTS_DIR, "coverage_list_full.txt")

# --- node drivers that live beside the Python suites ----------------------
E2E_PHONE_DRIVER = os.path.join(TESTS_DIR, "e2e_phone2.cjs")


def fixture(name):
    """Absolute path to a file in tests/fixtures."""
    return os.path.join(FIXTURES, name)


_SCRATCH = None
_SCRATCH_LOCK = threading.Lock()


def scratch(*parts):
    """A path inside this run's scratch directory, created on first use.

    Replaces the hard-coded "/tmp/..." the suites used to write to. The
    directory is per-process and left behind on purpose — a failed run's
    artefacts are usually what you want to look at.

    Creation is locked. Without it this was a textbook check-then-act race:
    e2e_server2 calls scratch() from its watcher thread and from the main
    thread at almost the same moment, both saw _SCRATCH as None, both called
    mkdtemp, and the two halves of the suite then exchanged flag files
    through two different directories. It failed roughly one run in three,
    with nothing wrong in the code under test.
    """
    global _SCRATCH
    if _SCRATCH is None:
        with _SCRATCH_LOCK:
            if _SCRATCH is None:                    # re-check inside the lock
                _SCRATCH = tempfile.mkdtemp(prefix="lockhunter-tests-")
    # Split on both separators so scratch("a/b") is a real nested path on
    # Windows too. Left as-is it produced "C:\\...\\a/b" — mixed separators
    # that some libraries (sqlite3 among them) refuse to open.
    bits = []
    for part in parts:
        bits.extend(p2 for p2 in str(part).replace("\\", "/").split("/") if p2)
    path = os.path.join(_SCRATCH, *bits) if bits else _SCRATCH
    parent = os.path.dirname(path)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    return path
