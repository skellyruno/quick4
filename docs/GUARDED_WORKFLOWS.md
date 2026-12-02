# Guarded repair and Windows host workflow

Quick4's repair runner applies a trusted agent-proposed patch in detached local Git worktrees. It does not generate unrestricted patches or automatically merge anything. Plan keys: exact baseline_commit, patch_sha256, allowed_paths (existing native source files under Source/src/include only), max_changed_lines (1–500), require_contract=true, resolve and scenes (see STRESS_AND_REPAIR). Execute:

```
python -m tools.repair_run --repo <clean-local-repo> --patch <trusted.patch> --plan <plan.json> --driver <trusted-executable> --output <fresh-external-folder>
```

The driver accepts --source, --output and --commit, builds that exact checkout using pinned cached dependencies outside the checkout, writes quality-native.json and real PNG scenes, and returns nonzero if the capture cannot complete. Layout findings in the baseline are not capture failure. The runner validates patch scope, both revision markers, clean worktrees, image integrity, visual assertion coverage, native checks previously passing, and image-change budgets. Both detached worktrees and logs are preserved, including failures. It is not a sandbox: use only a trusted local driver and proposed patch. No production checkout, branch or remote is changed. Visual human/agent inspection remains mandatory.

WindowsPointer uses Win32 SendInput, per-monitor DPI awareness, process identity, foreground checks and window hit-testing. It refuses input unless explicitly enabled for a disposable test process. The Windows native smoke test targets a small own-process Tk test window and checks real mouse opening, Escape cancellation and selection. It does not test JUCE or FL Studio. Run only in an isolated test desktop: python -m tools.windows_pointer --disposable-self-test. No screenshot CI. Windows hosted CI may not expose a usable interactive desktop; a failure must not be called a pass.

For actual FL Studio testing use `python -m tools.host_session new --plugin <name> --commit <sha> --binary <actual-VST3-module-file> --output <fresh-json>`. Copy a disposable project, use the exact hashed plugin binary, fill observations including the host/audio-device details, 50 editor cycles, preset save/cancel, project restore, automation, effect switching/unload, shutdown, and >=30 minutes at each listed sample rate with at least two instances. Then run `python -m tools.host_session check --report <json> --binary <same-file>`. This validates manual evidence completeness, never claims unattended DAW verification. Do not automate live projects.
