"""Immutable local preset-fixture metadata and compatibility checks.
No actual plugin state is executed here; native adapters must supply restored values.
"""
import argparse, hashlib, json, math, re, sys
from pathlib import Path
def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def parameters(value):
    if not isinstance(value,dict) or not value: raise ValueError("Expected nonempty parameter ID map")
    for k,v in value.items():
        if not isinstance(k,str) or not k or isinstance(v,bool) or not isinstance(v,(float,int)) or not math.isfinite(v) or not 0<=v<=1: raise ValueError("Invalid normalized parameter")
    return value
def compare(expected,restored,tolerance=1e-5):
    expected,restored=parameters(expected),parameters(restored)
    if not math.isfinite(tolerance) or not 0<=tolerance<=.01: raise ValueError("Invalid tolerance")
    missing=sorted(expected.keys()-restored.keys()); added=sorted(restored.keys()-expected.keys())
    deltas={k:abs(expected[k]-restored[k]) for k in expected.keys()&restored.keys()}
    mismatches=sorted(k for k,v in deltas.items() if v>tolerance)
    return {"passed":not missing and not mismatches,"missing_ids":missing,"added_ids":added,"mismatched_ids":mismatches,
            "max_error":max(deltas.values(),default=0),"tolerance":tolerance,"note":"Extra parameters are listed, not silently treated as missing; verify semantic migration separately."}
def record(plugin,commit,state,values,out):
    if not re.fullmatch("[A-Za-z0-9_-]+",plugin) or not re.fullmatch("[a-f0-9]{40}",commit): raise ValueError("Invalid plugin or revision")
    if state.stat().st_size==0 or state.stat().st_size>64*1024*1024: raise ValueError("Invalid fixture size")
    vals=parameters(json.loads(values.read_text()))
    out.mkdir(parents=True,exist_ok=False)
    payload=state.read_bytes()
    (out/"state.bin").write_bytes(payload)
    manifest={"plugin":plugin,"source_commit":commit,"state_sha256":hashlib.sha256(payload).hexdigest(),"parameters":vals}
    (out/"fixture.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
def check(fixture,restored,plugin):
    manifest=json.loads((fixture/"fixture.json").read_text())
    if manifest["plugin"]!=plugin or digest(fixture/"state.bin")!=manifest["state_sha256"]: raise ValueError("Fixture identity or checksum mismatch")
    return compare(manifest["parameters"],json.loads(restored.read_text()))
def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest="mode",required=True)
    r=sub.add_parser("record");r.add_argument("--plugin",required=True);r.add_argument("--commit",required=True);r.add_argument("--state",type=Path,required=True);r.add_argument("--values",type=Path,required=True);r.add_argument("--output",type=Path,required=True)
    c=sub.add_parser("check");c.add_argument("--plugin",required=True);c.add_argument("--fixture",type=Path,required=True);c.add_argument("--restored",type=Path,required=True)
    a=p.parse_args()
    try:
        if a.mode=="record":record(a.plugin,a.commit,a.state,a.values,a.output);return 0
        result=check(a.fixture,a.restored,a.plugin);print(json.dumps(result,indent=2));return 0 if result["passed"] else 1
    except (OSError,ValueError,KeyError) as exc:print(str(exc),file=sys.stderr);return 1
if __name__=="__main__":raise SystemExit(main())
