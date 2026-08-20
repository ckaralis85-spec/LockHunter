"""v7.0.3 / phone v1.9.0 - extract_profile_uid + canonical_profile_url must
behave IDENTICALLY in Python and JavaScript. The two live in different files
and are edited by different hands; this is the only thing that keeps them
twins. Run: python3.12 /tmp/parity_uid.py"""
import os
import _paths
import io, json, re, subprocess, sys

PY   = _paths.LOCK_HUNTER
PAGE = _paths.PHONE_SRC

# ---- lift the Python pair --------------------------------------------------
# The pair moved into lockhunter/services/lpu_profile.py in Phase 7. Slice
# them by name from wherever they live rather than by hunting for a comment
# in one file (see tests/_source.py).
import _source
ns = {"re": re}
for _n in ("_PROFILE_TRIM", "_RE_PROFILE_PATH", "_RE_ID_PARAM", "_RE_BARE_UID",
           "extract_profile_uid", "canonical_profile_url"):
    exec(compile(_source.grab(_n), "extracted", "exec"), ns)
py_uid, py_canon = ns["extract_profile_uid"], ns["canonical_profile_url"]

# ---- lift the JS pair ------------------------------------------------------
page = io.open(PAGE, encoding="utf-8").read()
def grab(name, kind="function"):
    i = page.index("  %s %s%s" % (kind, name, "(" if kind == "function" else " ="))
    j = page.index("\n  }\n", i) + len("\n  }\n")
    return page[i:j]
# the whole v7.0.3 block: shared trim table, the three patterns, both twins
i0 = page.index("  const PROFILE_TRIM =")
i1 = page.index("\n  }\n", page.index("function canonicalProfileUrl(url){", i0)) + len("\n  }\n")
js = page[i0:i1]

UID  = "S131zvhcryUvHckhdkVboIDRQnF3"
CASES = [
    None, "", "   ",
    UID, "  %s  " % UID, UID.lower(), "abcdefghij", "abcdefghi",      # 10 / 9 chars
    "cdfac03d",
    "https://explore.lpubelts.com/API/profile/?token=cdfac03d&id=" + UID,
    "https://explore.lpubelts.com/API/profile/?id=%s&token=cdfac03d" % UID,
    "https://explore.lpubelts.com/API/profile/?token=cdfac03d&id=%s&x=1" % UID,
    "https://explore.lpubelts.com/API/profile/?token=cdfac03d&id=%s#f" % UID,
    "https://explore.lpubelts.com/API/profile/?token=cdfac03d&userid=" + UID,
    "https://explore.lpubelts.com/API/profile/?token=cdfac03d&hid=" + UID,
    "https://explore.lpubelts.com/API/profile/?token=cdfac03d&id=short",
    "https://lpubelts.com/#/profile/" + UID,
    "https://lpubelts.com/#/profile/%s?name=Ferf&collection=Any" % UID,
    "https://lpubelts.com/#/profile/%s?collection=Own" % UID,
    "lpubelts.com/#/profile/" + UID,
    "HTTPS://LPUBELTS.COM/#/PROFILE/" + UID,
    "https://lpubelts.com/#/profile/abc",
    "https://lpubelts.com/", "lpubelts.com", "not a link at all", "short",
    '[{"a":1},{"status":"200 OK","userId":"%s"}]' % UID,
    "https://x.com/?id=%s&token=cdfac03d" % UID,
    "profile/" + UID,
    "/profile/%s/" % UID,
    "%s?collection=Any" % UID,                    # the shape that used to break
    "https://lpubelts.com/#/profile/" + UID + "?collection=Any",
    "id=" + UID,                                  # no ?/& boundary -> not form 2
    "?id=" + UID,
    "&id=" + UID,
    "a" * 10, "a" * 9, "-" * 10, "_" * 10,
    "with space " + UID,
    UID + "\n",
    "\t%s\t" % UID,
    # --- the whitespace tail where str.strip() and String.trim() disagree ---
    UID + "\ufeff", "\ufeff" + UID,               # BOM: JS trims, Python does not
    UID + "\x85", "\x85" + UID,                   # NEL: Python strips, JS does not
    UID + "\x1c", UID + "\x1d", UID + "\x1e", UID + "\x1f",
    UID + "\xa0", "\u2003" + UID, UID + "\u3000", UID + "\u2028",
    "\ufeff  %s  \x85" % UID,
    # --- where re.IGNORECASE folded the class and /i did not ---------------
    "https://x/profile/ABCDEFGHIJ\u017fXYZ",
    "https://x/profile/ABCDEFGHIJ\u212aK",
    "https://x/?id=ABCDEFGHIJ\u017fXYZ",
    "https://x/profile/\u0130BCDEFGHIJKLM",
    # --- case spellings of the path literal --------------------------------
    "https://lpubelts.com/#/Profile/" + UID,
    "https://lpubelts.com/#/PROFILE/" + UID,
    # --- the bare form is now Firebase-uid shaped --------------------------
    "a" * 24, "a" * 23, "a" * 36, "a" * 37,
    "A1b2C3d4E5f6G7h8I9j0K1l2",                    # 24 alnum
    "TESTUID_ferf_0001",                            # underscores: no longer bare
    "sk-ant-api03-" + "x" * 40,                     # an API key
    "ghp_" + "A" * 36,                              # a GitHub PAT
    "0123456789abcdef0123456789abcdef",             # a 32-hex pairing token
    "Sargent_and_Greenleaf", "abus-granit-37-55",
]

py_out = [[py_uid(c), py_canon(c)] for c in CASES]

harness = js + "\nconst CASES = " + json.dumps(CASES) + ";\n" + \
    "console.log(JSON.stringify(CASES.map(c => [extractUid(c), canonicalProfileUrl(c)])));\n"
io.open(_paths.scratch("parity_uid.js"), "w", encoding="utf-8").write(harness)
r = subprocess.run(["node", _paths.scratch("parity_uid.js")], capture_output=True, text=True)
if r.returncode:
    print("node failed:\n" + r.stderr[:2000]); sys.exit(2)
js_out = json.loads(r.stdout)

bad = 0
for c, p, j in zip(CASES, py_out, js_out):
    p = [p[0], p[1]]
    j = [j[0] if j[0] is not None else None, j[1]]
    if p != j:
        bad += 1
        print("MISMATCH on %r\n   python: %r\n   js:     %r" % (c, p, j))
print("%d cases, %d mismatches -- %s" % (len(CASES), bad, "PARITY OK" if not bad else "PARITY BROKEN"))
sys.exit(1 if bad else 0)
