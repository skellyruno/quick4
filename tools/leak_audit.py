"""Test-only LeakSanitizer audit with mandatory positive and negative controls."""
import argparse,json,re,sys,tempfile
from pathlib import Path
from tools.skelliere_probe import identity,isolated_env,write
from tools.project_audit import prefix,sha
from tools.process_monitor import run_monitored

OPTIONS="detect_leaks=1:exitcode=86:print_suppressions=1"

def classify(log,code,timed_out):
    if timed_out:return {"status":"timeout"}
    if re.search(r"LeakSanitizer has encountered a fatal error|LeakSanitizer does not work",log,re.I):
        return {"status":"sanitizer-error"}
    m=re.search(r"SUMMARY: (?:LeakSanitizer|AddressSanitizer): (\d+) byte\(s\) leaked in (\d+) allocation\(s\)",log)
    if m and code==86:return {"status":"leak-detected","bytes":int(m[1]),"allocations":int(m[2])}
    if code==0 and "LeakSanitizer" not in log and "AddressSanitizer" not in log:return {"status":"no-leak-reported"}
    if code==1 and "LeakSanitizer" not in log and "AddressSanitizer" not in log:return {"status":"native-test-failed"}
    return {"status":"inconclusive","exit_code":code}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("binary","control","commit-file","output"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--sha256",required=True);p.add_argument("--control-sha256",required=True)
    p.add_argument("--seconds",type=int,default=8)
    a=p.parse_args(argv)
    try:
        if not sys.platform.startswith("linux"):raise ValueError("LeakSanitizer audit currently supports Linux")
        if not 3<=a.seconds<=60:raise ValueError("Invalid leak-session duration")
        binary=a.binary.resolve();control=a.control.resolve();out=a.output.resolve()
        prov=identity(binary,a.commit_file,a.sha256)
        if sha(control)!=a.control_sha256.lower():raise ValueError("Control binary hash mismatch")
        out.mkdir(parents=True,exist_ok=False);result={**prov,"control_sha256":a.control_sha256.lower(),"sanitizer":"LeakSanitizer (no custom suppressions)","passed":False,"controls":{}}
        with tempfile.TemporaryDirectory(prefix="quick4-lsan-") as temp:
            env=isolated_env(Path(temp));env.pop("ASAN_OPTIONS",None);env["LSAN_OPTIONS"]=OPTIONS
            for name in ("clean","leak"):
                log=out/(name+".log");r=run_monitored([control,name],log,out/(name+"-monitor.json"),timeout=30,env=env,cwd=temp)
                result["controls"][name]=classify(log.read_text(errors="replace"),r["exit_code"],r["timed_out"])
            if result["controls"]["clean"]["status"]=="no-leak-reported" and result["controls"]["leak"].get("bytes",0)>=4096:
                native=out/"native";native.mkdir();log=out/"native.log"
                r=run_monitored([*prefix(),binary,"stress",native,str(a.seconds),"48000","512","1","cycle","full"],log,out/"native-monitor.json",timeout=180,env=env,cwd=temp)
                result["native"]=classify(log.read_text(errors="replace"),r["exit_code"],r["timed_out"])
                if (native/"stress.json").is_file():result["native_stress"]=json.loads((native/"stress.json").read_text())
                result["passed"]=result["native"]["status"]=="no-leak-reported" and result.get("native_stress",{}).get("passed") is True
            else:result["error"]="Sanitizer controls failed; no leak conclusion"
        result["scope"]="Unreachable allocations at process exit only; timing under sanitizer is not release performance, and reachable retained memory is not ruled out. No host validation."
        write(out/"leak-review.json",result);print(json.dumps(result,indent=2));return 0 if result["passed"] else 1
    except (OSError,ValueError,KeyError,RuntimeError) as exc:print(str(exc),file=sys.stderr);return 1
if __name__=="__main__":raise SystemExit(main())
