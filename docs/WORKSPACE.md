# Quick4 development workspace

Save a local JSON profile once and run it repeatedly from the Workspace tab or CLI. Each job pins a native binary SHA-256 and a revision-marker file. The profile is deliberately local; do not commit private paths or audio.

```json
{
  "schema": 1,
  "jobs": [
    {
      "id": "preset-ui",
      "kind": "audit",
      "plugin": "skell-preset-vst",
      "origin": "artifact-replay",
      "binary": {
        "path": "/local/SkellPresetUIRenderer",
        "marker": "/local/PLUGIN_COMMIT",
        "revision": "replace with exact 40-character source commit",
        "sha256": "replace with exact 64-character executable SHA-256"
      },
      "extended": true
    }
  ]
}
```

Paths are relative to the profile file (or absolute). Use actual native binary checksums, never update a pinned hash automatically. Supported jobs: audit (Skelliere/Preset), stress (Skelliere), pointer (Linux source-Python), compat (old_binary + factories), leak (control + checksum). Native adapters and supported project revisions are the same as the underlying commands. All jobs require trusted local inputs.

```bash
python -m tools.workspace doctor --profile /local/workspace.json
python -m tools.workspace run --profile /local/workspace.json --output /local/new-run
python -m tools.workspace run --profile /local/workspace.json --output /local/retry --only preset-ui
```

Each run preserves the input profile, stage logs, process monitoring, native reports, screenshots and a workspace-result.json updated after each stage. Failed and blocked tests do not stop independent stages. Missing or changed binaries fail closed. A successful exit without an explicit passing native report is a failure. Select a saved run in the desktop, then select a stage to review its native evidence. Retrying creates a new output directory; previous passes are not copied into a retry. The workspace orchestrates existing local executables, not unattended source builds, does not download dependencies and does not certify physical FL Studio.

The legacy build router now refuses existing evidence folders and retains the existing CMake cache's optimization flags by default. Fresh caches default to diagnostic O0 for rapid UI captures; explicitly use --optimization release for normal release CMake flags, or diagnostic for O0. Neither constitutes a measured release build or DAW benchmark. Record actual cache flags in the build report.

## Cached source build + audit
A build-audit job validates a preconfigured offline CMake build directory, source-tree digest and revision marker, exact JUCE version/digest, any external FetchContent override pins, and the registered renderer target. It runs CMake build without deleting or replacing the cache, validates source/dependency trees again, records compiler flags and new renderer hash, then audits that binary. Current built-in build-audit profiles are Skelliere and Skell Preset. Example job fields: kind=build-audit, plugin, source={path,marker,revision,tree_sha256}, juce={path,version,tree_sha256}, build, renderer (relative to build), dependencies=[{path,tree_sha256}], parallel, save_test/extended, timeout. Obtain explicit tree pins with `python -m tools.cached_build tree-hash /local/source`. This tree hash ignores .git metadata but includes source files, rejects symlinks, and is not independently signed provenance. A cache must already be configured offline using the correct SDK and environment; this runner is not a sandbox or a universal dependency resolver. No production VST3 release certification.

Create a pinned audit profile from the desktop Skell audit tab with **Save workspace profile**, or use `python -m tools.workspace pin-audit --plugin skelliere-rack --renderer <binary> --commit-file <marker> --origin local-build --save-test --output <new.json>`. The explicit creation step records the actual binary SHA-256 and refuses an inconsistent user-supplied hash. Add another job with --append-from <existing.json> --id <unique-id>; write a new profile beside its original to preserve relative path semantics. Existing files are never overwritten. The Workspace table updates while tests run, failed jobs can be opened individually, and historical compatibility reports are readable even without PNGs.
