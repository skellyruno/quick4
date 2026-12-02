"""Read-only local project/cache inventory. No downloads, execution or automatic pin changes."""
import argparse,json,re,sys
from pathlib import Path
from tools.quick4_projects import PROJECTS
from tools.cached_build import cache_values
from tools.native_capture import juce_version,project_pin

def discover(roots,caches,juce_roots):
    sources={};cache_rows=[];juces=[]
    for p in juce_roots:
        p=p.resolve()
        try:juces.append({"path":str(p),"version":juce_version(p)})
        except (OSError,ValueError) as e:juces.append({"path":str(p),"error":str(e)})
    for p in caches:
        p=p.resolve()
        try:
            v=cache_values(p/"CMakeCache.txt")
            cache_rows.append({"path":str(p),"source":str(Path(v["CMAKE_HOME_DIRECTORY"]).resolve()),"offline":v.get("FETCHCONTENT_FULLY_DISCONNECTED","").upper() in ("ON","TRUE","1"),"juce":v.get("JUCE_PATH") or v.get("FETCHCONTENT_SOURCE_DIR_JUCE"),"build_type":v.get("CMAKE_BUILD_TYPE"),"release_flags":v.get("CMAKE_CXX_FLAGS_RELEASE")})
        except (OSError,KeyError,ValueError) as e:cache_rows.append({"path":str(p),"error":str(e)})
    for root in roots:
        root=root.resolve()
        # Explicit roots and immediate children only. No system-wide scan.
        if not root.is_dir():raise ValueError("Missing search root: "+str(root))
        for p in [root,*sorted(root.iterdir())]:
            if p.is_symlink() or not p.is_dir() or not (p/"CMakeLists.txt").is_file():continue
            p=p.resolve()
            if str(p) in sources:continue
            content=(p/"CMakeLists.txt").read_text(encoding="utf-8",errors="replace")
            if not re.search(r"\bjuce_add_plugin\s*\(",content,re.I):continue
            targets=[key for key,entry in PROJECTS.items() if re.search(r"\b"+re.escape(entry["target"])+r"\b",content) and re.search(r"\b"+re.escape(entry["option"])+r"\b",content)]
            # Literal tags with suffixes are not interchangeable with semantic versions.
            declarations=re.findall(r"\bFetchContent_Declare\s*\(\s*JUCE\b([^)]*)\)",content,re.I|re.S)
            tags={t for declaration in declarations for t in re.findall(r"\bGIT_TAG\s+[\"\']?([^\s\"\')]+)",declaration)}
            pin=project_pin(p)
            if len(tags)==1 and not re.fullmatch(r"(?:refs/tags/|v)?\d+\.\d+\.\d+",next(iter(tags))):pin=None
            if not pin and not tags:
                pins=set(re.findall(r"\b(?:JUCE_VERSION|SKELL_JUCE_VERSION|JUCE_TAG)\s+[\"']?(?:v)?(\d+\.\d+\.\d+)\b",content,re.I))
                if len(pins)==1:pin=next(iter(pins))
            associated=[v for v in cache_rows if v.get("source")==str(p)]
            candidates=[j for j in juces if pin and j.get("version")==pin]
            renderer_candidates=sorted(set(re.findall(r"\b(?:add_executable|juce_add_console_app)\s*\(\s*([A-Za-z0-9_]*(?:UIRenderer|UiRenderer|Quick4|TourScreenshots|UISmoke|UiSmoke)[A-Za-z0-9_]*)",content)))
            reasons=[]
            if len(targets)!=1:reasons.append("No unique registered native renderer; adapter required")
            if not pin:reasons.append("JUCE pin not statically resolved; inspect CMake and dependency documentation")
            elif not candidates:reasons.append("Matching local JUCE tree not supplied")
            if not any(c.get("offline") for c in associated):reasons.append("No supplied offline CMake cache for this source")
            sources[str(p)]={"source":str(p),"registered_profiles":targets,"renderer_candidates":renderer_candidates,"juce_tags":sorted(tags),"juce_pin":pin,"matching_juce":candidates,"caches":associated,"status":"needs-review" if reasons else "discovered","findings":reasons}
    return {"projects":list(sources.values()),"registered_profiles":sorted(PROJECTS),"juce_candidates":juces,"caches":cache_rows,"scope":"Static local discovery, not source checksum attestation, build success or native validation."}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,action="append",required=True);p.add_argument("--cache",type=Path,action="append",default=[]);p.add_argument("--juce",type=Path,action="append",default=[]);p.add_argument("--output",type=Path,required=True);a=p.parse_args(argv)
    try:
        result=discover(a.root,a.cache,a.juce)
        with a.output.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
        print(json.dumps(result,indent=2));return 0
    except (OSError,ValueError,KeyError) as e:print(str(e),file=sys.stderr);return 1
if __name__=="__main__":raise SystemExit(main())
