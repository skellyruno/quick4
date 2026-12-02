"""Matched, repeated native performance regression comparisons.
Historical results without machine signatures are diagnostic only.
"""
import argparse, hashlib, json, math, os, platform, re, statistics, sys
from pathlib import Path
from tools.project_audit import sha

WORKLOAD=("sample_rate","block_size","instances","planned_blocks","editor_mode","rack_variant","mode")
METRICS=("p95_us","p99_us","max_us","cpu_p95_us","cpu_p99_us","cpu_max_us")
def machine_signature():
    cpu=platform.processor()
    try:
        if sys.platform.startswith("linux"):
            text=Path("/proc/cpuinfo").read_text(errors="replace")
            match=re.search(r"^model name\s*:\s*(.+)$",text,re.M)
            if match:cpu=match.group(1)
    except OSError:pass
    affinity=sorted(os.sched_getaffinity(0)) if hasattr(os,"sched_getaffinity") else None
    return {"system":platform.system(),"kernel":platform.release(),"machine":platform.machine(),
            "cpu":cpu or os.environ.get("PROCESSOR_IDENTIFIER","unknown"),"logical_cpus":os.cpu_count(),
            "affinity":affinity,"python":platform.python_version()}

def number(v,label,positive=False):
    if isinstance(v,bool) or not isinstance(v,(float,int)) or not math.isfinite(v) or v<0 or (positive and v<=0):
        raise ValueError("Invalid metric: "+label)
    return v

def read_run(path):
    data=json.loads(path.read_text(encoding="utf-8"));n=data.get("native")
    if not isinstance(n,dict):raise ValueError("Missing native stress results: "+str(path))
    if not re.fullmatch("[a-f0-9]{40}",data.get("source_commit","")) or not re.fullmatch("[a-f0-9]{64}",data.get("binary_sha256","")):raise ValueError("Missing exact native provenance")
    workload={k:n.get(k) for k in WORKLOAD}
    # Older stress adapters omitted rack_variant; default is explicitly full.
    if workload["rack_variant"] is None:workload["rack_variant"]="full"
    if any(v is None for v in workload.values()):raise ValueError("Missing workload identity")
    for k in ("sample_rate","block_size","instances","planned_blocks","blocks","deadline_misses","nonfinite_samples","samples_above_full_scale"):
        if type(n.get(k)) is not int or n[k]<0:raise ValueError("Invalid counter: "+k)
    if not all(n[k]>0 for k in ("sample_rate","block_size","instances","planned_blocks")):raise ValueError("Invalid workload dimensions")
    if n["blocks"]>n["planned_blocks"] or n["deadline_misses"]>n["blocks"]:raise ValueError("Invalid native counters")
    for k in ("p95_us","p99_us","max_us"):number(n[k],k)
    if not n["p95_us"]<=n["p99_us"]<=n["max_us"]:raise ValueError("Invalid percentile order")
    if n.get("thread_cpu_available"):
        for k in METRICS[3:]:number(n[k],k)
        if not n["cpu_p95_us"]<=n["cpu_p99_us"]<=n["cpu_max_us"]:raise ValueError("Invalid CPU percentile order")
    return data,n,workload

def group(paths):
    if not 1<=len(paths)<=12:raise ValueError("Require 1–12 runs per group")
    rows=[];seen=set()
    for path in paths:
        digest=sha(path)
        if digest in seen:raise ValueError("Duplicate run evidence")
        seen.add(digest);d,n,w=read_run(path);rows.append((d,n,w,digest))
    first=rows[0]
    for d,n,w,_ in rows:
        if w!=first[2] or d["source_commit"]!=first[0]["source_commit"] or d["binary_sha256"]!=first[0]["binary_sha256"] or d.get("build_note")!=first[0].get("build_note") or d.get("measurement_environment")!=first[0].get("measurement_environment"):
            raise ValueError("Group mixes workloads, binaries, compiler notes or machine signatures")
    return rows

def compare(baseline,candidate,p95_limit=10.,p99_limit=15.,exploratory=False):
    for v in (p95_limit,p99_limit):
        if not math.isfinite(v) or not 0<=v<=100:raise ValueError("Invalid regression limit")
    a,b=group(baseline),group(candidate)
    if {r[3] for r in a}&{r[3] for r in b}:raise ValueError("Baseline and candidate reuse the same run evidence")
    if a[0][2]!=b[0][2]:raise ValueError("Workload mismatch; do not compare different rates, block sizes, racks or editor modes")
    da,db=a[0][0],b[0][0]
    ea,eb=da.get("measurement_environment"),db.get("measurement_environment")
    comparable=bool(ea and ea==eb and da.get("build_note")==db.get("build_note") and da.get("build_note") not in (None,"Compiler optimization not declared","Not declared"))
    findings=[]
    if not comparable:findings.append("Build settings or recorded machine signatures do not match; exploratory only")
    if any(n["blocks"]!=n["planned_blocks"] or d.get("timed_out") or n["nonfinite_samples"] for d,n,_,_ in a):findings.append("Baseline has incomplete or nonfinite runs; cannot establish reliable reference")
    if min(len(a),len(b))<3:findings.append("At least three distinct runs per revision required for regression acceptance")
    def summarize(rows):
        result={"runs":len(rows),"source_commit":rows[0][0]["source_commit"],"binary_sha256":rows[0][0]["binary_sha256"],
                "run_hashes":[r[3] for r in rows],"deadline_misses":sum(r[1]["deadline_misses"] for r in rows),
                "nonfinite_samples":sum(r[1]["nonfinite_samples"] for r in rows),"clipped_samples":sum(r[1]["samples_above_full_scale"] for r in rows),
                "blocks":sum(r[1]["blocks"] for r in rows)}
        for k in METRICS:
            if all(k in n and (not k.startswith("cpu_") or n.get("thread_cpu_available")) for _,n,_,_ in rows):
                values=[n[k] for _,n,_,_ in rows]
                result[k]={"median":statistics.median(values),"min":min(values),"max":max(values)}
        return result
    sa,sb=summarize(a),summarize(b)
    changes={}
    for k,limit in (("p95_us",p95_limit),("p99_us",p99_limit),("cpu_p95_us",p95_limit),("cpu_p99_us",p99_limit)):
        if k in sa and k in sb:
            x,y=sa[k]["median"],sb[k]["median"]
            change=(y/x-1)*100 if x>0 else None
            changes[k]={"percent":change,"limit_percent":limit}
            if change is None or change>limit:findings.append(k+" exceeds declared regression budget or has no usable baseline")
    for d,n,_,_ in b:
        if d.get("timed_out") or d.get("exit_code")!=0 or n.get("passed") is not True or d.get("passed") is not True or n["blocks"]!=n["planned_blocks"]:
            findings.append("Candidate native session failed or did not complete");break
    if sb["deadline_misses"]:findings.append("Candidate still exceeds callback deadlines")
    if sb["nonfinite_samples"]:findings.append("Candidate contains nonfinite output")
    if sb["clipped_samples"]>sa["clipped_samples"]:findings.append("Candidate increases clipped samples")
    if any(d.get("memory",{}).get("status")=="growth-candidate" for d,_,_,_ in b):findings.append("Candidate memory-growth warning")
    if any(d.get("memory",{}).get("status")!="no-sustained-growth-flag" for d,_,_,_ in b):findings.append("Candidate memory trend not established in every run")
    return {"passed":not findings and not exploratory,"exploratory":exploratory or not comparable or min(len(a),len(b))<3,
            "source_commit":sb["source_commit"],"build_note":db.get("build_note","Not declared"),"workload":a[0][2],"baseline":sa,"candidate":sb,"changes":changes,"findings":list(dict.fromkeys(findings)),
            "scope":"Median of run-level percentiles, not pooled percentile or statistical confidence. Machine signature and build note are not hardware isolation. Native timing is not DAW CPU."}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--baseline",type=Path,action="append",required=True);p.add_argument("--candidate",type=Path,action="append",required=True);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--p95-limit",type=float,default=10);p.add_argument("--p99-limit",type=float,default=15);p.add_argument("--exploratory",action="store_true")
    a=p.parse_args(argv)
    try:
        result=compare(a.baseline,a.candidate,a.p95_limit,a.p99_limit,a.exploratory)
        with a.output.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
        print(json.dumps(result,indent=2));return 0 if result["passed"] else 1
    except (OSError,ValueError,KeyError,TypeError) as e:print(str(e),file=sys.stderr);return 1
if __name__=="__main__":raise SystemExit(main())
