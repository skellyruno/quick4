# Quick4 — native editor lab

Quick4 is the independent orchestration and regression layer for Skell plugins. SkellCore owns shared JUCE rendering primitives; the real plugin processor/editor remains the source of truth.

## Existing projects
`python tools/quick4_projects.py --list` retains the original router and project contracts copied from SkellCore at 1588dc3b9592b19c21ace4eaf8fd49599ba503d0. Existing plugin repos are unchanged. Treat its historic status labels as historical, not verification of the current checkout. Use a separate fresh output folder (the legacy router replaces PNGs there).

## External native editor
Run a clean local checkout with a matching offline JUCE source tree, compiler, Ninja, platform headers and Xvfb on Linux. The standalone adapter disables FetchContent downloads, checks JUCE version, requires a clean Git revision, preserves old evidence, validates PNG structure/CRC and writes exact source revision and renderer hash. Cache directories are ~/.cache/quick4/juce/<version>; alternatively use --juce /path. Indirect pins require explicit --juce-version. Verify the source archive SHA and dependency commit separately; a CMake version is not proof of source identity.

Example for the public Series-500-Modular-Rack (no source imported; evaluate locally, do not redistribute without permission):
```bash
python tools/native_capture.py --project ~/src/Series-500-Modular-Rack --build ~/build/rackstrip --output ~/captures/rackstrip-01 --juce ~/cache/juce/8.0.15 --target Snapshot --enable RACK_TOOLS --protocol rackstrip
```
This uses the upstream snapshot executable and its five scenes. The upstream tool writes /tmp/snaps; Quick4 refuses to touch that path if it already exists. The upstream exact revision compiled locally with JUCE 8.0.15, but its unmodified editor crashed at construction; see docs/REFERENCE_VALIDATION.md. The screenshots and lifecycle checks were made after a minimal local-only initialization-order fix. For other renderers choose --protocol manifest and supply each --scene filename. For additional dependencies supply pinned local --define overrides.

## Test helpers
`include/quick4/Scenario.h` provides deterministic live-audio stimulus with finite-output checks, ordered interaction assertions, and editor open/close cycles. Call from the JUCE message thread with an already-prepared processor; integrate per-plugin adapters, settle message queues explicitly, and keep test code out of shipping callbacks. This is not host-level, click-coordinate, audio-quality, or timing verification. Existing SkellCore capture functions remain unchanged.

## Evidence
`python -m unittest discover -s tests -v` checks adapter logic with synthetic PNG fixtures only (not UI evidence). The CI job runs Python tests only, never generates screenshots. Inspect every actual PNG, fix defects and recapture; a structural PASS never constitutes visual approval. Native Windows VST3, FL Studio, performance, animation sequences and per-plugin rollout are still independent work.

## Dependency recovery
The pinned source-cache workflow packages only the original public JUCE source and its licenses, not third-party plugin code, binaries, screenshots, or private dependencies. Download the artifact, verify SHA256SUMS and DEPENDENCIES, then extract the archive into a dedicated directory and use --juce <directory>/juce. Linux development headers (including ALSA, FreeType, Xrandr, Xinerama, Xcursor, OpenGL and related requirements) are also available through the manual Debian 13 amd64 SDK cache workflow. Verify its SHA256SUMS, extract into an isolated prefix and exclude libc, Linux kernel headers and C++ runtime packages. See docs/REFERENCE_VALIDATION.md for the verified local setup. Do not replace core system libraries or DNS settings with a foreign overlay.

The dependency-cache workflows are manual-only after initial recovery, so routine PR checks do not redownload large dependencies.

## Quality Control Center
Launch `python -m tools.desktop` after installing `requirements.txt`. See [Quality Control integration](docs/QUALITY_CONTROL.md) for native layout assertions, menu state testing, animation sequences, preset round trips, offline callback profiling, image regression analysis and the desktop workflow.

## Skelliere and Skell Preset quality gates
See [ecosystem QC](docs/ECOSYSTEM_QC.md) for the pinned native renderer replay, preset-save suite, process monitoring, private Xvfb input, semantic assertions, local fixture library and FL Studio verification checklist.

## Development workspace
Use [the workspace profile workflow](docs/WORKSPACE.md) to run pinned native audit, stress, pointer, compatibility and allocation jobs in a single preserved evidence run.

## Ecosystem gates
See [local discovery, native audio A/B and evidence gates](docs/ECOSYSTEM_GATES.md).

## Reference and performance control
See [historical vault, matched performance and repair campaigns](docs/REFERENCE_AND_PERFORMANCE.md).

## Repository-wide adoption
See [the repository-local Quick4 standard](docs/REPOSITORY_STANDARD.md).
