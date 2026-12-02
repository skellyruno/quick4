"""Evidence-driven diagnostic and agent repair packet. Does not invoke an AI service."""
import argparse,json,sys,re
from pathlib import Path
from tools.project_audit import sha

def stress_findings(report):
    n=report.get("native") or {};cpu=n.get("thread_cpu_available") is True
    notes=[]
    if not n:return ["Native stress metrics absent; inspect process logs before diagnosing."]
    misses=n.get("deadline_misses",0)
    if misses:
        notes.append(f"{misses} callback deadline misses in {n.get('blocks','unknown')} blocks.")
        if cpu:
            notes.append(f"{n.get('cpu_budget_misses',0)} measured CPU-budget misses; {n.get('wall_only_budget_misses',0)} wall-only misses. Wall-only delays may reflect waiting or scheduling, not a proven lock.")
        if n.get("gui_operation_budget_misses",0):notes.append("Some misses overlapped explicit editor operations; compare static and processor-only runs before attribution.")
        if n.get("editor_mode")=="none":notes.append("Misses occurred without an editor; editor lifecycle cannot be the sole explanation.")
        notes.append("Repeat at identical rate, block size, instances and compiler settings; inspect event blocks and per-instance costs.")
    if n.get("nonfinite_samples",0):notes.append("Nonfinite output: investigate signal path before optimization.")
    if n.get("samples_above_full_scale",0):notes.append("Samples exceeded full scale; compare with approved baseline and headroom contract.")
    mem=report.get("memory",{}).get("status")
    if mem=="growth-candidate":notes.append("Sustained RSS growth candidate: run longer, separate reachable retention from unreachable allocation leaks.")
    elif mem=="insufficient-samples":notes.append("Insufficient RSS samples; no memory-growth conclusion.")
    if not notes:notes.append("No reported diagnostic findings for this run; not DAW certification.")
    return notes

def packet(folder,revision,allowed):
    if not re.fullmatch("[a-f0-9]{40}",revision):raise ValueError("Exact source revision required")
    from tools.repair_run import allowed_paths
    paths=sorted(allowed_paths(allowed))
    report_path=folder/"quality-native.json"
    report=json.loads(report_path.read_text(encoding="utf-8"))
    if report.get("source_commit")!=revision:raise ValueError("Source revision mismatch")
    findings=[]
    for key,row in report.items():
        if not isinstance(row,dict) or not key.startswith(("layout","semantic")):continue
        for issue in row.get("issues",row.get("findings",[])):
            findings.append({"section":key,"kind":issue["kind"],"id":issue["id"],"rect":issue.get("rect"),"detail":issue.get("detail","")})
    if not findings:raise ValueError("No explicit native visual findings")
    scenes=[{"file":p.name,"sha256":sha(p)} for p in sorted(folder.glob("*.png")) if p.is_file() and not p.is_symlink()]
    if not scenes:raise ValueError("Actual scene evidence required")
    return {"baseline_commit":revision,"native_report_sha256":sha(report_path),"allowed_paths":paths,"findings":findings,"scenes":scenes,
            "agent_task":"Inspect the listed actual native captures and exact source revision. Propose a minimal unified diff restricted to allowed existing native files. Preserve all assertions, visible controls, parameters, presets, and sound. Do not edit tests to hide defects. Supply a strict Quick4 repair plan with patch hash, resolved issue IDs and explicit scene budgets. Run repair_run in detached worktrees and inspect real candidate captures. Never merge or publish automatically.",
            "model_invoked":False,"patch_generated":False}
def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest="mode",required=True)
    a=s.add_parser("stress");a.add_argument("--report",type=Path,required=True);a.add_argument("--output",type=Path,required=True)
    b=s.add_parser("repair-packet");b.add_argument("--folder",type=Path,required=True);b.add_argument("--commit",required=True);b.add_argument("--allow",action="append",required=True);b.add_argument("--output",type=Path,required=True)
    v=p.parse_args(argv)
    try:
        result={"findings":stress_findings(json.loads(v.report.read_text()))} if v.mode=="stress" else packet(v.folder,v.commit,v.allow)
        with v.output.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
        print(json.dumps(result,indent=2));return 0
    except (OSError,ValueError,KeyError,TypeError) as e:print(str(e),file=sys.stderr);return 1
if __name__=="__main__":raise SystemExit(main())
