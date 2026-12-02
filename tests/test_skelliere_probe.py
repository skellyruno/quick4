import copy
import unittest
from tools.skelliere_probe import metadata_compare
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
