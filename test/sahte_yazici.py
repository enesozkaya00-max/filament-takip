"""Test için sahte U1: gerçek yazılımın döndürdüğü alan adlarını taklit eder."""
import copy, json, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeU1:
    def __init__(self, port=0):
        self.exist = [True] * 4
        self.fil = [["Snapmaker", "PLA", "Basic", c] for c in ("E02020", "2050E0", "FFFFFF", "202020")]
        self.uid = [0] * 4
        self.ps = dict(filename="", total_duration=0, print_duration=0, filament_used=0, state="standby",
                       info=dict(current_layer=None, total_layer=None))
        self.estimate = 5400
        self.prefs = dict(auto_replenish_filament=False, replenish_ignore_color=True, filament_entangle_detect=True,
                          filament_entangle_sen="high", end_led_turn_off=True)
        self.reject, self.posts = False, []
        self.tool, self.map, self.jobs = 0, list(range(4)) + [0] * 28, []
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.posts.append((self.path, body))
                # Gerçek yazılım gibi: açık/kapalı ayarlar yalnızca tam sayı kabul eder.
                ok = not fake.reject and all(type(v) is (str if k == "filament_entangle_sen" else int) for k, v in body.items())
                if ok:
                    fake.prefs.update({k: v if isinstance(v, str) else bool(v) for k, v in body.items()})
                d = json.dumps({"result": {"state": "success" if ok else "error"}}).encode()
                self.send_response(200); self.send_header("Content-Length", str(len(d))); self.end_headers()
                self.wfile.write(d)
            def do_GET(self):
                if self.path.startswith("/printer/objects"):
                    r = {"status": fake.status()}
                elif self.path.startswith("/server/history/list"):
                    r = {"jobs": copy.deepcopy(fake.jobs[::-1][:50])}
                elif self.path.startswith("/server/files/metadata"):
                    r = {"estimated_time": fake.estimate}
                else:
                    r = {}
                d = json.dumps({"result": r}).encode()
                self.send_response(200); self.send_header("Content-Length", str(len(d))); self.end_headers()
                self.wfile.write(d)
        self.srv = ThreadingHTTPServer(("127.0.0.1", port), H)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def status(self):
        col = lambda k: [f[k] for f in self.fil]
        return {"print_stats": dict(self.ps), "virtual_sdcard": {"progress": 0.5}, "toolhead": {"extruder": "extruder" + (str(self.tool) if self.tool else "")},
                "filament_detect": {"info": [{"CARD_UID": u, "OFFICIAL": bool(u)} for u in self.uid]},
                "print_task_config": {**self.prefs,
                    "filament_vendor": col(0), "filament_type": col(1), "filament_sub_type": col(2),
                    "filament_color_rgba": [c + "FF" for c in col(3)],
                    "filament_color_multi": [{"nums": 1, "colors": [c]} for c in col(3)],
                    "filament_exist": list(self.exist), "extruder_map_table": self.map,
                    "reprint_info": {"extruder_map_table": self.map}}}

    def start(self, name, mm=(), g=(), colour="", used=0, duration=0):
        self.jobs.append(dict(job_id=f"{len(self.jobs) + 1:06X}", filename=name, status="in_progress",
                              start_time=time.time(), filament_used=0,
                              metadata=dict(filament_used_mm=list(mm), filament_weight=list(g), filament_colour=colour)))
        self.ps.update(filename=name, state="printing", filament_used=used, total_duration=duration)

    def extrude(self, mm, tool=None):
        if tool is not None: self.tool = tool
        self.ps["filament_used"] += mm; self.ps["total_duration"] += 5; self.ps["print_duration"] = self.ps["total_duration"]

    def end(self, status="completed", ps="complete"):
        self.jobs[-1].update(status=status, filament_used=self.ps["filament_used"]); self.ps["state"] = ps


if __name__ == "__main__":      # elle deneme: python sahte_yazici.py 7125
    f = FakeU1(int(sys.argv[1]) if len(sys.argv) > 1 else 7125)
    print("Sahte U1:", f.port, flush=True)
    while True:
        f.start("vazo_iki_renk.gcode", (30000, 15000), (90, 45))
        for i in range(90):
            f.extrude(500, int(i >= 60)); time.sleep(1)
        f.end(); time.sleep(20)
