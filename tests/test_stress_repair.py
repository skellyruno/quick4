import json,tempfile,unittest
from pathlib import Path
from PIL import Image
from tools.stress_session import growth
from tools.repair_gate import evaluate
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
