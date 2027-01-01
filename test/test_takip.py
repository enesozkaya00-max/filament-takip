import sys, tempfile, unittest
from pathlib import Path
sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parent.parent)]
from filament_takip import Tracker, UserError, time_left
from sahte_yazici import FakeU1

K = 0.003   # test dosyalarında g/mm


class T(unittest.TestCase):
    def setUp(self):
        self.u = FakeU1()
        self.dir = tempfile.TemporaryDirectory()
        self.t = self.make()
        self.t.set_printer(f"http://127.0.0.1:{self.u.port}/")
        self.t.poll()

    def tearDown(self):
        self.u.srv.shutdown(); self.u.srv.server_close(); self.dir.cleanup()

    def make(self): return Tracker(Path(self.dir.name) / "v.json")
    def restart(self):
        self.t.save(); self.t = self.make()
    def left(self, i):
        s = self.t.d["slots"][i]; return self.t.remaining(self.t.spool(s["spool"]))
    def status(self, i): return self.t.d["slots"][i]["status"]
    def swap(self, i, colour, typ="PLA"):
        self.u.exist[i] = False; self.t.poll()
        self.u.exist[i] = True; self.t.poll()           # yazıcı hâlâ eski rengi gösterir
        self.u.fil[i] = ["Snapmaker", typ, "Basic", colour]; self.t.poll()

    def test_renk_degisip_geri_takilinca_hatirlar(self):
        self.t.new_spool(0, 1000)
        self.u.start("a", (10000,), (30,)); self.t.poll()
        self.u.extrude(10000); self.t.poll(); self.u.end(); self.t.poll()
        self.assertAlmostEqual(self.left(0), 970)
        self.swap(0, "00FF00"); self.assertEqual(self.status(0), "new")
        self.t.new_spool(0, 500); self.assertAlmostEqual(self.left(0), 500)
        self.restart()
        self.swap(0, "E02020"); self.assertAlmostEqual(self.left(0), 970)

    def test_baska_slota_takilinca_tanir(self):
        self.t.new_spool(0, 800); self.swap(0, "00FF00"); self.swap(2, "E02020")
        self.assertAlmostEqual(self.left(2), 800)

    def test_cok_renk_ve_iptal(self):
        for i in range(2): self.t.new_spool(i, 1000)
        self.u.start("b", (20000, 20000), (60, 60)); self.t.poll()
        self.u.extrude(4000, 0); self.t.poll()
        self.u.tool = 1; self.t.poll()
        self.u.extrude(2000, 1); self.t.poll()
        self.u.end("cancelled", "cancelled"); self.t.poll()
        self.assertAlmostEqual(self.left(0), 988); self.assertAlmostEqual(self.left(1), 994)

    def test_program_kapaliyken_basilan_plana_ve_eslemeye_gore_duser(self):
        for i in range(4): self.t.new_spool(i, 1000)
        self.restart()
        self.u.map = [2, 3] + [0] * 30
        self.u.start("c", (20000, 10000), (60, 30)); self.u.extrude(30000); self.u.end()
        self.t.poll(); self.t.poll()
        self.assertEqual([round(self.left(i)) for i in range(4)], [1000, 1000, 940, 970])
        self.assertTrue(self.t.d["entries"][0]["offline"])
        self.restart(); self.t.poll(); self.assertAlmostEqual(self.left(2), 940)

    def test_baski_ortasinda_program_yeniden_acilir(self):
        self.t.new_spool(0, 1000)
        self.u.start("d", (10000,), (30,)); self.t.poll(); self.u.extrude(3000); self.t.poll()
        self.restart(); self.u.extrude(5000); self.t.poll()
        self.u.extrude(2000); self.u.end(); self.t.poll()
        self.assertAlmostEqual(self.left(0), 970)

    def test_kapaliyken_makara_da_degisti(self):
        self.t.new_spool(0, 1000); red = self.t.d["spools"][0]
        self.restart()
        self.u.fil[0][3] = "00FF00"
        self.u.start("e", (10000,), (30,), "#00EE00"); self.u.extrude(10000); self.u.end(); self.t.poll()
        self.assertEqual(self.t.spool(red["id"])["used"], 0)
        self.t.new_spool(0, 1000); self.assertAlmostEqual(self.left(0), 970)

    def test_elektrik_kesintisi_iki_kez_dusmez(self):
        self.t.new_spool(0, 1000)
        self.u.start("f", (20000,), (60,)); self.t.poll(); self.u.extrude(10000); self.t.poll()
        self.u.jobs[-1]["status"] = "interrupted"
        self.u.ps.update(state="standby", filename="", filament_used=0, total_duration=0); self.t.poll()
        self.u.start("f", (20000,), (60,), used=10000, duration=3600); self.t.poll()
        self.u.extrude(10000); self.t.poll(); self.u.end(); self.t.poll()
        self.assertAlmostEqual(self.left(0), 940)

    def test_ayni_dosya_pes_pese(self):
        self.t.new_spool(0, 1000)
        for _ in range(2):
            self.u.start("g", (10000,), (30,)); self.t.poll()
            self.u.extrude(10000); self.t.poll(); self.u.end()
        self.t.poll(); self.assertAlmostEqual(self.left(0), 940)

    def test_agirlik_baski_sirasinda_girilir(self):
        self.u.start("h", (10000,), (30,)); self.t.poll(); self.u.extrude(5000); self.t.poll()
        self.t.new_spool(0, 1000); self.assertAlmostEqual(self.left(0), 985)

    def test_ayni_renkten_iki_makara_sorulur(self):
        self.t.new_spool(0, 1000); self.t.new_spool(0, 700)
        self.swap(0, "00FF00"); self.swap(0, "E02020")
        self.assertEqual(self.status(0), "choose")
        self.t.link(0, self.t.d["spools"][0]["id"]); self.assertAlmostEqual(self.left(0), 1000)

    def test_rfid_ayni_renkleri_ayirir(self):
        self.u.uid[0] = [1, 2]; self.t.poll(); self.t.new_spool(0, 1000)
        self.u.uid[0] = [3, 4]; self.t.poll(); self.assertEqual(self.status(0), "choose")
        self.t.new_spool(0, 700); self.u.uid[0] = [1, 2]; self.t.poll()
        self.assertAlmostEqual(self.left(0), 1000)

    def test_ilk_baglantida_eski_baskilar_sayilmaz(self):
        self.t = Tracker(Path(self.dir.name) / "yeni.json")
        self.u.start("eski"); self.u.extrude(50000); self.u.end()
        self.t.set_printer(f"127.0.0.1:{self.u.port}"); self.t.poll()
        self.t.new_spool(0, 1000); self.t.poll(); self.assertAlmostEqual(self.left(0), 1000)

    def test_metadata_yoksa_yogunluk(self):
        self.t.new_spool(0, 1000)
        self.u.start("i"); self.t.poll(); self.u.extrude(10000); self.t.poll()
        self.assertAlmostEqual(self.left(0), 1000 - 29.83, places=1)

    def test_yazici_ayari_degisir_ve_dogrulanir(self):
        self.assertEqual(self.t.state()["prefs"]["auto_replenish_filament"], 0)
        self.t.set_pref("auto_replenish_filament", 1)
        self.assertTrue(self.u.prefs["auto_replenish_filament"])
        self.assertEqual(self.t.state()["prefs"]["auto_replenish_filament"], 1)
        self.t.set_pref("filament_entangle_sen", "low"); self.t.poll()
        self.assertEqual(self.t.state()["prefs"]["filament_entangle_sen"], "low")
        self.assertEqual([p for p, _ in self.u.posts], ["/printer/print_task_config/set_print_preferences"] * 2)

    def test_gecersiz_veya_reddedilen_ayar(self):
        for k, v in (("auto_replenish_filament", 2), ("auto_replenish_filament", True), ("gcode", "G28"),
                     ("filament_entangle_sen", "x"), ("filament_entangle_sen", None)):
            with self.assertRaises(UserError): self.t.set_pref(k, v)
        self.assertEqual(self.u.posts, [])                      # yazıcıya hiç gitmemeli
        self.u.reject = True
        with self.assertRaises(UserError): self.t.set_pref("end_led_turn_off", 0)
        self.assertEqual(self.t.state()["prefs"]["end_led_turn_off"], 1)

    def test_yalnizca_okurken_yaziciya_yazilmaz(self):
        self.t.new_spool(0, 1000); self.u.start("z"); self.t.poll(); self.u.extrude(100); self.t.poll()
        self.u.end(); self.t.poll(); self.assertEqual(self.u.posts, [])

    def test_azalinca_bir_kez_bildirir(self):
        self.t.new_spool(0, 130, "Kirmizi"); msgs = []
        self.t.on_keep = lambda: None
        self.u.start("n", (20000,), (60,)); self.t.poll(); self.u.extrude(5000); self.t.poll()     # 115 g
        self.t.on_notify = lambda *m: msgs.append(m)
        self.t.poll(); self.assertEqual(msgs, [])
        self.u.extrude(6000); self.t.poll(); self.t.poll()                                          # 97 g
        self.assertEqual(len(msgs), 1); self.assertIn("97 g", msgs[0][1]); self.assertIn("Kirmizi", msgs[0][1])
        self.restart(); self.t.on_keep = lambda: None; self.t.on_notify = lambda *m: msgs.append(m)
        self.t.poll(); self.assertEqual(len(msgs), 1)                   # yeniden açılınca tekrarlamaz
        sid = self.t.d["slots"][0]["spool"]
        self.t.edit(sid, 500); self.t.poll(); self.t.edit(sid, 101); self.t.poll(); self.assertEqual(len(msgs), 1)
        self.u.extrude(1000); self.t.poll(); self.assertEqual(len(msgs), 2)     # yeniden doldurulunca yine bildirir

    def test_baskiya_yetmeyecekse_bildirir(self):
        msgs = []; self.t.on_keep = lambda: None; self.t.on_notify = lambda *m: msgs.append(m)
        self.t.new_spool(0, 200)
        self.u.start("y", (100000,), (300,)); self.t.poll(); self.t.poll()
        self.assertEqual(len(msgs), 1); self.assertIn("300 g", msgs[0][1])
        self.u.extrude(1000); self.t.poll(); self.assertEqual(len(msgs), 1)

    def test_bildirim_kapatilabilir_ve_girilen_az_gram_bildirilmez(self):
        msgs = []
        with self.assertRaises(UserError): self.t.set_alert(50)         # bildirim desteklenmiyor
        self.t.on_keep = lambda: None; self.t.on_notify = lambda *m: msgs.append(m)
        self.t.new_spool(0, 80); self.t.poll(); self.assertEqual(msgs, [])
        for bad in (True, 75, "50", None):
            with self.assertRaises(UserError): self.t.set_alert(bad)
        self.t.set_alert(0); self.t.new_spool(1, 120)
        self.u.start("k", (0, 30000), (0, 90)); self.t.poll(); self.u.extrude(20000, 1); self.t.poll()
        self.assertEqual(msgs, [])

    def test_kalan_sure(self):
        self.assertEqual(time_left(32115, 3755, 0.04), 28360)
        self.assertAlmostEqual(time_left(1000, 1900, 0.95), 100)    # tahmin aşıldı
        self.assertAlmostEqual(time_left(None, 100, 0.5), 100)
        self.assertIsNone(time_left(None, 10, 0.001))
        self.u.start("k"); self.u.extrude(100); self.t.poll()
        self.assertEqual((self.t.live["left"], self.t.live["total"]), (5395, 5400))
        self.u.end(); self.t.poll(); self.assertIsNone(self.t.live["left"])

    def test_tema_hatirlanir(self):
        self.t.set_theme("light"); self.restart(); self.assertEqual(self.t.state()["theme"], "light")
        with self.assertRaises(UserError): self.t.set_theme("x")

    def test_geri_al_duzelt_ve_hatali_giris(self):
        self.t.new_spool(0, 1000); sid = self.t.d["spools"][0]["id"]
        self.u.start("j", (10000,), (30,)); self.t.poll(); self.u.extrude(10000); self.t.poll()
        eid = self.t.d["entries"][0]["id"]
        with self.assertRaises(UserError): self.t.undo(eid)
        self.u.end(); self.t.poll(); self.t.undo(eid); self.assertAlmostEqual(self.left(0), 1000)
        self.t.edit(sid, grams=250); self.assertAlmostEqual(self.left(0), 250)
        for bad in (0, -5, "1", None, float("nan")):
            with self.assertRaises(UserError): self.t.new_spool(0, bad)


if __name__ == "__main__":
    unittest.main()
