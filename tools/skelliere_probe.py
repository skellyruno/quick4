"""Real native Skelliere pointer and historical-preset regression runner."""
from __future__ import annotations
import argparse, hashlib, json, os, re, subprocess, sys, tempfile, time
from pathlib import Path
from PIL import ImageGrab, ImageStat
from tools.native_pointer import Pointer
from tools.preset_library import compare
from tools.project_audit import prefix, sha
from tools.process_monitor import run_monitored

FIELDS = ('factory','scale','tune_flats','types','enabled','artwork')

def metadata_compare(old,new):
    if not old.get('passed') or not new.get('passed'):
        raise ValueError('Native state export/restore failed')
    result=compare(old['parameters'],new['parameters'])
    result['metadata_mismatches']=[k for k in FIELDS if k not in old or k not in new or old[k]!=new[k]]
    result['passed']=result['passed'] and not result['metadata_mismatches']
    result['old_parameter_count']=len(old['parameters'])
    result['new_parameter_count']=len(new['parameters'])
    return result

def identity(binary,marker,expected):
    rev=marker.read_text(encoding='utf-8-sig').strip()
    if not re.fullmatch('[a-f0-9]{40}',rev) or sha(binary)!=expected.lower():
        raise ValueError('Invalid commit marker or binary hash mismatch')
    return {'source_commit':rev,'binary_sha256':expected.lower()}

def isolated_env(home):
    env=os.environ.copy()
    for key,sub in {'HOME':'','XDG_CONFIG_HOME':'config','XDG_DATA_HOME':'data','XDG_CACHE_HOME':'cache','APPDATA':'appdata','LOCALAPPDATA':'localappdata','USERPROFILE':''}.items():
        path=home/sub; path.mkdir(exist_ok=True);env[key]=str(path)
    return env

def load(path): return json.loads(path.read_text(encoding='utf-8'))
def write(path,result):
    with path.open('x',encoding='utf-8') as f: json.dump(result,f,indent=2)

def wait_state(out,process,condition,timeout=8):
    end=time.monotonic()+timeout; last=None
    while time.monotonic()<end:
        if process.poll() is not None: raise RuntimeError(f'Native editor exited: {process.returncode}')
        try:
            last=load(out/'state.json')
            if condition(last):return last
        except (OSError,ValueError): pass
        time.sleep(.1)
    raise TimeoutError(f'Native state timeout: {last}')

def wait_painted(state,process,timeout=8):
    x,y,w,h=state['editor']; deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if process.poll() is not None: raise RuntimeError('Editor exited before painting')
        im=ImageGrab.grab(bbox=(x,y,x+w,y+h),xdisplay=os.environ['DISPLAY']).convert('RGB')
        if max(ImageStat.Stat(im).stddev)>8: return
        time.sleep(.15)
    raise TimeoutError('Native editor did not paint on private display')

def pointer_worker(binary,out):
    if not sys.platform.startswith('linux') or not os.environ.get('DISPLAY') or os.environ.get('QUICK4_PRIVATE_DISPLAY')!=os.environ['DISPLAY']:
        raise ValueError('Worker requires explicitly isolated Xvfb display')
    with tempfile.TemporaryDirectory(prefix='quick4-pointer-') as home, (out/'native.log').open('x') as log:
        proc=subprocess.Popen([str(binary),'pointer',str(out)],cwd=home,env=isolated_env(Path(home)),stdout=log,stderr=subprocess.STDOUT)
        try:
            before=wait_state(out,proc,lambda s:s.get('factory')==3 and s.get('selected')==4 and s.get('selector',[0,0,0])[2]>0)
            wait_painted(before,proc)
            with Pointer() as ptr:
                ptr.screenshot(out/'before.png')
                x,y,w,h=before['selector'];ptr.click(x+w-10,y+h//2,settle=.5)
                popup=wait_state(out,proc,lambda s:bool(s.get('popup')))
                ptr.screenshot(out/'popup.png')
                # Escape is an OS keyboard event; assert that cancellation changed no preset.
                ptr.key('Escape')
                cancelled=wait_state(out,proc,lambda s:not s.get('popup'))
                if cancelled['factory']!=3 or cancelled['selected']!=4:raise RuntimeError('Cancel changed selected preset')
                ptr.screenshot(out/'cancelled.png')
                ptr.click(x+w-10,y+h//2,settle=.5)
                reopened=wait_state(out,proc,lambda s:bool(s.get('popup')))
                px,py,pw,ph=reopened['popup'][0]['bounds']
                if pw<500 or ph<100:raise RuntimeError('Unexpected preset popup geometry')
                ptr.click(px+60,py+38,settle=.5)
                after=wait_state(out,proc,lambda s:not s.get('popup') and s.get('factory')==7 and s.get('selected')==8)
                if after['label']!='Clean Studio':raise RuntimeError('Factory label mismatch')
                ptr.screenshot(out/'after.png')
            write(out/'pointer-result.json',{'passed':True,'before':before,'popup':popup,'cancelled':cancelled,'after':after,'method':'OS XTest events with real processor-state assertions; Linux private Xvfb'})
        finally:
            (out/'done').touch()
            try: proc.wait(timeout=8)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
        if proc.returncode: raise RuntimeError('Native editor shutdown failed')

def run_pointer(args):
    binary=args.binary.resolve();out=args.output.resolve();prov=identity(binary,args.commit_file,args.sha256)
    if not sys.platform.startswith('linux'):raise ValueError('Physical pointer regression currently supports Linux/Xvfb only')
    out.mkdir(parents=True,exist_ok=False)
    cmd=[*prefix(window_manager=True),'bash','-c','export QUICK4_PRIVATE_DISPLAY="$DISPLAY"; exec "$@"','q4-private',sys.executable,'-m','tools.skelliere_probe','_worker',str(binary),str(out)]
    r=run_monitored(cmd,out/'session.log',out/'monitor.json',timeout=60)
    result={'passed':not r['timed_out'] and r['exit_code']==0 and (out/'pointer-result.json').exists(),**prov,'visual_review':'required'}
    write(out/'regression.json',result);print(json.dumps(result,indent=2));return 0 if result['passed'] else 1

def run_compat(args):
    old=args.old.resolve();new=args.new.resolve();out=args.output.resolve()
    old_id=identity(old,args.old_commit,args.old_sha256);new_id=identity(new,args.new_commit,args.new_sha256)
    if old_id['source_commit']==new_id['source_commit']:raise ValueError('Use distinct source revisions for historical regression')
    factories=args.factory or [3,7,14]
    if len(set(factories))!=len(factories) or len(factories)>64 or any(not 0<=n<=1000 for n in factories):raise ValueError('Invalid factory list')
    out.mkdir(parents=True,exist_ok=False);rows=[]
    for n in factories:
        dest=out/f'factory-{n}';dest.mkdir();a=dest/'old';b=dest/'new';a.mkdir();b.mkdir()
        row={'factory':n,'passed':False}
        try:
            with tempfile.TemporaryDirectory(prefix='quick4-history-') as home:
                env=isolated_env(Path(home))
                for label,cmd,folder in [('export',[old,'export',a,str(n)],a),('restore',[new,'restore',b,a/'state.bin'],b)]:
                    r=run_monitored([*prefix(),*cmd],folder/'native.log',folder/'monitor.json',timeout=90,env=env,cwd=home)
                    if r['exit_code'] or r['timed_out']:raise RuntimeError(f'Native {label} failed')
            row.update(metadata_compare(load(a/'native-state.json'),load(b/'native-state.json')))
            row['fixture_sha256']=sha(a/'state.bin')
        except (OSError,ValueError,KeyError,RuntimeError) as exc:row['error']=str(exc)
        rows.append(row)
    result={'old':old_id,'new':new_id,'fixtures':rows,'passed':all(r['passed'] for r in rows),'scope':'Factory host-state migration, not arbitrary user presets or DAW session compatibility'}
    write(out/'compatibility.json',result);print(json.dumps(result,indent=2));return 0 if result['passed'] else 1

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='mode',required=True)
    a=sub.add_parser('pointer');a.add_argument('--binary',type=Path,required=True);a.add_argument('--commit-file',type=Path,required=True);a.add_argument('--sha256',required=True);a.add_argument('--output',type=Path,required=True)
    b=sub.add_parser('compat');b.add_argument('--old',type=Path,required=True);b.add_argument('--new',type=Path,required=True);b.add_argument('--old-commit',type=Path,required=True);b.add_argument('--new-commit',type=Path,required=True);b.add_argument('--old-sha256',required=True);b.add_argument('--new-sha256',required=True);b.add_argument('--output',type=Path,required=True);b.add_argument('--factory',type=int,action='append')
    w=sub.add_parser('_worker');w.add_argument('binary',type=Path);w.add_argument('output',type=Path)
    args=p.parse_args(argv)
    try:
        if args.mode=='_worker':pointer_worker(args.binary,args.output);return 0
        return run_pointer(args) if args.mode=='pointer' else run_compat(args)
    except (OSError,ValueError,RuntimeError,KeyError) as exc:print(f'Quick4 regression failed: {exc}',file=sys.stderr);return 1
if __name__=='__main__':raise SystemExit(main())
