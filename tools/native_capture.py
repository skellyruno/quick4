#!/usr/bin/env python3
"""Offline local build and capture of real native editors; no generated previews."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

def run(args, **kwargs):
    return subprocess.run([str(x) for x in args], check=True, **kwargs)

def git(project, *args):
    return run(["git", "-C", project, *args], capture_output=True, text=True).stdout.strip()

def juce_version(path):
    cmake = (Path(path) / "CMakeLists.txt").read_text(encoding="utf-8")
    match = re.search(r"\bproject\s*\(\s*JUCE\b.*?\bVERSION\s+(\d+\.\d+\.\d+)", cmake, re.I | re.S)
    if not match:
        raise ValueError("Cannot determine JUCE version from its CMakeLists.txt")
    return match.group(1)

def project_pin(project):
    text = (Path(project) / "CMakeLists.txt").read_text(encoding="utf-8")
    declarations = re.findall(r"\bFetchContent_Declare\s*\(\s*JUCE\b([^)]*)\)", text, re.I | re.S)
    pins = {pin for declaration in declarations for pin in re.findall(r"\bGIT_TAG\s+[\"']?(?:refs/tags/|v)?(\d+\.\d+\.\d+)\b", declaration, re.I)}
    # Multi-dependency CMake files can be ambiguous: do not guess.
    return next(iter(pins)) if len(pins) == 1 else None

def select_juce(project, explicit, cache, required):
    detected = project_pin(project)
    if detected and required and detected != required:
        raise ValueError(f"Declared JUCE pin {detected} conflicts with requested {required}")
    required = required or detected
    if not required:
        raise ValueError("Pass --juce-version for ambiguous or indirect dependency pins")
    root = Path(explicit).expanduser() if explicit else Path(cache).expanduser() / required
    if juce_version(root) != required:
        raise ValueError(f"JUCE version mismatch: expected {required}, found {juce_version(root)} at {root}")
    return root.resolve(), required

def png_info(path):
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"Not a PNG: {path}")
    offset, width, height, count = 8, 0, 0, 0
    has_data = False
    while offset + 12 <= len(data):
        length = struct.unpack_from(">I", data, offset)[0]
        end = offset + 12 + length
        if end > len(data):
            raise ValueError(f"Truncated PNG: {path}")
        kind = data[offset+4:offset+8]
        body = data[offset+8:end-4]
        crc = struct.unpack_from(">I", data, end-4)[0]
        if zlib.crc32(kind + body) & 0xffffffff != crc:
            raise ValueError(f"PNG CRC failure: {path}")
        if count == 0:
            if kind != b"IHDR" or length != 13:
                raise ValueError(f"Invalid PNG header: {path}")
            width, height = struct.unpack_from(">II", body)
        count += 1
        if kind == b"IDAT":
            has_data = True
        if kind == b"IEND":
            if length or end != len(data) or not has_data or not (64 <= width <= 8192 and 64 <= height <= 8192):
                raise ValueError(f"Invalid PNG dimensions/data: {path}")
            return {"file": path.name, "width": width, "height": height,
                    "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        offset = end
    raise ValueError(f"Missing PNG end: {path}")

def validate(folder, expected):
    if not expected or len(set(expected)) != len(expected):
        raise ValueError("Expected unique scene filenames")
    if any(Path(n).name != n or not n.endswith(".png") for n in expected):
        raise ValueError("Scene names must be plain PNG filenames")
    found = {p.name for p in folder.glob("*.png")}
    if found != set(expected):
        raise ValueError(f"Missing/unexpected scenes: {sorted(found ^ set(expected))}")
    result = [png_info(folder / n) for n in expected]
    if len({r["sha256"] for r in result}) != len(result):
        raise ValueError("Identical PNG files across distinct expected scenes")
    return result

RACKSTRIP = ["0_empty.png", "A_neve_opto_fet.png", "B_api_ssl.png",
             "C_after_moves.png", "D_vocal_chain.png"]

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project", type=Path, required=True)
    p.add_argument("--build", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--juce", type=Path)
    p.add_argument("--cache", type=Path, default=Path.home()/".cache"/"quick4"/"juce")
    p.add_argument("--juce-version")
    p.add_argument("--target", required=True)
    p.add_argument("--enable", required=True, help="CMake option enabling the actual native renderer")
    p.add_argument("--protocol", choices=["manifest", "rackstrip"], default="manifest")
    p.add_argument("--scene", action="append", default=[], help="Expected PNG name for manifest protocol")
    p.add_argument("--define", action="append", default=[], help="Offline dependency overrides NAME=VALUE")
    p.add_argument("--jobs", type=int, default=2)
    p.add_argument("--display", choices=["xvfb", "native"], default="xvfb" if sys.platform.startswith("linux") else "native")
    a = p.parse_args(argv)
    project, build, output = (x.expanduser().resolve() for x in (a.project, a.build, a.output))
    try:
        if output.exists():
            raise ValueError("Choose a new output directory; existing evidence is never erased")
        if a.jobs < 1 or not re.fullmatch(r"[A-Za-z0-9_-]+", a.target) or not re.fullmatch(r"[A-Za-z0-9_]+", a.enable):
            raise ValueError("Invalid target, option or jobs")
        for tool in ["cmake", "ninja", "git"] + (["xvfb-run"] if a.display == "xvfb" else []):
            if not shutil.which(tool):
                raise ValueError(f"Missing tool: {tool}")
        revision = git(project, "rev-parse", "HEAD")
        if git(project, "status", "--porcelain", "--untracked-files=normal"):
            raise ValueError("Use a clean source checkout for exact-revision capture")
        if project in (build, output) or project in build.parents or project in output.parents:
            raise ValueError("Build/output must be outside source checkout")
        juce, version = select_juce(project, a.juce, a.cache, a.juce_version)
        defines = []
        for item in a.define:
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.+", item):
                raise ValueError(f"Invalid CMake define: {item}")
            key = item.split("=", 1)[0]
            if key in {"JUCE_PATH", "FETCHCONTENT_SOURCE_DIR_JUCE", "FETCHCONTENT_FULLY_DISCONNECTED", a.enable}:
                raise ValueError(f"Reserved CMake setting: {key}")
            defines.append("-D" + item)
        expected = RACKSTRIP if a.protocol == "rackstrip" else a.scene
        if not expected:
            raise ValueError("Specify expected --scene filenames")
        # RackStrip declares JUCE directly through FetchContent, not JUCE_PATH.
        juce_paths = [f"-DFETCHCONTENT_SOURCE_DIR_JUCE={juce}"]
        if a.protocol != "rackstrip":
            juce_paths.append(f"-DJUCE_PATH={juce}")
        run(["cmake", "-S", project, "-B", build, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
             "-DFETCHCONTENT_FULLY_DISCONNECTED=ON", *juce_paths, f"-D{a.enable}=ON", *defines])
        run(["cmake", "--build", build, "--target", a.target, "--parallel", a.jobs])
        suffix = ".exe" if os.name == "nt" else ""
        candidates = [p for p in build.rglob(a.target + suffix) if p.is_file() and os.access(p, os.X_OK)]
        if len(candidates) != 1:
            raise ValueError(f"Expected one native renderer, found {len(candidates)}")
        prefix = ["xvfb-run", "-a", "-s", "-screen 0 1920x1200x24"] if a.display == "xvfb" else []
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="quick4-", dir=output.parent) as temp:
            stage = Path(temp)
            if a.protocol == "rackstrip":
                if os.name == "nt":
                    raise ValueError("Upstream rack snapshot uses POSIX /tmp/snaps")
                scratch = Path("/tmp/snaps")
                # Atomic ownership; never delete an existing directory.
                scratch.mkdir()
                try:
                    run([*prefix, candidates[0]])
                    for name in expected:
                        shutil.copy2(scratch / name, stage / name)
                finally:
                    shutil.rmtree(scratch)
            else:
                run([*prefix, candidates[0], "--output", stage])
                # Existing Quick4 native runners emit a manifest.
                manifest = json.loads((stage / "manifest.json").read_text())
                if manifest.get("count") != len(expected) or {s["file"] for s in manifest["scenes"]} != set(expected):
                    raise ValueError("Native manifest does not match expected scenes")
                # Contact sheets are derived evidence, not separate scenes.
                contact = stage / "contact-sheet.png"
                if contact.exists():
                    contact.rename(stage / "contact-sheet.derived")
            scenes = validate(stage, expected)
            derived = stage / "contact-sheet.derived"
            if derived.exists():
                derived.rename(stage / "contact-sheet.png")
            if git(project, "rev-parse", "HEAD") != revision or git(project, "status", "--porcelain", "--untracked-files=normal"):
                raise ValueError("Source changed during capture")
            report = {"source_commit": revision, "juce_version": version,
                      "juce_cmake_sha256": hashlib.sha256((juce/"CMakeLists.txt").read_bytes()).hexdigest(),
                      "renderer": str(candidates[0]), "renderer_sha256": hashlib.sha256(candidates[0].read_bytes()).hexdigest(),
                      "scenes": scenes, "structural_validation": "passed",
                      "visual_review": "required", "dsp_validation": "not performed",
                      "host_validation": "not performed"}
            (stage/"quick4-report.json").write_text(json.dumps(report, indent=2)+"\n")
            shutil.copytree(stage, output)
        print(f"Captured {len(scenes)} native scenes; visual review required: {output}")
        return 0
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        print(f"Quick4 failed: {exc}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
