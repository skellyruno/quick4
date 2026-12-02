import json,tempfile,unittest
from pathlib import Path
from tools.performance_regression import compare
from tools.reference_vault import Vault
from tools.repair_campaign import selection
from tools.project_audit import PROFILES

class ReferencePerformanceTests(unittest.TestCase):
    def make(self,p,rev,idx,miss=0,factor=1,rate=48000,env=True):
        d={"source_commit":rev*40,"binary_sha256":rev*64,"build_note":"O2 test","measurement_environment":{"machine":"fixture"} if env else None,"passed":not miss,"exit_code":int(bool(miss)),"timed_out":False,"memory":{"status":"no-sustained-growth-flag"},"run":idx,
           "native":{"sample_rate":rate,"block_size":512,"instances":2,"planned_blocks":100,"blocks":100,"editor_mode":"none","rack_variant":"full","mode":"paced test","p95_us":500*factor,"p99_us":700*factor,"max_us":900*factor,"deadline_misses":miss,"nonfinite_samples":0,"samples_above_full_scale":0,"passed":not miss}}
        p.write_text(json.dumps(d));return p
    def test_matched_repeat_performance_gate(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);a=[self.make(p/f"a{i}","a",i) for i in range(3)];b=[self.make(p/f"b{i}","b",i,factor=1.02) for i in range(3)]
            self.assertTrue(compare(a,b)["passed"])
            self.make(b[0],"b",0,miss=1);self.assertFalse(compare(a,b)["passed"])
            self.assertFalse(compare(a[:1],b[:1])["passed"])
            self.make(b[0],"b",0,rate=96000)
            with self.assertRaises(ValueError):compare(a,b)
    def test_legacy_and_duplicate_not_accepted(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);a=self.make(p/"a","a",0,env=False);b=self.make(p/"b","b",0,env=False)
            self.assertTrue(compare([a],[b])["exploratory"])
            self.assertFalse(compare([a],[b])["passed"])
            with self.assertRaises(ValueError):compare([a,a],[b])
    def test_vault_idempotent_and_tamper(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);source=p/"ref";source.write_bytes(b"fixture")
            with Vault(p/"vault") as v:
                k=v.add("rack","preset-snapshot","a"*40,"factory-1",{"snapshot.json":source},{"restorable_bytes":False})
                self.assertEqual(v.add("rack","preset-snapshot","a"*40,"factory-1",{"snapshot.json":source},{"restorable_bytes":False}),k)
                self.assertEqual(v.verify()["references"],1);self.assertTrue(v.verify()["passed"])
                v.export(k,p/"export")
                self.assertEqual((p/"export/snapshot.json").read_bytes(),b"fixture")
                object_path=next(v.objects.iterdir());object_path.write_bytes(b"changed")
                self.assertFalse(v.verify()["passed"])
                with self.assertRaises(ValueError):v.export(k,p/"other")
    def test_campaign_selects_only_verified(self):
        def row(id,passed,lines,delta):return {"id":id,"passed":passed,"changed_lines":lines,"gate":{"comparisons":[{"changed_fraction":delta}]}}
        self.assertEqual(selection([row("bad",False,1,0),row("large",True,9,.01),row("small",True,3,.02)]),"small")
        self.assertIsNone(selection([row("bad",False,1,0)]))
    def test_new_renderer_contracts(self):
        self.assertEqual(len(PROFILES["skell-separator-vst"]["required"]),8)
        self.assertEqual(len(PROFILES["skell-spectre-vst"]["required"]),14)
    def test_package_retains_notices_and_identity(self):
        import struct,zipfile,hashlib
        from tools.windows_vst3_build import package
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);bundle=p/"Test.vst3";m=bundle/"Contents/x86_64-win/Test.vst3";m.parent.mkdir(parents=True)
            data=bytearray(256);data[:2]=b"MZ";struct.pack_into("<I",data,60,64);data[64:68]=b"PE\0\0";struct.pack_into("<HH",data,68,0x8664,1);struct.pack_into("<HHH",data,84,112,0x2000,0x20b);m.write_bytes(data)
            info=bundle/"Contents/Resources/moduleinfo.json";info.parent.mkdir();info.write_text(json.dumps({"Name":"Test","Version":"1.0","Classes":[{"CID":"1"*32,"Category":"Audio Module Class"}]}))
            notices=p/"notice";notices.mkdir();(notices/"LICENSE.txt").write_text("fixture")
            report=package(bundle,notices,"a"*40,p/"archive.zip","historical-repackage",hashlib.sha256(data).hexdigest())
            self.assertTrue(report["passed"]);self.assertFalse(report["fresh_compilation"])
            self.assertFalse(report["release_approval"]);self.assertEqual(report["notice_files"],1)
            with zipfile.ZipFile(p/"archive.zip") as z:self.assertEqual(z.read("licenses/LICENSE.txt"),b"fixture")
            with self.assertRaises(ValueError):package(bundle,notices,"a"*40,p/"archive.zip","historical-repackage")
