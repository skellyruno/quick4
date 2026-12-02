"""Bounded, isolated repair trials with reproducible selection. Never changes the original branch."""
import argparse,json,re,sys,subprocess
from pathlib import Path
from tools.project_audit import sha
from tools.repair_run import execute,git

def selection(rows):
    good=[r for r in rows if r.get("passed") is True]
    if not good:return None
    return min(good,key=lambda r:(r["changed_lines"],sum(c.get("changed_fraction",1) for c in r["gate"]["comparisons"]),r["id"]))["id"]

def run(config,root,output):
    candidates=config["candidates"];plan=config["plan"]
    if not 1<=len(candidates)<=5 or not plan.get("require_contract"):raise ValueError("Require 1–5 candidates and strict contracts")
    ids=[c["id"] for c in candidates]
    if any(not re.fullmatch("[a-zA-Z0-9_-]{1,40}",i) for i in ids) or len({i.casefold() for i in ids})!=len(ids):raise ValueError("Invalid or duplicate candidate IDs")
    repo=(root/config["repo"]).resolve();driver=(root/config["driver"]).resolve()
    if sha(driver)!=config["driver_sha256"]:raise ValueError("Capture driver hash mismatch")
    if output.is_relative_to(repo) or repo.is_relative_to(output):raise ValueError("Use separate evidence directory")
    if git(repo,"status","--porcelain"):raise ValueError("Source checkout must be clean")
    original=git(repo,"rev-parse","HEAD")
    if original!=plan["baseline_commit"]:raise ValueError("Campaign baseline must match clean source HEAD")
    timeout=config.get("timeout",240)
    if type(timeout)is not int or not 5<=timeout<=1800:raise ValueError("Invalid trial timeout")
    output.mkdir(parents=True,exist_ok=False);rows=[]
    for item in candidates:
        patch=(root/item["patch"]).resolve()
        try:
            if sha(driver)!=config["driver_sha256"]:raise ValueError("Capture driver changed")
            result=execute(repo,patch,{**plan,"patch_sha256":item["patch_sha256"]},driver,output/item["id"],timeout)
            row={"id":item["id"],**result}
        except (OSError,ValueError,KeyError,RuntimeError,subprocess.CalledProcessError) as e:row={"id":item["id"],"passed":False,"error":str(e)}
        rows.append(row)
        if git(repo,"rev-parse","HEAD")!=original or git(repo,"status","--porcelain"):raise RuntimeError("Original source changed; abort campaign")
    chosen=selection(rows)
    result={"passed":chosen is not None,"baseline_commit":original,"selected_candidate":chosen,"trials":rows,"selection_policy":"Only passing trials; smallest changed-line count, then summed pixel change, then ID","visual_review":"required","release_approval":False,"model_invoked":False,"source_modified":False}
    with (output/"campaign.json").open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
    return result

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--config",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args(argv)
    try:
        config=json.loads(a.config.read_text());r=run(config,a.config.resolve().parent,a.output.resolve());print(json.dumps(r,indent=2));return 0 if r["passed"] else 1
    except (OSError,ValueError,KeyError,TypeError,RuntimeError) as e:print(str(e),file=sys.stderr);return 1
if __name__=="__main__":raise SystemExit(main())
