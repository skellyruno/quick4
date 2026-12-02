"""Apply a trusted, bounded UI patch in detached worktrees; recapture and gate it.
Never updates the source checkout, a named branch, or a production plugin.
The driver is trusted local executable code, not a security sandbox.
"""
import argparse, hashlib, json, os, re, subprocess, sys
from pathlib import Path, PurePosixPath
from tools.repair_gate import evaluate
from tools.native_capture import png_info
from tools.process_monitor import run_monitored

def git(repo,*args):
    return subprocess.check_output(["git","-C",str(repo),*args],text=True,encoding="utf-8").strip()

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def allowed_paths(paths):
    if not isinstance(paths,list) or not 1<=len(paths)<=12 or len(set(paths))!=len(paths):
        raise ValueError("Require a bounded, unique source path allowlist")
    for name in paths:
        p=PurePosixPath(name)
        if p.is_absolute() or p.as_posix()!=name or len(p.parts)<2 or ".." in p.parts or "\\" in name or any(part.startswith(".") for part in p.parts):
            raise ValueError("Unsafe source path")
        if p.parts[0] not in ("Source","src","include") or p.suffix not in (".cpp",".cc",".cxx",".h",".hpp"):
            raise ValueError("Only explicitly permitted native source files may change")
    return set(paths)

def validate_patch(repo,patch,plan):
    paths=allowed_paths(plan["allowed_paths"])
    if patch.stat().st_size>256*1024 or digest(patch)!=plan["patch_sha256"]:
        raise ValueError("Patch is oversized or checksum does not match")
    for name in paths:
        path=repo/name
        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(repo.resolve()):
            raise ValueError("Allowed source file is absent, linked or outside checkout")
        if not git(repo,"ls-files","--error-unmatch","--",name):
            raise ValueError("Only existing tracked files may change")
    git(repo,"apply","--check","--index",str(patch))
    git(repo,"apply","--index",str(patch))
    changed=set(git(repo,"diff","--cached","--name-only","--no-renames").splitlines())
    if changed!=paths:raise ValueError("Patch changed files outside its exact allowlist or omitted declared files")
    for line in git(repo,"diff","--cached","--raw","--no-renames").splitlines():
        if not re.fullmatch(r":100(644|755) 100\1 [0-9a-f]+ [0-9a-f]+ M\t.+",line):
            raise ValueError("Additions, deletions, mode changes and renames are forbidden")
    lines=0
    for line in git(repo,"diff","--cached","--numstat").splitlines():
        a,b,_=line.split("\t",2)
        if not (a.isdigit() and b.isdigit()):raise ValueError("Binary patches are forbidden")
        lines+=int(a)+int(b)
    if not 0<lines<=int(plan.get("max_changed_lines",160))<=500:raise ValueError("Patch exceeds change budget")
    return sorted(changed),lines

def check_capture(source,folder,revision,plan):
    if git(source,"rev-parse","HEAD")!=revision or git(source,"status","--porcelain"):
        raise ValueError("Capture driver modified its source checkout")
    report=json.loads((folder/"quality-native.json").read_text(encoding="utf-8"))
    if report.get("source_commit")!=revision:raise ValueError("Capture source revision mismatch")
    for scene in plan["scenes"]:
        name=scene["file"]
        if Path(name).name!=name or "\\" in name or not name.endswith(".png") or (folder/name).is_symlink():
            raise ValueError("Unsafe scene")
        png_info(folder/name)
    return report

def native_regressions(before,after):
    # Preserve independently passing native tests as well as declared visual geometry.
    return sorted(k for k,v in before.items() if isinstance(v,dict) and v.get("passed") is True
                  and not k.startswith(("layout","semantic"))
                  and not (isinstance(after.get(k),dict) and after[k].get("passed") is True))

def execute(repo,patch,plan,driver,output,timeout):
    repo,patch,driver,output=map(lambda p:p.resolve(),(repo,patch,driver,output))
    if output.is_relative_to(repo) or repo.is_relative_to(output):raise ValueError("Evidence must be outside source checkout")
    if not driver.is_file() or not os.access(driver,os.X_OK):raise ValueError("Use a trusted executable capture driver")
    original=git(repo,"rev-parse","HEAD")
    if git(repo,"status","--porcelain"):raise ValueError("Source must be clean")
    revision=plan["baseline_commit"]
    if not re.fullmatch("[0-9a-f]{40}",revision) or git(repo,"rev-parse",revision)!=revision:
        raise ValueError("Baseline must be an exact local commit")
    if not plan.get("require_contract"):raise ValueError("Autonomous repair requires strict visual assertion coverage")
    allowed_paths(plan["allowed_paths"])
    output.mkdir(parents=True,exist_ok=False)
    result={"passed":False,"original_head":original,"baseline_commit":revision,"patch_sha256":digest(patch),"release_approval":False,"visual_review":"required"}
    try:
        worktrees=[]
        for name in ("baseline","candidate"):
            work=output/(name+"-source")
            git(repo,"worktree","add","--detach",str(work),revision)
            worktrees.append(work)
        old,new=worktrees
        files,lines=validate_patch(new,patch,plan)
        git(new,"-c","user.name=Quick4 Local QA","-c","user.email=quick4@local.invalid","-c","core.hooksPath="+os.devnull,"commit","--no-gpg-sign","-m","Quick4 isolated repair candidate")
        candidate=git(new,"rev-parse","HEAD")
        result.update({"candidate_commit":candidate,"changed_files":files,"changed_lines":lines})
        checks=[]
        for source,name,rev in [(old,"baseline",revision),(new,"candidate",candidate)]:
            folder=output/name;folder.mkdir()
            run=run_monitored([driver,"--source",source,"--output",folder,"--commit",rev],output/(name+".log"),output/(name+"-monitor.json"),timeout=timeout,cwd=output)
            if run["exit_code"] or run["timed_out"]:raise RuntimeError(name+" native capture failed")
            checks.append(check_capture(source,folder,rev,plan))
        gate_plan={**plan,"candidate_commit":candidate}
        gate=evaluate(output/"baseline",output/"candidate",gate_plan)
        regressions=native_regressions(*checks)
        if git(repo,"rev-parse","HEAD")!=original or git(repo,"status","--porcelain"):raise RuntimeError("Original checkout changed during repair")
        result.update({"gate":gate,"native_test_regressions":regressions,"passed":gate["passed"] and not regressions})
    except (OSError,ValueError,KeyError,TypeError,RuntimeError,subprocess.CalledProcessError) as e:result["error"]=str(e)
    finally:
        # Keep detached candidate worktrees and failure evidence; never push or merge.
        with (output/"repair-result.json").open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
    return result

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("repo","patch","plan","driver","output"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--timeout",type=float,default=240)
    a=p.parse_args(argv)
    try:
        result=execute(a.repo,a.patch,json.loads(a.plan.read_text()),a.driver,a.output,a.timeout)
        print(json.dumps(result,indent=2));return 0 if result["passed"] else 1
    except (OSError,ValueError,KeyError,subprocess.CalledProcessError) as e:print(str(e),file=sys.stderr);return 1
if __name__=="__main__":raise SystemExit(main())
