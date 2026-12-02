import array,json,tempfile,unittest
from pathlib import Path
from tools.audio_ab import metrics,compare
from tools.discovery import discover
from tools.release_gate import evaluate,handoff
from tools.project_audit import sha

class EcosystemMilestoneTests(unittest.TestCase):
    def test_audio_metrics(self):
        a=[.1,-.1,.2,-.2];b=[v*2 for v in a]
        self.assertTrue(metrics(a,a)["identical"])
        self.assertAlmostEqual(metrics(a,b)["rms_delta_db"],6.0206,places=4)
        self.assertAlmostEqual(metrics(a,b)["relative_error_db"],0)
    def test_paired_native_format(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);a=root/"a";b=root/"b";a.mkdir();b.mkdir()
            m={"passed":True,"format":"f32le-interleaved","channels":2,"frames":64,"sample_rate":48000,"block_size":32,"latency_samples":0,"end_latency_samples":0,"stimulus":"test"}
            import struct
            for p in (a,b):
                (p/"audio.json").write_text(json.dumps(m));data=struct.pack("<128f",*([.1,-.1]*64))
                (p/"input.f32").write_bytes(data);(p/"output.f32").write_bytes(data)
            self.assertTrue(compare(a,b)["passed"])
            (b/"input.f32").write_bytes(b"changed")
            with self.assertRaises(ValueError):compare(a,b)
    def test_discovery_reports_unwired(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);p=root/"plugin";p.mkdir();(p/"CMakeLists.txt").write_text("juce_add_plugin(test)\nFetchContent_Declare(JUCE GIT_TAG 8.0.12)\n")
            result=discover([root],[],[])
            self.assertEqual(result["projects"][0]["juce_pin"],"8.0.12")
            self.assertEqual(result["projects"][0]["status"],"needs-review")
    def test_release_gate_refuses_missing_and_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);policy={"plugin":"rack","source_commit":"a"*40,"evidence":{}}
            self.assertFalse(evaluate(policy,root)["evidence_complete"])
            record=root/"r.json";record.write_text(json.dumps({"gate":"native_ui","plugin":"rack","source_commit":"b"*40,"status":"passed","reviewer":"test","observations":["fixture"]}))
            policy["evidence"]["native_ui"]={"path":"r.json","sha256":sha(record)}
            self.assertEqual(evaluate(policy,root)["gates"][0]["status"],"blocked")
            self.assertIn("failed",handoff({"jobs":[{"id":"stress","status":"failed","reason":"overruns"}]}))
