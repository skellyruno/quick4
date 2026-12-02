import array,json,tempfile,unittest
from pathlib import Path
from tools.audio_ab import metrics,compare
from tools.discovery import discover
from tools.release_gate import evaluate,handoff
from tools.project_audit import sha
from tools.vst3_intake import pe_x64,safe_entries,inspect
from tools.diagnosis import stress_findings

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
    def test_pe_and_vst3_intake(self):
        import zipfile,struct,hashlib
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"build.zip";data=bytearray(256);data[:2]=b"MZ";struct.pack_into("<I",data,60,64);data[64:68]=b"PE\0\0";struct.pack_into("<HH",data,68,0x8664,1);struct.pack_into("<HHH",data,84,112,0x2000,0x20b)
            self.assertEqual(pe_x64(data)["machine"],"x86_64")
            with zipfile.ZipFile(p,"w") as z:
                z.writestr("Test.vst3/Contents/x86_64-win/Test.vst3",data)
                z.writestr("Test-BUILD-INFO.txt",f"Product: Test\nVersion: 1.0\nPR Source Commit: {'a'*40}\nBundle: Test.vst3\nBinary SHA256: {hashlib.sha256(data).hexdigest()}\n")
                z.writestr("Test.vst3/Contents/Resources/moduleinfo.json",json.dumps({"Name":"Test","Version":"1.0","Classes":[{"CID":"1"*32,"Category":"Audio Module Class"}]}))
            self.assertTrue(inspect(p,"a"*40)["passed"])
            with self.assertRaises(ValueError):inspect(p,"b"*40)
            with zipfile.ZipFile(p,"a") as z:z.writestr("../escape","bad")
            with zipfile.ZipFile(p) as z:
                with self.assertRaises(ValueError):safe_entries(z)
    def test_diagnosis_not_causation(self):
        notes=stress_findings({"native":{"deadline_misses":4,"blocks":500,"thread_cpu_available":True,"cpu_budget_misses":3,"wall_only_budget_misses":1,"editor_mode":"none"},"memory":{"status":"insufficient-samples"}})
        self.assertTrue(any("sole explanation" in n for n in notes))
        self.assertTrue(any("no memory-growth conclusion" in n for n in notes))
    def test_suffixed_juce_tag_not_base_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);(p/"CMakeLists.txt").write_text("juce_add_plugin(test)\nFetchContent_Declare(JUCE GIT_TAG 8.0.17-security)\nadd_executable(TestUIRenderer test.cpp)")
            row=discover([p],[],[])["projects"][0]
            self.assertIsNone(row["juce_pin"]);self.assertEqual(row["juce_tags"],["8.0.17-security"])
            self.assertEqual(row["renderer_candidates"],["TestUIRenderer"])
