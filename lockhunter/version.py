"""The single source of truth for the version number.

Kept in its own module with no imports so that anything can read it — the
build helpers, the packaging script, the update check — without dragging in
the application.

The version scheme (MAJOR.MINOR.PATCH): each update bumps PATCH by 1, but
PATCH and MINOR only run 1-9, so the sequence rolls over like this:

    ... 3.1.8 -> 3.1.9 -> 3.2.1 -> 3.2.2 ... 3.9.9 -> 4.1.1 -> 4.1.2 ...

i.e. after x.N.9 go to x.(N+1).1, and after x.9.9 go to (x+1).1.1.

7.0.4 was built and tested but never released: the work that followed it
moved most of the program into this package, which is a big enough change of
shape to be a major version. 8.0.1 was prepared but never released either —
an LPU moderator's review of the Lock Bazaar feed landed first — so 8.0.2 is
the first 8.x anyone can download. A few comments in the source still date a
change to "v7.0.4"; that is the development line this release came from, not
a version anyone can download.
"""

VERSION = "8.0.2"
