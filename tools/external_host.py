"""Run an actual compiled VST3 in a disposable independent JUCE host.
A native host test is not FL Studio, REAPER, or physical audio-device validation.
"""
from __future__ import annotations
import argparse,json,math,os,re,subprocess,sys,tempfile,time
from pathlib import Path
from PIL import ImageGrab
from tools.project_audit import prefix,sha
from tools.skelliere_probe import identity,isolated_env
from tools.cached_build import tree_sha
from tools.process_monitor import run_monitored
from tools.quality_review import load_image

def module(bundle):
    if bundle.suffix.lower()!='.vst3' or not bundle.is_dir() or bundle.is_symlink():raise ValueError('Expected a real VST3 bundle directory')
    suffix,platform_dir=('.vst3','x86_64-win') if os.name=='nt' else ('.so','x86_64-linux')
    p=bundle/'Contents'/platform_dir/(bundle.stem+suffix)
    if not p.is_file() or p.is_symlink():raise ValueError('Missing native platform module: '+str(p))
    return p

def has_editor_content(image):
    # The outer frame/title bar is not evidence that the plugin painted its client.
    w,h=image.size
    if min(w,h)<32:return False
    interior=image.crop((w//10,h//10,w-w//10,h-h//10)).convert('RGB').resize((64,64))
    return len(interior.getcolors(4096) or [])>=8

def worker(args):
    # Linux capture runs inside an isolated Xvfb desktop only. Windows capture is not supported here.
    cmd=[str(args.host),str(args.bundle),str(args.output),str(args.rate),str(args.block),str(args.seconds),str(args.instances),str(args.cycles)]
    if args.fixture:cmd.append(str(args.fixture.resolve()))
    p=subprocess.Popen(cmd)
    try:
        marker=args.output/'editor-visible.json';deadline=time.monotonic()+min(20,args.seconds+8)
        if args.capture:
            while time.monotonic()<deadline and p.poll() is None:
                try:
                    row=json.loads(marker.read_text());x,y,w,h=(row[k] for k in ('x','y','width','height'))
                    if not all(type(v)is int for v in (x,y,w,h)) or min(w,h)<32 or x<0 or y<0 or x+w>1920 or y+h>1200:raise ValueError('Native window outside isolated desktop')
                    # Let the foreign native peer paint, not just its parent window.
                    frame=ImageGrab.grab(bbox=(x,y,x+w,y+h))
                    if has_editor_content(frame):
                        frame.save(args.output/'hosted-editor.png');break
                    # Retain the first blank image as failure evidence, but never accept it.
                    blank=args.output/'unpainted-editor.png'
                    if not blank.exists():frame.save(blank)
                    time.sleep(.10)
                except (FileNotFoundError,json.JSONDecodeError):time.sleep(.05)
        return p.wait()
    finally:
        if p.poll() is None:p.kill();p.wait()

def validate_native(n,args):
    findings=[]
    if n.get('host')!='Quick4 independent JUCE VST3 host':findings.append('Unexpected host identity')
    for k,v in (('sample_rate',args.rate),('block_size',args.block),('instances',args.instances),('requested_cycles',args.cycles),('planned_blocks',(args.seconds*args.rate+args.block-1)//args.block)):
        if type(n.get(k)) is not int or n[k]!=v:findings.append('Workload mismatch: '+k)
    for k in ('blocks','editor_opens','editor_closes','deadline_misses','nonfinite_samples','samples_above_full_scale','state_bytes'):
        if type(n.get(k))is not int or n[k]<0:findings.append('Missing/invalid counter: '+k)
    if n.get('blocks')!=n.get('planned_blocks'):findings.append('Incomplete playback')
    if n.get('editor_opens')!=args.cycles or n.get('editor_closes')!=args.cycles:findings.append('Incomplete editor lifecycle')
    for k,label in (('deadline_misses','Callback deadline misses'),('nonfinite_samples','Nonfinite audio'),('samples_above_full_scale','Samples above full scale')):
        if n.get(k,0):findings.append(label+': '+str(n[k]))
    for k in ('p95_us','p99_us','max_us','rms','recall_error','callback_budget_us'):
        x=n.get(k)
        if not isinstance(x,(int,float)) or isinstance(x,bool) or not math.isfinite(x) or x<0:findings.append('Invalid native metric: '+k)
    if not isinstance(n.get('recall_error'),(int,float)) or not 0<=n['recall_error']<.005 or n.get('state_bytes',0)<=0:findings.append('State recall failed')
    if not isinstance(n.get('rms'),(int,float)) or not n['rms']>0:findings.append('No finite audible output')
    if type(n.get('state_parameters_expected')) is not int or n.get('state_parameters_expected',0)<=0 or n.get('state_parameters_checked')!=n['state_parameters_expected'] or n.get('state_parameter_failures')!=0:findings.append('Automatable parameter state snapshot differs')
    if not isinstance(n.get('lifecycle'),list) or len(n['lifecycle'])!=args.cycles or any(not isinstance(r,dict) or r.get('closed_during_playback') is not True for r in n['lifecycle']):findings.append('Some editor cycles were not completed during playback')
    if getattr(args,'fixture',None):
        count=len(json.loads(args.fixture.read_text()))
        if n.get('fixture_parameters')!=count or n.get('fixture_writes')!=count*args.instances:findings.append('Active fixture was not fully applied')
    if n.get('passed') is not True:findings.append('Native host did not pass')
    if n.get('physical_audio_device') is not False or n.get('fl_studio_verified') is not False:findings.append('Incorrect host scope')
    return findings

def launch(args):
    bundle=args.bundle.resolve();host=args.host.resolve();out=args.output.resolve();binary=module(bundle)
    prov=identity(binary,args.commit_file,args.module_sha256)
    if not re.fullmatch('[a-f0-9]{64}',args.host_sha256) or sha(host)!=args.host_sha256:raise ValueError('Host binary checksum mismatch')
    if out.is_relative_to(bundle) or bundle.is_relative_to(out):raise ValueError('Use separate evidence directory')
    if not 44100<=args.rate<=192000 or not 32<=args.block<=2048 or not 3<=args.seconds<=1800 or not 1<=args.instances<=4 or not 1<=args.cycles<=100:raise ValueError('Invalid test workload')
    if os.name=='nt' and not args.disposable_desktop:raise ValueError('Windows requires explicit --disposable-desktop consent; do not use a production DAW session')
    if os.name=='nt' and args.capture:raise ValueError('Windows desktop capture is not supported by this adapter')
    if args.fixture:
        if not args.fixture_sha256 or not re.fullmatch('[a-f0-9]{64}',args.fixture_sha256) or sha(args.fixture)!=args.fixture_sha256:raise ValueError('Fixture checksum mismatch')
    elif args.fixture_sha256:raise ValueError('Fixture hash provided without fixture')
    before=tree_sha(bundle);out.mkdir(parents=True,exist_ok=False)
    report={**prov,'host_sha256':args.host_sha256,'bundle_tree_sha256':before,'build_note':args.build_note,'host_type':'independent-vst3-host','physical_audio_device':False,'fl_studio_verified':False,'daw_verified':False,'passed':False,'findings':[]}
    try:
        with tempfile.TemporaryDirectory(prefix='quick4-host-') as home:
            cmd=([sys.executable,'--quick4-tool','external_host'] if getattr(sys,'frozen',False) else [sys.executable,'-m','tools.external_host'])+['worker','--host',str(host),'--bundle',str(bundle),'--output',str(out)]
            for k in ('rate','block','seconds','instances','cycles'):cmd+=['--'+k,str(getattr(args,k))]
            if args.fixture:cmd+=['--fixture',str(args.fixture.resolve())]
            if args.capture:cmd.append('--capture')
            run=run_monitored([*prefix(window_manager=True),*cmd],out/'host.log',out/'monitor.json',timeout=args.seconds+90,env=isolated_env(Path(home)),cwd=Path(__file__).resolve().parents[1]);report['execution']={k:run[k] for k in ('exit_code','timed_out','elapsed_s','peak_sampled_rss_sum_bytes')}
        if sha(binary)!=prov['binary_sha256'] or tree_sha(bundle)!=before or sha(host)!=args.host_sha256:report['findings'].append('Plugin or host changed during run')
        if args.fixture:
            report['fixture_sha256']=args.fixture_sha256
            if sha(args.fixture)!=args.fixture_sha256:report['findings'].append('Fixture changed during run')
        if run['timed_out']:report['findings'].append('Native host timed out')
        elif run['exit_code']:report['findings'].append('Native host returned failure (exit '+str(run['exit_code'])+')')
        path=out/'host-native.json'
        if path.is_file():report['native']=json.loads(path.read_text());report['findings']+=validate_native(report['native'],args)
        else:report['findings'].append('Native host report missing (inspect host.log)')
        state=out/'state.bin'
        if not state.is_file() or state.stat().st_size!=report.get('native',{}).get('state_bytes'):report['findings'].append('Saved state fixture missing or size mismatch')
        else:report['state_sha256']=sha(state)
        image=out/'hosted-editor.png'
        if args.capture:
            if not image.is_file():report['findings'].append('Actual native editor capture missing')
            else:
                rgb=load_image(image)
                if not has_editor_content(rgb):report['findings'].append('Native editor client area has insufficient visual variation')
                report['capture_sha256']=sha(image)
        report['passed']=not report['findings']
    except (OSError,ValueError,KeyError,TypeError,RuntimeError) as e:report['findings'].append(str(e))
    report['scope']='Actual VST3 binary loaded into independent JUCE host; paced synthetic audio, one changed continuous parameter and automatable parameter state snapshot restore, native editor lifecycle. Not physical DAW, audio device, long-session or complete automation validation.'
    with (out/'host-review.json').open('x',encoding='utf-8') as f:json.dump(report,f,indent=2)
    print(json.dumps(report,indent=2));return 0 if report['passed'] else 1

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='mode',required=True)
    for mode in ('run','worker'):
        a=s.add_parser(mode)
        for k in ('host','bundle','output'):a.add_argument('--'+k,type=Path,required=True)
        for k,v in (('rate',48000),('block',512),('seconds',12),('instances',2),('cycles',10)):a.add_argument('--'+k,type=int,default=v)
        a.add_argument('--capture',action='store_true');a.add_argument('--fixture',type=Path)
        if mode=='run':a.add_argument('--fixture-sha256')
        if mode=='run':
            a.add_argument('--commit-file',type=Path,required=True);a.add_argument('--module-sha256',required=True);a.add_argument('--host-sha256',required=True);a.add_argument('--build-note',required=True);a.add_argument('--disposable-desktop',action='store_true')
    a=p.parse_args(argv)
    try:return worker(a) if a.mode=='worker' else launch(a)
    except (OSError,ValueError,KeyError,TypeError,RuntimeError) as e:print(str(e),file=sys.stderr);return 1
if __name__=='__main__':raise SystemExit(main())
