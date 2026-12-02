# Native timing and allocation diagnostics

Use the existing pinned JUCE/build cache. The test-only Skelliere probe accepts `--editor-mode cycle|static|none` and `--rack-variant full|without-tune` through `tools.stress_session`. The latter removes Tune only from a disposable Clean Studio test rack before prepare, not from a factory preset or shipping code. Record build settings with `--build-note`. The probe measures thread CPU time where CLOCK_THREAD_CPUTIME_ID is supported, separately from wall duration. It records up to 128 offending blocks, per-instance CPU time, overlap with editor construction/destruction/capture, scheduler reanchors and counts; excess records are explicitly marked truncated. An overlap is not causation; wall-only delay may be descheduling, waiting or instrumentation overhead. Windows thread CPU attribution is unavailable in this implementation. No editor screenshots are required for processor-only reports.

For allocation-level diagnostics, configure the existing probe target with `-DQUICK4_LEAK_SANITIZER=ON` on Linux Clang/GCC, and build `Quick4SkelliereProbe` and `Quick4LeakControl`. Run:

```
python -m tools.leak_audit --binary <sanitized-probe> --control <sanitized-control> --commit-file <marker> --sha256 <probe-hash> --control-sha256 <control-hash> --output <new-folder> --seconds 8
```

The negative control must be clean and the positive control must report the deliberate 4096-byte leak. No custom suppressions. The native process must complete its real editor/audio lifecycle; sanitizer output and native stress status are retained separately. LeakSanitizer detects unreachable allocations at process exit, not reachable retained memory or callback allocation freedom. Timing with the sanitizer is diagnostic only. Do not run on a user's production project.

Visual repair contracts now record declared overlap pairs and clipping allowances. A repair plan may require `"require_contract":true`; older evidence without these fields is explicitly incomplete for strict coverage. Removing an assertion or changing a target to allow clipping fails the gate. This does not generate or apply source edits. All actual captures still require inspection.

## Local evidence (JUCE 8.0.12, Skelliere 1d2a4565d99417161921a9426b86ebc16fddfe04)

Hybrid diagnostic build: seven plugin source objects and probe O2, reused JUCE O0. No production code changed. Two instances, 96000 Hz, 256 samples, 5625 blocks per run. Initial cycle/static/none sessions reported 6/4/4 misses. Rebuilt with bounded event capture: full processor-only rack 4 misses (3 CPU-budget, 1 wall-only), P95 689.271 us; without Tune 1 CPU-budget miss, P95 208.892 us. No nonfinite samples or clipping in either. Overruns occurred throughout playback, not only at start. The off Tune slot still calls its engine to maintain delay and history; ablation does not establish that changing bypass implementation is safe or that all spikes originate there. No release/FL Studio conclusions. Actual cycle and static native snapshots captured and inspected.

LeakSanitizer: positive control found exactly 4096 bytes in 1 allocation; negative control clean. One real instance at 48 kHz/512, 750 paced blocks, 2 editor open/close cycles, no reported leaks, no nonfinite samples. This was a short exit-time allocation check, not long-session leak certification. Native Windows input and physical FL Studio testing remain outstanding.
