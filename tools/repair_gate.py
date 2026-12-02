"""Fail-closed visual repair acceptance for explicitly named native findings.
The tool evaluates evidence after a human/agent edits source; never edits source blindly.
"""
import argparse, json, re, sys
from pathlib import Path
from tools.quality_review import compare_images, safe_png

def issues(report):
    result=set()
    for section,row in report.items():
        if not section.startswith(("layout","semantic")) or not isinstance(row,dict):continue
        for issue in row.get("issues",row.get("findings",[])):
            key=(section,issue["kind"],issue["id"])
            if key in result:raise ValueError("Duplicate finding identity")
            result.add(key)
    return result

def evaluate(baseline,candidate,plan):
    before=json.loads((baseline/"quality-native.json").read_text());after=json.loads((candidate/"quality-native.json").read_text())
    revisions=[x.get("source_commit","") for x in (before,after)]
    if any(not re.fullmatch("[a-f0-9]{40}",v) for v in revisions) or revisions[0]==revisions[1]:raise ValueError("Require distinct exact source revisions")
    if plan.get("baseline_commit")!=revisions[0] or plan.get("candidate_commit")!=revisions[1]:raise ValueError("Repair plan does not match evidence revisions")
    old,new=issues(before),issues(after)
    expected={tuple(x) for x in plan["resolve"]}
    if not expected or not expected<=old:raise ValueError("Repair must target existing findings")
    # Missing checks are never a fix.
    def coverage(report):
        return {k for k,v in report.items() if k.startswith(("layout","semantic")) and isinstance(v,dict)}
    def targets(report):
        return {(k,t["id"]) for k,v in report.items() if k.startswith(("layout","semantic")) and isinstance(v,dict) for t in v.get("targets",[])}
    missing=coverage(before)-coverage(after)
    hidden={(k,t["id"]) for k,v in after.items() if k.startswith(("layout","semantic")) and isinstance(v,dict) for t in v.get("targets",[]) if t.get("visible") is False} & {(k,t["id"]) for k,v in before.items() if k.startswith(("layout","semantic")) and isinstance(v,dict) for t in v.get("targets",[]) if t.get("visible") is True}
    removed=targets(before)-targets(after)
    def assertions(report):
        return {(k,*sorted(pair)) for k,v in report.items() if k.startswith("layout") and isinstance(v,dict) for pair in v.get("overlap_assertions",[])}
    lost_assertions=assertions(before)-assertions(after)
    def relaxed(report):
        return {(k,t["id"]) for k,v in report.items() if k.startswith("layout") and isinstance(v,dict) for t in v.get("targets",[]) if t.get("allow_clipped") is True}
    relaxed_targets=relaxed(after)-relaxed(before)
    contract_complete=all("overlap_assertions" in v for report in (before,after) for k,v in report.items() if k.startswith("layout") and isinstance(v,dict))
    # Legacy manifests never recorded assertion identities. They cannot attest strict coverage.
    strict_missing=plan.get("require_contract",False) and not contract_complete
    changes=[]; failures=[]
    for entry in plan["scenes"]:
        name=entry["file"];limit=entry["max_changed_fraction"]
        if not isinstance(limit,(float,int)) or not 0<=limit<=1:raise ValueError("Invalid scene threshold")
        c=compare_images(safe_png(baseline,name),safe_png(candidate,name))
        changes.append({"file":name,**c})
        if not c["same_size"] or c.get("changed_fraction",1)>limit:failures.append(name)
    if not changes:raise ValueError("Require real paired scene captures")
    unresolved=expected&new;introduced=new-old
    passed=not (unresolved or introduced or missing or removed or hidden or lost_assertions or relaxed_targets or strict_missing or failures)
    return {"passed":passed,"resolved":sorted(expected-new),"unresolved":sorted(unresolved),"new_findings":sorted(introduced),"missing_checks":sorted(missing),"removed_targets":sorted(removed),"newly_hidden_targets":sorted(hidden),"lost_overlap_assertions":sorted(lost_assertions),"relaxed_clipping_targets":sorted(relaxed_targets),"contract_complete":contract_complete,"strict_contract_missing":strict_missing,"image_budget_failures":failures,"comparisons":changes,"visual_review":"required","release_approval":False}
def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--baseline",type=Path,required=True);p.add_argument("--candidate",type=Path,required=True);p.add_argument("--plan",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args(argv)
    try:
        result=evaluate(a.baseline,a.candidate,json.loads(a.plan.read_text()))
        with a.output.open("x") as f:json.dump(result,f,indent=2)
        print(json.dumps(result,indent=2));return 0 if result["passed"] else 1
    except (OSError,ValueError,KeyError,TypeError) as e:print(str(e),file=sys.stderr);return 1
if __name__=="__main__":raise SystemExit(main())
