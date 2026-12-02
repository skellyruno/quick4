import json,tempfile,unittest
from pathlib import Path
from tools.repo_contract import doctor,read_contract,tag_from_cmake
class RepoContractTests(unittest.TestCase):
    def test_exact_tags(self):
        self.assertEqual(tag_from_cmake("FetchContent_Declare(JUCE GIT_TAG 8.0.17-security)"),"8.0.17-security")
        self.assertEqual(tag_from_cmake("set(JUCE_VERSION 8.0.4)\nFetchContent_Declare(JUCE GIT_TAG ${JUCE_VERSION})"),"8.0.4")
    def test_contract_does_not_infer_native_success(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);(root/".quick4").mkdir()
            c={"schema":1,"repository":"skellyruno/skelliere-rack","quick4_commit":"a"*40,"mode":"native-audit","profile":"skelliere-rack","target":"SkelliereRackUIRenderer","option":"SKELLIERE_BUILD_UI_RENDERER","juce_tag":"8.0.12"}
            (root/".quick4/project.json").write_text(json.dumps(c))
            (root/"CMakeLists.txt").write_text("FetchContent_Declare(JUCE GIT_TAG 8.0.12)\noption(SKELLIERE_BUILD_UI_RENDERER \"test\" OFF)\nadd_executable(SkelliereRackUIRenderer test.cpp)")
            report=doctor(root,revision="a"*40)
            self.assertFalse(report["ready"]);self.assertFalse(report["native_verified"])
            self.assertTrue(next(x for x in report["checks"] if x["check"]=="target")["passed"])
            c["target"]="wrong";(root/".quick4/project.json").write_text(json.dumps(c))
            with self.assertRaises(ValueError):read_contract(root)
    def test_unknown_source_not_ready(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);(root/".quick4").mkdir()
            (root/".quick4/project.json").write_text(json.dumps({"schema":1,"repository":"skellyruno/example","quick4_commit":"a"*40,"mode":"source-needed"}))
            self.assertFalse(doctor(root,revision="a"*40)["ready"])

class RendererProtocolTests(unittest.TestCase):
    def test_legacy_protocol_is_explicit(self):
        from tools.project_audit import audit_profile
        p=audit_profile("skell-preset-vst",False,"legacy-extras")
        self.assertEqual(p["args"],["--quick4","--extras"])
        self.assertEqual(len(p["aux_required"]),13)
        self.assertEqual(audit_profile("skell-preset-vst",True)["args"],["--aux-rack-audit","--extras"])
        with self.assertRaises(ValueError):audit_profile("skell-preset-vst",True,"legacy")
        with self.assertRaises(ValueError):audit_profile("skelliere-rack",False,"legacy")
    def test_package_legacy_checkout_and_conflict(self):
        import struct,zipfile,hashlib
        from tools.vst3_intake import inspect
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"fixture.zip";data=bytearray(256);data[:2]=b"MZ";struct.pack_into("<I",data,60,64);data[64:68]=b"PE\0\0";struct.pack_into("<HH",data,68,0x8664,1);struct.pack_into("<HHH",data,84,112,0x2000,0x20b)
            def package(markers):
                with zipfile.ZipFile(p,"w") as z:
                    z.writestr("Test.vst3/Contents/x86_64-win/Test.vst3",data)
                    z.writestr("Test-BUILD-INFO.txt",f"Product: Test\nVersion: 1.0\n{markers}Bundle: Test.vst3\nBinary SHA256: {hashlib.sha256(data).hexdigest()}\n")
                    z.writestr("Test.vst3/Contents/Resources/moduleinfo.json",json.dumps({"Name":"Test","Version":"1.0","Classes":[{"CID":"1"*32,"Category":"Audio Module Class"}]}))
            a,b="a"*40,"b"*40
            package(f"Commit: {a}\n");self.assertEqual(inspect(p,a)["checkout_commit"],a)
            with self.assertRaises(ValueError):inspect(p,b)
            package(f"PR Source Commit: {a}\nCI Checkout Commit: {b}\n");self.assertEqual(inspect(p,a)["checkout_commit"],b)
            package(f"PR Source Commit: {a}\nSource Commit: {b}\n")
            with self.assertRaises(ValueError):inspect(p,a)
            package(f"Commit: {a}\nCommit: {b}\n")
            with self.assertRaises(ValueError):inspect(p,a)

    def test_rack_generation_preserves_strict_current_contract(self):
        from tools.project_audit import audit_profile
        legacy=audit_profile('skelliere-rack',rack_protocol='legacy')
        self.assertEqual(len(legacy['required']),4)
        self.assertFalse(legacy['save_check'])
        self.assertIn('contact-sheet.png',legacy['aux_required'])
        current=audit_profile('skelliere-rack')
        self.assertEqual(len(current['required']),6)
        self.assertTrue(current['save_check'])
        with self.assertRaises(ValueError):audit_profile('skell-preset-vst',rack_protocol='legacy')

    def test_deesser_extended_requires_actual_popup_scenes(self):
        from tools.project_audit import audit_profile
        p=audit_profile('skell-deesser-vst',True)
        self.assertEqual(len(p['required']),19)
        self.assertEqual(p['args'],['--full'])
        self.assertTrue(p['window_manager'])
        self.assertEqual(len(p['aux_required']),5)
        self.assertIn('popup-preset.png',p['aux_required'])

    def test_preflight_detects_cmake_drift_and_invalid_protocol(self):
        import hashlib
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);(root/'.quick4').mkdir()
            raw=b'FetchContent_Declare(JUCE GIT_TAG 8.0.12)\noption(SKELLIERE_BUILD_UI_RENDERER "test" OFF)\nadd_executable(SkelliereRackUIRenderer test.cpp)\n'
            blob=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
            (root/'CMakeLists.txt').write_bytes(raw)
            contract={'schema':1,'repository':'skellyruno/skelliere-rack','quick4_commit':'a'*40,'mode':'native-audit','profile':'skelliere-rack','target':'SkelliereRackUIRenderer','option':'SKELLIERE_BUILD_UI_RENDERER','juce_tag':'8.0.12','rack_protocol':'legacy','inspected_cmake_blob':blob}
            p=root/'.quick4/project.json';p.write_text(json.dumps(contract))
            r=doctor(root,revision='a'*40)
            self.assertTrue(next(x for x in r['checks'] if x['check']=='cmake-identity')['passed'])
            self.assertEqual(r['audit_options']['rack_protocol'],'legacy')
            (root/'CMakeLists.txt').write_bytes(raw+b'# changed\n')
            self.assertFalse(next(x for x in doctor(root,revision='a'*40)['checks'] if x['check']=='cmake-identity')['passed'])
            contract['save_test']=True;p.write_text(json.dumps(contract))
            with self.assertRaises(ValueError):read_contract(root)
