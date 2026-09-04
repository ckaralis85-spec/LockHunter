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
shape to be a major version. 8.0.1 and 8.0.2 were both prepared and neither
was released — 8.0.1 waited on an LPU moderator's review of the Lock Bazaar
feed, and 8.0.2 waited on the phone-link and Compare work that followed — so
8.0.3 is the first 8.x anyone can download.

A number of comments in the source date a change to "v7.0.4", "v8.0.1" or
"v8.0.2". Those are the development lines this release came from, not
versions anyone can download; they are left as written because they say WHEN
a decision was taken, and rewriting them every time an unreleased version
rolls forward would erase that history for no gain.
"""

VERSION = "8.0.4"
