"""One local workspace, reproducible native jobs, immutable evidence.

Profiles contain trusted local executables, not arbitrary shell commands.
No artifact is downloaded or production plugin installed. External host jobs use an explicitly pinned disposable test process.
"""
from __future__ import annotations
import argparse, json, math, os, re, sys, tempfile, time
from pathlib import Path
from tools.project_audit import PROFILES, sha, audit_profile, PRESET_PROTOCOLS, RACK_PROTOCOLS
from tools.process_monitor import run_monitored
from tools.cached_build import validate as validate_build
from tools.external_host import module as vst3_module

KINDS={"external-host":"host-review.json","audio-ab":"audio-ab.json","build-audit":"build-review.json","audit":"quick4-report.json","stress":"stress-review.json","pointer":"regression.json","compat":"compatibility.json","leak":"leak-review.json"}
TOOLS={"external-host":"external_host","audio-ab":"audio_ab","build-audit":"cached_build","audit":"project_audit","stress":"stress_session","pointer":"skelliere_probe","compat":"skelliere_probe","leak":"leak_audit"}
ID=re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}")
HASH=re.compile(r"[0-9a-f]{64}")
REV=re.compile(r"[0-9a-f]{40}")

def load(path):
    if path.stat().st_size>2*1024*1024:raise ValueError("Workspace configuration is too large")
    return json.loads(path.read_text(encoding="utf-8-sig"))

def valid_id(value):
    return isinstance(value,str) and ID.fullmatch(value) and value.upper() not in {"CON","PRN","AUX","NUL",*(f"COM{i}" for i in range(1,10)),*(f"LPT{i}" for i in range(1,10))}

def read_profile(path):
    data=load(path)
    if not isinstance(data,dict) or data.get("schema")!=1 or not isinstance(data.get("jobs"),list) or not 1<=len(data["jobs"])<=64:
        raise ValueError("Expected workspace schema 1 with 1–64 jobs")
    ids=set()
    for job in data["jobs"]:
        if not isinstance(job,dict) or not valid_id(job.get("id")) or job["id"] in ids or job.get("kind") not in KINDS:
            raise ValueError("Invalid or duplicate workspace job")
        ids.add(job["id"])
    return data

def path_at(root,value):
    if not isinstance(value,str) or not value.strip():raise ValueError("Missing local path")
    p=Path(value).expanduser()
    return (p if p.is_absolute() else root/p).resolve()

def binary_at(root,record):
    if not isinstance(record,dict) or not HASH.fullmatch(record.get("sha256","")) or not REV.fullmatch(record.get("revision","")):
        raise ValueError("Explicit binary hash and exact source revision required")
    binary=path_at(root,record["path"]);marker=path_at(root,record["marker"])
    if not binary.is_file() or not marker.is_file():raise ValueError("Missing cached executable or revision marker")
    if marker.read_text(encoding="utf-8-sig").strip()!=record["revision"]:raise ValueError("Source marker changed; explicitly update the profile")
    if sha(binary)!=record["sha256"]:raise ValueError("Binary hash changed; explicitly update the profile")
    if os.name!="nt" and not os.access(binary,os.X_OK):raise ValueError("Native binary is not executable")
    return binary,marker,record["sha256"]

def flag(job,name,default=False):
    v=job.get(name,default)
    if type(v) is not bool:raise ValueError("Expected boolean: "+name)
    return v

def integer(job,name,default,lo,hi):
    value=job.get(name,default)
    if type(value) is not int or not lo<=value<=hi:raise ValueError("Invalid "+name)
    return value

def tool_command(tool):
    if getattr(sys,"frozen",False):
        return [sys.executable,"--quick4-tool",tool]
    return [sys.executable,"-m","tools."+tool]

def prepare(root,job,out):
    kind=job["kind"];tool=TOOLS[kind];command=tool_command(tool)
    if kind in ("pointer","leak") and not sys.platform.startswith("linux"):
        raise ValueError(kind+" currently needs Linux native adapters")
    if kind=="pointer" and getattr(sys,"frozen",False):
        raise ValueError("Pointer worker requires source-Python launcher")
    if kind=="build-audit":
        validate_build(root,job)
        return command+["run","--root",str(root),"--job-json",json.dumps(job),"--output",str(out)],integer(job,"timeout",1200,5,14400)
    binary,marker,expected=binary_at(root,job["binary"])
    command+=({"pointer":["pointer"],"compat":["compat"]}.get(kind,[]))
    if kind=="external-host":
        bundle=path_at(root,job["bundle"])
        if vst3_module(bundle).resolve()!=binary:raise ValueError("Pinned module is not inside the supplied native VST3 bundle")
        host,_,host_hash=binary_at(root,job["host"])
        note=job.get("build_note")
        if not isinstance(note,str) or not note.strip():raise ValueError("Declare plugin and host build settings")
        command+=["run","--host",str(host),"--host-sha256",host_hash,"--bundle",str(bundle),"--module-sha256",expected,"--commit-file",str(marker),"--build-note",note]
        for name,default,lo,hi in (("seconds",25,3,1800),("rate",48000,44100,192000),("block",512,32,2048),("instances",2,1,4),("cycles",5,1,100)):
            command+=["--"+name,str(integer(job,name,default,lo,hi))]
        if flag(job,"capture"):
            if os.name=="nt":raise ValueError("Independent host Windows capture is unavailable")
            command.append("--capture")
        if os.name=="nt":
            if not flag(job,"disposable_desktop"):raise ValueError("Explicit disposable Windows desktop required")
            command.append("--disposable-desktop")
    elif kind=="audit":
        plugin=job.get("plugin")
        if plugin not in PROFILES:raise ValueError("Unsupported audited plugin")
        origin=job.get("origin")
        if origin not in ("local-build","artifact-replay"):raise ValueError("Declare binary origin")
        command+=["--plugin",plugin,"--renderer",str(binary),"--commit-file",str(marker),"--renderer-sha256",expected,"--origin",origin]
        protocol=job.get("preset_protocol","current")
        rack_protocol=job.get("rack_protocol","current")
        profile=audit_profile(plugin,flag(job,"extended"),protocol,rack_protocol)
        if rack_protocol!="current":command+=["--rack-protocol",rack_protocol]
        if protocol!="current":command+=["--preset-protocol",protocol]
        if flag(job,"extended"):
            command.append("--extended")
        if flag(job,"save_test"):
            if not profile["save_check"]:raise ValueError("Preset-save test unavailable")
            command.append("--save-test")
        if job.get("baseline"):
            baseline=path_at(root,job["baseline"])
            if not baseline.is_dir():raise ValueError("Missing baseline directory")
            command+=["--baseline",str(baseline)]
        command+=["--timeout",str(integer(job,"renderer_timeout",240,10,1800))]
    elif kind=="audio-ab":
        old,old_marker,old_sha=binary_at(root,job["old_binary"])
        command+=["render","--old",str(old),"--old-commit",str(old_marker),"--old-sha256",old_sha,"--new",str(binary),"--new-commit",str(marker),"--new-sha256",expected]
        for name,default,lo,hi in (("factory",7,0,1000),("rate",48000,44100,192000),("block",512,32,2048),("seconds",2,1,10)):
            command+=["--"+name,str(integer(job,name,default,lo,hi))]
    elif kind=="compat":
        old,old_marker,old_sha=binary_at(root,job["old_binary"])
        if job["old_binary"]["revision"]==job["binary"]["revision"]:raise ValueError("Compatibility requires distinct source revisions")
        command+=["--new",str(binary),"--new-commit",str(marker),"--new-sha256",expected,
                  "--old",str(old),"--old-commit",str(old_marker),"--old-sha256",old_sha]
        factories=job.get("factories",[3,7,14])
        if not isinstance(factories,list) or not 1<=len(factories)<=64 or any(type(x)is not int or not 0<=x<=1000 for x in factories) or len(set(factories))!=len(factories):
            raise ValueError("Invalid factory list")
        for n in factories:command+=["--factory",str(n)]
    else:
        command+=["--binary",str(binary),"--commit-file",str(marker),"--sha256",expected]
        if kind=="stress":
            for name,default,lo,hi in (("seconds",30,3,1800),("rate",48000,44100,192000),("block",512,32,2048),("instances",2,1,4)):
                command+=["--"+name,str(integer(job,name,default,lo,hi))]
            mode=job.get("editor_mode","cycle");rack=job.get("rack_variant","full")
            if mode not in ("cycle","static","none") or rack not in ("full","without-tune"):raise ValueError("Invalid stress mode")
            command+=["--editor-mode",mode,"--rack-variant",rack,"--build-note",str(job.get("build_note","Not declared"))]
        elif kind=="leak":
            control=path_at(root,job["control"]["path"]);control_hash=job["control"]["sha256"]
            if not HASH.fullmatch(control_hash) or not control.is_file() or sha(control)!=control_hash:raise ValueError("Control binary checksum mismatch")
            command+=["--control",str(control),"--control-sha256",control_hash,"--seconds",str(integer(job,"seconds",8,3,60))]
    command+=["--output",str(out)]
    timeout=integer(job,"timeout",900,5,14400)
    return command,timeout

def job_revision(job):
    record=job.get("source" if job["kind"]=="build-audit" else "binary",{})
    return record.get("revision") if isinstance(record,dict) else None

def selected_jobs(data,only):
    if len(set(only))!=len(only):raise ValueError("Duplicate selected job")
    unknown=set(only)-{j["id"] for j in data["jobs"]}
    if unknown:raise ValueError("Unknown jobs: "+", ".join(sorted(unknown)))
    return [j for j in data["jobs"] if not only or j["id"] in only]

def doctor(profile,only=()):
    data=read_profile(profile);rows=[]
    for job in selected_jobs(data,only):
        row={"id":job["id"],"kind":job["kind"],"status":"ready","revision":job_revision(job)}
        try:prepare(profile.parent,job,profile.parent/".quick4-preview")
        except (OSError,ValueError,KeyError,TypeError) as exc:row.update(status="blocked",reason=str(exc))
        rows.append(row)
    return rows

def atomic_json(path,value):
    fd,tmp=tempfile.mkstemp(prefix=".quick4-",suffix=".json",dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:json.dump(value,f,indent=2);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def diagnose(kind,report,execution):
    if execution["timed_out"]:return "timeout","Test exceeded its workspace time limit"
    if not isinstance(report,dict):return "failed","Native evidence report missing or invalid; inspect stage log"
    if kind=="stress":
        native=report.get("native") or {}
        if native.get("nonfinite_samples",0):return "failed","Nonfinite audio output"
        if native.get("deadline_misses",0):return "failed",f"{native['deadline_misses']} callback budget misses"
        if report.get("memory",{}).get("status")=="growth-candidate":return "failed","Sustained RSS growth candidate"
    if kind=="external-host" and report.get("findings"):return "failed","; ".join(report["findings"])
    if kind=="audio-ab" and report.get("findings"):return "failed","; ".join(report["findings"])
    if execution["exit_code"] or report.get("passed") is not True:return "failed",str(report.get("error","Native test did not pass"))
    return "passed","Native stage passed; visual and DAW review remain separate"

def run_suite(profile,output,only=()):
    profile=profile.resolve();output=output.resolve()
    snapshot=profile.read_bytes()
    data=read_profile(profile);jobs=selected_jobs(data,only)
    if profile.read_bytes()!=snapshot:raise ValueError("Profile changed during load")
    if not jobs:raise ValueError("No jobs selected")
    output.mkdir(parents=True,exist_ok=False)
    # Freeze the profile for replay: retain the original location for relative paths.
    (output/"workspace-profile.json").write_bytes(snapshot)
    summary={"schema":1,"profile":str(profile),"profile_sha256":sha(output/"workspace-profile.json"),"passed":False,
             "state":"running","visual_review":"required","host_validation":"not performed","jobs":[]}
    manifest=output/"workspace-result.json"
    atomic_json(manifest,summary)
    for job in jobs:
        folder=output/job["id"];row={"id":job["id"],"kind":job["kind"],"status":"running","evidence":job["id"]+("/native" if job["kind"]=="build-audit" else ""),"revision":job_revision(job)}
        summary["jobs"].append(row);atomic_json(manifest,summary)
        start=time.monotonic()
        try:
            command,timeout=prepare(profile.parent,job,folder)
        except (OSError,ValueError,KeyError,TypeError) as exc:
            row.update(status="blocked",reason=str(exc))
        else:
            try:
                execution=run_monitored(command,output/(job["id"]+".log"),output/(job["id"]+"-monitor.json"),timeout=timeout,cwd=Path(__file__).resolve().parents[1])
                report_path=folder/KINDS[job["kind"]]
                report=json.loads(report_path.read_text(encoding="utf-8")) if report_path.is_file() else None
                status,reason=diagnose(job["kind"],report,execution)
                row.update(status=status,reason=reason,exit_code=execution["exit_code"],report=str(report_path.relative_to(output)) if report_path.is_file() else None)
            except (OSError,ValueError,KeyError,TypeError,RuntimeError) as exc:row.update(status="failed",reason=str(exc))
        row["elapsed_s"]=round(time.monotonic()-start,2)
        print(f"{row['status'].upper()} {row['id']}: {row['reason']}",flush=True)
        atomic_json(manifest,summary)
    summary["state"]="finished";summary["passed"]=all(r["status"]=="passed" for r in summary["jobs"])
    atomic_json(manifest,summary)
    return summary

def pin_audit(plugin,binary,marker,origin,*,extended=False,save_test=False,baseline=None,expected=None,job_id=None,preset_protocol="current",rack_protocol="current"):
    binary,marker=binary.resolve(),marker.resolve()
    if plugin not in PROFILES or origin not in ("local-build","artifact-replay"):raise ValueError("Unknown native audit profile")
    revision=marker.read_text(encoding="utf-8-sig").strip()
    if not REV.fullmatch(revision):raise ValueError("Invalid source revision marker")
    actual=sha(binary)
    if expected and actual!=expected.lower():raise ValueError("Provided renderer hash differs from local binary")
    job={"id":job_id or plugin+"-ui","kind":"audit","plugin":plugin,"origin":origin,
         "binary":{"path":str(binary),"marker":str(marker),"sha256":actual,"revision":revision},
         "extended":extended,"save_test":save_test,"preset_protocol":preset_protocol,"rack_protocol":rack_protocol}
    if not valid_id(job["id"]):raise ValueError("Invalid job ID")
    if baseline:job["baseline"]=str(baseline.resolve())
    prepare(binary.parent,job,binary.parent/".quick4-preview")
    return job

def save_profile(job,output,base=None):
    output=output.resolve()
    jobs=[]
    if base:
        base=base.resolve()
        existing=read_profile(base)
        if base.parent!=output.parent:raise ValueError("Save an extended profile beside its original profile")
        jobs=existing["jobs"]
    if job["id"] in {j["id"] for j in jobs}:raise ValueError("Job ID already exists; choose a new name")
    if len(jobs)>=64:raise ValueError("Workspace already has 64 jobs")
    with output.open("x",encoding="utf-8") as file:json.dump({"schema":1,"jobs":[*jobs,job]},file,indent=2)
    return output

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest="action",required=True)
    for name in ("doctor","run"):
        a=sub.add_parser(name);a.add_argument("--profile",type=Path,required=True);a.add_argument("--only",action="append",default=[])
        if name=="run":a.add_argument("--output",type=Path,required=True)
    pin=sub.add_parser("pin-audit",help="Create a local audit profile using the actual executable checksum")
    pin.add_argument("--plugin",choices=sorted(PROFILES),required=True);pin.add_argument("--renderer",type=Path,required=True)
    pin.add_argument("--commit-file",type=Path,required=True);pin.add_argument("--origin",choices=["local-build","artifact-replay"],required=True)
    pin.add_argument("--output",type=Path,required=True);pin.add_argument("--append-from",type=Path);pin.add_argument("--id")
    pin.add_argument("--expected-sha256");pin.add_argument("--extended",action="store_true");pin.add_argument("--save-test",action="store_true");pin.add_argument("--baseline",type=Path)
    pin.add_argument("--rack-protocol",choices=RACK_PROTOCOLS,default="current")
    pin.add_argument("--preset-protocol",choices=PRESET_PROTOCOLS,default="current")
    a=p.parse_args(argv)
    try:
        if a.action=="pin-audit":
            job=pin_audit(a.plugin,a.renderer,a.commit_file,a.origin,extended=a.extended,save_test=a.save_test,baseline=a.baseline,expected=a.expected_sha256,job_id=a.id,preset_protocol=a.preset_protocol,rack_protocol=a.rack_protocol)
            print(save_profile(job,a.output,a.append_from));return 0
        if a.action=="doctor":
            result=doctor(a.profile.resolve(),a.only);print(json.dumps(result,indent=2));return 0 if all(r["status"]=="ready" for r in result) else 1
        return 0 if run_suite(a.profile,a.output,a.only)["passed"] else 1
    except (OSError,ValueError,KeyError,TypeError) as exc:print(str(exc),file=sys.stderr);return 1
if __name__=="__main__":raise SystemExit(main())
