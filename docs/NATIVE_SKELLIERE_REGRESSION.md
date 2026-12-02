# Native Skelliere regression adapter

Test-only CMake injection, no changes to production plugin targets. Configure a verified clean Skelliere checkout using the matching JUCE and offline dependencies; add -DCMAKE_PROJECT_INCLUDE=/absolute/quick4/integrations/skelliere/Probe.cmake and build Quick4SkelliereProbe. This target needs the same plugin features, build flags and source revision as the renderer. Run commands from the Quick4 checkout.

Pointer: python -m tools.skelliere_probe pointer --binary /path/to/probe --commit-file /path/to/SOURCE_COMMIT.txt --sha256 <binary-hash> --output /new/folder

Compatibility: python -m tools.skelliere_probe compat --old /path/to/old-probe --new /path/to/new-probe --old-commit /path/to/old-commit --new-commit /path/to/new-commit --old-sha256 <hash> --new-sha256 <hash> --output /new/folder

The pointer path starts private Xvfb plus Openbox, verifies nonblank native paint, sends actual XTest mouse events and Escape, checks popup visibility, cancel preservation, Clean Studio selection and clean shutdown. Coordinates are specific to this Skelliere menu revision; a layout change must be reviewed and adapted, not silently treated as success. Windows pointer automation and other menus remain separate. Generated screenshots are private local evidence.

The historical runner exports real JUCE host-state bytes from the old processor and restores them into a different seeded new processor. It checks every normalized parameter ID plus factory identity, rack types, enabled slots, artwork, editor scale and tune flats. Default fixtures 3, 7, 14. It does not imply user presets or FL Studio projects have been restored. Both binaries must be built with matching options. Keep state fixtures local; no private data committed.

Local validation: JUCE 8.0.12, Skelliere 21945290586e5a87541c1f55c9669ad83ac789e5 to 1d2a4565d99417161921a9426b86ebc16fddfe04. Three factory states each restored 3932/3932 IDs with zero normalized error and no metadata differences. Historical source archive SHA256 7d9f1d3b5039844c872de0bdfdabcab2a9d28a4cffbf5987401af138a02cc4db. Native adapter compiled with CMake; for the local experiment linked to cached renderer JUCE objects to avoid duplicate compilation; older processor/editor translation units and adapter rebuilt from verified older source, unchanged remaining objects reused (source/CMake/assets comparison). Clean Studio physical popup, cancel and selection passed on Linux. No DAW validation or native Windows input claim. Standalone CMake target's full link and CI at latest commit are separate checks.
