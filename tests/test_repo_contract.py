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
