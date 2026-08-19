import os, sys, tempfile, types, queue, time, json, urllib.request, urllib.error, threading
import _bootstrap                      # noqa: F401  (sets sys.path)
_bootstrap.use_real_tk()               # this suite drives a REAL Tk window
import lock_hunter as lh
tmp=tempfile.mkdtemp()
lh.APP_DIR=tmp; lh.DB_PATH=tmp+"/t.db"; lh.LOG_PATH=tmp+"/t.log"; lh.CFG_PATH=tmp+"/c.json"; lh.IMG_DIR=tmp+"/img"
lh.init_db()
FAILS=[]
def chk(n,c,d=""):
    print(f"  [{'ok' if c else 'FAIL'}] {n}"+("" if c else f"  {d}")); 
    if not c: FAILS.append(n)

TOKEN="testtoken_"+os.urandom(4).hex()
# fake app 'self' for the real _bridge_results / _dispatch_walled methods
app=types.SimpleNamespace(_search_gen=7, q=queue.Queue(), _walled_enabled=True)
def results_cb(payload): return lh.LockHunter._bridge_results(app, payload)
cap=[]
br=lh._WalledBridge(TOKEN, on_results=results_cb, on_captcha=lambda p: cap.append(p), version="6.1.1")
br.start()
app._bridge=br
print("bridge port:", br.port)
base=f"http://127.0.0.1:{br.port}"
def GET(path, token=TOKEN):
    try:
        r=urllib.request.urlopen(f"{base}{path}"+(f"?token={token}" if token is not None else ""), timeout=30)
        return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, None
def POST(path, obj, token=TOKEN):
    data=json.dumps(obj).encode()
    req=urllib.request.Request(f"{base}{path}?token={token}", data=data, headers={"Content-Type":"application/json"})
    try:
        r=urllib.request.urlopen(req, timeout=30); return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, None

# 1) auth
st,body=GET("/hello"); chk("/hello with good token -> 200 ok", st==200 and body.get("ok") and "Leboncoin" in body.get("sites",[]), str((st,body)))
st,_=GET("/hello", token="wrongtoken"); chk("/hello with bad token -> 401", st==401, str(st))
st,_=POST("/results", {"gen":7,"site":"Leboncoin","lock":"x","rows":[]}, token="bad"); chk("POST bad token -> 401", st==401, str(st))

# 2) dispatch enqueues a job (simulate connected extension)
br.last_poll=time.time()
lh.LockHunter._dispatch_walled(app, ["Fichet 787 A2P"])
chk("dispatch bumped search gen", app._search_gen==8, str(app._search_gen))
st,body=GET("/jobs"); 
job=(body or {}).get("jobs",[])
chk("/jobs returns the enqueued job", st==200 and len(job)==1 and job[0]["gen"]==8, str(body)[:200])
chk("job carries all 6 walled targets", len(job[0]["targets"])==6, str(len(job[0]["targets"])))
chk("target url is the real leboncoin search", any("leboncoin.fr/recherche?text=Fichet" in t["url"] for t in job[0]["targets"]))

# 3) results merge (matching gen=8)
st,body=POST("/results", {"gen":8,"site":"Leboncoin","lock":"Fichet 787 A2P",
    "rows":[{"title":"Serrure Fichet 787 A2P complete","price":"120","currency":"EUR","url":"https://www.leboncoin.fr/ad/123","location":"Paris"},
            {"title":"Fichet 787","price":"95","currency":"EUR","url":"https://www.leboncoin.fr/ad/456","location":"Lyon"}]})
chk("/results accepted 2 rows", st==200 and body.get("accepted")==2, str(body))
conn=lh.db(); rows=list(conn.execute("SELECT lock_name,title,price,currency,site,url,location FROM listings ORDER BY url")); conn.close()
chk("2 rows merged into listings", len(rows)==2, str(rows))
chk("row has right site+currency+location", rows[0][4]=="Leboncoin" and rows[0][3]=="EUR" and rows[0][6] in ("Paris","Lyon"), str(rows[0]))

# 4) stale gen discarded
st,body=POST("/results", {"gen":999,"site":"Leboncoin","lock":"Fichet 787 A2P",
    "rows":[{"title":"stale","price":"1","currency":"EUR","url":"https://www.leboncoin.fr/ad/999"}]})
chk("stale-gen results discarded (accepted 0)", body.get("accepted")==0, str(body))
conn=lh.db(); n=conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0]; conn.close()
chk("stale row NOT merged", n==2, str(n))

# 5) captcha endpoint
st,_=POST("/captcha", {"site":"Etsy"}); chk("/captcha ok", st==200 and cap and cap[0]["site"]=="Etsy", str(cap))

# 6) fallback: disabled -> dispatch is a no-op
app._walled_enabled=False; app._search_gen=8
lh.LockHunter._dispatch_walled(app, ["Abloy PL 330"])
st,body=GET("/jobs")   # long-poll ~25s? no — should return [] fast? it hangs 25s. Use a quick check instead:
# instead check queue directly
chk("fallback: disabled dispatch enqueues nothing", br._jobs.qsize()==0, f"qsize={br._jobs.qsize()}")
chk("fallback still bumped gen", app._search_gen==9)

# 7) fallback: no bridge -> no-op, no crash
app2=types.SimpleNamespace(_search_gen=0, q=queue.Queue(), _walled_enabled=True, _bridge=None)
lh.LockHunter._dispatch_walled(app2, ["x"]); chk("no-bridge dispatch is safe no-op", app2._search_gen==1)

br.stop()
print("RESULT:", "ALL PASS" if not FAILS else f"FAILURES: {FAILS}")
sys.exit(1 if FAILS else 0)
