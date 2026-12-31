import json, sys, tempfile, threading, unittest, urllib.request
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).parent.parent))
import filament_takip as f
sys.path.insert(0, str(Path(__file__).parent))
from sahte_yazici import FakeU1


class T(unittest.TestCase):
    def test_eski_kayit_bir_kez_kopyalanir(self):
        with tempfile.TemporaryDirectory() as d:
            old, new = Path(d) / "veri.json", Path(d) / "a" / "b" / "veri.json"
            old.write_text("1"); f.import_old(new, d); self.assertEqual(new.read_text(), "1")
            old.write_text("2"); f.import_old(new, d); self.assertEqual(new.read_text(), "1")

    def test_ikinci_kopya_var_olan_pencereyi_gosterir_ve_dosyalar_sunulur(self):
        with tempfile.TemporaryDirectory() as d:
            shown, s = [], f.open_server([0], "127.0.0.1")
            s.RequestHandlerClass = f.make_handler(f.Tracker(Path(d) / "v.json"), True, lambda: shown.append(1))
            threading.Thread(target=s.serve_forever, daemon=True).start()
            port = s.server_address[1]
            self.assertIsNone(f.open_server([port], "127.0.0.1")); self.assertEqual(shown, [1])
            for path in f.FILES:
                self.assertEqual(urllib.request.urlopen(f"http://127.0.0.1:{port}{path}").status, 200)
            s.shutdown(); s.server_close()

    def test_agda_yalnizca_u1_bulunur(self):
        u, s = FakeU1(), f.open_server([0], "127.0.0.1")        # s: yazıcı olmayan bir web sunucusu
        threading.Thread(target=s.serve_forever, daemon=True).start()
        r = f.discover(["127.0.0.1"], (s.server_address[1], u.port))
        self.assertEqual([(p["host"], p["port"], p["locked"]) for p in r["found"]], [("127.0.0.1", u.port, False)])
        self.assertEqual(f.discover([], (u.port,)), {"found": [], "network": False})
        for x in (u.srv, s): x.shutdown(); x.server_close()

    def test_taranan_adresler_yalnizca_yerel_ag(self):
        with mock.patch.object(f, "own_addresses", return_value=["192.168.1.7", "192.168.1.9", "10.0.0.2"]):
            n = f.neighbours()
        self.assertEqual((len(n), n[0], n[-1]), (508, "192.168.1.1", "10.0.0.254"))

    def test_butun_mesajlarin_ingilizcesi_var(self):
        import ast
        tree = ast.parse(Path(f.__file__).read_text("utf-8"))
        texts = [c.args[0].value for c in ast.walk(tree) if isinstance(c, ast.Call)
                 and getattr(c.func, "id", "") in ("UserError", "PrinterError", "message", "tr")
                 and c.args and isinstance(c.args[0], ast.Constant)]
        self.assertGreater(len(texts), 20)
        self.assertEqual([x for x in texts if x not in f.EN], [])

    def test_acik_kal_hatirlanir(self):
        with tempfile.TemporaryDirectory() as d:
            t, calls = f.Tracker(Path(d) / "v.json"), []
            self.assertEqual((t.state()["keep"], t.state()["tray"]), (False, False))
            with self.assertRaises(f.UserError): t.set_keep(True)       # simge yoksa açılamaz
            t.on_keep = lambda: calls.append(1)
            with self.assertRaises(f.UserError): t.set_keep("x")
            t.set_keep(True); self.assertEqual(calls, [1])
            self.assertTrue(f.Tracker(t.path).state()["keep"])

    def test_dil_secimi_hatirlanir(self):
        with tempfile.TemporaryDirectory() as d:
            t = f.Tracker(Path(d) / "v.json")
            t.set_lang("en"); self.assertEqual(f.Tracker(t.path).state()["error"], "No printer address yet")
            t.set_lang("tr"); self.assertEqual(t.state()["error"], "Yazıcı adresi girilmedi")

    def test_eski_surumden_gecen_turkce_kalir(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(f, "system_lang", return_value="en"):
            p = Path(d) / "v.json"
            self.assertEqual(f.Tracker(p).state()["error"], "No printer address yet")
            p.write_text('{"printer": {}}', "utf-8")
            self.assertEqual(f.Tracker(p).state()["error"], "Yazıcı adresi girilmedi")

    def test_eski_surum_acikken_uyarir(self):
        with mock.patch.object(f, "running_app", return_value="eski"), mock.patch.object(f, "message") as m, \
                mock.patch.object(f, "Server", side_effect=OSError):
            self.assertIsNone(f.open_server([1], "127.0.0.1")); m.assert_called_once()


if __name__ == "__main__":
    unittest.main()
