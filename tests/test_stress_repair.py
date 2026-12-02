import json,tempfile,unittest
from pathlib import Path
from PIL import Image
from tools.stress_session import growth
from tools.repair_gate import evaluate
from tools.project_audit import audit_profile
from tools.quality_review import review,report_summary
class StressRepairTests(unittest.TestCase):
    def test_growth(self):
        def rows(f):return [{"elapsed_s":i,"rss_sum_bytes":f(i)*1048576,"processes":1} for i in range(40)]
        self.assertEqual(growth(rows(lambda i:100))["status"],"no-sustained-growth-flag")
        self.assertEqual(growth(rows(lambda i:100+i*2))["status"],"growth-candidate")
        self.assertEqual(growth(rows(lambda i:100)[:5])["status"],"insufficient-samples")
    def test_repair_gate(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);a=root/"a";b=root/"b";a.mkdir();b.mkdir()
            for x in (a,b):Image.new("RGB",(64,64),"gray").save(x/"scene.png")
            issue={"kind":"overlap","id":"header"}
            old={"source_commit":"a"*40,"layout":{"targets":[{"id":"header"}],"issues":[issue]}}
            new={"source_commit":"b"*40,"layout":{"targets":[{"id":"header"}],"issues":[]}}
            plan={"baseline_commit":"a"*40,"candidate_commit":"b"*40,"resolve":[["layout","overlap","header"]],"scenes":[{"file":"scene.png","max_changed_fraction":0.1}]}
            def run():
                (a/"quality-native.json").write_text(json.dumps(old));(b/"quality-native.json").write_text(json.dumps(new));return evaluate(a,b,plan)
            self.assertTrue(run()["passed"]);self.assertFalse(run()["release_approval"])
            new["layout"]["targets"]=[];self.assertFalse(run()["passed"])
            new["layout"]["targets"]=[{"id":"header"}];new["layout"]["issues"]=[issue];self.assertFalse(run()["passed"])
            del new["layout"];self.assertFalse(run()["passed"])
    def test_extended_profile(self):
        p=audit_profile("skell-preset-vst",True)
        self.assertEqual(p["args"],["--aux-rack-audit","--extras"])
        self.assertIn("aux-racks-right-818.png",p["aux_required"])
        self.assertEqual(audit_profile("skell-preset-vst")["aux_required"],[])
        with self.assertRaises(ValueError):audit_profile("skelliere-rack",True)
    def test_stress_visible_in_report(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            Image.new("RGB",(64,64),"gray").save(p/"live-start.png")
            data={"passed":False,"native":{"deadline_misses":26,"blocks":7500,"editor_opens":24,"editor_closes":24},"memory":{"status":"growth-candidate","delta_mib":20.0},"source_commit":"a"*40}
            (p/"stress-review.json").write_text(json.dumps(data))
            result=review(p)
            self.assertIn("Sustained native playback stress gate failed",result["warnings"])
            text=report_summary(result)
            self.assertIn("26/7500",text);self.assertIn("24/24",text);self.assertIn("growth-candidate",text)
