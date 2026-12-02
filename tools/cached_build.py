"""Build an exact pinned local source in an already configured offline CMake cache."""
import argparse, hashlib, json, os, re, shutil, subprocess, sys
from pathlib import Path
from types import SimpleNamespace
from tools.native_capture import juce_version
from tools.project_audit import PROFILES, audit, audit_profile, sha
from tools.process_monitor import run_monitored

def tree_sha(root):
    if not root.is_dir():raise ValueError("Missing source tree: "+str(root))
    h=hashlib.sha256()
    files=[]
    for parent,dirs,names in os.walk(root,followlinks=False):
        p=Path(parent)
        dirs[:]=sorted(d for d in dirs if d!=".git")
        if any((p/d).is_symlink() for d in dirs):raise ValueError("Linked directories are not supported in pinned trees")
        for name in names:
            if name==".git":continue
            f=p/name
            if f.is_symlink() or not f.is_file():raise ValueError("Linked or nonregular source file")
            files.append(f)
    if not files:raise ValueError("Empty source tree")
    for f in sorted(files,key=lambda x:x.relative_to(root).as_posix()):
        name=f.relative_to(root).as_posix().encode("utf-8")
        h.update(len(name).to_bytes(8,"big"));h.update(name);h.update(bytes.fromhex(sha(f)))
    return h.hexdigest()

def resolve(root,value):
    if not isinstance(value,str) or not value.strip():raise ValueError("Missing local path")
    return (root/Path(value).expanduser()).resolve()

def pin(root,row):
    path=resolve(root,row["path"]);expected=row["tree_sha256"]
    if not isinstance(expected,str) or not re.fullmatch("[0-9a-f]{64}",expected) or tree_sha(path)!=expected:
        raise ValueError("Pinned tree checksum changed: "+str(path))
    return path

def cache_values(path):
    rows={}
    for line in path.read_text(encoding="utf-8",errors="replace").splitlines():
        if line.startswith(("//","#")) or "=" not in line:continue
        k,v=line.split("=",1)
        if ":" in k:rows[k.split(":",1)[0]]=v
    return rows

def validate(root,job):
    plugin=job["plugin"]
    if plugin not in PROFILES:raise ValueError("Cache build/audit requires a registered native renderer profile")
    source=pin(root,job["source"]);juce=pin(root,job["juce"])
    build=resolve(root,job["build"])
    if source==build or source in build.parents or build in source.parents:raise ValueError("Source and build directories must be separate")
    revision=job["source"]["revision"]
    if not re.fullmatch("[0-9a-f]{40}",revision):raise ValueError("Exact source revision required")
    marker=resolve(root,job["source"]["marker"])
    if marker.read_text(encoding="utf-8-sig").strip()!=revision:raise ValueError("Source marker mismatch")
    if (source/".git").exists():
        def git(*args):return subprocess.check_output(["git","-C",str(source),*args],text=True).strip()
        if git("rev-parse","HEAD")!=revision or git("status","--porcelain"):raise ValueError("Expected clean source checkout at pinned revision")
    if juce_version(juce)!=job["juce"]["version"]:raise ValueError("Pinned JUCE version mismatch")
    cache=build/"CMakeCache.txt";values=cache_values(cache)
    if Path(values.get("CMAKE_HOME_DIRECTORY","")).resolve()!=source:raise ValueError("CMake cache points to different source")
    if values.get("FETCHCONTENT_FULLY_DISCONNECTED","").upper() not in ("ON","TRUE","1"):raise ValueError("Cache must be explicitly configured offline")
    if values.get(PROFILES[plugin]["option"],"").upper() not in ("ON","TRUE","1"):raise ValueError("Native renderer target is not enabled")
    juce_dirs=[values[k] for k in ("JUCE_PATH","FETCHCONTENT_SOURCE_DIR_JUCE") if values.get(k)]
    if not juce_dirs or any(Path(d).resolve()!=juce for d in juce_dirs):raise ValueError("CMake cache uses different JUCE source")
    extra=job.get("dependencies",[])
    if not isinstance(extra,list) or len(extra)>20:raise ValueError("Invalid dependency pins")
    dependencies={pin(root,row) for row in extra}
    for k,v in values.items():
        if v and (k.startswith("FETCHCONTENT_SOURCE_DIR_") or k=="SKELLCORE_PATH"):
            p=Path(v).resolve()
            if p!=juce and p!=source and source not in p.parents and p not in dependencies:raise ValueError("Unpinned CMake dependency override: "+k)
    renderer=resolve(build,job["renderer"])
    expected=PROFILES[plugin]["target"]+(".exe" if os.name=="nt" else "")
    if renderer.name!=expected or build not in renderer.parents:raise ValueError("Expected registered renderer inside its cache")
    jobs=job.get("parallel",2)
    if type(jobs)is not int or not 1<=jobs<=16:raise ValueError("Invalid parallel job count")
    for flag in ("save_test","extended"):
        if type(job.get(flag,False))is not bool:raise ValueError("Expected boolean "+flag)
    profile=audit_profile(plugin,job.get("extended",False),job.get("preset_protocol","current"),job.get("rack_protocol","current"))
    if job.get("save_test") and not profile["save_check"]:raise ValueError("Save test unavailable")
    if not shutil.which("cmake"):raise ValueError("CMake unavailable")
    return source,build,juce,marker,renderer,values

def execute(root,job,out):
    source,build,juce,marker,renderer,values=validate(root,job)
    if out==source or source in out.parents or out==build or build in out.parents:raise ValueError("Evidence must be outside source and build")
    out.mkdir(parents=True,exist_ok=False)
    result={"passed":False,"plugin":job["plugin"],"source_commit":job["source"]["revision"],"source_tree_sha256":job["source"]["tree_sha256"],"juce_tree_sha256":job["juce"]["tree_sha256"],
            "cache":str(build),"source_attestation":"Pinned tree and caller marker; Git HEAD checked if available","visual_review":"required","host_validation":"not performed"}
    try:
        # Never silently reconfigure flags, replace dependencies, or delete the cache.
        command=["cmake","--build",str(build),"--config","Release","--target",PROFILES[job["plugin"]]["target"],"--parallel",str(job.get("parallel",2))]
        result["command"]=command
        result["cache_sha256_before"]=sha(build/"CMakeCache.txt")
        run=run_monitored(command,out/"build.log",out/"build-monitor.json",timeout=job.get("build_timeout",600),cwd=build)
        result["build_exit_code"]=run["exit_code"];result["build_timed_out"]=run["timed_out"]
        if run["timed_out"] or run["exit_code"]:raise RuntimeError("Cached native build failed; inspect build.log")
        _,_,_,_,renderer,after=validate(root,job)
        result["compiler_flags"]={k:v for k,v in after.items() if k in ("CMAKE_BUILD_TYPE","CMAKE_CXX_FLAGS_RELEASE","CMAKE_C_FLAGS_RELEASE","CMAKE_CXX_COMPILER")}
        result["cache_sha256_after"]=sha(build/"CMakeCache.txt")
        if not renderer.is_file():raise RuntimeError("Native build did not produce expected renderer")
        result["renderer_sha256"]=sha(renderer)
        baseline=resolve(root,job["baseline"]) if job.get("baseline") else None
        code=audit(SimpleNamespace(plugin=job["plugin"],renderer=renderer,output=out/"native",commit_file=marker,renderer_sha256=result["renderer_sha256"],origin="local-build",extended=job.get("extended",False),preset_protocol=job.get("preset_protocol","current"),rack_protocol=job.get("rack_protocol","current"),save_test=job.get("save_test",False),timeout=job.get("renderer_timeout",240),baseline=baseline))
        result["audit_exit_code"]=code
        if code:raise RuntimeError("Native audit failed; inspect native evidence")
        validate(root,job)
        result["passed"]=True
    except (OSError,ValueError,KeyError,TypeError,RuntimeError,subprocess.CalledProcessError) as exc:result["error"]=str(exc)
    with (out/"build-review.json").open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
    print(json.dumps(result,indent=2));return result

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest="action",required=True)
    h=sub.add_parser("tree-hash");h.add_argument("path",type=Path)
    a=sub.add_parser("run");a.add_argument("--root",type=Path,required=True);a.add_argument("--job-json",required=True);a.add_argument("--output",type=Path,required=True)
    a=p.parse_args(argv)
    try:
        if a.action=="tree-hash":print(tree_sha(a.path.resolve()));return 0
        return 0 if execute(a.root.resolve(),json.loads(a.job_json),a.output.resolve())["passed"] else 1
    except (OSError,ValueError,KeyError,TypeError,subprocess.CalledProcessError) as exc:print(str(exc),file=sys.stderr);return 1
if __name__=="__main__":raise SystemExit(main())
