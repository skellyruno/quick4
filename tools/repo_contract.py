"""Repository-local Quick4 contract and offline preflight.

Contracts are deliberately declarative. A renderer declaration is not a passing test.
No network, CMake configuration, or production file edits are performed by doctor.
"""
import argparse,hashlib,json,re,shutil,subprocess,sys
from pathlib import Path
from tools.project_audit import PROFILES,sha,audit_profile
from tools.quick4_projects import PROJECTS
from tools.native_capture import juce_version
from tools.cached_build import cache_values

SCHEMA=1
REV=re.compile(r"[a-f0-9]{40}")
VALID_MODES={"native-audit","legacy-router","custom-renderer","adapter-needed","source-needed"}
def git(repo,*args):
    return subprocess.check_output(["git","-C",str(repo),*args],text=True,stderr=subprocess.DEVNULL).strip()
def own_revision():
    root=Path(__file__).resolve().parents[1]
    if (root/".git").exists():
        if git(root,"status","--porcelain"):raise ValueError("Quick4 checkout is dirty; use the exact pinned revision")
        return git(root,"rev-parse","HEAD")
    for marker in (root/"QUICK4_COMMIT",root.parent/"QUICK4_COMMIT"):
        if marker.is_file():
            value=marker.read_text(encoding="utf-8-sig").strip()
            if REV.fullmatch(value):return value
    return None
def read_contract(project):
    path=project/".quick4/project.json"
    if path.is_symlink() or path.stat().st_size>65536:raise ValueError("Unsafe project contract")
    c=json.loads(path.read_text(encoding="utf-8"))
    if c.get("schema")!=SCHEMA or not re.fullmatch(r"skellyruno/[A-Za-z0-9_.-]+",c.get("repository","")) or not REV.fullmatch(c.get("quick4_commit","")):
        raise ValueError("Invalid project contract identity")
    if c.get("mode") not in VALID_MODES:raise ValueError("Unknown adapter mode")
    if c.get("mode") in ("native-audit","legacy-router"):
        registry=PROFILES if c["mode"]=="native-audit" else PROJECTS
        entry=registry.get(c.get("profile"))
        if not entry or any(c.get(k)!=entry[k] for k in ("target","option")):raise ValueError("Contract renderer differs from central registry")
    for k in ("target","option"):
        if c.get(k) is not None and not re.fullmatch(r"[A-Za-z0-9_]+",c[k]):raise ValueError("Invalid CMake "+k)
    if c["mode"]=="native-audit":
        if type(c.get("extended",False)) is not bool or type(c.get("save_test",False)) is not bool:raise ValueError("Invalid audit switches")
        profile=audit_profile(c["profile"],c.get("extended",False),c.get("preset_protocol","current"),c.get("rack_protocol","current"))
        if c.get("save_test",False) and not profile["save_check"]:raise ValueError("Selected renderer protocol does not support preset-save test")
    if c.get("inspected_cmake_blob") is not None and not REV.fullmatch(c["inspected_cmake_blob"]):raise ValueError("Invalid inspected CMake blob")
    return c
def tag_from_cmake(text):
    found=set(re.findall(r"\bFetchContent_Declare\s*\(\s*JUCE\b[^)]*?\bGIT_TAG\s+[\"']?([^\s\"')]+)",text,re.I|re.S))
    if len(found)==1:
        tag=next(iter(found))
        if tag=="${JUCE_VERSION}":
            m=re.search(r"\bset\s*\(\s*JUCE_VERSION\s+([0-9]+\.[0-9]+\.[0-9]+)",text,re.I)
            return m.group(1) if m else tag
        return tag
    return None
def doctor(project,juce=None,build=None,revision=None):
    project=project.resolve();c=read_contract(project)
    checks=[];findings=[]
    def check(name,passed,detail):
        checks.append({"check":name,"passed":bool(passed),"detail":detail})
        if not passed:findings.append(detail)
    actual=revision if revision is not None else own_revision()
    check("quick4-revision",actual==c["quick4_commit"],"Expected Quick4 "+c["quick4_commit"]+"; found "+str(actual))
    if c["mode"]=="source-needed":
        check("source",False,"No root native CMake source at the inspected default revision; locate active implementation branch")
    else:
        cmake=project/"CMakeLists.txt"
        check("source",cmake.is_file(),"Root CMake source "+("found" if cmake.is_file() else "missing"))
        if cmake.is_file():
            raw=cmake.read_bytes()
            if c.get("inspected_cmake_blob"):
                actual_blob=hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
                check("cmake-identity",actual_blob==c["inspected_cmake_blob"],"Inspected CMake graph identity; update contract only after reviewing graph changes")
            text=raw.decode("utf-8",errors="replace")
            for k in ("target","option"):
                if c.get(k):check(k,re.search(r"\b"+re.escape(c[k])+r"\b",text) is not None,"Declared "+k+": "+c[k])
            expected=c.get("juce_tag");found=tag_from_cmake(text)
            check("juce-declaration",bool(expected and found==expected),"Inspected JUCE tag "+str(found)+"; contract "+str(expected))
        if c["mode"] in ("adapter-needed","custom-renderer"):check("adapter",False,"Native renderer protocol needs implementation or verification")
    if juce:
        # Security-suffixed tags and commit pins cannot be verified by a version string.
        expected=c.get("juce_tag")
        try:
            version=juce_version(juce.resolve())
            literal=bool(expected and re.fullmatch(r"\d+\.\d+\.\d+",expected))
            check("juce-version",literal and version==expected,"Local JUCE version "+version+"; exact tag "+str(expected)+" (suffixed/commit pins need separately verified source archive)")
        except (OSError,ValueError) as e:check("juce-version",False,str(e))
    else:check("juce-version",False,"Supply the verified local JUCE source path")
    if build:
        try:
            values=cache_values(build.resolve()/"CMakeCache.txt")
            check("cache-source",Path(values.get("CMAKE_HOME_DIRECTORY","")).resolve()==project,"Cache source identity")
            check("offline",values.get("FETCHCONTENT_FULLY_DISCONNECTED","").upper() in ("ON","TRUE","1"),"FetchContent explicitly disconnected")
            if c.get("option"):check("renderer-enabled",values.get(c["option"],"").upper() in ("ON","TRUE","1"),"Native renderer target enabled")
            if juce:
                paths=[values[k] for k in ("JUCE_PATH","FETCHCONTENT_SOURCE_DIR_JUCE") if values.get(k)]
                check("cache-juce",bool(paths) and all(Path(p).resolve()==juce.resolve() for p in paths),"Cache JUCE path matches supplied tree")
        except (OSError,ValueError) as e:check("cache",False,str(e))
    else:check("cache",False,"Supply existing offline CMake cache; doctor does not configure or download")
    for tool in ("cmake",):check("tool-"+tool,shutil.which(tool) is not None,tool+" available")
    return {"repository":c["repository"],"mode":c["mode"],"profile":c.get("profile"),"audit_options":{k:c[k] for k in ("preset_protocol","rack_protocol","extended","save_test") if k in c},"ready":not findings,"checks":checks,"findings":findings,
            "native_verified":False,"host_validation":"not performed","scope":"Static preflight only; local archive checksums, transitive dependency pins, real build, capture and inspection remain required."}
def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--project",type=Path,required=True);p.add_argument("--juce",type=Path);p.add_argument("--build",type=Path);p.add_argument("--output",type=Path);a=p.parse_args(argv)
    try:
        result=doctor(a.project,a.juce,a.build)
        if a.output:
            with a.output.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
        print(json.dumps(result,indent=2));return 0 if result["ready"] else 1
    except (OSError,ValueError,KeyError,TypeError,subprocess.CalledProcessError) as e:print(str(e),file=sys.stderr);return 1
if __name__=="__main__":raise SystemExit(main())
