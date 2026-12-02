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
    diagnostic_names=("stress-review.json","leak-review.json","compatibility.json","regression.json","build-review.json","audio-ab.json","performance-regression.json","campaign.json","host-review.json","reaper-review.json")
    if not scenes and not any((folder/n).is_file() for n in diagnostic_names): raise ValueError("No native PNG scenes or diagnostic reports in selected directory")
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
    elif not any((folder/n).is_file() for n in diagnostic_names): output["warnings"].append("Native quality checks not supplied by renderer")
    output["stress_review"]=read_json(folder/"stress-review.json") if (folder/"stress-review.json").is_file() else None
    if output["stress_review"] and output["stress_review"].get("passed") is not True:
        output["warnings"].append("Sustained native playback stress gate failed")
    output["leak_review"]=read_json(folder/"leak-review.json") if (folder/"leak-review.json").is_file() else None
    if output["leak_review"] and output["leak_review"].get("passed") is not True:output["warnings"].append("Allocation-level sanitizer audit failed or inconclusive")
    for name,file in (("compat_review","compatibility.json"),("pointer_review","regression.json"),("build_review","build-review.json")):
        output[name]=read_json(folder/file) if (folder/file).is_file() else None
        if output[name] and output[name].get("passed") is not True:output["warnings"].append(name.replace("_review","")+" native gate failed")
    output["audio_ab"]=read_json(folder/"audio-ab.json") if (folder/"audio-ab.json").is_file() else None
    if output["audio_ab"] and output["audio_ab"].get("passed") is not True:output["warnings"].append("Native audio A/B gate failed")
    output["perf_regression"]=read_json(folder/"performance-regression.json") if (folder/"performance-regression.json").is_file() else None
    output["repair_campaign"]=read_json(folder/"campaign.json") if (folder/"campaign.json").is_file() else None
    for key,label in (("perf_regression","Matched performance regression"),("repair_campaign","Repair campaign")):
        if output[key] and output[key].get("passed") is not True:output["warnings"].append(label+" gate not passed")
    output["external_host"]=read_json(folder/"host-review.json") if (folder/"host-review.json").is_file() else None
    output["reaper_session"]=read_json(folder/"reaper-review.json") if (folder/"reaper-review.json").is_file() else None
    for key,label in (("external_host","Independent VST3 host"),("reaper_session","REAPER disposable session")):
        if output[key] and output[key].get("passed") is not True:output["warnings"].append(label+" gate failed")
    output["process_monitors"]={}
    for name in ("process-monitor.json","save-monitor.json","monitor.json"):
        if (folder/name).is_file(): output["process_monitors"][name]=read_json(folder/name)
    output["status"]="review-required"
    return output

def report_summary(report):
    """Concise evidence summary; retain complete JSON for exported forensic details."""
    lines=["REVIEW FINDINGS"]
    lines.extend("• "+w for w in report["warnings"])
    if not report["warnings"]: lines.append("No structural warnings. Manual visual review remains required.")
    native=report.get("native_checks") or {}
    lines.extend(["","NATIVE CHECKS"])
    if not native: lines.append("No layout/preset assertions in this diagnostic report." if any(report.get(k) for k in ("stress_review","leak_review","compat_review","pointer_review","build_review","audio_ab","perf_regression","repair_campaign","external_host","reaper_session")) else "Native quality checks were not supplied by this renderer.")
    for name,row in native.items():
        if not name.startswith(("menu","presets","performance","layout")) or not isinstance(row,dict): continue
        label=name.replace("_"," ").title()
        status="PASS" if row.get("passed") is True else "FINDING" if row.get("passed") is False else "UNVERIFIED"
        detail=""
        if name.startswith("layout"):
            detail=f"{len(row.get('targets',[]))} targets  |  {len(row.get('issues',[]))} issues"
        elif name.startswith("menu"):
            detail=f"{row.get('assertions','—')} assertions"
        elif name.startswith("presets"):
            detail=f"{row.get('parameter_count','—')} parameters  |  max recall error {row.get('max_normalized_error','—')}"
        elif name.startswith("performance") and isinstance(row.get("p95_us"),(int,float)):
            detail=(f"{row.get('instances','—')} instance(s)  |  {row.get('sample_rate','—')} Hz / {row.get('block_size','—')} samples"
                    f"\n    P95 {row['p95_us']:.1f} µs  |  P99 {row.get('p99_us',0):.1f} µs  |  max {row.get('max_us',0):.1f} µs"
                    f"\n    Deadline misses {row.get('deadline_misses','—')}/{row.get('blocks','—')}  |  nonfinite {row.get('nonfinite_samples','—')}")
        lines.append(f"{status}  •  {label}   {detail}")
        for issue in row.get("issues",[]):
            lines.append(f"    {issue.get('kind','Issue')}: {issue.get('id','')}  {issue.get('rect','')}")
        for error in row.get("errors",[]): lines.append("    "+str(error))
    stress=report.get("stress_review")
    if stress:
        lines.extend(["","SUSTAINED NATIVE PLAYBACK","PASS" if stress.get("passed") else "FINDING"])
        row=stress.get("native") or {}
        lines.append(f"{row.get('instances','—')} instances  |  {row.get('sample_rate','—')} Hz / {row.get('block_size','—')} samples")
        lines.append(f"Callback P95 {row.get('p95_us',0):.1f} µs  |  maximum {row.get('max_us',0):.1f} µs")
        lines.append(f"Budget misses {row.get('deadline_misses','—')}/{row.get('blocks','—')}  |  late wakes {row.get('late_wakeups','—')}")
        lines.append(f"Editor opens/closes {row.get('editor_opens','—')}/{row.get('editor_closes','—')}  |  nonfinite samples {row.get('nonfinite_samples','—')}")
        if row.get("thread_cpu_available"):
            lines.append(f"Audio-thread CPU P95 {row.get('cpu_p95_us',0):.1f} µs  |  max {row.get('cpu_max_us',0):.1f} µs")
            lines.append(f"CPU budget misses {row.get('cpu_budget_misses',0)}  |  wall-only {row.get('wall_only_budget_misses',0)}  |  GUI overlap {row.get('gui_operation_budget_misses',0)}")
        lines.append(f"Editor: {row.get('editor_mode','cycle')}  |  rack: {row.get('rack_variant','full')}")
        for event in row.get("overrun_events",[])[:5]:
            lines.append(f"  Block {event['block']}: wall {event['wall_us']:.1f} µs, CPU {event['cpu_us']:.1f} µs")
        memory=stress.get("memory") or {}
        lines.append("RSS: "+str(memory.get("status","unverified")))
        if isinstance(memory.get("delta_mib"),(float,int)):lines.append(f"Median RSS change {memory['delta_mib']:+.2f} MiB")
        lines.extend([str(stress.get("build_note","Compiler optimization not declared")), "Source: "+str(stress.get("source_commit","unverified")), "Paced synthetic audio; not real-time DAW playback or leak certification."])
    leak=report.get("leak_review")
    if leak:
        lines.extend(["","ALLOCATION-LEVEL AUDIT","PASS" if leak.get("passed") else "FINDING"])
        for name,row in leak.get("controls",{}).items():lines.append(f"Control {name}: {row.get('status','unknown')}")
        result=leak.get("native") or {}
        lines.append("Native process: "+str(result.get("status","unverified")))
        if result.get("bytes") is not None:lines.append(f"Reported {result['bytes']} bytes in {result.get('allocations','?')} allocations")
        lines.append(str(leak.get("scope","Sanitizer coverage limited")))
    compat=report.get("compat_review")
    if compat:
        rows=compat.get("fixtures",[])
        lines.extend(["","HISTORICAL STATE COMPATIBILITY",f"{sum(x.get('passed') is True for x in rows)}/{len(rows)} fixtures passed"])
        for row in rows:
            lines.append(f"Factory {row.get('factory','?')}  |  {'PASS' if row.get('passed') else 'FINDING'}  |  {row.get('old_parameter_count','—')} old IDs / {row.get('new_parameter_count','—')} restored  |  max error {row.get('max_error','—')}")
            for key in ("missing_ids","mismatched_ids","metadata_mismatches"):
                if row.get(key):lines.append(f"  {key}: {', '.join(map(str,row[key][:12]))}")
    pointer=report.get("pointer_review")
    if pointer:lines.extend(["","NATIVE INPUT","PASS" if pointer.get("passed") else "FINDING","Source: "+str(pointer.get("source_commit","unverified"))])
    build=report.get("build_review")
    if build:lines.extend(["","CACHED NATIVE BUILD","PASS" if build.get("passed") else "FINDING",str(build.get("error","Native build and audit completed")),str(build.get("compiler_flags",{}))])
    ab=report.get("audio_ab")
    if ab:
        m=ab.get("metrics",{})
        lines.extend(["","NATIVE AUDIO A/B","PASS" if ab.get("passed") else "FINDING",f"RMS delta: {m.get('rms_delta_db','—')} dB  |  relative error: {m.get('relative_error_db','—')} dB",f"Maximum sample error: {m.get('max_sample_error','—')}  |  correlation: {m.get('correlation','—')}",*ab.get("findings",[]),f"Baseline latency: {ab.get('baseline',{}).get('latency_samples','—')} samples  |  candidate: {ab.get('candidate',{}).get('latency_samples','—')} samples", "Matched input; no automatic gain or latency correction. Listening review required."])
    perf=report.get("perf_regression")
    if perf:
        lines.extend(["","PERFORMANCE REGRESSION","PASS" if perf.get("passed") else "FINDING / NOT ACCEPTED"])
        for label in ("baseline","candidate"):
            row=perf.get(label,{})
            lines.append(f"{label.title()}: {row.get('runs','?')} runs; {row.get('deadline_misses','?')} misses / {row.get('blocks','?')} blocks")
        for k,row in perf.get("changes",{}).items():
            change=row.get("percent")
            lines.append(f"{k}: {change:+.2f}% (limit {row['limit_percent']}%)" if isinstance(change,(int,float)) else k+": unverified")
        lines.extend(perf.get("findings",[]));lines.append(perf.get("scope",""))
    campaign=report.get("repair_campaign")
    if campaign:
        lines.extend(["","REPAIR CAMPAIGN","Candidate: "+str(campaign.get("selected_candidate") or "none accepted")])
        for trial in campaign.get("trials",[]):lines.append(f"{trial['id']}: {'PASS' if trial.get('passed') else 'FINDING'}")
    host=report.get("external_host")
    if host:
        n=host.get("native") or {};lines.extend(["","INDEPENDENT VST3 HOST", "PASS" if host.get("passed") else "FINDING"])
        lines.append(f"{n.get('plugin','Unknown plugin')}  |  {n.get('instances','—')} instances  |  {n.get('sample_rate','—')} Hz / {n.get('block_size','—')} samples")
        lines.append(f"Editor opened/closed: {n.get('editor_opens','—')}/{n.get('editor_closes','—')}  |  deadline misses: {n.get('deadline_misses','—')}/{n.get('blocks','—')}")
        lines.append(f"State parameters checked: {n.get('state_parameters_checked','—')} / {n.get('state_parameters_expected','—')}  |  mismatches: {n.get('state_parameter_failures','—')}")
        for item in n.get("state_mismatches",[])[:12]:lines.append(f"  {item.get('name','?')} [{item.get('id','?')}]: {item.get('saved','—')} → {item.get('restored','—')}")
        if isinstance(n.get("max_editor_open_and_settle_ms"),(int,float)):lines.append(f"Slowest open + settle: {n['max_editor_open_and_settle_ms']:.1f} ms  |  close: {n.get('max_editor_close_ms',0):.1f} ms")
        lines.extend(host.get("findings",[]));lines.append("Actual external VST3 binary. Synthetic paced processing; not a DAW or physical audio device.")
    reaper=report.get("reaper_session")
    if reaper:
        n=reaper.get("native") or {};lines.extend(["","REAPER DISPOSABLE HOST SESSION", "PASS" if reaper.get("passed") else "FINDING", str(n.get("host_version","unverified"))])
        lines.append(f"Audio device: {n.get('audio_mode','—')}  |  {n.get('sample_rate','—')} Hz / {n.get('block_size','—')} samples")
        lines.append(f"Editor opened/closed: {n.get('editor_opens','—')}/{n.get('editor_closes','—')}  |  project reopened: {n.get('project_reopened',False)}")
        lines.extend(reaper.get("findings",[]));lines.append("Actual REAPER dummy-device session; never FL Studio or physical-device certification.")
    lines.extend(["","ANIMATION SEQUENCES"])
    for s in report["sequences"]:
        lines.append(f"{s['name']}  |  {s['frames']} frames  |  {s['unchanged_transitions']} unchanged transitions"
                     f"\n    Longest capture gap {s['max_capture_gap_ms']:.1f} ms; {s['long_capture_gaps']} above threshold")
    if not report["sequences"]: lines.append("No sequence manifest.")
    for name,m in report.get("process_monitors",{}).items():
        lines.append(f"{name}  |  {m['elapsed_s']:.2f} s  |  peak sampled RSS {m['peak_sampled_rss_sum_bytes']/1048576:.1f} MiB  |  observed CPU {m['observed_cpu_s']:.2f} s")
    diagnostic=host or reaper or stress or leak or pointer or build or perf or ({"source_commit":campaign.get("baseline_commit")} if campaign else {}) or (compat.get("new",{}) if compat else {}) or (ab.get("provenance",{}).get("new",{}) if ab else {})
    provenance=native or diagnostic or report.get("capture_provenance",{})
    lines.extend(["","PROVENANCE & LIMITATIONS",str(provenance.get("build_note","Compiler settings not supplied in this report.")),
                  "Source marker: "+str(provenance.get("source_commit","unverified")),
                  "Offline callback timing is not real-time DAW CPU. Capture timing is not display FPS.",
                  "Manual visual review, physical host checks and release verification remain separate."])
    return "\n".join(lines)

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
