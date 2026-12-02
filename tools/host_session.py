"""FL Studio manual evidence checklist. Never drives or installs the user's DAW."""
import argparse, hashlib, json, math, re, sys
from pathlib import Path
STEPS={
 "editor_cycles":50,"preset_save_cancel":1,"project_save_reopen":1,"automation_recall":1,
 "effect_switch_while_playing":1,"plugin_unload_while_playing":1,"host_close":1}
RATES=(44100,48000,96000)
def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
    return h.hexdigest()
def template(plugin,revision,binary):
    if not re.fullmatch("[0-9a-f]{40}",revision):raise ValueError("Exact source revision required")
    return {"plugin":plugin,"source_commit":revision,"binary_sha256":sha(binary),"binary_name":binary.name,
      "host":"FL Studio","host_version":"","windows_version":"","audio_device":"","buffer_samples":0,
      "disposable_project_confirmed":False,"observer":"","steps":{k:{"result":"pending","completed":0,"notes":""} for k in STEPS},
      "playback":[{"sample_rate":r,"seconds":0,"instances":0,"crackles":None,"crashes":None,"notes":""} for r in RATES],
      "scope":"Manually observed host evidence, not automated host certification"}
def inspect(report,binary):
    failures=[]
    if report.get("binary_sha256")!=sha(binary):failures.append("Binary checksum mismatch")
    for k in ("host_version","windows_version","audio_device","observer"):
        if not isinstance(report.get(k),str) or not report[k].strip():failures.append("Missing "+k)
    if report.get("host")!="FL Studio":failures.append("Wrong host")
    if report.get("disposable_project_confirmed") is not True:failures.append("Disposable project not confirmed")
    if type(report.get("buffer_samples")) is not int or report["buffer_samples"]<=0:failures.append("Buffer not recorded")
    for name,minimum in STEPS.items():
        row=report.get("steps",{}).get(name,{})
        if row.get("result")!="pass" or type(row.get("completed")) is not int or row["completed"]<minimum or not str(row.get("notes","")).strip():
            failures.append("Unverified "+name)
    playback=report.get("playback",[])
    if sorted(x.get("sample_rate",0) for x in playback)!=list(RATES):failures.append("Missing/duplicate sample rates")
    for row in playback:
        seconds=row.get("seconds");instances=row.get("instances")
        if not isinstance(seconds,(int,float)) or isinstance(seconds,bool) or not math.isfinite(seconds) or seconds<1800 or type(instances) is not int or instances<2 or row.get("crackles") is not False or row.get("crashes") is not False or not str(row.get("notes","")).strip():
            failures.append("Unverified sustained playback at "+str(row.get("sample_rate")))
    return {"complete":not failures,"findings":failures,"source_commit":report.get("source_commit"),"binary_sha256":report.get("binary_sha256"),"automated_host_validation":False,"scope":"Completeness of manually recorded evidence only; reviewer must corroborate observations."}
def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest="mode",required=True)
    a=s.add_parser("new");a.add_argument("--plugin",required=True);a.add_argument("--commit",required=True);a.add_argument("--binary",type=Path,required=True);a.add_argument("--output",type=Path,required=True)
    b=s.add_parser("check");b.add_argument("--report",type=Path,required=True);b.add_argument("--binary",type=Path,required=True)
    a=p.parse_args(argv)
    try:
        if a.mode=="new":
            with a.output.open("x",encoding="utf-8") as f:json.dump(template(a.plugin,a.commit,a.binary),f,indent=2)
            return 0
        report=inspect(json.loads(a.report.read_text()),a.binary);print(json.dumps(report,indent=2));return 0 if report["complete"] else 1
    except (OSError,ValueError,KeyError,TypeError) as e:print(str(e),file=sys.stderr);return 1
if __name__=="__main__":raise SystemExit(main())
