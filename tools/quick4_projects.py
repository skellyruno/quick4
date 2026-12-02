#!/usr/bin/env python3
"""Skelly local UI router. Builds REAL plugin editors; never fabricates previews.

No GitHub Actions are used for screenshots. For a fresh source change a locally
compiled JUCE renderer is required. Windows VST3/DSP validation is independent.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

# Each entry is a real, opt-in CMake target in that repository.
# "wired" means code exists; it does NOT imply the local C++ build was tested.
PROJECTS = {
    "skelliere-rack": {
        "target": "SkelliereRackUIRenderer", "option": "SKELLIERE_BUILD_UI_RENDERER",
        "core_dependency": "", "status": "native-profile-wired", "extra": [],
    },
    "skell-master-vst": {
        "target": "SkellyMasterUIRenderer",
        "option": "SKELLY_MASTER_BUILD_UI_RENDERER",
        "core_dependency": "SKELLCORESHARED",
        "status": "locally-verified",
        "extra": [],
    },
    "skelltune-mini": {
        "target": "SkellyTuneQuick4",
        "option": "SKELLY_BUILD_UI_QUICK4",
        "core_dependency": "SKELLCORESHARED",
        "status": "locally-verified",
        "extra": ["SKELLY_BUILD_PLUGIN=ON", "SKELLY_BUILD_DSP_TESTS=OFF"],
    },
    "skell-silence-vst": {
        "target": "SkellSilenceUIRenderer",
        "option": "SKELL_SILENCE_BUILD_UI_RENDERER",
        "core_dependency": "SKELLCOREPINNED",
        "status": "wired-needs-native-check",
        "extra": [],
    },
    "skell-deesser-vst": {
        "target": "SkellyDeEsserUIRenderer",
        "option": "SKELLY_DEESSER_BUILD_UI_RENDERER",
        "core_dependency": "SKELLCORE_PATH",
        "status": "wired-needs-native-check",
        "extra": [],
    },
    "skell-preset-vst": {
        "target": "SkellPresetUIRenderer",
        "option": "SKELL_PRESET_BUILD_UI_RENDERER",
        "core_dependency": "",
        "status": "wired-needs-native-check",
        "extra": ["SKELL_PRESET_PACKAGE_TESTS=OFF"],
    },
    "skell-fan-vst": {
        "target": "SkellFanQuick4",
        "option": "SKELLFAN_BUILD_UI_QUICK4",
        "core_dependency": "SKELLCORE",
        "status": "wired-needs-native-check",
        "extra": ["SKELLFAN_BUILD_TESTS=OFF"],
    },
    "skell-flang-vst": {
        "target": "SkellFlangUiSmoke",
        "option": "SKELLFLANG_BUILD_UI_SMOKE",
        "core_dependency": "",
        "status": "locally-verified",
        "extra": [],
    },
    "skell-choir-vst": {
        "target": "SkellyChoirQuick4",
        "option": "OMNICHOIR_BUILD_QUICK4",
        "core_dependency": "SKELLCORESHARED",
        "status": "verified-ci-local-replay-blocked",
        "runtime_bins": ["scrot", "openbox", "xprop"],
        "window_manager": True,
        "extra": [],
    },
}

def absolute(path: Path) -> Path:
    return path.expanduser().resolve()


def capture_command(runner: Path, output: Path, full: bool = False,
                   window_manager: bool = False) -> list[str]:
    arguments = [str(runner), "--output", str(output)]
    if full:
        arguments.append("--full")
    xvfb = ["xvfb-run", "-a", "-s", "-screen 0 1920x1200x24"]
    if not window_manager:
        return xvfb + arguments

    # JUCE's native X11 popup/window path requires a real window manager.
    # Headless Xvfb without one can fail in XChangeProperty with BadAtom (0).
    script = r"""
set -euo pipefail
openbox --sm-disable >/tmp/skell-quick4-openbox.log 2>&1 &
wm_pid=$!
trap 'kill "$wm_pid" 2>/dev/null || true' EXIT
wm_ready=0
for attempt in $(seq 1 30); do
    if xprop -root _NET_SUPPORTING_WM_CHECK 2>/dev/null | grep -q 'window id'; then
        wm_ready=1
        break
    fi
    sleep 0.1
done
if [ "$wm_ready" -ne 1 ]; then
    cat /tmp/skell-quick4-openbox.log >&2 || true
    echo "Quick4 requires a running X11 window manager" >&2
    exit 1
fi
exec "$@"
"""
    return xvfb + ["bash", "-euo", "pipefail", "-c", script, "_"] + arguments


def main() -> int:
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--list",action="store_true",help="List registered UI renderer targets")
    p.add_argument("--plugin",choices=sorted(PROJECTS))
    p.add_argument("--project",type=Path,help="Local plugin source checkout")
    p.add_argument("--juce",type=Path,help="Local JUCE source checkout pinned by the selected plugin")
    p.add_argument("--skellcore",type=Path,help="Local pinned SkellCore source checkout")
    p.add_argument("--output",type=Path,default=Path("quick4-local"))
    p.add_argument("--build",type=Path,help="Separate native build directory")
    p.add_argument("--jobs",type=int,default=1)
    p.add_argument("--optimization",choices=["reuse","diagnostic","release"],default="reuse",help="Reuse existing CMake flags, or explicitly select fast diagnostic O0 / normal release")
    p.add_argument("--full",action="store_true",help="Explicit deep audit, not Quick4")
    p.add_argument("--define",action="append",default=[],
                   help="Additional CMake NAME=VALUE (repeatable)")
    args=p.parse_args()
    if args.list:
        for key,item in sorted(PROJECTS.items()):
            print(f"{key}: {item['target']} [{item['status']}]")
        return 0
    if not args.plugin or not args.project or not args.juce:
        p.error("--plugin, --project and --juce are required unless --list")
    cfg=PROJECTS[args.plugin]
    project,juce,output=map(absolute,[args.project,args.juce,args.output])
    build=absolute(args.build) if args.build else project/".skell-ui-local"
    core=absolute(args.skellcore) if args.skellcore else None
    if output.exists():p.error("Choose a new evidence directory; previous captures are immutable")
    if output==project or project in output.parents:p.error("Keep capture evidence outside source checkout")
    for label,path in [("plugin",project/"CMakeLists.txt"),
                       ("JUCE",juce/"CMakeLists.txt")]:
        if not path.is_file():
            p.error(f"Missing {label} source: {path}")
    coredep=cfg["core_dependency"]
    if coredep and (core is None or not (core/"SkellCore"/"CMakeLists.txt").is_file()):
        p.error("This plugin needs --skellcore pointing to a local repo with SkellCore/CMakeLists.txt")
    for binary in ("cmake","ninja","xvfb-run", *cfg.get("runtime_bins", [])):
        if not shutil.which(binary):
            p.error(f"{binary} is required for a local real-JUCE screenshot")
    extra=cfg["extra"]+args.define
    for value in extra:
        if "=" not in value or not value.split("=",1)[0].replace("_","").isalnum():
            p.error("Invalid --define: "+value)
    cmake=["cmake","-S",str(project),"-B",str(build),"-G","Ninja",
           "-DCMAKE_BUILD_TYPE=Release",

           f"-DJUCE_PATH={juce}", "-DFETCHCONTENT_FULLY_DISCONNECTED=ON",f"-D{cfg['option']}=ON"]
    cache=build/"CMakeCache.txt"
    if args.optimization=="diagnostic" or (args.optimization=="reuse" and not cache.exists()):
        cmake+=["-DCMAKE_CXX_FLAGS_RELEASE=-O0 -DNDEBUG","-DCMAKE_C_FLAGS_RELEASE=-O0 -DNDEBUG"]
    elif args.optimization=="release":
        cmake+=["-UCMAKE_CXX_FLAGS_RELEASE","-UCMAKE_C_FLAGS_RELEASE"]
    if coredep=="SKELLCORE_PATH":
        cmake.append(f"-DSKELLCORE_PATH={core/'SkellCore'}")
    elif coredep:
        cmake.append(f"-DFETCHCONTENT_SOURCE_DIR_{coredep}={core}")
    cmake += ["-D"+value for value in extra]
    started=time.perf_counter()
    try:
        subprocess.run(cmake,check=True)
        subprocess.run(["cmake","--build",str(build),"--target",cfg["target"],
                        "--parallel",str(max(1,args.jobs))],check=True)
        runners=[x for x in build.rglob(cfg["target"])
                 if x.is_file() and os.access(x,os.X_OK)]
        if len(runners)!=1:
            raise RuntimeError(f"Expected one genuine UI executable; found {len(runners)}")
        output.mkdir(parents=True,exist_ok=False)
        cmd=capture_command(runners[0], output, args.full,
                            cfg.get("window_manager", False))
        subprocess.run(cmd,check=True)
        manifest=json.loads((output/"manifest.json").read_text())
        entries=manifest.get("scenes",[])
        if len(entries)!=(manifest.get("count")):
            raise RuntimeError("Invalid scene count in actual renderer manifest")
        if not args.full and len(entries)!=(6 if args.plugin=="skelliere-rack" else 4):
            raise RuntimeError("Quick4 native manifest count mismatch")
        expected={"contact-sheet.png"}|{entry["file"] for entry in entries}
        found={x.name for x in output.glob("*.png")}
        if (not expected.issubset(found) if args.plugin=="skelliere-rack" else expected!=found):
            raise RuntimeError("Missing or stale UI screenshots: "+repr(expected^found))
        for item in entries:
            frame=output/item["file"]
            if frame.stat().st_size<1024 or item["width"]<64 or item["height"]<64:
                raise RuntimeError("Blank/invalid screenshot: "+item["file"])
        source_hash=hashlib.sha256((project/"CMakeLists.txt").read_bytes()).hexdigest()
        report={
            "passed":True, "plugin":args.plugin,"source":str(project),
            "renderer":str(runners[0]),"quick4":not args.full,
            "screenshots":len(entries),"elapsed_seconds":round(time.perf_counter()-started,3),
            "cmake_sha256":source_hash,
            "renderer_status":cfg["status"],
            "optimization_requested":args.optimization,
            "compiler_flags":[line for line in cache.read_text(encoding="utf-8",errors="replace").splitlines() if line.startswith(("CMAKE_CXX_FLAGS_RELEASE:","CMAKE_C_FLAGS_RELEASE:"))],
            "caveat_build":"UI capture build; do not use its flags to infer release DSP performance",
            "caveat":"Not Windows VST3 or FL Studio validation",
        }
        (output/"local-build-report.json").write_text(json.dumps(report,indent=2)+"\n")
        print(f"PASS: {args.plugin} compiled locally, {len(entries)} actual JUCE screenshots -> {output}")
        return 0
    except (subprocess.CalledProcessError,RuntimeError,OSError,ValueError,KeyError) as error:
        print(f"FAILED {args.plugin}: {error}",file=sys.stderr)
        return 1

if __name__=="__main__":
    sys.exit(main())
