import tempfile, unittest, sys, json
from pathlib import Path
from tools.process_monitor import run_monitored
from tools.preset_library import compare,record,check
from tools.semantic_review import contrast,audit_text
from tools.project_audit import verify_manifest,prefix
from unittest.mock import patch
from PIL import Image,ImageDraw

class IntegrationTests(unittest.TestCase):
    def test_dialog_private_window_manager(self):
        with patch("tools.project_audit.sys.platform","linux"), patch("tools.project_audit.shutil.which",return_value="/usr/bin/tool"):
            self.assertEqual(prefix()[:2],["xvfb-run","-a"])
            command=prefix(window_manager=True)
            self.assertIn("openbox --sm-disable",command[-2])
            self.assertIn('"$@"',command[-2])
        with patch("tools.project_audit.sys.platform","linux"), patch("tools.project_audit.shutil.which",side_effect=lambda name: None if name=="openbox" else "/usr/bin/tool"):
            with self.assertRaises(ValueError):prefix(window_manager=True)
    def test_monitor(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);r=run_monitored([sys.executable,"-c","import time; print('ready'); time.sleep(.25)"],p/"log",p/"report",timeout=5,interval=.05)
            self.assertEqual(r["exit_code"],0);self.assertGreater(r["peak_sampled_rss_sum_bytes"],0)
            self.assertIn("ready",(p/"log").read_text())
            r=run_monitored([sys.executable,"-c","import time; time.sleep(10)"],p/"timeout.log",p/"timeout.json",timeout=.15,interval=.05)
            self.assertTrue(r["timed_out"])
    def test_preset_fixture(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);(p/"state").write_bytes(b"fixture");(p/"values").write_text('{"gain":0.25,"wet":0.75}')
            record("rack","a"*40,p/"state",p/"values",p/"fixture")
            self.assertTrue(check(p/"fixture",p/"values","rack")["passed"])
            self.assertFalse(compare({"gain":.25,"wet":.75},{"gain":.5})["passed"])
            self.assertTrue(compare({"gain":.25},{"gain":.25,"new":0})["passed"])
            (p/"fixture"/"state.bin").write_bytes(b"changed")
            with self.assertRaises(ValueError):check(p/"fixture",p/"values","rack")
    def test_semantic(self):
        self.assertAlmostEqual(contrast([255]*3,[0]*3),21)
        row={"id":"label","foreground":[30]*3,"background":[35]*3,"control_bounds":[0,0,10,10],"ink_bounds":[1,1,12,8],"alignment_target":5,"alignment_actual":9}
        self.assertEqual(len(audit_text([row])["findings"]),3)
    def test_manifest_auxiliary(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)
            for n,color in [("main.png","white"),("extra.png","red")]:
                im=Image.new("RGB",(64,64),color);ImageDraw.Draw(im).line((0,0,30,30),fill="black");im.save(p/n)
            m={"count":1,"scenes":[{"file":"main.png","width":64,"height":64}]};(p/"manifest.json").write_text(json.dumps(m))
            a,b=verify_manifest(p,{"required":["main.png"],"aux_required":["extra.png"]})
            self.assertEqual(len(a),1);self.assertEqual(len(b),1)
            m["scenes"][0]["width"]=99;(p/"manifest.json").write_text(json.dumps(m))
            with self.assertRaises(ValueError):verify_manifest(p,{"required":["main.png"],"aux_required":[]})
