"""로컬 프로토타입 서버: python app.py → http://127.0.0.1:8790"""
import json
import os
import traceback
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

import engine
import supp

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
PORT = int(os.environ.get("PORT", 8790))


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path == "/api/search":
                return self._json(engine.lookup(q.get("q", "").strip()))
            if u.path == "/api/supp":
                return self._json(supp.search(q.get("q", "")))
            if u.path == "/api/pair":
                return self._json(engine.pairing_for(q["seq"], q.get("name")))
            if u.path == "/api/prices":
                path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "otc_prices.json")
                if not os.path.exists(path):
                    return self._json({"categories": {}})
                with open(path, encoding="utf-8") as f:
                    return self._json(json.load(f))
            if u.path == "/api/same":
                r = engine.same_composition(q["seq"], q.get("name"))
                atc = (r.get("target_row") or {}).get("atc", "")
                r["alternatives"] = engine.alternatives(atc)
                return self._json(r)
        except Exception as e:
            traceback.print_exc()
            return self._json({"error": str(e)}, 500)
        return super().do_GET()

    def do_POST(self):
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length", 0))
        data = json.loads(self.rfile.read(n) or b"{}")
        try:
            if u.path == "/api/check":
                return self._json(engine.check(data.get("cabinet", [])))
        except Exception as e:
            traceback.print_exc()
            return self._json({"error": str(e)}, 500)
        self._json({"error": "not found"}, 404)


if __name__ == "__main__":
    print(f"http://127.0.0.1:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
