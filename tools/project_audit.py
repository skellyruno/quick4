"""Centralized, isolated capture/replay for Skelliere and Skell Preset."""
from __future__ import annotations
import argparse, hashlib, json, os, re, shutil, sys, tempfile
from pathlib import Path
from tools.native_capture import png_info
from tools.quality_review import review
from tools.process_monitor import run_monitored

PROFILES={
    "skell-deesser-vst":{
        "target":"SkellyDeEsserUIRenderer","option":"SKELLY_DEESSER_BUILD_UI_RENDERER",
        "required":[n+".png" for n in ("compact_split","compact_phrase","compact_preset_b","compact_frequency_high")],
        "aux_required":["contact-sheet.png"],"save_check":False},
    "skell-separator-vst":{
        "target":"SkellSeparatorUIRenderer","option":"SKELL_BUILD_UI_RENDERER",
        "required":[n+".png" for n in ("compact-classical","compact-bypass","compact-voice-solo","compact-neural","standard-classical","large-classical","compact-guided-tour","large-guided-tour")],
        "aux_required":[],"save_check":False},
    "skell-spectre-vst":{
        "target":"SkellSpectreUIRenderer","option":"SKELL_BUILD_UI_RENDERER",
        "required":[f"{m}-{w}.png" for w in (704,880,1440) for m in ("basic","expert")]+[n+".png" for n in ("bypass-880","slot-b-880","selected-880","expert-bypass-704","tour-basic-704","tour-basic-880","tour-basic-1440","tour-expert-880")],
        "aux_required":["contact-sheet.png"],"save_check":False},
    "skelliere-rack":{
        "target":"SkelliereRackUIRenderer","option":"SKELLIERE_BUILD_UI_RENDERER",
        "required":["approved_studio.png","studio_edit.png","library_hidden.png","studio_midnight.png","guard_on.png","rack_70.png"],
        "aux_required":["fresh_empty.png","main_preset_menu.png"],
        "save_check":True},
    "skell-preset-vst":{
        "target":"SkellPresetUIRenderer","option":"SKELL_PRESET_BUILD_UI_RENDERER",
        "required":["obsidian-simple-100.png","obsidian-advanced-100.png","obsidian-module-picker-70.png","obsidian-mic-panel-70.png"],
        "aux_required":[],"save_check":False},
}

PRESET_PROTOCOLS=("current","legacy","legacy-extras")
RACK_PROTOCOLS=("current","legacy")
EXTENDED_PROFILES={"skell-preset-vst","skell-deesser-vst"}

def audit_profile(plugin, extended=False, preset_protocol="current", rack_protocol="current"):
    profile=dict(PROFILES[plugin])
    profile["args"]=[]
    profile["window_manager"]=False
    if rack_protocol not in RACK_PROTOCOLS:raise ValueError("Unknown Skelliere renderer protocol")
    if rack_protocol=="legacy":
        if plugin!="skelliere-rack" or extended:raise ValueError("Legacy Skelliere four-scene protocol does not support extended audit")
        profile.update(required=[n+".png" for n in ("approved_studio","studio_edit","library_hidden","studio_midnight")],aux_required=["contact-sheet.png"],save_check=False)
    if preset_protocol not in PRESET_PROTOCOLS:raise ValueError("Unknown Preset renderer protocol")
    if preset_protocol!="current":
        if plugin!="skell-preset-vst" or extended:raise ValueError("Legacy Preset protocol does not support the extended routing audit")
        profile["args"]=["--quick4"]
        if preset_protocol=="legacy-extras":
            profile["args"].append("--extras")
            profile["aux_required"]=[name+".png" for name in (
                "contact-sheet","obsidian-home-100","obsidian-studio-limiter-100",
                "obsidian-deuce-dmax-native-simple-100","obsidian-deuce-dmax-native-rack-100",
                "obsidian-deuce-v25-native-simple-100","obsidian-deuce-v25-native-7khz-100",
                "obsidian-alchemist-refined-trial-100","obsidian-alchemist-lighter-dynamics-100",
                "obsidian-alchemist-fast-compressor-blend-100","obsidian-alchemist-smooth-compressor-blend-100",
                "obsidian-alchemist-serial-dynamics-100","obsidian-rack-context-menu-100")]
    if extended and plugin=="skell-deesser-vst":
        profile["args"]=["--full"]
        profile["window_manager"]=True
        profile["required"]=[f"{size}_{mode}.png" for size in ("minimum","compact","medium","large","maximum") for mode in ("split","phrase")]+[f"compact_{name}.png" for name in ("wide","sidechain","bandpass","preset_b","disabled","threshold_low","threshold_high","frequency_high","keyboard_focus")]
        profile["aux_required"]=["contact-sheet.png","popup-filter.png","popup-preset.png","popup-settings.png","popup-contact-sheet.png"]
    elif extended:
        if plugin!="skell-preset-vst": raise ValueError("Extended audit unavailable for this profile")
        profile["args"]=["--aux-rack-audit","--extras"]
        profile["aux_required"]=[
            *(f"aux-racks-{w}.png" for w in (818,1168,1460)),
            *(f"aux-racks-right-{w}.png" for w in (818,1168,1460)),
            "obsidian-rack-context-menu-100.png","obsidian-history-undo-70.png","obsidian-history-redo-70.png",
            "library-list-100.png","library-grid-view-100.png","manage-library-100.png","my-presets-100.png",
            "match-style-70.png","match-done-100.png","match-refine-70.png"]
    return profile

def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
    return h.hexdigest()

def verify_manifest(folder,profile):
    data=json.loads((folder/"manifest.json").read_text(encoding="utf-8"))
    entries=data.get("scenes",[])
    names=[x["file"] for x in entries]
    if len(names)!=len(set(names)) or data.get("count")!=len(names) or set(names)!=set(profile["required"]):
        raise ValueError(f"Native manifest mismatch: {names}")
    found={}
    for item in entries:
        name=item["file"]
        if Path(name).name!=name or "/" in name or "\\" in name or not name.endswith(".png"): raise ValueError("Unsafe manifest filename")
        path=folder/name
        if path.is_symlink(): raise ValueError("Symlinked scene")
        row=png_info(path)
        if (row["width"],row["height"])!=(item["width"],item["height"]): raise ValueError("Scene dimensions differ from native manifest")
        found[name]=row
    if len({r["sha256"] for r in found.values()})!=len(found): raise ValueError("Distinct required scenes are identical")
    auxiliary=[]
    for path in sorted(folder.glob("*.png")):
        if path.name not in found:
            if path.is_symlink(): raise ValueError("Symlinked auxiliary capture")
            auxiliary.append(png_info(path))
    if not set(profile["aux_required"])<={r["file"] for r in auxiliary}: raise ValueError("Required actual menu/empty evidence missing")
    return list(found.values()),auxiliary

def prefix(window_manager=False):
    if sys.platform.startswith("linux"):
        if not shutil.which("xvfb-run"): raise ValueError("Linux needs Xvfb")
        cmd=["xvfb-run","-a","-s","-screen 0 1920x1200x24"]
        if not window_manager: return cmd
        for binary in ("openbox","xprop","bash"):
            if not shutil.which(binary): raise ValueError("Native dialog audit requires "+binary)
        script=r"""
set -euo pipefail
openbox --sm-disable >&2 &
wm=$!
trap 'kill "$wm" 2>/dev/null || true' EXIT
ready=0
for i in $(seq 1 50); do
    if xprop -root _NET_SUPPORTING_WM_CHECK 2>/dev/null | grep -q 'window id'; then
        ready=1
        break
    fi
    sleep .1
done
if [ "$ready" -ne 1 ]; then
    echo 'Private X11 window manager did not become ready' >&2
    exit 1
fi
"$@"
"""
        return cmd+["bash","-c",script,"quick4-wm"]
    if os.name=="nt": return []
    raise ValueError("Unsupported local renderer platform")

def audit(args):
    profile=audit_profile(args.plugin,args.extended,getattr(args,"preset_protocol","current"),getattr(args,"rack_protocol","current"));
    if args.save_test and not profile["save_check"]:raise ValueError("Selected protocol has no preset-save test")
    binary=args.renderer.expanduser().resolve()
    output=args.output.expanduser().resolve()
    revision=args.commit_file.read_text(encoding="utf-8-sig").strip()
    if not re.fullmatch("[a-f0-9]{40}",revision): raise ValueError("Invalid revision marker")
    actual=sha(binary)
    if actual!=args.renderer_sha256.lower(): raise ValueError("Renderer hash mismatch")
    if args.origin not in ("local-build","artifact-replay"): raise ValueError("Unknown provenance")
    # A caller-supplied marker/hash is evidence, not attestation of a build from source.
    output.mkdir(parents=True,exist_ok=False)
    result={"plugin":args.plugin,"source_commit":revision,"renderer_sha256":actual,
            "origin":args.origin,"renderer_args":profile["args"],"preset_protocol":getattr(args,"preset_protocol","current"),"rack_protocol":getattr(args,"rack_protocol","current"),"extended":args.extended,"source_attestation":"caller-supplied revision marker and verified binary hash",
            "visual_review":"required","host_validation":"not performed","passed":False}
    try:
        with tempfile.TemporaryDirectory(prefix="quick4-isolated-profile-") as temp:
            home=Path(temp); env=os.environ.copy()
            for k,sub in {"HOME":"","XDG_CONFIG_HOME":"config","XDG_DATA_HOME":"data","XDG_CACHE_HOME":"cache","APPDATA":"appdata","LOCALAPPDATA":"localappdata","USERPROFILE":""}.items():
                value=home/sub; value.mkdir(exist_ok=True); env[k]=str(value)
            result["profile_isolation"]="temporary environment directories; not a security sandbox"
            execution=run_monitored([*prefix(window_manager=profile["window_manager"]),binary,"--output",output,*profile["args"]],output/"renderer.log",output/"process-monitor.json",
                                    timeout=args.timeout,env=env,cwd=home)
            result["renderer_exit_code"]=execution["exit_code"]
            if execution["exit_code"] or execution["timed_out"]: raise RuntimeError("Native renderer failed or timed out; inspect renderer.log")
            scenes,aux=verify_manifest(output,profile)
            result["scenes"]=scenes; result["auxiliary_scenes"]=aux
            if args.save_test:
                if not profile["save_check"]: raise ValueError("This profile has no separate save-dialog test")
                capture=output/"managed-save-dialog.png"
                save=run_monitored([*prefix(window_manager=True),binary,"--preset-save-test",capture],output/"save-test.log",output/"save-monitor.json",timeout=args.timeout,env=env,cwd=home)
                if save["exit_code"] or save["timed_out"]: raise RuntimeError("Native preset-save test failed")
                result["managed_save_dialog"]=png_info(capture)
            if sha(binary)!=actual: raise RuntimeError("Renderer changed during audit")
            result["passed"]=True
    except (OSError,ValueError,RuntimeError,KeyError) as exc:
        result["error"]=str(exc)
    with (output/"quick4-report.json").open("x",encoding="utf-8") as f: json.dump(result,f,indent=2)
    if result["passed"]:
        report=review(output,args.baseline)
        with (output/"review.json").open("x",encoding="utf-8") as f: json.dump(report,f,indent=2)
    print(json.dumps({k:v for k,v in result.items() if k not in ("scenes","auxiliary_scenes")},indent=2))
    return 0 if result["passed"] else 1

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--plugin",choices=sorted(PROFILES),required=True)
    p.add_argument("--renderer",type=Path,required=True)
    p.add_argument("--commit-file",type=Path,required=True)
    p.add_argument("--renderer-sha256",required=True)
    p.add_argument("--origin",choices=["local-build","artifact-replay"],required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--baseline",type=Path)
    p.add_argument("--timeout",type=float,default=240)
    p.add_argument("--save-test",action="store_true")
    p.add_argument("--extended",action="store_true",help="Extended Preset or DeEsser audit")
    p.add_argument("--rack-protocol",choices=RACK_PROTOCOLS,default="current",help="Skelliere renderer generation; legacy supports four scenes and no preset-save test")
    p.add_argument("--preset-protocol",choices=PRESET_PROTOCOLS,default="current",help="Explicit renderer generation; legacy requires --quick4")
    try: return audit(p.parse_args(argv))
    except (OSError,ValueError,KeyError) as exc: print(f"Quick4 audit failed: {exc}",file=sys.stderr);return 1
if __name__=="__main__": raise SystemExit(main())
