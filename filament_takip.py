"""Snapmaker U1 filament takibi (masaüstü uygulaması).

Yazıcıyı Moonraker HTTP API ile okur. Yazıcıya yalnızca kullanıcı PREFS içindeki bir
ayarı değiştirdiğinde istek gönderir; baskıyı veya hareketleri hiç yönetmez.
"""
import argparse
import ipaddress
import json
import math
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
WEB = Path(getattr(sys, "_MEIPASS", HERE)) / "web"
FILES = {"/": ("index.html", "text/html"), "/tabler.min.css": ("tabler.min.css", "text/css"),
         "/icon.png": ("icon.png", "image/png")}
PORTS = range(8377, 8387)
SLOTS = 4
ALERTS = (0, 50, 100, 150, 200, 300)     # kaç gram kalınca bildirilsin; 0 = bildirme
ACTIVE = ("printing", "paused")
AREA_MM2 = math.pi * (1.75 / 2) ** 2
DENSITY = {"PLA": 1.24, "PETG": 1.27, "PET": 1.27, "PCTG": 1.23, "ABS": 1.04, "ASA": 1.07,
           "TPU": 1.21, "PVA": 1.23, "PA": 1.14, "PC": 1.20, "PP": 0.90, "HIPS": 1.04}
GAP_S = 15          # yoklamalar arası bundan uzunsa tüketim plana göre dağıtılır
NOISE_MM = 0.5
# Yazıcının kendi "Print Preferences" ayarları ve izin verilen değerleri
PREFS = {"auto_replenish_filament": (0, 1), "replenish_ignore_color": (0, 1),
         "filament_entangle_detect": (0, 1), "filament_entangle_sen": ("low", "medium", "high"),
         "end_led_turn_off": (0, 1)}
OBJECTS = "print_stats&toolhead=extruder&print_task_config&filament_detect=info&virtual_sdcard=progress"


EN = {
    "Yazıcı erişimi reddetti. Yazıcıda LAN erişimini aç veya ayarlara API anahtarı gir.":
        "The printer refused access. Turn on LAN access on the printer or enter an API key in settings.",
    "Yazıcı hatası": "Printer error", "Yazıcıya ulaşılamıyor": "Can't reach the printer",
    "Yazıcı hazır değil veya bu cihaz bir Snapmaker U1 değil":
        "The printer isn't ready, or this device isn't a Snapmaker U1",
    "Yazıcı adresi girilmedi": "No printer address yet", "Bağlanılıyor…": "Connecting…",
    "Beklenmeyen hata": "Unexpected error",
    "Geçerli bir IP adresi gir, örnek: 192.168.1.50": "Enter a valid IP address, e.g. 192.168.1.50",
    "Slot bulunamadı": "Slot not found", "Bu slotta filament takılı değil": "No filament is loaded in this slot",
    "Önce yazıcı ekranından filament türünü ve rengini seç":
        "First set the filament type and color on the printer screen",
    "Geçerli bir ağırlık gir": "Enter a valid weight", "Makara bulunamadı": "Spool not found",
    "Bu makara başka bir slotta takılı görünüyor": "This spool appears to be loaded in another slot",
    "Takılı makara arşivlenemez": "A loaded spool can't be archived",
    "Filament azalıyor": "Filament is running low", "Filament yetmeyebilir": "Filament may run out",
    "Slot {slot}, {name}: {left} g kaldı.": "Slot {slot}, {name}: {left} g left.",
    "Bu baskıya {need} g daha gerekiyor.": "This print needs {need} g more.",
    "Aç": "Open", "Çıkış": "Quit",
    "Program burada çalışmaya devam ediyor.": "The app is still running here.",
    "Geçersiz ayar": "Invalid setting", "Yazıcı bağlı değil": "The printer isn't connected",
    "Yazıcı ayarı kabul etmedi": "The printer didn't accept the setting",
    "Geçersiz tema": "Invalid theme", "Geçersiz dil": "Invalid language", "Kayıt bulunamadı": "Record not found",
    "Baskı sürerken geri alınamaz": "This can't be undone while the print is running",
    "Erişim yok": "No access", "Yok": "Not found", "Geçersiz istek": "Invalid request",
    "Eski sürüm hâlâ açık. Görev çubuğundaki siyah 'Filament Takip' penceresini kapatıp programı yeniden aç.":
        "The old version is still open. Close the black 'Filament Takip' window on the taskbar, then open the app again.",
    "Program için boş bir bağlantı noktası bulunamadı.": "No free port was found for the app.",
    "Filament Takip tarayıcıda açıldı. Programı kapatmak için Tamam'a bas.":
        "Filament Takip has opened in your browser. Press OK to close the app.",
}


def system_lang():
    """Bilgisayarın dili Türkçeyse 'tr', değilse 'en'."""
    try:
        if sys.platform == "win32":
            import ctypes
            return "tr" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x1F else "en"
        if sys.platform == "darwin":
            out = subprocess.run(["defaults", "read", "-g", "AppleLanguages"], capture_output=True,
                                 text=True, timeout=5).stdout
            return "tr" if out.strip(' (\n"').startswith("tr") else "en"
    except Exception:
        pass
    env = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    return "tr" if env.startswith("tr") else "en"


LANG = system_lang()


def tr(text):
    return EN.get(text, text) if LANG == "en" else text


class PrinterError(Exception):
    pass


class UserError(Exception):
    pass


# ---------------------------------------------------------------- yazıcı
class Printer:
    def __init__(self, host, port=None, api_key=""):
        self.host, self.port, self.api_key = host, port, api_key
        self.now = time.time()

    def _get(self, port, path):
        req = urllib.request.Request(f"http://{self.host}:{port}{path}")
        if self.api_key:
            req.add_header("X-Api-Key", self.api_key)
        with urllib.request.urlopen(req, timeout=6) as r:
            try:
                self.now = parsedate_to_datetime(r.headers["Date"]).timestamp()
            except Exception:
                self.now = time.time()
            return json.load(r)["result"]

    def get(self, path):
        err = None
        for port in ([self.port] if self.port else [7125, 80]):
            try:
                res = self._get(port, path)
                self.port = port
                return res
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    raise PrinterError("Yazıcı erişimi reddetti. Yazıcıda LAN erişimini aç "
                                       "veya ayarlara API anahtarı gir.")
                err = f"{tr('Yazıcı hatası')}: HTTP {e.code}"
            except (OSError, ValueError, KeyError, TypeError) as e:
                err = f"{tr('Yazıcıya ulaşılamıyor')} ({getattr(e, 'reason', None) or e})"
        raise PrinterError(err)

    def status(self):
        st = self.get("/printer/objects/query?" + OBJECTS)["status"]
        if not st.get("print_stats") or not st.get("print_task_config"):
            raise PrinterError("Yazıcı hazır değil veya bu cihaz bir Snapmaker U1 değil")
        return st

    def set_pref(self, key, value):
        """Ayarı yazar, sonra yazıcıdan geri okuyup gerçekten değiştiğini doğrular."""
        req = urllib.request.Request(
            f"http://{self.host}:{self.port or 7125}/printer/print_task_config/set_print_preferences",
            json.dumps({key: value}).encode(), {"Content-Type": "application/json"})
        if self.api_key:
            req.add_header("X-Api-Key", self.api_key)
        try:
            with urllib.request.urlopen(req, timeout=8) as r:
                ok = json.load(r)["result"].get("state") == "success"
        except urllib.error.HTTPError:
            ok = False
        except (OSError, ValueError, KeyError, AttributeError):
            raise PrinterError(tr("Yazıcıya ulaşılamıyor"))
        prefs = read_prefs(self.get("/printer/objects/query?print_task_config")["status"]["print_task_config"])
        if not ok or prefs.get(key) != value:
            raise PrinterError("Yazıcı ayarı kabul etmedi")
        return prefs

    def jobs(self, limit=50):
        return self.get(f"/server/history/list?limit={limit}&order=desc")["jobs"]

    def metadata(self, filename):
        try:
            return self.get("/server/files/metadata?filename=" + urllib.parse.quote(filename))
        except PrinterError:
            return {}


# ---------------------------------------------------------------- ağda arama
def own_addresses():
    """Bu bilgisayarın yerel ağ adresleri; internete çıkan bağdaştırıcı önce gelir."""
    out = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))         # UDP: paket gönderilmez, yalnızca yol seçilir
            out.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        out += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    ok = lambda a: ipaddress.ip_address(a).is_private and not a.startswith(("127.", "169.254."))
    return [a for a in dict.fromkeys(out) if ok(a)]


def neighbours():
    nets = list(dict.fromkeys(ipaddress.ip_network(a + "/24", strict=False) for a in own_addresses()))[:4]
    return [str(h) for n in nets for h in n.hosts()]


def probe(target):
    """Adresteki cihaz U1 ise bilgisini, değilse None döndürür."""
    host, port = target
    try:
        socket.create_connection(target, timeout=0.8).close()
    except OSError:
        return None

    def get(path):
        with urllib.request.urlopen(f"http://{host}:{port}{path}", timeout=4) as r:
            return json.loads(r.read(1_000_000))["result"]
    try:
        cfg = get("/printer/objects/query?print_task_config")["status"]["print_task_config"]
        if len(cfg["filament_color_rgba"]) != SLOTS or "extruder_map_table" not in cfg:
            return None
    except urllib.error.HTTPError as e:         # 7125'te anahtar isteyen bir yazıcı olabilir
        return {"host": host, "port": port, "name": "", "locked": True} \
            if e.code in (401, 403) and port == 7125 else None
    except Exception:
        return None
    try:
        name = str(get("/printer/info").get("hostname") or "")[:60]
    except Exception:
        name = ""
    return {"host": host, "port": port, "name": name, "locked": False}


SCAN_LOCK = threading.Lock()


def discover(hosts=None, ports=(7125, 80)):
    with SCAN_LOCK:
        hosts = neighbours() if hosts is None else hosts
        found = {}
        with ThreadPoolExecutor(200) as pool:
            for hit in pool.map(probe, [(h, p) for p in ports for h in hosts]):
                if hit:
                    found.setdefault(hit["host"], hit)
        return {"found": list(found.values()), "network": bool(hosts)}


# ---------------------------------------------------------------- yardımcılar
def num_list(v):
    if isinstance(v, (int, float)):
        v = [v]
    return [float(x) if isinstance(x, (int, float)) else 0.0 for x in v] if isinstance(v, list) else []


def slim_meta(meta):
    meta = meta or {}
    return {"mm": num_list(meta.get("filament_used_mm")), "g": num_list(meta.get("filament_weight")),
            "colour": meta.get("filament_colour") if isinstance(meta.get("filament_colour"), str) else ""}


def density_g_per_mm(ftype):
    t = (ftype or "").upper()
    for key in sorted(DENSITY, key=len, reverse=True):
        if t.startswith(key):
            return DENSITY[key] * AREA_MM2 / 1000
    return DENSITY["PLA"] * AREA_MM2 / 1000


def time_left(estimate, printed, progress):
    """Kalan saniye: önce dilimleyici tahmini, o aşılırsa veya yoksa dosyadaki ilerleme."""
    if estimate and estimate > printed:
        return estimate - printed
    if progress and progress >= 0.02:
        return printed * (1 - min(progress, 1.0)) / progress
    return None


def slot_of(name):
    tail = (name or "")[len("extruder"):] if (name or "").startswith("extruder") else "x"
    n = 0 if tail == "" else int(tail) if tail.isdigit() else -1
    return n if 0 <= n < SLOTS else None


def clean_uid(uid):
    parts = uid if isinstance(uid, list) else [uid]
    return "-".join(map(str, parts)) if any(parts) else ""


def colour_distance(a, b):
    try:
        pa, pb = ([int(c.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)] for c in (a, b))
        return sum((x - y) ** 2 for x, y in zip(pa, pb))
    except ValueError:
        return 10 ** 9


def read_prefs(cfg):
    """Bu yazılım sürümünün desteklediği ayarlar; açık/kapalı olanlar 1/0."""
    out = {k: int(cfg[k]) if isinstance(cfg[k], bool) else cfg[k] for k in PREFS if k in cfg}
    return {k: v for k, v in out.items() if v in PREFS[k]}


def read_slots(st):
    cfg = st["print_task_config"]
    rfid = (st.get("filament_detect") or {}).get("info") or []
    out = []
    for i in range(SLOTS):
        multi = cfg["filament_color_multi"][i] if cfg.get("filament_color_multi") else {}
        colors = [c.upper() for c in (multi.get("colors") or [])[:multi.get("nums") or 1]]
        if len(colors) < 2:
            colors = [cfg["filament_color_rgba"][i][:6].upper()]
        tag = rfid[i] if i < len(rfid) else {}
        out.append({
            "exist": bool(cfg["filament_exist"][i]), "colors": colors,
            "type": cfg["filament_type"][i], "sub": cfg["filament_sub_type"][i],
            "vendor": cfg["filament_vendor"][i],
            "uid": clean_uid(tag.get("CARD_UID")) if tag.get("OFFICIAL") else ""})
    return out


IDENT = ("colors", "type", "sub", "vendor")


def same(a, b, keys=IDENT):
    return all(a.get(k) == b.get(k) for k in keys)


# ---------------------------------------------------------------- takip
class Tracker:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.error = "Yazıcı adresi girilmedi"
        self.on_notify = None     # bildirim gösterebilen sistemde atanır: f(başlık, metin)
        self.on_keep = None       # sağ alt simge kurulunca atanır; yoksa Açık kal desteklenmiyor
        self.live = None
        self.prefs, self.pref_rev = {}, 0
        self.estimate = (None, None, 0)     # (iş, saniye, sorgu zamanı)
        self.last_ok = 0
        self.dirty = False
        self.saved_at = 0
        self.d = {"printer": {}, "spools": [], "slots": [None] * SLOTS, "entries": [],
                  "jobs": {}, "baseline": None, "cur": None, "next_id": 1, "theme": "auto", "lang": None,
                  "keep": False, "alert": 100}
        if self.path.exists():
            saved = json.loads(self.path.read_text("utf-8"))
            saved.setdefault("lang", "tr")      # yalnız Türkçe olan sürümden geçiş: dil değişmesin
            self.d.update(saved)
        self.printer = None
        self._make_printer()
        self.apply_lang()

    def _make_printer(self):
        p = self.d["printer"]
        self.printer = Printer(p["host"], p.get("port"), p.get("api_key", "")) if p.get("host") else None

    def save(self, force=True):
        self.dirty = True
        if force or time.time() - self.saved_at > 5:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.d, ensure_ascii=False, indent=1), "utf-8")
            os.replace(tmp, self.path)
            self.dirty, self.saved_at = False, time.time()

    def new_id(self):
        self.d["next_id"] += 1
        return self.d["next_id"] - 1

    def spool(self, sid):
        return next((s for s in self.d["spools"] if s["id"] == sid), None)

    @staticmethod
    def remaining(s):
        return s["initial"] - s["used"]

    # ---- slot tanıma
    def candidates(self, i):
        slot = self.d["slots"][i]
        busy = {s["spool"] for j, s in enumerate(self.d["slots"]) if s and j != i and s["exist"]}
        return [s for s in self.d["spools"] if not s["archived"] and s["id"] not in busy
                and same(s, slot, ("colors", "type"))]

    def resolve(self, i):
        """Takılan filamenti hafızadaki makaralarla eşleştir."""
        slot = self.d["slots"][i]
        slot["spool"], slot["suggest"] = None, []
        if slot["type"] in ("", "NONE", None):
            slot["status"] = "unset"
            return
        if slot["uid"]:
            hit = next((s for s in self.d["spools"] if slot["uid"] in s["uids"] and not s["archived"]), None)
            if hit:
                return self.assign(i, hit)
        cands = self.candidates(i)
        exact = [s for s in cands if same(s, slot)]
        sure = (len(exact) == 1 and self.remaining(exact[0]) > 0
                and not (slot["uid"] and exact[0]["uids"]))
        if sure:
            return self.assign(i, exact[0])
        slot["status"] = "choose" if cands else "new"
        slot["suggest"] = [s["id"] for s in sorted(cands, key=lambda s: -s["last_seen"])]

    def assign(self, i, spool):
        slot = self.d["slots"][i]
        for j, other in enumerate(self.d["slots"]):
            if other and j != i and other["spool"] == spool["id"]:
                other["spool"] = None
                if other["exist"]:
                    other["status"], other["suggest"] = "new", []
        slot["spool"], slot["status"], slot["suggest"] = spool["id"], "ok", []
        spool["last_seen"] = time.time()
        if slot["uid"] and slot["uid"] not in spool["uids"]:
            spool["uids"].append(slot["uid"])
        for jid, g in slot["pending"].items():      # tanıtılmadan önce basılan gramlar
            self.add_entry(spool, i, jid, g)
        slot["pending"] = {}

    def update_slots(self, fresh):
        changed = False
        for i, new in enumerate(fresh):
            old = self.d["slots"][i]
            if old and all(old[k] == new[k] for k in new):
                continue
            changed = True
            if old is None:
                old = self.d["slots"][i] = dict(new, spool=None, status="new", suggest=[], pending={})
                if new["exist"]:
                    self.resolve(i)
                else:
                    old["status"] = "empty"
                continue
            inserted = new["exist"] and not old["exist"]
            differs = not same(old, new) or (new["uid"] and new["uid"] != old["uid"])
            if not new["exist"]:
                # Makara bağlı kalır: uç bittikten sonra hortumda kalan da ondan düşer.
                old["exist"], old["status"] = False, "empty"
                continue
            if differs:
                old["pending"] = {}
            old.update(new)
            if inserted or differs:
                self.resolve(i)
        return changed

    # ---- tüketim
    def add_entry(self, spool, i, jid, g):
        job = self.d["jobs"].get(jid, {})
        e = next((e for e in self.d["entries"]
                  if e["job"] == jid and e["spool"] == spool["id"] and not e["undone"]), None)
        if e is None:
            e = {"id": self.new_id(), "job": jid, "spool": spool["id"], "slot": i, "g": 0.0,
                 "file": job.get("file", ""), "time": time.time(), "offline": False, "undone": False}
            self.d["entries"].append(e)
        e["g"] += g
        e["offline"] = e["offline"] or bool(job.get("offline"))
        spool["used"] += g
        spool["last_seen"] = time.time()

    def g_per_mm(self, job, i):
        for t, (mm, g) in enumerate(zip(job["meta"]["mm"], job["meta"]["g"])):
            if self.mapped(job, t) == i and mm > 100 and 0.0015 < g / mm < 0.006:
                return g / mm
        return density_g_per_mm((self.d["slots"][i] or {}).get("type"))

    @staticmethod
    def mapped(job, tool):
        m = job.get("map") or []
        i = m[tool] if tool < len(m) else tool
        return i if isinstance(i, int) and 0 <= i < SLOTS else 0

    def plan(self, job):
        out = [0.0] * SLOTS
        for t, mm in enumerate(job["meta"]["mm"]):
            out[self.mapped(job, t)] += mm
        return out

    def charge(self, jid, i, mm):
        job, slot = self.d["jobs"][jid], self.d["slots"][i]
        job["slots_mm"][i] += mm
        g = mm * self.g_per_mm(job, i)
        spool = self.spool(slot["spool"]) if slot and slot["spool"] else None
        if spool:
            self.add_entry(spool, i, jid, g)
        elif slot:
            slot["pending"][jid] = slot["pending"].get(jid, 0.0) + g

    def consume(self, jid, total_mm, tool=None):
        """İşin toplam tüketimini total_mm'ye getir; eksik kalan kısmı slotlara yaz."""
        job = self.d["jobs"][jid]
        delta = total_mm - job["mm"]
        if delta < NOISE_MM:
            return False
        job["mm"] = total_mm
        if tool is not None:
            self.charge(jid, tool, delta)
            return True
        left = [max(0.0, p - d) for p, d in zip(self.plan(job), job["slots_mm"])]
        if sum(left) <= 0:
            left = [0.0] * SLOTS
            left[job["tool"] if job["tool"] is not None else 0] = 1.0
        s = sum(left)
        for i, w in enumerate(left):
            if w > 0:
                self.charge(jid, i, delta * w / s)
        return True

    def open_job(self, row, mapping):
        meta = slim_meta(row.get("metadata"))
        if not meta["mm"]:
            meta = slim_meta(self.printer.metadata(row["filename"]))
        job = {"file": row["filename"], "mm": 0.0, "slots_mm": [0.0] * SLOTS, "tool": None,
               "map": mapping or [], "meta": meta, "status": "in_progress", "offline": False}
        self.d["jobs"][row["job_id"]] = job
        return job

    def poll(self):
        rev = self.pref_rev
        st = self.printer.status()
        ps, cfg = st["print_stats"], st["print_task_config"]
        tool = slot_of((st.get("toolhead") or {}).get("extruder"))
        fresh = read_slots(st)
        used, active = float(ps.get("filament_used") or 0), ps.get("state") in ACTIVE
        now = time.time()
        printed = float(ps.get("print_duration") or 0)
        job_key = (ps.get("filename"), self.d["cur"])
        if active and (self.estimate[0] != job_key or (not self.estimate[1] and now - self.estimate[2] > 60)):
            est = self.printer.metadata(ps["filename"]).get("estimated_time")
            self.estimate = (job_key, est if isinstance(est, (int, float)) else None, now)
        left = time_left(self.estimate[1], printed, (st.get("virtual_sdcard") or {}).get("progress")) if active else None
        with self.lock:
            gap = now - self.last_ok > GAP_S
            prev = self.live or {}
            cur = self.d["cur"]
            fetch = (self.d["baseline"] is None or gap or (cur and not active)
                     or (active and (not cur or ps["filename"] != self.d["jobs"][cur]["file"]
                                     or ps["total_duration"] < prev.get("total_duration", 0))))
        rows = self.printer.jobs() if fetch else None
        with self.lock:
            changed = False
            if rows is not None:
                # Geçmişteki tüketim, slotlar güncellenmeden önce takılı olana yazılır.
                changed = self.sync_history(rows, ps, cfg, active, used, fresh)
            changed |= self.update_slots(fresh)
            cur = self.d["cur"]
            if cur and active:
                job = self.d["jobs"][cur]
                if cfg.get("extruder_map_table"):
                    job["map"] = cfg["extruder_map_table"]
                # Kafa değiştiyse aradaki tüketim önceki kafaya aittir.
                changed |= self.consume(cur, used, None if gap else
                                        job["tool"] if job["tool"] is not None else tool)
                job["tool"] = tool if tool is not None else job["tool"]
            self.live = {"state": ps.get("state"), "filename": ps.get("filename"),
                         "total_duration": ps.get("total_duration") or 0, "tool": tool,
                         "left": left, "total": None if left is None else printed + left,
                         "layer": (ps.get("info") or {}).get("current_layer"),
                         "layers": (ps.get("info") or {}).get("total_layer")}
            if rev == self.pref_rev:        # bu sırada ayar değiştiyse eski değeri gösterme
                self.prefs = read_prefs(cfg)
            self.last_ok, self.error = now, None
            if self.printer.port != self.d["printer"].get("port"):
                self.d["printer"]["port"] = self.printer.port
                changed = True
            if changed or self.dirty:
                self.save(force=not (cur and active))
            self.check_alerts()

    # ---- azalma bildirimi
    def need(self):
        """Süren baskının her slottan daha kaç gram kullanacağı."""
        cur = self.d["jobs"].get(self.d["cur"]) if self.d["cur"] else None
        if not cur:
            return [0.0] * SLOTS
        return [max(0.0, p - d) * self.g_per_mm(cur, i)
                for i, (p, d) in enumerate(zip(self.plan(cur), cur["slots_mm"]))]

    def check_alerts(self):
        """Her makara için bir kez 'azalıyor', her baskı için bir kez 'yetmeyebilir' der."""
        limit = self.d["alert"]
        if not limit or not self.on_notify:
            return
        for i, need in enumerate(self.need()):
            slot = self.d["slots"][i]
            s = self.spool(slot["spool"]) if slot and slot["exist"] and slot["spool"] else None
            if not s:
                continue
            left = max(0.0, self.remaining(s))
            low = left <= limit
            tell_low = low and not s.get("told_low")
            tell_short = need > left and s.get("told_job") != self.d["cur"]
            if low != bool(s.get("told_low")):
                s["told_low"] = low         # ağırlık düzeltilip eşiğin üstüne çıkınca yeniden kurulur
                self.dirty = True
            if not tell_low and not tell_short:
                continue
            name = s["name"] or " ".join(s[k] for k in ("vendor", "type", "sub") if s[k] and s[k] != "NONE")
            text = tr("Slot {slot}, {name}: {left} g kaldı.").format(slot=i + 1, name=name, left=round(left))
            if need > left:
                s["told_job"] = self.d["cur"]
                text += " " + tr("Bu baskıya {need} g daha gerekiyor.").format(need=math.ceil(need))
            self.save()
            self.on_notify(tr("Filament yetmeyebilir") if need > left else tr("Filament azalıyor"), text)

    def set_alert(self, grams):
        if isinstance(grams, bool) or grams not in ALERTS or not self.on_notify:
            raise UserError("Geçersiz ayar")
        with self.lock:
            self.d["alert"] = grams
            self.save()
        self.on_keep()

    def sync_history(self, rows, ps, cfg, active, used, fresh):
        num = lambda r: int(r["job_id"], 16)
        rows = sorted(rows, key=num)
        running = rows[-1] if (rows and active and rows[-1]["status"] == "in_progress"
                               and rows[-1]["filename"] == ps["filename"]) else None
        if self.d["baseline"] is None:                  # ilk bağlantı: geçmiş sayılmaz
            self.d["baseline"] = num(rows[-1]) if rows else 0
            if running:
                self.open_job(running, cfg.get("extruder_map_table"))["mm"] = used
                self.d["cur"] = running["job_id"]
            return True
        changed = False
        for row in rows:
            jid, job = row["job_id"], self.d["jobs"].get(row["job_id"])
            if row is running or (job is None and num(row) <= self.d["baseline"]):
                continue
            if row["status"] == "in_progress" or (job and job["status"] != "in_progress"):
                continue
            if job is None:
                job = self.open_job(row, (cfg.get("reprint_info") or {}).get("extruder_map_table"))
                job["offline"] = True
                self.pick_slots(job, fresh)
            total = float(row.get("filament_used") or 0)
            small = total - job["mm"] < 100 and not job["offline"]
            self.consume(jid, total, job["tool"] if small else None)
            job["status"] = row["status"]
            self.d["baseline"] = max(self.d["baseline"], num(row))
            changed = True
        cur = self.d["cur"]
        if cur and (running is None or running["job_id"] != cur) and self.d["jobs"][cur]["status"] != "in_progress":
            self.d["cur"], changed = None, True
        if running and running["job_id"] != self.d["cur"]:
            jid = running["job_id"]
            job = self.d["jobs"].get(jid)
            if job is None:
                before = [j for j in self.d["jobs"].values() if j["file"] == running["filename"]
                          and j["status"] not in ("completed", "cancelled", "in_progress")]
                job = self.open_job(running, cfg.get("extruder_map_table"))
                # Elektrik kesintisinden devam: sayaç eski değerle başlar, iki kez düşme.
                resumed = ps["total_duration"] > self.printer.now - running["start_time"] + 120
                if resumed and before:
                    job["mm"] = min(used, before[-1]["mm"])
                    job["slots_mm"] = list(before[-1]["slots_mm"])
            self.d["cur"], changed = jid, True
        for jid in sorted(self.d["jobs"], key=lambda j: int(j, 16))[:-200]:
            if jid != self.d["cur"]:
                del self.d["jobs"][jid]
        return changed

    def pick_slots(self, job, fresh):
        """Program kapalıyken hem baskı hem makara değişimi olduysa: dilimleyici rengi
        yeni makaraya daha yakınsa slotu tüketimden önce güncelle."""
        colours = [c.strip().strip('"') for c in job["meta"]["colour"].split(";")]
        for t, mm in enumerate(job["meta"]["mm"]):
            i = self.mapped(job, t)
            old, new = self.d["slots"][i], fresh[i]
            if mm <= 0 or t >= len(colours) or not old or not new["exist"] or same(old, new):
                continue
            if colour_distance(colours[t], new["colors"][0]) < colour_distance(colours[t], old["colors"][0]):
                self.update_slots([new if j == i else {k: s[k] for k in new}
                                   for j, s in enumerate(self.d["slots"])])

    def loop(self):
        while True:
            if self.printer:
                printer = self.printer
                try:
                    self.poll()
                except PrinterError as e:
                    if printer is self.printer:
                        self.error = str(e)
                except Exception as e:      # takip iş parçacığı asla ölmesin
                    self.error = f"{tr('Beklenmeyen hata')}: {type(e).__name__}: {e}"
            self.wake.wait(1.0 if not self.error else 5.0)
            self.wake.clear()

    # ---- kullanıcı işlemleri
    def set_printer(self, host, api_key=None):
        host = str(host or "").strip()
        u = urllib.parse.urlsplit(host if "://" in host else "http://" + host)
        try:
            name, port = u.hostname, u.port
        except ValueError:
            name = None
        if not name:
            raise UserError("Geçerli bir IP adresi gir, örnek: 192.168.1.50")
        with self.lock:
            old = self.d["printer"]
            self.d["printer"] = {"host": name, "port": port,
                                 "api_key": api_key if api_key else old.get("api_key", "")}
            self.error = "Bağlanılıyor…"
            self._make_printer()
            self.save()
        self.wake.set()

    def _slot(self, i):
        if not isinstance(i, int) or not 0 <= i < SLOTS or not self.d["slots"][i]:
            raise UserError("Slot bulunamadı")
        slot = self.d["slots"][i]
        if not slot["exist"]:
            raise UserError("Bu slotta filament takılı değil")
        if slot["status"] == "unset":
            raise UserError("Önce yazıcı ekranından filament türünü ve rengini seç")
        return slot

    @staticmethod
    def _grams(g, allow_zero=False):
        if isinstance(g, bool) or not isinstance(g, (int, float)) or not math.isfinite(g) \
                or g > 20000 or g < 0 or (g == 0 and not allow_zero):
            raise UserError("Geçerli bir ağırlık gir")
        return float(g)

    def new_spool(self, i, grams, name=""):
        with self.lock:
            slot, grams = self._slot(i), self._grams(grams)
            s = {k: slot[k] for k in IDENT}
            s.update(id=self.new_id(), name=str(name or "").strip()[:60], initial=grams, used=0.0,
                     uids=[], archived=False, last_seen=time.time(),
                     told_low=grams <= self.d["alert"])      # az gramı kullanıcı kendi girdi, bildirme
            old = self.spool(slot["spool"]) if slot["spool"] else None
            if old and slot["uid"] in old["uids"]:
                old["uids"].remove(slot["uid"])
            self.d["spools"].append(s)
            self.assign(i, s)
            self.save()

    def link(self, i, sid):
        with self.lock:
            slot, s = self._slot(i), self.spool(sid)
            if not s:
                raise UserError("Makara bulunamadı")
            if any(o and j != i and o["exist"] and o["spool"] == sid for j, o in enumerate(self.d["slots"])):
                raise UserError("Bu makara başka bir slotta takılı görünüyor")
            s.update({k: slot[k] for k in IDENT}, archived=False)
            self.assign(i, s)
            self.save()

    def edit(self, sid, grams=None, name=None, archived=None):
        with self.lock:
            s = self.spool(sid)
            if not s:
                raise UserError("Makara bulunamadı")
            if archived and any(o and o["exist"] and o["spool"] == sid for o in self.d["slots"]):
                raise UserError("Takılı makara arşivlenemez")
            if grams is not None:
                grams = self._grams(grams, allow_zero=True)
                s["initial"] = max(s["initial"], grams)
                s["used"] = s["initial"] - grams
                s["told_low"] = grams <= self.d["alert"]
            if name is not None:
                s["name"] = str(name).strip()[:60]
            if archived is not None:
                s["archived"] = bool(archived)
            self.save()

    def set_pref(self, key, value):
        if key not in PREFS or isinstance(value, bool) or value not in PREFS[key]:
            raise UserError("Geçersiz ayar")
        printer = self.printer
        if not printer or self.error:
            raise UserError("Yazıcı bağlı değil")
        try:
            prefs = printer.set_pref(key, value)
        except PrinterError as e:
            raise UserError(str(e))
        with self.lock:
            if printer is self.printer:
                self.prefs, self.pref_rev = prefs, self.pref_rev + 1

    def set_theme(self, theme):
        if theme not in ("auto", "light", "dark"):
            raise UserError("Geçersiz tema")
        with self.lock:
            self.d["theme"] = theme
            self.save()

    def set_keep(self, on):
        if not isinstance(on, bool) or not self.on_keep:
            raise UserError("Geçersiz ayar")
        with self.lock:
            self.d["keep"] = on
            self.save()
        self.on_keep()

    def apply_lang(self):
        global LANG
        LANG = self.d["lang"] or system_lang()

    def set_lang(self, lang):
        if lang not in ("tr", "en"):
            raise UserError("Geçersiz dil")
        with self.lock:
            self.d["lang"] = lang
            self.apply_lang()
            self.save()

    def undo(self, eid):
        with self.lock:
            e = next((e for e in self.d["entries"] if e["id"] == eid), None)
            if not e or e["undone"]:
                raise UserError("Kayıt bulunamadı")
            if e["job"] == self.d["cur"]:
                raise UserError("Baskı sürerken geri alınamaz")
            e["undone"] = True
            self.spool(e["spool"])["used"] -= e["g"]
            self.save()

    def state(self):
        with self.lock:
            need = self.need()
            p = self.d["printer"]
            return {
                "app": "filament-takip", "theme": self.d["theme"],
                "keep": bool(self.d["keep"]), "tray": bool(self.on_keep), "alert": self.d["alert"],
                "printer": {"host": p.get("host", ""), "has_key": bool(p.get("api_key"))},
                "error": self.error and tr(self.error), "live": self.live,
                "prefs": self.prefs,
                "slots": [s and dict({k: v for k, v in s.items() if k not in ("uid", "pending")},
                                     pending=sum(s["pending"].values()), need=need[i])
                          for i, s in enumerate(self.d["slots"])],
                "spools": [dict({k: v for k, v in s.items() if k != "uids"}, remaining=self.remaining(s))
                           for s in self.d["spools"]],
                "entries": self.d["entries"][:-101:-1], "cur": self.d["cur"]}


# ---------------------------------------------------------------- web arayüzü
def make_handler(tracker, local_only, show=lambda: None):
    actions = {
        "/api/show": lambda b: show(),
        "/api/discover": lambda b: discover(),
        "/api/printer": lambda b: tracker.set_printer(b.get("host"), b.get("api_key")),
        "/api/slot/new": lambda b: tracker.new_spool(b.get("slot"), b.get("grams"), b.get("name")),
        "/api/slot/link": lambda b: tracker.link(b.get("slot"), b.get("spool")),
        "/api/spool": lambda b: tracker.edit(b.get("id"), b.get("grams"), b.get("name"), b.get("archived")),
        "/api/pref": lambda b: tracker.set_pref(b.get("key"), b.get("value")),
        "/api/theme": lambda b: tracker.set_theme(b.get("theme")),
        "/api/keep": lambda b: tracker.set_keep(b.get("on")),
        "/api/alert": lambda b: tracker.set_alert(b.get("grams")),
        "/api/lang": lambda b: tracker.set_lang(b.get("lang")),
        "/api/undo": lambda b: tracker.undo(b.get("id")),
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def reply(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def allowed(self):
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            if local_only and host not in ("127.0.0.1", "localhost"):
                self.reply(403, {"error": tr("Erişim yok")})
                return False
            return True

        def do_GET(self):
            if not self.allowed():
                return
            if self.path in FILES:
                name, ctype = FILES[self.path]
                body = (WEB / name).read_bytes()
                if self.path == "/":        # tema ilk çizimden önce belli olsun
                    body = body.replace(b"__TEMA__", tracker.d["theme"].encode()).replace(b"__DIL__", LANG.encode())
                self.reply(200, body, ctype)
            elif self.path == "/api/state":
                self.reply(200, tracker.state())
            else:
                self.reply(404, {"error": tr("Yok")})

        def do_POST(self):
            if not self.allowed():
                return
            # JSON şartı, başka sitelerin bu adrese form göndermesini engeller.
            if self.headers.get("Content-Type") != "application/json" or self.path not in actions:
                return self.reply(400, {"error": tr("Geçersiz istek")})
            try:
                body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 65536)))
                if not isinstance(body, dict):
                    raise ValueError
                self.reply(200, actions[self.path](body) or tracker.state())
            except UserError as e:
                self.reply(400, {"error": tr(str(e))})
            except ValueError:
                self.reply(400, {"error": tr("Geçersiz istek")})

    return Handler


class Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"   # Windows'ta aynı portu iki kopya paylaşmasın
    daemon_threads = True


# ---------------------------------------------------------------- masaüstü
def data_file():
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home())
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "FilamentTakip" / "veri.json"


def import_old(target, folder):
    """İlk açılışta programın yanındaki eski sürüm kaydını kopyala (aslı yerinde kalır)."""
    old = Path(folder) / "veri.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists() and old.is_file():
        shutil.copy2(old, target)


def message(text):
    text = tr(text)
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "Filament Takip", 0x40)
    else:
        print(text)


def running_app(port):
    """Porttaki program: 'yeni', 'eski' (ilk .bat sürümü) veya None."""
    base = f"http://127.0.0.1:{port}"
    try:
        with urllib.request.urlopen(base + "/api/state", timeout=3) as r:
            state = json.load(r)
        if state.get("app") != "filament-takip":
            return "eski" if "slots" in state and "spools" in state else None
        urllib.request.urlopen(urllib.request.Request(
            base + "/api/show", b"{}", {"Content-Type": "application/json"}), timeout=3).close()
        return "yeni"
    except (OSError, ValueError, AttributeError):
        return None


def open_server(ports, host):
    for port in ports:
        try:
            return Server((host, port), BaseHTTPRequestHandler)
        except OSError:
            found = running_app(port)
            if found == "eski":
                message("Eski sürüm hâlâ açık. Görev çubuğundaki siyah 'Filament Takip' "
                        "penceresini kapatıp programı yeniden aç.")
            if found:
                return None
    message("Program için boş bir bağlantı noktası bulunamadı.")
    return None


def main():
    ap = argparse.ArgumentParser(description="Snapmaker U1 filament takibi")
    ap.add_argument("--port", type=int)
    ap.add_argument("--veri", help="kayıt dosyası")
    ap.add_argument("--ag", action="store_true", help="aynı ağdaki telefon vb. cihazlar da açabilsin")
    ap.add_argument("--penceresiz", action="store_true", help="pencere açmadan çalış")
    a = ap.parse_args()
    server = open_server([a.port] if a.port else PORTS, "0.0.0.0" if a.ag else "127.0.0.1")
    if not server:
        return
    path = Path(a.veri) if a.veri else data_file()
    if not a.veri:
        import_old(path, Path(sys.executable).parent if getattr(sys, "frozen", False) else HERE.parent)
    tracker = Tracker(path)
    windows = []

    def show():
        for w in windows:
            w.restore()
            w.show()

    server.RequestHandlerClass = make_handler(tracker, not a.ag, show)
    threading.Thread(target=tracker.loop, daemon=True).start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        if a.penceresiz:
            threading.Event().wait()
        elif not open_window(url, windows, tracker):
            webbrowser.open(url)
            if sys.platform == "win32":
                message("Filament Takip tarayıcıda açıldı. Programı kapatmak için Tamam'a bas.")
            else:
                print(f"Filament Takip: {url}")
                threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        with tracker.lock:
            tracker.save()


def add_tray(window, tracker):
    """Windows'ta sağ alttaki simge. Açık kal etkinken pencereyi kapatmak onu yalnızca gizler."""
    from System import Action
    from System.Windows.Forms import CloseReason, ContextMenuStrip, FormWindowState, MouseButtons, NotifyIcon, ToolTipIcon
    form = window.native
    icon, menu = NotifyIcon(), ContextMenuStrip()
    leaving, told = [], []

    def show(*_):
        form.Show()
        if form.WindowState == FormWindowState.Minimized:
            form.WindowState = FormWindowState.Normal
        form.Activate()

    def leave(*_):
        leaving.append(1)
        form.Close()

    def closing(_, e):
        # Windows kapanırken engel olma; yalnızca kullanıcının kapatmasını gizlemeye çevir
        if not tracker.d["keep"] or leaving or e.CloseReason != CloseReason.UserClosing:
            return
        e.Cancel = True
        form.Hide()
        if not told:
            told.append(1)
            icon.ShowBalloonTip(4000, "Filament Takip", tr("Program burada çalışmaya devam ediyor."), ToolTipIcon.Info)

    def closed(*_):
        icon.Visible = False
        icon.Dispose()

    def label(*_):
        open_item.Text, quit_item.Text = tr("Aç"), tr("Çıkış")

    def refresh():
        # Windows bildirimi yalnızca görünür bir simgeden gösterir
        icon.Visible = bool(tracker.d["keep"] or tracker.d["alert"])

    def notify(title, text):
        form.BeginInvoke(Action(lambda: icon.ShowBalloonTip(10000, title, text, ToolTipIcon.Warning)))

    def setup():
        nonlocal open_item, quit_item
        open_item, quit_item = menu.Items.Add("-"), menu.Items.Add("-")
        label()
        open_item.Click += show
        quit_item.Click += leave
        menu.Opening += label
        icon.Icon, icon.Text, icon.ContextMenuStrip = form.Icon, "Filament Takip", menu
        icon.MouseClick += lambda _, e: show() if e.Button == MouseButtons.Left else None
        icon.BalloonTipClicked += show
        form.FormClosing += closing
        form.FormClosed += closed
        refresh()
        tracker.on_notify = notify
        tracker.on_keep = lambda: form.BeginInvoke(Action(refresh))

    open_item = quit_item = None
    form.Invoke(Action(setup))
    return icon


def open_window(url, windows, tracker):
    """Pencereyi açar, kapanana kadar bekler. Sistemde uygun web bileşeni yoksa False."""
    try:
        import webview
        if sys.platform == "win32":
            from webview.platforms import winforms
            if not winforms.is_chromium:        # WebView2 yok; eski IE motoru arayüzü çizemez
                return False
        windows.append(webview.create_window("Filament Takip", url, width=1240, height=860,
                                             min_size=(420, 560), text_select=True))
        if sys.platform == "win32":
            windows[0].events.shown += lambda: add_tray(windows[0], tracker)
        webview.start()
        return True
    except Exception as e:
        print(f"Pencere açılamadı: {e}")
        windows.clear()
        return False


if __name__ == "__main__":
    main()
