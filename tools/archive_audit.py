"""Validate archived SkellCore native captures without mislabeling a replay as a fresh build."""
import argparse,json,re,sys
from pathlib import Path
from tools.project_audit import PROFILES,verify_manifest
from tools.quality_review import review

def check(folder,plugin,revision):
    if plugin not in PROFILES or not re.fullmatch("[a-f0-9]{40}",revision):raise ValueError("Unknown profile or invalid revision")
    scenes,aux=verify_manifest(folder,PROFILES[plugin])
    visual=review(folder)
    flat=[s["file"] for s in visual["scenes"] if s["flat"]]
    return {"passed":not flat,"plugin":plugin,"source_commit":revision,"scenes":scenes,"auxiliary_scenes":aux,"flat_frames":flat,"origin":"archived-native-captures","fresh_build":False,"fresh_render":False,"visual_review":"required","scope":"Exact manifest and decoded PNG verification; source revision supplied by caller from artifact provenance."}
def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--folder",type=Path,required=True);p.add_argument("--plugin",choices=sorted(PROFILES),required=True);p.add_argument("--commit",required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args(argv)
    try:
        result=check(a.folder,a.plugin,a.commit)
        with a.output.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
        print(json.dumps(result,indent=2));return 0 if result["passed"] else 1
    except (OSError,ValueError,KeyError,TypeError) as e:print(str(e),file=sys.stderr);return 1
if __name__=="__main__":raise SystemExit(main())
