import json,tempfile,unittest
from pathlib import Path
from PIL import Image
from tools.leak_audit import classify
from tools.quality_review import review,report_summary
from tools.repair_gate import evaluate

class DiagnosticsTests(unittest.TestCase):
    def test_lsan_requires_explicit_evidence(self):
        leak="SUMMARY: LeakSanitizer: 4096 byte(s) leaked in 1 allocation(s)."
        self.assertEqual(classify(leak,86,False),{"status":"leak-detected","bytes":4096,"allocations":1})
        self.assertEqual(classify(leak,0,False)["status"],"inconclusive")
        self.assertEqual(classify("LeakSanitizer has encountered a fatal error",86,False)["status"],"sanitizer-error")
        self.assertEqual(classify("",0,True)["status"],"timeout")
        self.assertEqual(classify("",1,False)["status"],"native-test-failed")
    def test_report_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);(p/"stress-review.json").write_text(json.dumps({"passed":False,"native":{"editor_mode":"none","thread_cpu_available":True,"cpu_budget_misses":3,"wall_only_budget_misses":1}}))
            r=review(p);self.assertEqual(r["scenes"],[]);self.assertIn("CPU budget misses 3",report_summary(r))
            (p/"leak-review.json").write_text(json.dumps({"passed":True,"controls":{"leak":{"status":"leak-detected"}},"native":{"status":"no-leak-reported"}}))
            self.assertIn("ALLOCATION-LEVEL AUDIT",report_summary(review(p)))
    def test_no_dropped_overlap_assertion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);a=root/"a";b=root/"b";a.mkdir();b.mkdir()
            for folder in (a,b):Image.new("RGB",(64,64),"gray").save(folder/"scene.png")
            old={"source_commit":"a"*40,"layout":{"targets":[{"id":"x","allow_clipped":False},{"id":"y"}],"issues":[{"kind":"overlap","id":"x / y"}],"overlap_assertions":[["x","y"]]}}
            new={"source_commit":"b"*40,"layout":{"targets":[{"id":"x","allow_clipped":False},{"id":"y"}],"issues":[],"overlap_assertions":[["y","x"]]}}
            plan={"baseline_commit":"a"*40,"candidate_commit":"b"*40,"require_contract":True,"resolve":[["layout","overlap","x / y"]],"scenes":[{"file":"scene.png","max_changed_fraction":.1}]}
            def run():
                (a/"quality-native.json").write_text(json.dumps(old));(b/"quality-native.json").write_text(json.dumps(new));return evaluate(a,b,plan)
            self.assertTrue(run()["passed"]);new["layout"]["overlap_assertions"]=[];self.assertFalse(run()["passed"])
            new["layout"]["overlap_assertions"]=[["y","x"]];new["layout"]["targets"][0]["allow_clipped"]=True;self.assertFalse(run()["passed"])
            new["layout"]["targets"][0]["allow_clipped"]=False;del new["layout"]["overlap_assertions"];self.assertFalse(run()["passed"])
