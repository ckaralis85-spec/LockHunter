"""Slice a top-level block out of the application's source, wherever it lives.

Several suites test the app by cutting named functions and tables out of the
source text and exec'ing them in a synthetic namespace. That let them reach
code that was otherwise unreachable without a GUI — but it hard-wired them to
one file, so the first time a function moved into lockhunter/ the slice
failed with "block not found" and the suite died.

The fix is small: look in every file the application is made of, not just
lock_hunter.py. A suite keeps its NAMES list and its exec; it just stops
caring which module a name currently lives in. That is what makes the
remaining refactor phases movable without rewriting these suites first.

    import _source
    code = "\\n\\n".join(_source.grab(n) for n in NAMES)
"""
import io
import os
import re

import _paths

_CACHE = {}


def sources():
    """Every application source file, monolith first.

    Order matters: a name defined in both (a re-export shim, say) must resolve
    to the real definition, and the monolith is where the not-yet-moved code
    lives."""
    out = [_paths.LOCK_HUNTER]
    pkg = os.path.join(_paths.REPO_ROOT, "lockhunter")
    for root, dirs, files in os.walk(pkg):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for f in sorted(files):
            if f.endswith(".py"):
                out.append(os.path.join(root, f))
    return out


def _lines(path):
    if path not in _CACHE:
        _CACHE[path] = io.open(path, encoding="utf-8").read().split("\n")
    return _CACHE[path]


def _slice(lines, name):
    """[start, end) of the top-level block defining `name`, or None."""
    pat_def = re.compile(r"^(?:def|class) " + re.escape(name) + r"\b")
    pat_const = re.compile(r"^" + re.escape(name) + r"\s*=")
    start = None
    for i, ln in enumerate(lines):
        if pat_def.match(ln) or pat_const.match(ln):
            start = i
            break
    if start is None:
        return None
    j = start + 1
    while j < len(lines):
        ln = lines[j]
        if ln and not ln[0].isspace():
            if ln.startswith(("def ", "class ", "@", "import ", "from ")) \
                    or re.match(r"^[A-Za-z_][A-Za-z0-9_]*\s*=", ln):
                break
            if ln.startswith("#"):
                # A comment block ends this one only when the code it
                # introduces does. A trailing comment INSIDE a block (the note
                # above a table's .sort() call, say) must not cut the block in
                # two and strand the line after it.
                k = j
                while k < len(lines) and lines[k].startswith("#"):
                    k += 1
                nxt = lines[k] if k < len(lines) else ""
                if nxt and not nxt[0].isspace() and (
                        nxt.startswith(("def ", "class ", "@", "import ",
                                        "from "))
                        or re.match(r"^[A-Za-z_][A-Za-z0-9_]*\s*=", nxt)):
                    break
        j += 1
    return start, j


def grab(name):
    """The source text of one top-level def/class/constant, from whichever
    application file currently holds it.

    A name defined in TWO files is an error, not a choice. Returning the first
    match would silently hand back a stale copy in lock_hunter.py while the
    real one in the package was broken — the suite would slice dead code and
    pass. Nothing in the app defines a name twice, so this can only fire on a
    mistake."""
    found = [p for p in sources() if _slice(_lines(p), name)]
    if len(found) > 1:
        raise AssertionError(
            "%s is defined in more than one application source: %s\n"
            "  slicing it would test whichever copy happens to come first"
            % (name, ", ".join(os.path.relpath(p, _paths.REPO_ROOT)
                               for p in found)))
    if not found:
        raise AssertionError(
            "block not found in any application source: %s\n  looked in: %s"
            % (name, ", ".join(os.path.basename(p) for p in sources())))
    span = _slice(_lines(found[0]), name)
    return "\n".join(_lines(found[0])[span[0]:span[1]])


def home(name):
    """Which file currently defines `name` (basename), for diagnostics."""
    for path in sources():
        if _slice(_lines(path), name):
            return os.path.basename(path)
    return ""


def text_of(*relpaths):
    """The source of specific application files, concatenated.

    For assertions about code that must live in ONE place. Widening a suite's
    `src` to every source keeps the assertion alive through a move, but it
    also lets an unrelated file satisfy it — scope those to the file that owns
    them."""
    out = []
    for rel in relpaths:
        path = os.path.join(_paths.REPO_ROOT, rel.replace("/", os.sep))
        out.append(io.open(path, encoding="utf-8").read())
    return "\n".join(out)
