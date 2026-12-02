import copy
import unittest
from tools.skelliere_probe import metadata_compare, has_native_paint
from PIL import Image, ImageDraw
class SkelliereProbeTests(unittest.TestCase):
    def test_native_metadata(self):
        a={"passed":True,"parameters":{"gain":.5},"factory":7,"scale":.7,"tune_flats":True,
           "types":[1,2],"enabled":[True,False],"artwork":[0,1]}
        self.assertTrue(metadata_compare(a,copy.deepcopy(a))["passed"])
        b=copy.deepcopy(a);b["types"].reverse()
        self.assertEqual(metadata_compare(a,b)["metadata_mismatches"],["types"])
        self.assertFalse(metadata_compare(a,b)["passed"])
        b=copy.deepcopy(a);b["parameters"]["gain"]=.7
        self.assertFalse(metadata_compare(a,b)["passed"])
        b=copy.deepcopy(a);b["passed"]=False
        with self.assertRaises(ValueError):metadata_compare(a,b)
    def test_missing_metadata_fails(self):
        a={"passed":True,"parameters":{"gain":.5}}
        self.assertFalse(metadata_compare(a,a)["passed"])
    def test_reject_partial_native_paint(self):
        image=Image.new("RGB",(320,240),"white")
        self.assertFalse(has_native_paint(image))
        ImageDraw.Draw(image).rectangle((0,0,80,80),fill="black")
        self.assertFalse(has_native_paint(image))
        texture=Image.new("RGB",(320,240))
        texture.putdata([((x*7+y*3)%256,(x*11+y)%256,(x+y*9)%256) for y in range(240) for x in range(320)])
        self.assertTrue(has_native_paint(texture))
        texture.paste("black",(160,120,320,240))
        self.assertFalse(has_native_paint(texture))
