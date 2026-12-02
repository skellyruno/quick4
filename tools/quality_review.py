"""Quick4 review and regression analysis. Never generates replacement UI images."""
from __future__ import annotations
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
from PIL import Image, ImageChops

MAX_PIXELS = 8192 * 8192

def load_image(path):
    with Image.open(path) as image:
        if image.format != "PNG" or min(image.size) < 1 or max(image.size) > 8192 or image.width * image.height > MAX_PIXELS:
            raise ValueError(f"Unsupported image: {path.name}")
        return image.convert("RGB")

def compare_images(first, second, tolerance=8):
    if not isinstance(tolerance, int) or not 0 <= tolerance <= 255:
        raise ValueError("Tolerance must be 0–255")
    a, b = load_image(first), load_image(second)
    if a.size != b.size:
        return {"same_size": False, "first": list(a.size), "second": list(b.size)}
    diff = ImageChops.difference(a, b)
    r, g, blue = diff.split()
    maximum = ImageChops.lighter(ImageChops.lighter(r,g),blue)
    hist = maximum.histogram()
    n = a.width*a.height
    changed = sum(hist[tolerance+1:])
    bounds = maximum.point(lambda x: 255 if x > tolerance else 0).getbbox()
    return {"same_size": True, "size": list(a.size), "changed_fraction": changed/n,
            "mean_absolute_channel_error": sum(i*v for channel in diff.split() for i,v in enumerate(channel.histogram()))/(3*n),
            "change_bounds": list(bounds) if bounds else None, "tolerance": tolerance}

def read_json(path):
    if path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError(f"Manifest too large: {path}")
    return json.loads(path.read_text(encoding="utf-8"))

def safe_png(folder, name):
    if not isinstance(name,str) or Path(name).name != name or not name.endswith(".png") or "/" in name or "\\" in name:
        raise ValueError("Invalid scene filename")
    file = folder / name
    if file.is_symlink() or not file.is_file():
        raise ValueError(f"Missing or unsafe scene: {name}")
    return file

def scene_files(folder):
    folder = Path(folder)
    return sorted(p for p in folder.glob("*.png") if p.name != "contact-sheet.png" and p.is_file() and not p.is_symlink())

def analyze_sequence(folder, tolerance=8, stall_ms=250):
    folder = Path(folder)
    data=read_json(folder/"sequence.json")
    frames=data["frames"]
    if not 2 <= len(frames) <= 120 or not math.isfinite(stall_ms) or stall_ms <= 0:
        raise ValueError("Invalid sequence or stall threshold")
    previous=None; rows=[]; gaps=[]; unchanged=0
    seen=set()
    for item in frames:
        path=safe_png(folder,item["file"])
        ms=float(item["elapsed_ms"])
        if not math.isfinite(ms) or ms<0 or path.name in seen or (previous and ms<previous[1]):
            raise ValueError("Invalid sequence order/timestamps")
        seen.add(path.name)
        if previous:
            comparison=compare_images(previous[0],path,tolerance)
            gap=ms-previous[1]; gaps.append(gap)
            if comparison.get("changed_fraction")==0: unchanged+=1
            rows.append({"from":previous[0].name,"to":path.name,"gap_ms":gap,**comparison})
        previous=(path,ms)
    return {"frames":len(frames),"capture_passed":data.get("passed") is True,
            "unchanged_transitions":unchanged,"max_capture_gap_ms":max(gaps),
            "long_capture_gaps":sum(g>stall_ms for g in gaps),"stall_threshold_ms":stall_ms,
            "dimension_changes":sum(not row["same_size"] for row in rows),"transitions":rows,
            "interpretation":"Capture gaps include stimulus, timer settling and image writing; unchanged frames may be intentional. Visual review required."}

def review(folder, baseline=None, tolerance=8, fraction_limit=.01):
    folder=Path(folder)
    if not 0<=fraction_limit<=1: raise ValueError("Invalid change fraction limit")
    scenes=scene_files(folder)
    if not scenes: raise ValueError("No native PNG scenes in selected directory")
    reference={p.name:p for p in scene_files(baseline)} if baseline else {}
    output={"folder":str(folder.resolve()),"visual_review":"required","scenes":[],"sequences":[],
            "native_checks":None,"warnings":[],"baseline":str(baseline) if baseline else None}
    manifest=folder/"quick4-report.json"
    if manifest.is_file():
        output["capture_provenance"]=read_json(manifest)
    for path in scenes:
        image=load_image(path)
        row={"file":path.name,"size":list(image.size),"sha256":hashlib.sha256(path.read_bytes()).hexdigest()}
        # Only a flat-frame signal, not semantic visual approval.
        row["flat"]=all(lo==hi for lo,hi in image.getextrema())
        if row["flat"]: output["warnings"].append(f"Flat image: {path.name}")
        if baseline:
            if path.name not in reference: output["warnings"].append(f"No baseline: {path.name}")
            else:
                row["comparison"]=compare_images(reference.pop(path.name),path,tolerance)
                c=row["comparison"]
                if not c["same_size"] or c.get("changed_fraction",0)>fraction_limit:
                    output["warnings"].append(f"Visual regression candidate: {path.name}")
        output["scenes"].append(row)
    output["warnings"].extend(f"Missing current scene: {name}" for name in sorted(reference))
    for sequence in sorted(folder.glob("*/sequence.json")):
        if sequence.parent.is_symlink(): continue
        analysis=analyze_sequence(sequence.parent,tolerance)
        output["sequences"].append({"name":sequence.parent.name,**analysis})
        if not analysis["capture_passed"]: output["warnings"].append(f"Incomplete native sequence: {sequence.parent.name}")
        if analysis["dimension_changes"]: output["warnings"].append(f"Frame size changed: {sequence.parent.name}")
        if analysis["long_capture_gaps"]: output["warnings"].append(f"Long capture gaps (review only): {sequence.parent.name}")
    if (folder/"quality-native.json").is_file():
        native=read_json(folder/"quality-native.json")
        output["native_checks"]=native
        for section,row in native.items():
            if not section.startswith(("layout","presets","performance","menu")) or not isinstance(row,dict): continue
            if row.get("passed") is False: output["warnings"].append(f"Native {section} check failed")
            if row.get("samples_above_full_scale",0)>0: output["warnings"].append(f"Samples above full scale: {section}")
        provenance=output.get("capture_provenance",{})
        if provenance.get("source_commit") and native.get("source_commit") and provenance["source_commit"]!=native["source_commit"]:
            output["warnings"].append("Native checks and screenshot provenance refer to different source commits")
    else: output["warnings"].append("Native quality checks not supplied by renderer")
    output["status"]="review-required"
    return output

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder",type=Path); p.add_argument("--baseline",type=Path)
    p.add_argument("--output",type=Path,required=True); p.add_argument("--tolerance",type=int,default=8)
    p.add_argument("--fraction-limit",type=float,default=.01)
    a=p.parse_args()
    try:
        report=review(a.folder,a.baseline,a.tolerance,a.fraction_limit)
        with a.output.open("x",encoding="utf-8") as f: json.dump(report,f,indent=2)
        print(f"Reviewed {len(report['scenes'])} scenes, {len(report['warnings'])} warnings. Human inspection required.")
        return 0
    except (OSError,ValueError,KeyError,TypeError) as exc:
        print(f"Quick4 review failed: {exc}",file=sys.stderr); return 1

if __name__=="__main__": raise SystemExit(main())
