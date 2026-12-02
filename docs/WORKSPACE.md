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
