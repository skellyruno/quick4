import json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from tools.external_host import validate_native,has_editor_content
from PIL import Image,ImageDraw
from tools.quality_review import review,report_summary

class ExternalHostTests(unittest.TestCase):
    def fixture(self):
        args=SimpleNamespace(rate=48000,block=512,seconds=12,instances=2,cycles=2)
        n={'host':'Quick4 independent JUCE VST3 host','sample_rate':48000,'block_size':512,'instances':2,'requested_cycles':2,'planned_blocks':1125,'blocks':1125,'editor_opens':2,'editor_closes':2,'deadline_misses':0,'nonfinite_samples':0,'samples_above_full_scale':0,'state_bytes':128,'state_parameters_expected':12,'state_parameters_checked':12,'state_parameter_failures':0,'lifecycle':[{'closed_during_playback':True}]*2,'p95_us':100,'p99_us':200,'max_us':500,'callback_budget_us':10666.7,'rms':.1,'recall_error':0,'physical_audio_device':False,'fl_studio_verified':False,'passed':True}
        return args,n
    def test_actual_host_gate_is_strict(self):
        a,n=self.fixture();self.assertFalse(validate_native(n,a))
        n['deadline_misses']=1;self.assertIn('Callback deadline misses: 1',validate_native(n,a))
        n['deadline_misses']=0;n['state_parameter_failures']=1;self.assertIn('Automatable parameter state snapshot differs',validate_native(n,a))
        n['state_parameter_failures']=0;n['lifecycle'][0]['closed_during_playback']=False
        self.assertIn('Some editor cycles were not completed during playback',validate_native(n,a))
    def test_active_fixture_requires_all_instances(self):
        a,n=self.fixture()
        with tempfile.TemporaryDirectory() as t:
            a.fixture=Path(t)/'fixture.json';a.fixture.write_text('[{"index":0,"name":"Mix","value":0.5}]')
            self.assertIn('Active fixture was not fully applied',validate_native(n,a))
            n['fixture_parameters']=1;n['fixture_writes']=2
            self.assertFalse(validate_native(n,a))
            n['fixture_writes']=1
            self.assertIn('Active fixture was not fully applied',validate_native(n,a))
    def test_report_only_and_program_mismatch(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);_,n=self.fixture();n['state_mismatches']=[{'name':'Program','id':'1886548852','saved':.9821428,'restored':1.0}]
            (root/'host-review.json').write_text(json.dumps({'passed':False,'native':n,'findings':['State snapshot differs']}))
            r=review(root);self.assertIn('Independent VST3 host gate failed',r['warnings']);self.assertIn('Program [1886548852]',report_summary(r))
            (root/'reaper-review.json').write_text(json.dumps({'passed':False,'native':{'host_version':'7.86'},'findings':['Dummy audio failed']}))
            self.assertIn('REAPER DISPOSABLE HOST SESSION',report_summary(review(root)))
    def test_window_frame_is_not_editor_content(self):
        frame=Image.new('RGB',(800,600),'gray');draw=ImageDraw.Draw(frame)
        for i in range(32):draw.rectangle((i*25,0,i*25+24,25),fill=(i*7,30,120))
        self.assertFalse(has_editor_content(frame))
        for i in range(32):draw.rectangle((100+i*18,100,117+i*18,500),fill=(i*7,30,120))
        self.assertTrue(has_editor_content(frame))
