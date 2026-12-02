"""Run a paced native playback/lifecycle session and flag sustained RSS growth."""
import argparse, json, math, statistics, sys, tempfile
from pathlib import Path
from tools.skelliere_probe import identity, isolated_env, write
from tools.project_audit import prefix
from tools.process_monitor import run_monitored
from tools.performance_regression import machine_signature

def growth(samples, warmup=5, min_seconds=10, threshold_mib=16):
    # Ignore exiting/empty processes, startup, and one-off high-water peaks.
    rows=[(s["elapsed_s"],s["rss_sum_bytes"]/1048576) for s in samples
          if s["elapsed_s"]>=warmup and s["processes"]>0 and s["rss_sum_bytes"]>0]
    if len(rows)<9 or rows[-1][0]-rows[0][0]<min_seconds:
        return {"status":"insufficient-samples","note":"No leak conclusion"}
    n=len(rows)//3
    groups=[rows[:n],rows[n:2*n],rows[2*n:]]
    t=[statistics.median(x[0] for x in g) for g in groups]
    m=[statistics.median(x[1] for x in g) for g in groups]
    delta=m[-1]-m[0]; slope=delta/(t[-1]-t[0])
    suspect=delta>=threshold_mib and m[0]<m[1]<m[2]
    return {"status":"growth-candidate" if suspect else "no-sustained-growth-flag","median_rss_mib":m,
            "delta_mib":delta,"slope_mib_per_second":slope,"threshold_mib":threshold_mib,
            "note":"Sampled process-tree RSS, not allocation tracing or proof of leak freedom."}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary",type=Path,required=True);p.add_argument("--commit-file",type=Path,required=True);p.add_argument("--sha256",required=True);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--seconds",type=int,default=30);p.add_argument("--rate",type=int,default=48000);p.add_argument("--block",type=int,default=512);p.add_argument("--instances",type=int,default=2)
    p.add_argument("--build-note",default="Compiler optimization not declared")
    p.add_argument("--editor-mode",choices=["cycle","static","none"],default="cycle")
    p.add_argument("--rack-variant",choices=["full","without-tune"],default="full",help="Diagnostic-only rack ablation; never a preset change")
    a=p.parse_args(argv)
    try:
        if not 3<=a.seconds<=1800 or not 44100<=a.rate<=192000 or not 32<=a.block<=2048 or not 1<=a.instances<=4:raise ValueError("Invalid stress configuration")
        binary=a.binary.resolve();out=a.output.resolve();prov=identity(binary,a.commit_file,a.sha256);out.mkdir(parents=True,exist_ok=False)
        with tempfile.TemporaryDirectory(prefix="quick4-stress-") as temp:
            monitor=run_monitored([*prefix(),binary,"stress",out,str(a.seconds),str(a.rate),str(a.block),str(a.instances),a.editor_mode,a.rack_variant],out/"native.log",out/"monitor.json",timeout=a.seconds*3+90,env=isolated_env(Path(temp)),cwd=temp)
        native=json.loads((out/"stress.json").read_text()) if (out/"stress.json").exists() else None
        result={**prov,"measurement_environment":machine_signature(),"build_note":a.build_note,"native":native,"memory":growth(monitor["samples"]),"exit_code":monitor["exit_code"],"timed_out":monitor["timed_out"],"host_validation":"not performed","visual_review":"required"}
        result["passed"]=bool(native and native.get("passed") is True and not monitor["timed_out"] and monitor["exit_code"]==0 and result["memory"]["status"]!="growth-candidate")
        write(out/"stress-review.json",result);print(json.dumps(result,indent=2));return 0 if result["passed"] else 1
    except (OSError,ValueError,KeyError,RuntimeError) as exc:print(str(exc),file=sys.stderr);return 1
if __name__=="__main__":raise SystemExit(main())
