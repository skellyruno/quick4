"""Compare two actual offline processor renders with identical input and timing.
No automatic gain or latency alignment; differences remain visible.
"""
from __future__ import annotations
import argparse,array,json,math,sys,wave
from pathlib import Path
from tools.project_audit import sha
from tools.process_monitor import run_monitored
from tools.project_audit import prefix
from tools.skelliere_probe import identity,isolated_env
import tempfile

def load(path):
    return json.loads(path.read_text(encoding="utf-8"))

def floats(path,count):
    if path.stat().st_size!=count*4:raise ValueError("Invalid float render length")
    a=array.array("f")
    with path.open("rb") as f:a.fromfile(f,count)
    if sys.byteorder!="little":a.byteswap()
    if not all(math.isfinite(x) for x in a):raise ValueError("Nonfinite audio")
    return a

def db(value):
    return 20*math.log10(max(value,1e-15))

def metrics(a,b):
    if not a or len(a)!=len(b):raise ValueError("Unpaired audio")
    aa=bb=ab=dd=0.;peak_a=peak_b=max_error=0.;clip_a=clip_b=0
    for x,y in zip(a,b):
        aa+=x*x;bb+=y*y;ab+=x*y;delta=x-y;dd+=delta*delta
        peak_a=max(peak_a,abs(x));peak_b=max(peak_b,abs(y));max_error=max(max_error,abs(delta))
        clip_a+=abs(x)>1;clip_b+=abs(y)>1
    n=len(a);rms_a=math.sqrt(aa/n);rms_b=math.sqrt(bb/n)
    return {"rms_a_dbfs":db(rms_a),"rms_b_dbfs":db(rms_b),"rms_delta_db":db(rms_b)-db(rms_a),
            "peak_a_dbfs":db(peak_a),"peak_b_dbfs":db(peak_b),"max_sample_error":max_error,
            "difference_rms_dbfs":db(math.sqrt(dd/n)),"relative_error_db":db(math.sqrt(dd/max(aa,1e-30))),
            "correlation":ab/math.sqrt(aa*bb) if aa and bb else None,
            "clipped_samples_a":clip_a,"clipped_samples_b":clip_b,"identical":max_error==0}

def render_info(folder):
    m=load(folder/"audio.json")
    if m.get("passed") is not True or m.get("format")!="f32le-interleaved" or m.get("channels")!=2 or m.get("latency_samples")!=m.get("end_latency_samples"):raise ValueError("Native render incomplete or latency changed")
    for k,lo,hi in (("frames",1,1922048),("sample_rate",44100,192000),("block_size",32,2048),("latency_samples",0,2000000)):
        if type(m.get(k))is not int or not lo<=m[k]<=hi:raise ValueError("Invalid native render "+k)
    return m

def compare(a,b,limit_db=-60.,level_db=.1):
    if not math.isfinite(limit_db) or not -300<=limit_db<=0 or not math.isfinite(level_db) or not 0<=level_db<=20:raise ValueError("Invalid explicit audio thresholds")
    ma,mb=render_info(a),render_info(b)
    for k in ("sample_rate","block_size","frames","channels","stimulus","format"):
        if ma.get(k)!=mb.get(k):raise ValueError("Render pairing mismatch: "+k)
    count=ma["frames"]*2
    if sha(a/"input.f32")!=sha(b/"input.f32"):raise ValueError("Input stimulus differs")
    floats(a/"input.f32",count)
    x,y=floats(a/"output.f32",count),floats(b/"output.f32",count)
    m=metrics(x,y)
    m["channels"]=[metrics(x[c::2],y[c::2]) for c in range(2)]
    findings=[]
    if ma["latency_samples"]!=mb["latency_samples"]:findings.append("Reported latency changed; no alignment applied")
    if m["relative_error_db"]>limit_db:findings.append("Waveform difference exceeds explicit threshold")
    if abs(m["rms_delta_db"])>level_db:findings.append("RMS level difference exceeds explicit threshold")
    for index,channel in enumerate(m["channels"]):
        if channel["relative_error_db"]>limit_db or abs(channel["rms_delta_db"])>level_db:findings.append(f"Channel {index+1} exceeds waveform or RMS threshold")
    if m["clipped_samples_b"]>m["clipped_samples_a"]:findings.append("Candidate has additional samples above full scale")
    if m["rms_a_dbfs"]<-100 or m["rms_b_dbfs"]<-100:findings.append("Silent or near-silent render; not a meaningful A/B")
    return {"passed":not findings,"findings":findings,"metrics":m,"baseline":ma,"candidate":mb,"input_sha256":sha(a/"input.f32"),
            "output_hashes":[sha(a/"output.f32"),sha(b/"output.f32")],"thresholds":{"relative_error_db":limit_db,"rms_delta_db":level_db},"listening_review":"required","scope":"Sample-aligned deterministic stereo synthetic stimulus; not perceptual equivalence, loudness LUFS or real vocal listening."}

def wav_pair(a,b,out):
    ma,mb=render_info(a),render_info(b);count=ma["frames"]*2
    x,y=floats(a/"output.f32",count),floats(b/"output.f32",count)
    gain=min(1.,.999999/max(1e-12,max(map(abs,x)),max(map(abs,y))))
    for name,data in (("A-baseline.wav",x),("B-candidate.wav",y)):
        with (out/name).open("xb") as file:
            with wave.open(file,"wb") as w:
                w.setnchannels(2);w.setsampwidth(3);w.setframerate(ma["sample_rate"])
                w.writeframes(b"".join(int(round(v*gain*8388607)).to_bytes(3,"little",signed=True) for v in data))
    return gain

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest="mode",required=True)
    for mode in ("compare","render"):
        q=sub.add_parser(mode);q.add_argument("--output",type=Path,required=True);q.add_argument("--limit-db",type=float,default=-60.);q.add_argument("--level-db",type=float,default=.1)
        if mode=="compare":q.add_argument("--a",type=Path,required=True);q.add_argument("--b",type=Path,required=True)
        else:
            for name in ("old","new","old-commit","new-commit"):q.add_argument("--"+name,type=Path,required=True)
            for name in ("old-sha256","new-sha256"):q.add_argument("--"+name,required=True)
            q.add_argument("--factory",type=int,default=7);q.add_argument("--rate",type=int,default=48000);q.add_argument("--block",type=int,default=512);q.add_argument("--seconds",type=int,default=2)
    v=p.parse_args(argv)
    try:
        out=v.output.resolve();out.mkdir(parents=True,exist_ok=False);provenance={}
        if v.mode=="render":
            if not 0<=v.factory<=1000 or not 44100<=v.rate<=192000 or not 32<=v.block<=2048 or not 1<=v.seconds<=10:raise ValueError("Invalid native render settings")
            for label in ("old","new"):
                binary=getattr(v,label).resolve();marker=getattr(v,label+"_commit");expected=getattr(v,label+"_sha256")
                provenance[label]=identity(binary,marker,expected)
                folder=out/label;folder.mkdir()
                with tempfile.TemporaryDirectory(prefix="quick4-audio-") as home:
                    result=run_monitored([*prefix(),binary,"audio",folder,str(v.factory),str(v.rate),str(v.block),str(v.seconds)],folder/"render.log",folder/"monitor.json",timeout=120,env=isolated_env(Path(home)),cwd=home)
                if result["exit_code"] or result["timed_out"]:raise RuntimeError(label+" native audio render failed")
                if sha(binary)!=expected.lower():raise ValueError("Binary changed during render")
            a,b=out/"old",out/"new";provenance["factory"]=v.factory
        else:a,b=v.a.resolve(),v.b.resolve()
        report=compare(a,b,v.limit_db,v.level_db);report["provenance"]=provenance
        report["listening_wav_common_gain"]=wav_pair(a,b,out)
        with (out/"audio-ab.json").open("x",encoding="utf-8") as f:json.dump(report,f,indent=2)
        print(json.dumps(report,indent=2));return 0 if report["passed"] else 1
    except (OSError,ValueError,KeyError,TypeError,RuntimeError) as e:print("Quick4 audio A/B: "+str(e),file=sys.stderr);return 1
if __name__=="__main__":raise SystemExit(main())
