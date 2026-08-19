COVERAGE TEST - which locks return NOTHING under "Locks only"
=============================================================

1. Copy these four files into your Lock Hunter folder (the one
   with lock_hunter.py in it):
       coverage_test.py
       coverage_list.txt        <- 547 locks: never searched in your
                                   Jul 31 - Aug 3 log, plus Lucznik E8
       coverage_list_full.txt   <- the whole 926-lock catalog, if you
                                   ever want to test everything
       Run Coverage Test.bat

2. Double-click "Run Coverage Test.bat". No window opens; progress
   and an ETA print in the console. It is an overnight-sized job
   (roughly 12-25 seconds per lock, from your own connection, at the
   app's normal polite pace).

3. Ctrl+C any time - progress is saved after every lock and the next
   run RESUMES. Delete coverage_progress.json to start over.

4. The answer lands in coverage_report.xlsx:
       "ZERO under Locks only"  <- the list you asked for
       "Every lock tested"      <- full detail per lock
   A lock whose probes all FAILED says "no data (sites unreachable)"
   and is never counted as ZERO - a dead connection must not look
   like a missing lock.

The test uses your installed Lock Hunter's own engine and the exact
"Locks only" judgement the results table applies, so its verdicts are
what the app itself would show you.

To test the full catalog instead: rename coverage_list_full.txt to
coverage_list.txt (back up the original first) and run again.
