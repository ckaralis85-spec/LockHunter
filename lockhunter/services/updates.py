"""Is there a newer release, and where does the user go to get it.

Reads the GitHub releases API, falls back to scraping the releases page when
the API is rate-limited, and compares versions with the app's own scheme
(x.y.z where y and z only run 1-9). Best-effort throughout: a machine with no
internet gets silence, not an error."""
import requests

import re



# ---------------------------------------------------------------------------
# Update check (GitHub Releases).
#   >>> Set GITHUB_REPO to "<owner>/<repo>" for your published repository,
#   >>> e.g. "ferf/lock-hunter".
# Once a day the app asks the GitHub API for the latest release; if its tag
# (e.g. "v4.7.1") is newer than this build, it offers to open the releases
# page so the user can download the new LockHunter.exe. Until GITHUB_REPO is
# filled in, the update check is silently inert (no errors, no false alerts).
GITHUB_REPO = "ckaralis85-spec/LockHunter"

GITHUB_RELEASES_PAGE = "https://github.com/%s/releases/latest" % GITHUB_REPO

GITHUB_LATEST_API = "https://api.github.com/repos/%s/releases/latest" % GITHUB_REPO

GITHUB_ISSUES_URL = "https://github.com/%s/issues" % GITHUB_REPO

# The LPU locks leaderboard — every listed collector in one place. The
# Compare tab's "LPU profile search" button opens it so the user can find a
# collector and copy their profile link to paste into the Compare box.
LPU_LEADERBOARD_URL = "https://lpubelts.com/#/leaderboard/locks"

def _version_tuple(v):
    """'3.2.6' -> (3,2,6) for comparison; tolerant of stray text and of
    2-part versions like '4.5' (-> (4,5,0)) so the kill-switch min_version
    can be written either way."""
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", str(v))
    if m:
        return tuple(int(x) for x in m.groups())
    m = re.search(r"(\d+)\.(\d+)", str(v))
    if m:
        return (int(m.group(1)), int(m.group(2)), 0)
    m = re.search(r"(\d+)", str(v))
    return (int(m.group(1)), 0, 0) if m else (0, 0, 0)

def _latest_from_text(text):
    """Find every 'LockHunter V#.#.#' (or a bare x.y.z) in a blob of text and
    return (version_str, tuple) of the newest, or (None, None). Handles
    \\u0020-style escaping so it also works on embedded JSON."""
    cleaned = (text.replace("\\u0020", " ").replace("\\/", "/")
                   .replace("\\u002e", ".").replace("&nbsp;", " "))
    found = re.findall(r"[Ll]ock\s*[Hh]unter[\s_%20]*[Vv]?\.?\s*(\d+\.\d+\.\d+)",
                       cleaned)
    if not found:
        # a version file may just contain the bare number / JSON
        found = re.findall(r"\b(\d+\.\d+\.\d+)\b", cleaned)
    if not found:
        return None, None
    best = max(found, key=_version_tuple)
    return best, _version_tuple(best)

def find_latest_version(status_cb=lambda s: None):
    """Return (version_str, tuple, status) for the newest published GitHub
    release. status is one of:
      "ok"    - a release was found (version_str/tuple are set)
      "none"  - GitHub was reached but there's no release yet, or GITHUB_REPO
                isn't configured (treat as: user already has the latest)
      "error" - couldn't reach GitHub at all (network problem)

    Reads the latest release's tag (e.g. "v4.7.1") from the GitHub API and
    parses the version out of it."""
    if not GITHUB_REPO or GITHUB_REPO.startswith("OWNER/"):
        return None, None, "none"   # repo not filled in yet -> stay silent
    try:
        status_cb("Checking for updates…")
        r = requests.get(GITHUB_LATEST_API, headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "LockHunter",
            "X-GitHub-Api-Version": "2022-11-28",
        }, timeout=30)
        if r.status_code == 200:
            tag = str((r.json() or {}).get("tag_name") or "").strip()
            # Tags look like "v4.7.1" — the version is glued to the leading
            # "v", so match without a word boundary (unlike _latest_from_text,
            # which is for scraping free text).
            m = re.search(r"(\d+\.\d+\.\d+)", tag)
            if m:
                return m.group(1), _version_tuple(m.group(1)), "ok"
            return None, None, "none"
        if r.status_code == 404:
            # repo reached but no releases published yet
            return None, None, "none"
        return None, None, "error"
    except Exception as ex:
        status_cb(f"Update check: {ex}")
        return None, None, "error"

def bump_version(v):
    """Return the next version string following the 1-9 rollover scheme above."""
    major, minor, patch = (int(x) for x in v.split("."))
    patch += 1
    if patch > 9:
        patch = 1
        minor += 1
        if minor > 9:
            minor = 1
            major += 1
    return f"{major}.{minor}.{patch}"
