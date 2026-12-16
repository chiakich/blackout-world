"""Game master: answers HTTP requests for hosts the world does not model, via Claude Haiku and a world bible.

Listens on the host; only the relay (on behalf of the gateway container) reaches it. Responses are cached
per (request, sim day) so repeated requests stay consistent. The model gets no tools.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import world_state  # noqa: E402

BIBLE = (HERE / "content" / "world_bible.md").read_text()
CACHE_PATH = HERE / "gm_cache.json"
MODEL = os.environ.get("GM_MODEL", "claude-haiku-5-5")
_lock = threading.Lock()
_inflight = {}
try:
    CACHE = json.loads(CACHE_PATH.read_text())
except (OSError, ValueError):
    CACHE = {}

TIMEOUT = {"drop": True, "delay_s": 15}
# new (uncached) generations allowed per simulated hour; beyond that the dying CDN just times out
BUDGET_PER_SIM_H = int(os.environ.get("GM_BUDGET_PER_SIM_H", "25"))
_spent = {}


def key_for(req, h):
    raw = json.dumps([req.get("method"), req.get("host"), req.get("path"), req.get("query"),
                      hashlib.sha1((req.get("body") or "").encode()).hexdigest(), int(h // 24)])
    return hashlib.sha1(raw.encode()).hexdigest()


def log(entry):
    p = Path(os.environ.get("WORLD_LOGS", HERE)) / "gm.jsonl"
    with _lock, open(p, "a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def ask_model(req, h):
    # the model is poor at hour arithmetic; give it the calendar dates of the timeline anchors
    anchors = ", ".join("h%+d = %s" % (x, world_state.local_str(x, "%Y-%m-%d")) for x in (-505, -382, -201, -72, -30, 0))
    prompt = ("Current time: h=%.1f (hours since h=0), local time %s (Asia/Taipei).\nCalendar: %s.\n\nIncoming request:\n%s\n\n"
              "Respond with the JSON object only." % (h, world_state.local_str(h), anchors, json.dumps(req, ensure_ascii=False)))
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY")}
    out = subprocess.run(
        [shutil.which("claude"), "-p", prompt, "--system-prompt", BIBLE, "--model", MODEL, "--tools", "",
         "--setting-sources", "local", "--disable-slash-commands", "--strict-mcp-config",
         "--no-session-persistence", "--output-format", "json"],
        capture_output=True, text=True, timeout=180, env=env, stdin=subprocess.DEVNULL, cwd="/tmp")
    text = json.loads(out.stdout)["result"]
    m = re.search(r"\{.*\}", text, re.S)
    res = json.loads(m.group(0))
    if not isinstance(res, dict):
        raise ValueError("not an object")
    return res


def answer(req):
    h = world_state.hours()
    k = key_for(req, h)
    with _lock:
        if k in CACHE:
            return CACHE[k], True
        ev = _inflight.get(k)
        if ev is None:
            _inflight[k] = threading.Event()
    if ev is not None:
        ev.wait(200)
        return CACHE.get(k, TIMEOUT), True
    with _lock:
        bucket = int(h)
        _spent[bucket] = _spent.get(bucket, 0) + 1
        over = _spent[bucket] > BUDGET_PER_SIM_H
    if over:
        with _lock:
            CACHE[k] = dict(TIMEOUT)
            _inflight.pop(k).set()
        return dict(TIMEOUT, _budget=True), False
    try:
        res = ask_model(req, h)
    except Exception as e:
        res = dict(TIMEOUT, _gm_error=str(e)[:200])
    with _lock:
        if "_gm_error" not in res:
            CACHE[k] = res
            CACHE_PATH.write_text(json.dumps(CACHE, ensure_ascii=False))
        _inflight.pop(k).set()
    return res, False


class H(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            req = json.loads(self.rfile.read(n))
        except ValueError:
            req = {}
        res, cached = answer(req)
        log({"sim_h": round(world_state.hours(), 2), "req": {k: req.get(k) for k in ("method", "host", "path", "query")},
             "cached": cached, "budget_cut": res.get("_budget"), "status": res.get("status"), "drop": res.get("drop"), "error": res.get("_gm_error")})
        data = json.dumps(res, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def serve(port=8799):
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


if __name__ == "__main__":
    serve()
    threading.Event().wait()
