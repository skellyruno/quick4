import json,tempfile,unittest
from pathlib import Path
from tools.cached_build import tree_sha, cache_values, pin

class CachedBuildTests(unittest.TestCase):
    def test_tree_identity(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/"a").write_text("a");(root/"b").write_text("b")
            original=tree_sha(root)
            self.assertEqual(pin(root,{"path":str(root),"tree_sha256":original}),root.resolve())
            (root/".git").mkdir();(root/".git/HEAD").write_text("ignored")
            self.assertEqual(tree_sha(root),original)
            (root/"b").write_text("modified")
            with self.assertRaises(ValueError):pin(root,{"path":str(root),"tree_sha256":original})
    def test_cache_parsing(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"CMakeCache.txt";p.write_text("// comment\nCMAKE_HOME_DIRECTORY:INTERNAL=/source\nFETCHCONTENT_FULLY_DISCONNECTED:BOOL=ON\nCMAKE_CXX_FLAGS_RELEASE:STRING=-O0 -DNDEBUG\n")
            values=cache_values(p);self.assertEqual(values["CMAKE_HOME_DIRECTORY"],"/source");self.assertEqual(values["FETCHCONTENT_FULLY_DISCONNECTED"],"ON")
