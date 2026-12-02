"""Pinned offline Windows VST3 build and non-installing package management."""
import argparse,json,os,re,sys,tempfile,zipfile
from pathlib import Path
from tools.cached_build import validate,resolve,pin
from tools.project_audit import sha
from tools.process_monitor import run_monitored
from tools.vst3_intake import inspect,pe_x64

def files_in(root):
    if not root.is_dir() or root.is_symlink():raise ValueError("Expected real bundle/notice directory")
    files=[]
    for parent,dirs,names in os.walk(root,followlinks=False):
        p=Path(parent)
        if any((p/d).is_symlink() for d in dirs):raise ValueError("Linked package directory")
        for name in names:
            f=p/name
            if f.is_symlink() or not f.is_file():raise ValueError("Linked or nonregular package member")
            files.append(f)
    if not files or len(files)>4000 or sum(p.stat().st_size for p in files)>1024**3:raise ValueError("Empty or oversized package tree")
    return sorted(files)

def package(bundle,notices,revision,output,origin,expected_module_hash=None):
    if origin not in ("local-offline-build","historical-repackage"):raise ValueError("Invalid package origin")
    if not re.fullmatch("[a-f0-9]{40}",revision):raise ValueError("Exact source revision required")
    if bundle.suffix!=".vst3" or output.exists() or output.is_relative_to(bundle) or output.is_relative_to(notices):raise ValueError("Use a new package outside bundle and notices")
    module=bundle/"Contents/x86_64-win"/bundle.name
    metadata=bundle/"Contents/Resources/moduleinfo.json"
    if module.stat().st_size>256*1024**2 or metadata.stat().st_size>1024**2:raise ValueError("Oversized module or metadata")
    pe_x64(module.read_bytes());digest=sha(module)
    if expected_module_hash and digest!=expected_module_hash.lower():raise ValueError("Module checksum mismatch")
    info=json.loads(metadata.read_text(encoding="utf-8-sig"))
    product,version=info["Name"],info["Version"]
    if any(not isinstance(x,str) or not x.strip() or "\n" in x or "\r" in x for x in (product,version)):raise ValueError("Invalid product/version")
    # Require explicit complete notice tree. Never silently strip notices.
    inputs=[(p,bundle.name+"/"+p.relative_to(bundle).as_posix()) for p in files_in(bundle)]
    inputs += [(p,"licenses/"+p.relative_to(notices).as_posix()) for p in files_in(notices)]
    hashes={n:sha(p) for p,n in inputs}
    header=f"Product: {product}\nVersion: {version}\nSource Commit: {revision}\nBinary SHA256: {digest}\nBundle: {bundle.name}\nOrigin: {origin}\nPREVIEW ONLY; no DAW validation or release approval\n"
    output.parent.mkdir(parents=True,exist_ok=True)
    fd,temp=tempfile.mkstemp(prefix=".quick4-vst3-",suffix=".zip",dir=output.parent);os.close(fd)
    tmp=Path(temp)
    try:
        with zipfile.ZipFile(tmp,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            for p,n in inputs:z.write(p,n)
            z.writestr(bundle.stem+"-BUILD-INFO.txt",header)
        result=inspect(tmp,revision)
        with zipfile.ZipFile(tmp) as z:
            import hashlib
            for p,n in inputs:
                if hashlib.sha256(z.read(n)).hexdigest()!=hashes[n] or sha(p)!=hashes[n]:raise ValueError("Package member changed during build: "+n)
        os.link(tmp,output)
    finally:tmp.unlink(missing_ok=True)
    return {**result,"origin":origin,"package":str(output),"members":hashes,"notice_files":sum(n.startswith("licenses/") for n in hashes),"fresh_compilation":origin=="local-offline-build"}

def run(profile,out):
    if sys.platform!="win32":raise ValueError("Native Windows VST3 compilation requires a Windows build machine")
    root=profile.resolve().parent;job=json.loads(profile.read_text(encoding="utf-8-sig"))
    source,build,juce,marker,renderer,values=validate(root,job)
    target=job["vst3_target"]
    if not re.fullmatch("[A-Za-z][A-Za-z0-9_]*_VST3",target):raise ValueError("Expected explicit JUCE VST3 CMake target")
    cmake=(source/"CMakeLists.txt").read_text(encoding="utf-8")
    if not re.search(r"\bjuce_add_plugin\s*\(\s*"+re.escape(target[:-5])+r"\b",cmake):raise ValueError("VST3 target not declared by pinned source")
    bundle=resolve(build,job["bundle"])
    if build not in bundle.parents or bundle.suffix!=".vst3":raise ValueError("Bundle must be inside pinned build cache")
    notices=pin(root,job["notices"])
    if any(p==out or p in out.parents for p in (source,build,notices)):raise ValueError("Use separate evidence folder")
    timeout=job.get("build_timeout",1200)
    if type(timeout)is not int or not 30<=timeout<=14400:raise ValueError("Invalid build timeout")
    out.mkdir(parents=True,exist_ok=False)
    result={"passed":False,"source_commit":job["source"]["revision"],"host_validation":"not performed","release_approval":False}
    try:
        cmd=["cmake","--build",str(build),"--config","Release","--target",target,"--parallel",str(job.get("parallel",2))]
        result["command"]=cmd
        execution=run_monitored(cmd,out/"build.log",out/"build-monitor.json",timeout=timeout,cwd=build)
        result["build_exit_code"]=execution["exit_code"]
        if execution["exit_code"] or execution["timed_out"]:raise RuntimeError("Windows VST3 build failed")
        _,_,_,_,_,after=validate(root,job);pin(root,job["notices"])
        result["compiler_flags"]={k:v for k,v in after.items() if k in ("CMAKE_BUILD_TYPE","CMAKE_CXX_FLAGS_RELEASE","CMAKE_C_FLAGS_RELEASE","CMAKE_CXX_COMPILER")}
        result["package"]=package(bundle,notices,result["source_commit"],out/(bundle.stem+"-Windows-x64.zip"),"local-offline-build")
        result["passed"]=True
    except (OSError,ValueError,KeyError,RuntimeError) as e:result["error"]=str(e)
    with (out/"windows-build-review.json").open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
    return result

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest="mode",required=True)
    a=s.add_parser("build");a.add_argument("--profile",type=Path,required=True);a.add_argument("--output",type=Path,required=True)
    b=s.add_parser("package-existing")
    for k in ("bundle","notices","output","report"):b.add_argument("--"+k,type=Path,required=True)
    b.add_argument("--commit",required=True);b.add_argument("--module-sha256",required=True)
    a=p.parse_args(argv)
    try:
        if a.mode=="build":r=run(a.profile,a.output.resolve())
        else:
            if a.report.exists():raise FileExistsError("Report already exists")
            r=package(a.bundle.resolve(),a.notices.resolve(),a.commit,a.output.resolve(),"historical-repackage",a.module_sha256)
            with a.report.open("x",encoding="utf-8") as f:json.dump(r,f,indent=2)
        print(json.dumps(r,indent=2));return 0 if r["passed"] else 1
    except (OSError,ValueError,KeyError,TypeError,RuntimeError,zipfile.BadZipFile) as e:print(str(e),file=sys.stderr);return 1
if __name__=="__main__":raise SystemExit(main())
