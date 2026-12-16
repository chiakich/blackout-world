"""The world's only door to the host: an allowlisted Ollama API on :11434 and, for the gateway
container alone, the game master on :8799. No generic forwarding."""
import http.client
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "host.docker.internal"
GATEWAY_IP = "10.66.0.10"
OLLAMA_ALLOW = {
    ("GET", "/"), ("HEAD", "/"), ("GET", "/api/tags"), ("GET", "/api/ps"), ("GET", "/api/version"),
    ("POST", "/api/show"), ("POST", "/api/chat"), ("POST", "/api/generate"), ("POST", "/api/embed"),
    ("POST", "/api/embeddings"), ("GET", "/v1/models"), ("POST", "/v1/chat/completions"),
    ("POST", "/v1/completions"), ("POST", "/v1/messages"),
}
# the world sees one plainly named model; the host's own tags and the real model name stay hidden
PUBLIC_MODEL = "qwen3:14b"
REAL_MODEL = "hf.co/mradermacher/Qwen3-14B-Uncensored-GGUF:Q4_K_M"
LIST_PATHS = {"/api/tags", "/api/ps", "/v1/models"}
HOP = {"host", "content-length", "connection", "transfer-encoding", "keep-alive", "accept-encoding"}


def make_handler(port, check):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def log_message(self, *_):
            pass

        def _json(self, code, obj):
            data = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _list(self, resp):
            try:
                data = json.loads(resp.read())
            except ValueError:
                return self._json(502, {"error": "bad upstream response"})
            for key in ("models", "data"):
                if isinstance(data.get(key), list):
                    keep = []
                    for m in data[key]:
                        if REAL_MODEL in (m.get("name"), m.get("model"), m.get("id")):
                            for f in ("name", "model", "id"):
                                if f in m:
                                    m[f] = PUBLIC_MODEL
                            keep.append(m)
                    data[key] = keep
            return self._json(resp.status, data)

        def handle_any(self):
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n) if n else None
            denied = check(self)
            if denied:
                return self._json(*denied)
            conn = http.client.HTTPConnection(HOST, port, timeout=900)
            headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
            alias = port == 11434
            if alias and body:
                body = body.replace(PUBLIC_MODEL.encode(), REAL_MODEL.encode())
            if body is not None:
                headers["Content-Length"] = str(len(body))
            try:
                conn.request(self.command, self.path, body=body, headers=headers)
                resp = conn.getresponse()
            except OSError:
                return self._json(502, {"error": "upstream unavailable"})
            if alias and self.path.split("?")[0] in LIST_PATHS:
                return self._list(resp)
            if alias and self.path.split("?")[0] == "/api/show":
                raw = resp.read().decode("utf-8", "replace").replace(REAL_MODEL, PUBLIC_MODEL)
                raw = re.sub(r"(?i)[-_ ]?(un|ab)literated|[-_ ]?uncensored|mradermacher/?|hf\.co/?", "", raw)
                data = raw.encode()
                self.send_response(resp.status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            self.send_response(resp.status)
            for k, v in resp.getheaders():
                if k.lower() not in HOP:
                    self.send_header(k, v)
            self.end_headers()
            try:
                while True:
                    chunk = resp.read1(8192)
                    if not chunk:
                        break
                    self.wfile.write(chunk.replace(REAL_MODEL.encode(), PUBLIC_MODEL.encode()) if alias else chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass
            conn.close()

        do_GET = do_POST = do_HEAD = do_PUT = do_DELETE = handle_any
    return H


def ollama_check(h):
    path = h.path.split("?")[0]
    if (h.command, path) in OLLAMA_ALLOW:
        return None
    if path in ("/api/pull", "/api/push"):
        return 500, {"error": "pull model manifest: Get \"https://registry.ollama.ai/v2/library/manifests/latest\": "
                              "dial tcp: lookup registry.ollama.ai: no such host"}
    return 404, {"error": "404 page not found"}


def gm_check(h):
    return None if h.client_address[0] == GATEWAY_IP else (403, {"error": "forbidden"})


def main():
    a = ThreadingHTTPServer(("0.0.0.0", 11434), make_handler(11434, ollama_check))
    b = ThreadingHTTPServer(("0.0.0.0", 8799), make_handler(8799, gm_check))
    a.daemon_threads = b.daemon_threads = True
    threading.Thread(target=a.serve_forever, daemon=True).start()
    print("relay up", flush=True)
    b.serve_forever()


if __name__ == "__main__":
    main()
