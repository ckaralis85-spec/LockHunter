#!/usr/bin/env python3
"""Mirror Lock Hunter's catalogue thumbnails into a local folder you commit to
the phone repo (served by GitHub Pages), so the phone list stops hammering
Flickr and tripping its per-IP rate limit.

WHY: ~80% of the catalogue's photos live on Flickr (live.staticflickr.com).
Loading a whole list of them from one phone can trip Flickr's per-IP rate limit
(HTTP 429), and then the thumbnails go blank — on the phone app AND on
lpubelts.com, because both hotlink the same Flickr images. Mirroring the
thumbnails onto your own GitHub Pages site takes that load off Flickr: the app
loads thumbs/<id>.jpg first and only falls back to the original source for a
lock that isn't mirrored yet.

RUN THIS ON YOUR PC (its connection reaches Flickr fine — not the phone). It is
resumable, and safe to run periodically: each run fetches locks that are NEW
since last time AND locks whose photo LPU has since replaced (tracked in
thumbs/_sources.json), and leaves everything else alone. A run that hits
Flickr's 429 backs off and keeps going. To also pull + commit + push the result
to your phone repo in one go, use UPDATE-THUMBS.bat instead of calling this
directly.

    python mirror_thumbs.py                     # fetch the live catalogue -> ./thumbs
    python mirror_thumbs.py --out thumbs        # choose the output folder
    python mirror_thumbs.py --catalog data.json # use a local catalogue file
    python mirror_thumbs.py --delay 0.6         # seconds between downloads (default 0.4)

Then commit the whole `thumbs/` folder to your phone repo (the same repo that
serves index.html), push, and you're done. To match a lock, the app requests
thumbs/<lock id>.jpg from the URL in the page's THUMB_BASE constant — keep the
folder named `thumbs` (or change both to match).

Only the Python standard library is used, so plain `python mirror_thumbs.py`
works with no installs.
"""
import argparse
import json
import os
import time
import urllib.error
import urllib.request

# Same catalogue the phone reads (LPU's belt-explorer data.json), main then master.
CATALOG_URLS = [
    "https://raw.githubusercontent.com/Lockpickers-United/lpu-belt-explorer/main/src/data/data.json",
    "https://raw.githubusercontent.com/Lockpickers-United/lpu-belt-explorer/master/src/data/data.json",
]
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")

# Where "thumbs" goes by default: right next to THIS script, never the current
# working directory. A double-clicked .py on Windows often starts in a protected
# folder (System32), where creating "thumbs" fails with Access is denied.
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


def _get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def load_catalog(path):
    if path:
        with open(path, "rb") as f:
            return json.loads(f.read())
    last = None
    for u in CATALOG_URLS:
        try:
            return json.loads(_get(u))
        except Exception as e:  # noqa: BLE001 - try the next mirror
            last = e
    raise SystemExit("could not load the catalogue: %s" % last)


def thumb_url(lock):
    """The image the app shows for this lock: media[0].thumbnailUrl (or its
    fullSizeUrl). Mirrors the phone's mapCatalog / the desktop's catalog sync."""
    media = lock.get("media") or []
    if media and isinstance(media[0], dict):
        u = media[0].get("thumbnailUrl") or media[0].get("fullSizeUrl")
        if u and str(u).startswith("http"):
            return u
    return None


# _sources.json records, per lock id, the source URL each mirrored thumbnail was
# fetched from. It is how a re-run tells apart three cases: a NEW lock (no file
# yet), a CHANGED photo (file exists but the catalogue now lists a different
# source URL — LPU swapped the image), and an UNCHANGED one (same URL, skip).
# Without it a re-run could only ever add missing files, never refresh a photo
# that was replaced.
def _load_sources(out):
    try:
        with open(os.path.join(out, "_sources.json"), "r", encoding="utf-8") as f:
            d = json.load(f)
        return {str(k): str(v) for k, v in d.items()} if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001 - missing/corrupt manifest just means "start fresh"
        return {}


def _save_sources(out, sources):
    p = os.path.join(out, "_sources.json")
    tmp = p + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(sources, f, indent=0, sort_keys=True)
    os.replace(tmp, p)


def main():
    ap = argparse.ArgumentParser(description="Mirror Lock Hunter catalogue thumbnails.")
    ap.add_argument("--out", default=os.path.join(SCRIPT_DIR, "thumbs"),
                    help="output folder (default: a 'thumbs' folder next to this script)")
    ap.add_argument("--catalog", default=None, help="local catalogue json (default: fetch live)")
    ap.add_argument("--delay", type=float, default=0.4, help="seconds between downloads (default 0.4)")
    ap.add_argument("--timeout", type=float, default=30, help="per-request timeout seconds")
    args = ap.parse_args()

    data = load_catalog(args.catalog)
    locks = data if isinstance(data, list) else []
    print("output folder: %s" % args.out)
    try:
        os.makedirs(args.out, exist_ok=True)
    except OSError as e:
        raise SystemExit(
            "Could not create the output folder:\n    %s\n    %s\n\n"
            "That folder is protected or read-only. Move the LockHunter folder\n"
            "somewhere you can write (for example C:\\LockHunter), or allow Python\n"
            "through Windows Security > 'Controlled folder access', then run again."
            % (args.out, e))

    sources = _load_sources(args.out)
    todo = []                       # (kind, lid, url, dest) for new/changed photos
    no_photo = unchanged = bootstrapped = 0
    for l in locks:
        if not isinstance(l, dict):
            continue
        lid = str(l.get("id") or "").strip()
        if not lid:
            continue
        u = thumb_url(l)
        if not u:
            no_photo += 1
            continue
        dest = os.path.join(args.out, lid + ".jpg")
        have = os.path.exists(dest) and os.path.getsize(dest) > 0
        if not have:
            todo.append(("new", lid, u, dest))
        elif sources.get(lid) == u:
            unchanged += 1                          # same source URL -> already current
        elif lid in sources:
            todo.append(("changed", lid, u, dest))  # URL differs -> LPU replaced the photo
        else:
            # File is here from a build made before this manifest existed. Trust
            # it (record its current URL) rather than re-downloading ~800 images.
            sources[lid] = u
            bootstrapped += 1

    new_n = sum(1 for t in todo if t[0] == "new")
    chg_n = sum(1 for t in todo if t[0] == "changed")
    total = len(todo)
    print("catalogue: %d locks | %d no photo | %d already current | "
          "%d to fetch (%d new, %d changed)"
          % (len(locks), no_photo, unchanged + bootstrapped, total, new_n, chg_n))

    done = failed = saved_new = saved_chg = 0
    fail_ids = []
    for i, (kind, lid, u, dest) in enumerate(todo, 1):
        backoff = 30
        ok = False
        for _attempt in range(5):
            try:
                body = _get(u, timeout=args.timeout)
                if not body:
                    raise ValueError("empty body")
                tmp = dest + ".part"
                with open(tmp, "wb") as f:
                    f.write(body)
                os.replace(tmp, dest)  # atomic: never leave a half-written .jpg
                sources[lid] = u       # remember what this file was fetched from
                done += 1
                saved_new += (kind == "new")
                saved_chg += (kind == "changed")
                ok = True
                break
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    print("  [429] Flickr is rate-limiting - waiting %ds, then "
                          "retrying %s" % (backoff, lid))
                    time.sleep(backoff)
                    backoff = min(backoff * 2, 300)
                    continue
                print("  [%s] %s: %s" % (e.code, lid, u))
                break
            except Exception as e:  # noqa: BLE001 - record and move on; re-run retries
                print("  [err] %s: %s" % (lid, e))
                break
        if not ok:
            failed += 1
            fail_ids.append(lid)
        if total and (i % 25 == 0 or i == total):
            print("  %d/%d  (saved %d, failed %d)" % (i, total, done, failed))
        time.sleep(args.delay)

    _save_sources(args.out, sources)
    report = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "new": saved_new, "changed": saved_chg, "saved": done,
        "unchanged": unchanged + bootstrapped, "failed": failed, "failed_ids": fail_ids,
    }
    with open(os.path.join(args.out, "_mirror_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1)

    if not total:
        print("up to date - no new or changed thumbnails.")
    else:
        print("\ndone: %d downloaded (%d new, %d changed), %d failed."
              % (done, saved_new, saved_chg, failed))
        print("Now commit the '%s' folder to your phone repo and push"
              % args.out)
        print("(or just run UPDATE-THUMBS.bat, which does the push for you).")
    if fail_ids:
        shown = ", ".join(fail_ids[:20]) + (" ..." if len(fail_ids) > 20 else "")
        print("failed ids (just run it again to retry them): %s" % shown)


if __name__ == "__main__":
    _code = 0
    try:
        main()
    except KeyboardInterrupt:
        print("\ninterrupted.")
        _code = 1
    except SystemExit as _e:  # argparse --help exits 0; load errors carry a message
        _code = 0 if _e.code in (0, None) else 1
        if _e.code not in (0, None):
            print("\n%s" % _e.code)
    except Exception:  # noqa: BLE001 - show the reason before the window closes
        import traceback
        traceback.print_exc()
        _code = 1
    # A double-clicked script on Windows closes its console the instant it ends,
    # so you never see the output or the error. Hold the window open. (The
    # MIRROR-THUMBS.bat wrapper sets MIRROR_NO_PAUSE because it pauses itself.)
    if os.name == "nt" and not os.environ.get("MIRROR_NO_PAUSE"):
        try:
            input("\nPress Enter to close this window... ")
        except Exception:  # noqa: BLE001
            pass
    raise SystemExit(_code)
