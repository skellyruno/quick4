# Independent VST3 host and real DAW testing

Quick4 can now exercise the actual compiled VST3, not only its in-process AudioProcessor. Build the test-only native host against the exact verified local JUCE 8.0.12 source:

```
cmake -S native/host -B /local/quick4-host-build -DJUCE_PATH=/local/verified/juce -DFETCHCONTENT_FULLY_DISCONNECTED=ON -DCMAKE_BUILD_TYPE=Release
cmake --build /local/quick4-host-build --config Release --target Quick4ExternalHost --parallel 2
python -m tools.external_host run --host <host-executable> --host-sha256 <sha256> --bundle <native-vst3-bundle> --module-sha256 <sha256> --commit-file <plugin-source-marker> --output <new-evidence-directory> --rate 48000 --block 512 --seconds 25 --instances 2 --cycles 5 --capture --build-note 'actual host and plugin compiler settings'
```

Linux uses a private Xvfb desktop and window manager for real editor capture. On Windows use a disposable desktop and `--disposable-desktop` (no screenshot capture in this adapter). The Windows host build path is not yet verified. The native target uses the JUCE VST3 host API and scans only the specified bundle, prepares stereo effect instances, provides paced original synthetic audio and transport position on a worker thread, opens and closes real hosted editor windows while processing, saves serialized state bytes, destroys instances and creates a new instance for recall. All automatable non-meta parameters are compared by index, hosted ID, name and normalized value. One parameter is deliberately changed before saving; a different value is set before restore. The test does not replace a full automation replay, actual project-format save, physical audio-device test, or FL Studio. Native wall-clock callback misses are strict failures; no DAW CPU inference from diagnostic O0 builds. The report records opening/settling, closing and instance teardown times, scheduler reanchors and exact binary/host/state hashes. Preserve failure evidence. A Program pseudo-parameter mismatch remains a finding rather than being silently excluded.

Workspace supports kind `external-host`. In addition to the standard binary pin (the native module), supply `bundle`, `host` (path, marker, revision, sha256), `build_note`, `rate`, `block`, `seconds`, `instances`, `cycles`, and optional `capture`. Windows explicitly requires `disposable_desktop:true`. The host module and bundle are not installed or copied into the user's plugin directory. Only trusted plugin code and host executables should be run. No sandbox security guarantee.

The existing physical FL Studio checklist remains strict; no independent host or alternative DAW result replaces it. REAPER is a separate test backend under development; use a licensed or official evaluation installation and an isolated dummy-device resource directory. No license-dialog bypass, no redistributing REAPER and no production project changes.
