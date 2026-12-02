# Skell ecosystem QC integration

The existing native renderer targets are the integration surface; no production processor, parameter or UI source changes. The centralized project audit replays a freshly built renderer or a revision-marked CI-built native runner in a temporary profile. It validates the current Skelliere six-scene manifest (plus genuine empty/preset-menu captures) and Skell Preset four-scene manifest; auxiliary captures are retained and validated separately. It can run Skelliere's real message-loop named-preset save suite. It records the caller's revision marker, SHA-256 checked executable, return code, sampled process-tree CPU/RSS and capture hashes. This is not a cryptographic build attestation; distinguish local builds and artifact replays.

```
python -m tools.project_audit --plugin skelliere-rack --renderer /local/build/SkelliereRackUIRenderer --commit-file /local/SOURCE_COMMIT.txt --renderer-sha256 <sha256> --origin local-build --output /local/new-evidence --save-test
python -m tools.project_audit --plugin skell-preset-vst --renderer /local/SkellPresetUIRenderer --commit-file /local/PLUGIN_COMMIT --renderer-sha256 <sha256> --origin artifact-replay --output /local/new-evidence
```

Existing CMake targets: SKELLIERE_BUILD_UI_RENDERER / SkelliereRackUIRenderer and SKELL_PRESET_BUILD_UI_RENDERER / SkellPresetUIRenderer. Use verified JUCE 8.0.12, pinned dependencies, offline CMake, and separate build directories. Capture a fresh local binary after editing source. For review run quality_review against the earlier evidence and inspect all actual frames; do not apply blind source patches from pixels. Native mouse API uses XTest only inside an explicit private Xvfb display; caller supplies coordinates and verifies real app state. The semantic review API checks explicit native text ink bounds, alignment and declared foreground/background colors; it is not OCR. The preset library records immutable local fixture bytes and normalized ID maps; requires a real processor restore to generate candidate values, and does not certify migration merely from bytes. Never commit private states.

## FL Studio gate (manual Windows host)

Use a verified Windows VST3 from the same commit, a disposable test project, and a copy of the factory/user presets. Run: load empty instance; open/close editor 50 times; select/save/duplicate/cancel presets; reopen project; verify exact rack and automation; play continuously for at least 30 minutes at 44.1/48/96 kHz with multiple instances; switch effects and unload plugin while audio plays; monitor crackles, CPU, memory and latency, including save and shutdown. Log FL Studio version, plugin binary SHA-256, audio interface/buffer, counts, timestamps, actual failures and whether save/reopen was verified. Do not automate on an owner's live project or infer DAW success from a headless test. No FL Studio runtime is provided here.

Windows packaging creates an experimental desktop executable via PyInstaller; the built executable must be launched on Windows separately for UI/DAW proof.

The desktop's **Skell audit** tab exposes both registered profiles, a binary origin selector, expected binary hash, revision marker, optional baseline and separate Skelliere save test. Process-monitor data appears in Test results. Windows short-form paths are resolved in dependency tests before comparison.

Linux named-preset dialog tests start a private Xvfb display with Openbox and verify the window manager before launching the renderer. The baseline renderer still uses the simpler offscreen display. This avoids X11 BadAtom failures without masking a plugin error.
