# First native reference validation — 2026-12-01

## Exact inputs
- External reference: darks7ven-code/Series-500-Modular-Rack commit 05dd75d77ed9dd8e99b8936b483f955610ac40f4, retrieved for private local evaluation. No third-party code or screenshot is committed to Quick4.
- JUCE 8.0.15 commit 91ad83ae34a81e0833b1a2b0866f54846370ae53; dependency workflow run 46789602270, artifact 15561236086, outer ZIP SHA256 d548fc4231b680ecfae326041e6069b4cf2fac6a49c5d0420389f8af5cf07887. Internal SHA256SUMS verified.
- Debian 13 amd64 SDK workflow run 46790042937, artifact 15560741672, outer ZIP SHA256 8b07673694669660940a9bd808f9c8abeb4f37eed04be42260a519a79d206093. All .deb checksums verified, extracted into isolated prefix; no system libraries or DNS overwritten.
- Restored existing Quick4 8.0.12 source cache: Skell Preset run 46707657027, artifact 15518798648. Outer ZIP SHA256 635863f6d0787e7a8e86e68a7036781f08eb22c4993ba57593f2b195927a4c9d. Library caches hold the dependencies privately, not the public repo.

## Results
- Clean upstream Snapshot target compiled offline with Clang 17 and Ninja. First launch segfaulted before any capture; a backtrace located RackEditor::layoutForCount called by resized during the constructor before the module-panel array was populated.
- Minimal **local-only** repair: defer initial setSize until after the panels and attachments are constructed. No external DSP modification and no upstream patch submitted.
- Recompiled Snapshot and captured five original scenario PNGs at 900x900 using Xvfb. Additional local real-editor captures used the viewport to inspect Opto, FET, Pro EQ, Diode and Tube. Ten distinct PNGs, all decoded and visually inspected (including contact sheet).
- Quick4 Scenario.h: five rack action/state assertions passed; 80 blocks of 512 samples at 48 kHz yielded finite output with nonzero meters; invalid probe configuration rejected; 20 real editor creation/snapshot/deletion cycles completed with zero errors. The first lifecycle test exposed missing JUCE host notification; fixed with an RAII deleter calling editorBeingDeleted before delete. Feature-detected modern/legacy creation API compiled warning-free on 8.0.15 and passed syntax checking with 8.0.12.
- Tested header Git blob b1461919d5bc7577e1ed2c4c7de547395d70d776.
- Visual audit: newest reference uses a vertical scrollable rack; header meters overlap the output knob/text, controls are spread over oversized panels and header scrolls away. Use model-specific hardware identities as design research, not the layout or code as a production dependency.

## Repeatable isolated SDK setup
Verify checksums before extracting; on Debian 13 amd64 only. Extract .deb packages using dpkg-deb -x into a new prefix. Exclude libc6*, libc-dev*, linux-libc-dev*, libgcc-s1*, libstdc++6*, libstdc++-*-dev* and gcc-*-base*. For prefix O, set PKG_CONFIG_PATH to O/usr/lib/x86_64-linux-gnu/pkgconfig:O/usr/share/pkgconfig and PKG_CONFIG_SYSROOT_DIR to O. Set CPLUS_INCLUDE_PATH to O/usr/include:O/usr/include/freetype2:O/usr/include/x86_64-linux-gnu; C_INCLUDE_PATH to O/usr/include:O/usr/include/x86_64-linux-gnu; LIBRARY_PATH to O/usr/lib/x86_64-linux-gnu. No runtime core-library replacement. Configure native CMake with FETCHCONTENT_FULLY_DISCONNECTED=ON and FETCHCONTENT_SOURCE_DIR_JUCE pointing to exact recovered version. Build Snapshot with RACK_TOOLS=ON; execute via xvfb-run. This was the actual successful local build/capture route, not screenshot CI.

## Remaining verification
The generic Python adapter has passed its unit checks; the initial native reference used direct offline CMake and upstream Snapshot, not the generic adapter end-to-end. Real DAW windows, FL Studio, measured real-time CPU/latency, animation sequencing, other project integrations and full desktop app are not certified. Do not merge until reviewed.
