import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from tools.workspace import read_profile,doctor,run_suite,diagnose,pin_audit,save_profile
from tools.project_audit import sha

class WorkspaceTests(unittest.TestCase):
    def make(self,root):
        binary=root/"native";binary.write_bytes(b"test binary fixture");binary.chmod(0o755)
        marker=root/"commit";marker.write_text("a"*40)
        rec={"path":"native","marker":"commit","sha256":sha(binary),"revision":"a"*40}
        profile=root/"profile.json"
        profile.write_text(json.dumps({"schema":1,"jobs":[{"id":"first","kind":"audit","plugin":"skelliere-rack","origin":"local-build","binary":rec},{"id":"second","kind":"stress","binary":rec}]}))
        return profile
    def test_stale_binary_and_preserved_output(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=self.make(root)
            self.assertEqual([r["status"] for r in doctor(p)],["ready","ready"])
            (root/"native").write_bytes(b"changed")
            result=run_suite(p,root/"out")
            self.assertFalse(result["passed"]);self.assertEqual([r["status"] for r in result["jobs"]],["blocked","blocked"])
            self.assertTrue((root/"out/workspace-result.json").is_file())
            with self.assertRaises(FileExistsError):run_suite(p,root/"out")
    def test_batch_does_not_stop_at_failure(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=self.make(root)
            def fake(command,log,report,**kwargs):
                folder=Path(command[command.index("--output")+1]);folder.mkdir()
                if folder.name=="first":
                    (folder/"quick4-report.json").write_text(json.dumps({"passed":False,"error":"native failed"}))
                    return {"exit_code":1,"timed_out":False}
                (folder/"stress-review.json").write_text(json.dumps({"passed":True,"native":{"deadline_misses":0}}))
                return {"exit_code":0,"timed_out":False}
            with patch("tools.workspace.run_monitored",side_effect=fake):
                r=run_suite(p,root/"out")
            self.assertFalse(r["passed"]);self.assertEqual([x["status"] for x in r["jobs"]],["failed","passed"])
            self.assertIn("native failed",r["jobs"][0]["reason"])
    def test_invalid_ids_and_selected_jobs(self):
        with tempfile.TemporaryDirectory() as d:
            p=self.make(Path(d));data=read_profile(p);data["jobs"][0]["id"]="../escape";p.write_text(json.dumps(data))
            with self.assertRaises(ValueError):read_profile(p)
    def test_failure_classification(self):
        status,reason=diagnose("stress",{"passed":False,"native":{"deadline_misses":7}},{"exit_code":1,"timed_out":False})
        self.assertEqual(status,"failed");self.assertIn("7 callback",reason)
        self.assertEqual(diagnose("audit",None,{"exit_code":0,"timed_out":False})[0],"failed")
    def test_pin_audit_creates_immutable_profile(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self.make(root)
            j=pin_audit("skelliere-rack",root/"native",root/"commit","local-build")
            path=save_profile(j,root/"saved.json")
            self.assertEqual(read_profile(path)["jobs"][0]["binary"]["sha256"],sha(root/"native"))
            with self.assertRaises(FileExistsError):save_profile(j,path)
            with self.assertRaises(ValueError):pin_audit("skelliere-rack",root/"native",root/"commit","local-build",expected="0"*64)
    def test_compatibility_report_without_screenshot(self):
        from tools.quality_review import review,report_summary
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/"compatibility.json").write_text(json.dumps({"passed":True,"fixtures":[{"factory":3,"passed":True,"old_parameter_count":3932,"new_parameter_count":3932,"max_error":0}]}))
            self.assertIn("1/1 fixtures passed",report_summary(review(root)))
