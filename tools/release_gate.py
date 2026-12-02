"""Conservative evidence gate and development handoff, never publishes a release."""
import argparse,json,re,sys
from pathlib import Path
from tools.project_audit import sha

REQUIRED=("native_ui","audio_ab","stress","preset_compat","memory","windows_vst3","fl_studio","visual_review")
def evaluate(policy,root):
    if not re.fullmatch("[a-f0-9]{40}",policy.get("source_commit","")):raise ValueError("Exact source commit required")
    plugin=policy["plugin"]; rows=[]
    evidence=policy.get("evidence",{})
    for name in REQUIRED:
        item=evidence.get(name);status="missing";reason="Required evidence not supplied"
        if item:
            path=(root/item["path"]).resolve()
            if not path.is_relative_to(root.resolve()):raise ValueError("Evidence path must remain inside bundle")
            if not path.is_file():status,reason="missing","Evidence file absent"
            elif sha(path)!=item.get("sha256"):status,reason="blocked","Evidence checksum mismatch"
            else:
                record=json.loads(path.read_text(encoding="utf-8"))
                # Gate consumes an explicitly reviewed envelope, not arbitrary legacy PASS flags.
                if record.get("gate")!=name or record.get("plugin")!=plugin or record.get("source_commit")!=policy["source_commit"]:status,reason="blocked","Evidence identity/revision mismatch"
                elif record.get("status")!="passed":status,reason="failed",str(record.get("reason","Evidence has not passed"))
                elif not isinstance(record.get("reviewer"),str) or not record["reviewer"].strip():status,reason="blocked","Reviewer missing"
                elif not record.get("observations"):status,reason="blocked","Observations missing"
                else:
                    artifact=record.get("artifact")
                    if not isinstance(artifact,dict) or not isinstance(artifact.get("path"),str):status,reason="blocked","Underlying evidence reference missing"
                    else:
                        actual=(path.parent/artifact["path"]).resolve()
                        if not actual.is_relative_to(root.resolve()) or not actual.is_file() or sha(actual)!=artifact.get("sha256"):status,reason="blocked","Underlying evidence absent or changed"
                        else:status,reason="passed","Reviewed evidence envelope and underlying file checksums verified"
        rows.append({"gate":name,"status":status,"reason":reason})
    return {"plugin":plugin,"source_commit":policy["source_commit"],"evidence_complete":all(r["status"]=="passed" for r in rows),"release_approval":False,"gates":rows,"scope":"Evidence completeness only; manual reviewer observations are not independently attested. Does not publish, merge, or install."}

def handoff(workspace,gate=None):
    rows=workspace.get("jobs",[])
    lines=["# Quick4 development handoff","","Workspace state: "+str(workspace.get("state","unknown")),"","## Implemented / tested / failed / blocked","","| Job | Result | Revision | Finding |","|---|---|---|---|"]
    def clean(v):return str(v).replace("|","\\|").replace("\n"," ")
    for r in rows:lines.append("| "+" | ".join(clean(r.get(k,"")) for k in ("id","status","revision","reason"))+" |")
    lines+=["","## Next actions"]
    outstanding=[r for r in rows if r.get("status")!="passed"]
    lines.extend([f"- {clean(r.get('id'))}: {clean(r.get('reason','Review remaining evidence'))}" for r in outstanding] or ["- Inspect real native captures and listening samples; no release inferred."])
    if gate:
        lines+=["","## Release evidence"]
        lines.extend(f"- {r['gate']}: {r['status']} — {clean(r['reason'])}" for r in gate["gates"])
    lines+=["","Physical DAW verification, subjective listening, and release approval are separate. No automated merge or publishing."]
    return "\n".join(lines)+"\n"

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest="mode",required=True)
    a=s.add_parser("check");a.add_argument("--policy",type=Path,required=True);a.add_argument("--output",type=Path,required=True)
    b=s.add_parser("handoff");b.add_argument("--workspace",type=Path,required=True);b.add_argument("--gate",type=Path);b.add_argument("--output",type=Path,required=True)
    v=p.parse_args(argv)
    try:
        if v.mode=="check":
            result=evaluate(json.loads(v.policy.read_text()),v.policy.resolve().parent)
            with v.output.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
            print(json.dumps(result,indent=2));return 0 if result["evidence_complete"] else 1
        result=handoff(json.loads(v.workspace.read_text()),json.loads(v.gate.read_text()) if v.gate else None)
        with v.output.open("x",encoding="utf-8") as f:f.write(result)
        return 0
    except (OSError,ValueError,KeyError,TypeError) as e:print(str(e),file=sys.stderr);return 1
if __name__=="__main__":raise SystemExit(main())
