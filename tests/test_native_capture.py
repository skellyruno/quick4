import tempfile
import unittest
from pathlib import Path
import struct
import zlib
from tools.native_capture import juce_version, select_juce, validate

def chunk(kind, payload):
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xffffffff)

def png(color):
    header = struct.pack(">IIBBBBB", 64, 64, 8, 2, 0, 0, 0)
    pixels = (b"\0" + bytes(color) * 64) * 64
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b"")

class NativeCaptureTests(unittest.TestCase):
    def test_pinned_versions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = root / "plugin"
            project.mkdir()
            (project/"CMakeLists.txt").write_text("FetchContent_Declare(JUCE GIT_TAG 8.0.15)\nFetchContent_Declare(OTHER GIT_TAG 1.2.3)")
            juce = root/"8.0.15"
            juce.mkdir()
            (juce/"CMakeLists.txt").write_text("project(JUCE VERSION 8.0.15 LANGUAGES C CXX)")
            self.assertEqual(juce_version(juce), "8.0.15")
            self.assertEqual(select_juce(project, None, root, None), (juce.resolve(), "8.0.15"))
            with self.assertRaises(ValueError):
                select_juce(project, juce, root, "8.0.12")
            (juce/"CMakeLists.txt").write_text("project(JUCE VERSION 8.0.12)")
            with self.assertRaises(ValueError):
                select_juce(project, juce, root, None)

    def test_validation_rejects_bad_sets_and_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a, b = root/"a.png", root/"b.png"
            a.write_bytes(png((1,2,3)))
            b.write_bytes(png((4,5,6)))
            self.assertEqual(len(validate(root, ["a.png","b.png"])), 2)
            with self.assertRaises(ValueError):
                validate(root, ["a.png"])
            with self.assertRaises(ValueError):
                validate(root, ["../a.png","b.png"])
            b.write_bytes(a.read_bytes())
            with self.assertRaises(ValueError):
                validate(root, ["a.png","b.png"])
            b.write_bytes(png((4,5,6))[:-1])
            with self.assertRaises(ValueError):
                validate(root, ["a.png","b.png"])

if __name__ == "__main__":
    unittest.main()
