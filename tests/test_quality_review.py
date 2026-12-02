import json
from pathlib import Path
import tempfile
import unittest
from PIL import Image, ImageDraw
from tools.quality_review import compare_images, analyze_sequence, review, report_summary

def png(path, changed=False, size=(64,64)):
    img=Image.new("RGB",size,(20,30,40))
    ImageDraw.Draw(img).rectangle((8,8,15,15), fill=(80,90,100) if changed else (40,50,60))
    img.save(path)

class ReviewTests(unittest.TestCase):
    def test_exact_difference(self):
        with tempfile.TemporaryDirectory() as tmp:
            a,b=Path(tmp)/"a.png",Path(tmp)/"b.png"
            png(a); png(b,True)
            c=compare_images(a,b,8)
            self.assertEqual(c["changed_fraction"],64/4096)
            self.assertEqual(c["change_bounds"],[8,8,16,16])
            self.assertEqual(compare_images(a,a)["changed_fraction"],0)
            self.assertEqual(compare_images(a,b,40)["changed_fraction"],0)
            png(b,True,(65,64))
            self.assertFalse(compare_images(a,b)["same_size"])
    def test_timeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for i in range(3): png(root/f"frame-{i}.png",i==2)
            data={"passed":True,"frames":[{"file":f"frame-{i}.png","elapsed_ms":t} for i,t in enumerate([0,30,500])]}
            (root/"sequence.json").write_text(json.dumps(data))
            result=analyze_sequence(root)
            self.assertEqual(result["unchanged_transitions"],1)
            self.assertEqual(result["long_capture_gaps"],1)
            data["frames"][2]["file"]="../frame-2.png"
            (root/"sequence.json").write_text(json.dumps(data))
            with self.assertRaises(ValueError): analyze_sequence(root)
    def test_review_never_auto_approves(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); old=root/"old"; old.mkdir(); current=root/"new"; current.mkdir()
            png(old/"a.png"); png(old/"missing.png"); png(current/"a.png",True)
            (current/"quality-native.json").write_text(json.dumps({"layout":{"passed":False}}))
            report=review(current,old)
            self.assertEqual(report["status"],"review-required")
            self.assertEqual(len(report["warnings"]),3)
    def test_native_warnings_and_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); png(root/"scene.png")
            (root/"quick4-report.json").write_text(json.dumps({"source_commit":"a"}))
            (root/"quality-native.json").write_text(json.dumps({"source_commit":"b","performance_two_instances":{"passed":False,"samples_above_full_scale":3}}))
            report=review(root)
            self.assertEqual(len(report["warnings"]),3)
            self.assertIn("different source commits",report_summary(report))
            self.assertIn("FINDING",report_summary(report))
    def test_flat_frame(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); Image.new("RGB",(64,64)).save(root/"blank.png")
            self.assertTrue(review(root)["scenes"][0]["flat"])
