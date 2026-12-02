import hashlib,json,subprocess,tempfile,unittest
from pathlib import Path
from tools.repair_run import allowed_paths,validate_patch,native_regressions
from tools.windows_pointer import check_target
from tools.host_session import template,inspect,STEPS,RATES

class WorkflowTests(unittest.TestCase):
    def test_input_guard(self):
        check_target(9,9,9,True)
        for args in [(9,8,9,True),(9,9,8,True),(9,9,None,False),(0,0,0,True)]:
            with self.assertRaises(RuntimeError):check_target(*args)
    def test_patch_allowlist_and_real_git(self):
        for names in [["../src/x.cpp"],["Source/../x.cpp"],["tests/test.cpp"],["Source/new.py"],["Source/a.cpp","Source/a.cpp"]]:
            with self.assertRaises(ValueError):allowed_paths(names)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);repo=p/"repo";repo.mkdir();(repo/"Source").mkdir()
            def git(*args):return subprocess.check_output(["git","-C",str(repo),*args],text=True).strip()
            git("init");git("config","user.name","Quick4 Tests");git("config","user.email","test@example.invalid");git("config","core.autocrlf","false")
            f=repo/"Source/a.cpp";f.write_bytes(b"int x=1;\n");git("add",".");git("commit","-m","baseline")
            f.write_bytes(b"int x=2;\n");patch=p/"fix.patch";patch.write_bytes(subprocess.check_output(["git","-C",str(repo),"diff"]));git("restore","Source/a.cpp")
            plan={"allowed_paths":["Source/a.cpp"],"patch_sha256":hashlib.sha256(patch.read_bytes()).hexdigest(),"max_changed_lines":4}
            files,lines=validate_patch(repo,patch,plan);self.assertEqual(files,["Source/a.cpp"]);self.assertEqual(lines,2)
            self.assertEqual(f.read_bytes(),b"int x=2;\n")
    def test_native_regression(self):
        self.assertEqual(native_regressions({"menu":{"passed":True},"layout":{"passed":True}},{"layout":{"passed":False}}),["menu"])
    def test_host_report_pending_and_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            b=Path(tmp)/"fixture.vst3";b.write_bytes(b"synthetic fixture")
            report=template("rack","a"*40,b)
            self.assertFalse(inspect(report,b)["complete"])
            for k in ("host_version","windows_version","audio_device","observer"):report[k]="TEST FIXTURE"
            report["buffer_samples"]=256;report["disposable_project_confirmed"]=True
            for k,n in STEPS.items():report["steps"][k]={"result":"pass","completed":n,"notes":"synthetic test evidence"}
            for row in report["playback"]:row.update(seconds=1800,instances=2,crackles=False,crashes=False,notes="synthetic test evidence")
            self.assertTrue(inspect(report,b)["complete"])
            self.assertFalse(inspect(report,b)["automated_host_validation"])
            b.write_bytes(b"different");self.assertFalse(inspect(report,b)["complete"])
