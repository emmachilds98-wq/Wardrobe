"""Real Dave preview service: runs on Emma's own PC and makes photos of Dave in a Wardrobe outfit.

The Wardrobe page (opened once with ?real=1 on the same PC) asks this service for a picture when "Real Dave"
is chosen in an outfit. The service keeps everything of Dave on the PC: the approved photo of him, the models
and every picture it makes stay in the DaveAI folder. Nothing here uploads anything, and this file holds no
image or detail of him, so it is safe in the public repository.

    python server.py --config C:\\Users\\Emma\\DaveAI\\preview\\config.json

See README.md next to this file for the config and the generator contract.
Standard library only, so the Python that ships with ComfyUI portable runs it.
"""
import argparse, base64, hashlib, json, os, queue, re, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEFAULTS = {
    "port": 7861,
    "allowed_origins": ["https://emmachilds98-wq.github.io", "http://localhost:8000", "http://127.0.0.1:8000"],
    "dave_image": "",
    "cache_dir": "",
    "command": [],
    "timeout_s": 900,
}
MAX_BODY = 40 * 1024 * 1024
MAX_PIECES = 10
MAX_IMG = 8 * 1024 * 1024
DATA_URI = re.compile(r"^data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=]+)$")
JOB_ID = re.compile(r"^[0-9a-f]{20}$")
BELOW_NORMAL = 0x00004000  # Windows: run the generator below normal priority so the PC stays usable

CFG = {}
JOBS = {}          # job id -> {"status", "error", "made"}
LOCK = threading.Lock()
WORK = queue.Queue()


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def job_dir(jid):
    return os.path.join(CFG["cache_dir"], jid)


def describe(pieces):
    """'black Trojan Records t-shirt, beige cargo trousers' from the outfit's pieces."""
    out = []
    for p in pieces:
        name = (p.get("name") or "").strip()
        what = (p.get("what") or "").strip()
        col = (p.get("col") or "").strip()
        out.append(name or " ".join(x for x in (col, what) if x))
    return ", ".join(x for x in out if x)[:600]


def ahead_of(jid):
    with LOCK:
        q = [k for k, v in JOBS.items() if v["status"] == "queued"]
        q.sort(key=lambda k: JOBS[k].get("t", 0))
    return q.index(jid) if jid in q else 0


def state(jid):
    with LOCK:
        j = dict(JOBS.get(jid) or {})
    if not j:
        if os.path.isfile(os.path.join(job_dir(jid), "latest.png")):
            return {"job": jid, "status": "done"}
        return {"job": jid, "status": "failed", "error": "unknown picture"}
    out = {"job": jid, "status": j["status"]}
    if j["status"] == "queued":
        out["ahead"] = ahead_of(jid)
    if j.get("error"):
        out["error"] = j["error"]
    return out


def worker():
    while True:
        jid = WORK.get()
        with LOCK:
            JOBS[jid]["status"] = "working"
        d = job_dir(jid)
        out = os.path.join(d, "new.png")
        meta = json.load(open(os.path.join(d, "request.json"), encoding="utf-8"))
        garments = [os.path.join(d, g) for g in meta["garments"]]
        args = []
        for a in CFG["command"]:
            if a == "{garments}":
                args += garments
            else:
                args.append(a.replace("{dave}", CFG["dave_image"]).replace("{out}", out).replace("{desc}", meta["desc"]))
        log("making", jid, "-", meta["desc"])
        err = ""
        try:
            if os.path.exists(out):
                os.remove(out)
            kw = {"creationflags": BELOW_NORMAL} if os.name == "nt" else {}
            r = subprocess.run(args, cwd=d, capture_output=True, text=True, timeout=CFG["timeout_s"], **kw)
            with open(os.path.join(d, "generator.log"), "w", encoding="utf-8") as fh:
                fh.write(r.stdout[-20000:] + "\n---\n" + r.stderr[-20000:])
            if r.returncode != 0 or not os.path.isfile(out):
                err = "the generator stopped (see generator.log in the DaveAI outputs folder)"
        except subprocess.TimeoutExpired:
            err = "it took too long"
        except Exception as e:  # noqa: BLE001 - report anything to the page
            err = str(e)[:200]
        with LOCK:
            if err:
                JOBS[jid].update(status="failed", error=err)
            else:
                os.replace(out, os.path.join(d, "latest.png"))
                JOBS[jid].update(status="done", error="", made=time.strftime("%d %b %H:%M"))
        log(jid, "failed: " + err if err else "done")


def enqueue(body):
    pieces = body.get("pieces")
    if not isinstance(pieces, list) or not pieces or len(pieces) > MAX_PIECES:
        return {"error": "no pieces"}
    outfit = str(body.get("outfit") or "")[:120]
    sig = outfit + "|" + ",".join(f'{p.get("item", "")}:{p.get("col", "")}' for p in pieces)
    jid = hashlib.sha1(sig.encode("utf-8")).hexdigest()[:20]
    d = job_dir(jid)
    with LOCK:
        cur = JOBS.get(jid, {}).get("status")
    if cur in ("queued", "working"):
        return state(jid)
    if not body.get("again") and os.path.isfile(os.path.join(d, "latest.png")):
        return {"job": jid, "status": "done"}
    os.makedirs(d, exist_ok=True)
    garments = []
    for i, p in enumerate(pieces):
        m = DATA_URI.match(str(p.get("img") or ""))
        if not m:
            continue
        raw = base64.b64decode(m.group(2))
        if len(raw) > MAX_IMG:
            continue
        name = f"garment_{i}.{'jpg' if m.group(1) == 'jpeg' else m.group(1)}"
        with open(os.path.join(d, name), "wb") as fh:
            fh.write(raw)
        garments.append(name)
    if not garments:
        return {"error": "none of the pieces has a photo"}
    clean = [{k: str(p.get(k) or "")[:200] for k in ("item", "what", "col", "shape", "name")} for p in pieces]
    with open(os.path.join(d, "request.json"), "w", encoding="utf-8") as fh:
        json.dump({"outfit": outfit, "name": str(body.get("name") or "")[:200], "pieces": clean,
                   "garments": garments, "desc": describe(clean)}, fh, indent=1)
    with LOCK:
        JOBS[jid] = {"status": "queued", "t": time.time()}
    WORK.put(jid)
    return state(jid)


class Handler(BaseHTTPRequestHandler):
    server_version = "DavePreview/1"

    def log_message(self, fmt, *a):
        pass

    def origin_ok(self):
        o = self.headers.get("Origin")
        return o is None or o in CFG["allowed_origins"]

    def cors(self):
        o = self.headers.get("Origin")
        if o and o in CFG["allowed_origins"]:
            self.send_header("Access-Control-Allow-Origin", o)
            self.send_header("Vary", "Origin")

    def send_json(self, code, obj):
        b = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_OPTIONS(self):
        if not self.origin_ok() or self.headers.get("Origin") is None:
            self.send_response(403)
            self.end_headers()
            return
        self.send_response(204)
        self.cors()
        self.send_header("Access-Control-Allow-Methods", "GET, POST")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Access-Control-Max-Age", "600")
        self.end_headers()

    def do_GET(self):
        if not self.origin_ok():
            return self.send_json(403, {"error": "not allowed"})
        path = self.path.split("?")[0]
        if path == "/health":
            with LOCK:
                busy = sum(1 for v in JOBS.values() if v["status"] in ("queued", "working"))
            return self.send_json(200, {"ok": True, "service": "dave-preview", "busy": busy})
        m = re.match(r"^/(job|image)/([0-9a-f]+)$", path)
        if not m or not JOB_ID.match(m.group(2)):
            return self.send_json(404, {"error": "not found"})
        jid = m.group(2)
        if m.group(1) == "job":
            return self.send_json(200, state(jid))
        f = os.path.join(job_dir(jid), "latest.png")
        if not os.path.isfile(f):
            return self.send_json(404, {"error": "not made yet"})
        with LOCK:
            made = JOBS.get(jid, {}).get("made") or time.strftime("%d %b %H:%M", time.localtime(os.path.getmtime(f)))
        with open(f, "rb") as fh:
            img = "data:image/png;base64," + base64.b64encode(fh.read()).decode("ascii")
        return self.send_json(200, {"img": img, "made": made})

    def do_POST(self):
        if not self.origin_ok():
            return self.send_json(403, {"error": "not allowed"})
        if self.path.split("?")[0] != "/preview":
            return self.send_json(404, {"error": "not found"})
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > MAX_BODY:
            return self.send_json(413, {"error": "too big"})
        try:
            body = json.loads(self.rfile.read(n).decode("utf-8"))
        except ValueError:
            return self.send_json(400, {"error": "bad request"})
        return self.send_json(200, enqueue(body))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--config", required=True)
    a = ap.parse_args()
    CFG.update(DEFAULTS)
    CFG.update(json.load(open(a.config, encoding="utf-8")))
    for k in ("dave_image", "cache_dir"):
        if not CFG[k]:
            sys.exit(f"config needs {k}")
    if not os.path.isfile(CFG["dave_image"]):
        sys.exit("dave_image not found: " + CFG["dave_image"])
    if not CFG["command"]:
        sys.exit("config needs command")
    os.makedirs(CFG["cache_dir"], exist_ok=True)
    threading.Thread(target=worker, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", int(CFG["port"])), Handler)  # this PC only, never the network
    log(f"Real Dave preview service on http://127.0.0.1:{CFG['port']} (Ctrl+C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
