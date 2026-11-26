"""Parallel search through QGIS networking on Qt threads, against a local fake STAC server (needs QGIS)."""
import json, os, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ["QGIS_CUSTOM_CONFIG_PATH"] = tempfile.mkdtemp()
for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"): os.environ.pop(k, None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
hits = []
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        cid = body["collections"][0]; hits.append(cid); time.sleep(0.2)
        feats = [{"id": f"{cid}-{i}", "collection": cid, "properties": {"datetime": f"2026-11-0{i+1}T00:00:00Z"}, "assets": {}} for i in range(3)]
        out = json.dumps({"features": feats, "links": []}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(out)
srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"
from qgis.core import QgsApplication
app = QgsApplication([], False); app.initQgis()
from globetrotter import stac
from globetrotter.net import QgisHttp
from globetrotter.tasks import FuncTask
jobs = [(base, f"c{i}") for i in range(24)]
res = {}
def work(task):
    from globetrotter.net import qt_map; t = time.time(); r = stac.search_all(QgisHttp, jobs, [0, 0, 1, 1], workers=8, mapper=qt_map); return r, time.time() - t
def done(ok, r, err): res["r"] = (ok, r, err)
task = FuncTask("t", work, done); QgsApplication.taskManager().addTask(task)
end = time.time() + 60
while "r" not in res and time.time() < end: app.processEvents(); time.sleep(0.02)
ok, (out, errs), = res["r"][0], res["r"][1][0]
print("ok:", ok, "| catalogs:", len(out), "| items:", sum(len(v) for v in out.values()), "| errors:", errs[:2], "| requests served:", len(hits))
print(f"24 searches x 0.2 s took {res['r'][1][1]:.1f} s (serial would be ~4.8 s)")
srv.shutdown(); app.exitQgis()
