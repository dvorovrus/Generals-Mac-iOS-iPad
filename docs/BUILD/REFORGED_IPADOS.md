# Experimental Reforged iPadOS build

The opt-in Hub build embeds the native engine and a lightweight diagnostics framework. It adds a Metal and retail-layout check under **Diagnostics → Check Reforged graphics**. The standalone build remains available as a separate baseline.

## Source and rendering

The build pins [Reforged main at 2b331b2](https://github.com/olcayseygan/CnCGeneralsZH-Reforged/commit/2b331b2057577e158de724cb3d2b3fe574752bd2). The source identifies itself as v4.3.2. The published [v4.3.2 tag](https://github.com/olcayseygan/CnCGeneralsZH-Reforged/releases/tag/v4.3.2) is a different commit, `ab986646b3ab5a60e8379f775f945d5dc5eb4273`.

The Apple path uses the Reforged SDL3 GPU backend with Metal. Shader generators compile through glslang and SDL_shadercross with SPIRV-Cross to produce the Metal shader source at runtime. The Windows DX11 shader cache is specific to that backend. The build also uses Reforged's FreeType, miniaudio, and static FFmpeg Bink decoder path. It stages the upstream source overlay and skips downloadable art archives.

Reforged is GPL-3.0-or-later with EA's Section 7 terms. The bundle includes upstream notices, the port patch, and licenses selected from the libraries on the link line. Keep the matching source, port build scripts, and dependency sources available for any future distribution. [Upstream license](https://github.com/olcayseygan/CnCGeneralsZH-Reforged/blob/2b331b2057577e158de724cb3d2b3fe574752bd2/LICENSE.md) · [Upstream notices](https://github.com/olcayseygan/CnCGeneralsZH-Reforged/blob/2b331b2057577e158de724cb3d2b3fe574752bd2/NOTICE.md)

## Build the experimental Hub

An isolated [GitHub Actions workflow](../../.github/workflows/build-reforged-hub.yml) builds an unsigned combined Hub IPA when commits are pushed to `feature/reforged-ios` or when manually dispatched. It downloads the published Hub 1.4.15 shell only after verifying its pinned SHA-256, builds the engine and diagnostics frameworks and checks the finished IPA. This does not publish or sign a release.

On macOS with Xcode, the iPhoneOS SDK, CMake, Ninja, Python 3.11 or newer, and the upstream vendor tools, build the frameworks and use its printed `HubRuntime` directory when repackaging an unsigned Hub shell.

```sh
bash scripts/build/ios/build-reforged-ipados.sh --hub-engine
GX_REFORGED_HUB_RUNTIME=/absolute/path/to/HubRuntime \
  bash scripts/build/ios/package-launcher-fast.sh /absolute/path/to/hub-shell.ipa \
  /absolute/path/to/GeneralsHub-Reforged-experimental.ipa
```

The launcher opens the bundled `ReforgedDiagnostics.framework` on the active UIKit main thread and calls `GXReforgedProbeV1`. The shell owns the SDL UIKit bootstrap. The probe balances its SDL video reference, submits a Metal command buffer and waits for GPU completion. The graphics result is independent of the retail layout result.

The layout check uses absolute paths for the existing `Library/Application Support/GeneralsX/Hub/Mods/online/profile`, then the legacy `Documents/Mods/online/profile` if the managed directory is absent. When both directories are absent it checks `Documents/ReforgedRetail` for a manually supplied install. An existing Online directory with a layout mismatch reports the missing marker instead of silently checking another copy. The pinned validator checks for `INIZH.big` and a base Generals `Textures.big` in the supported locations. It checks presence only. The probe performs no archive mounts, file copies, migration, cwd changes, environment changes, or writes to the data. The Hub reports the separate Reforged resources directory and keeps gameplay disabled.

The engine framework in build `4f864816c` ran C++ static constructors inside `dlopen`. The registry's file-scope `AsciiString` started the legacy memory manager and its debug-log cleanup before the probe entry point. The iPad aborted in libsystem_malloc during path resolution. Catching an exception around the probe cannot intercept a loader-time abort.

The diagnostics build allows only the `installroot`, `wwlib`, and `wwdebug` static libraries. The build, packager and final IPA check use `verify-reforged-images.py` to inspect arm64 iPhoneOS platform, install names, runpaths, imports, exports and engine allocator symbols. The only private diagnostic dependency is the Hub's shared SDL, resolved from the framework's enclosing `Frameworks` directory. Shared SDL may only depend on system libraries. The inventory records SHA-256 and initializer sections. The workflow compares the build inventory against the extracted IPA and rejects the old runtime, bundled GameData, bundled profiles, BIG archives, and Windows mod executables. The packager still requires replacement SDL to export the complete shell SDL symbol set. Sign both embedded frameworks and the dylibs along with the app. The launcher opens only the diagnostics image. The bundled engine has no Hub gameplay entry until loader and lifecycle validation succeeds.

### Cloud resources

The existing cloud mod download and installer support a reserved `reforged` profile in the beta catalog with field `runtime: reforged-data-v1`. Its manifest must use the same value for `runtimeAdapter` and set `channel` to `beta`. The package may contain only the manifest and top-level `profile/Reforged*.big` archives. The Hub checks the BIGF header and the offline verifier checks member names and ranges. Use the existing generic gxmod builder with `--channel beta` on a directory of reviewed resources, then check it with `verify-gxmod.py --package-bytes ... --sha256 ...`. Verify the source and redistribution terms for every input, including any retail-derived art, before approving a package.

An experimental launcher accepts a release only when `GX_REFORGED_DATA_SHA256` and `GX_REFORGED_DATA_BYTES` were provided to the packaging command and exactly match the catalog and download. The installer stages resources in the isolated Hub `Mods/reforged/profile` directory. The runtime check reports their presence and leaves them unopened. The pinned upstream art selection includes retail-derived work and no reviewed archive was available for this change. Catalog version 64 contains no Reforged entry.

## Build the standalone baseline

On macOS with Xcode and the iPhoneOS SDK, CMake, Ninja, Python 3, and upstream's vendor tools available:

```sh
bash scripts/build/ios/build-reforged-ipados.sh
```

The script creates a fresh run folder under `build/reforged-ipados/`. It fetches the pinned source, applies the port patch, builds a host-native fingerprint generator and the ARM64 device runtime, and checks the executable's architecture, Mach-O platform, and dynamic dependencies before publishing the local app bundle. The output is an unsigned `Reforged-iPad.app`.

At runtime the app expects an authorized retail install copied to its own Files app folder under `GameData`. The upstream validator looks for `INIZH.big` and the base game's `Textures.big` in one of its supported layouts, such as `GameData/ZH_Generals/Textures.big`. The runtime uses that install as a read-only root and keeps its registry, options, and saves under its own Application Support directory. Input starts with SDL's touch-to-mouse mapping and the upstream mouse and keyboard path.

The iOS engine patch defers log rotation and pool override lookup until explicit startup. Static constructors can still allocate from the game pools, using their compiled defaults during bootstrap. Standalone startup validates the writable state directory before initializing the engine. When file logging is enabled, its destination is `Library/Application Support/Zero Hour Reforged/Logs` in the app container.

## Build the engine framework test app

```sh
bash scripts/build/ios/build-reforged-ipados.sh --engine-candidate
```

The local output is an unsigned `ReforgedEngineHarness.app`. Its SDL entry owns the UIKit bootstrap and opens the bundled `ReforgedEngine.framework` on the main thread. The framework exports `GXReforgedRunEngineV1`, which calls the full engine's `GameMain`. The separate app needs a clean authorized retail install in its own `Documents/GameData` and uses its own Application Support state directory. The harness keeps the framework loaded for the lifetime of the process and permits a single game invocation. The device test is to sign the app and both embedded images, launch it, enter a match and quit. Record where startup or exit fails and collect the device log. Run the existing Hub diagnostic build to test shared Online data presence in the Hub container.

The standalone CI workflow has an engine-harness matrix job configured to produce a separate `ReforgedEngineHarness-unsigned` IPA artifact alongside the image audit logs. This IPA must be signed before installation and uses its own bundle identifier; it must not replace the existing Game Hub. The audit checks arm64 iPhoneOS images, install names, runpaths, private dependency closure, the versioned export and linked `GameMain`. It rejects code signatures on the staged harness and engine image and records initializer sections for inspection. The Hub packager accepts the engine only from the opt-in build and checks the exact framework path, export, game entry and dependency closure. Hub packages omit the harness and overlay.

## Device validation

Standalone GitHub run [46181253294](https://github.com/dvorovrus/Generals-Mac-iOS-iPad/actions/runs/46181253294) built the earlier unsigned baseline. Hub run [46249202940](https://github.com/dvorovrus/Generals-Mac-iOS-iPad/actions/runs/46249202940) built and verified the diagnostics IPA at `51834b542`. The iPad owner reported a successful Metal probe, a recognized Online retail layout, and a Zero Hour + Online match that they ended manually. Baseline run [46262561798](https://github.com/dvorovrus/Generals-Mac-iOS-iPad/actions/runs/46262561798) built the standalone and engine-harness IPAs. The engine still needs device validation in the Hub.

1. Sign the experimental IPA with the same bundle ID and signing identity used for the installed Hub. Install it as an update so it can access the same app container.
2. Open **Diagnostics → Check Reforged graphics** with the installed Online data in place. Record the Metal result, layout result and data source. Repeat after backgrounding and foregrounding the app.
3. On a separate test install without Online data, check that the probe reports the manual fallback and missing folder, then repeat with a recognized authorized manual layout if available.
4. Launch Zero Hour and an installed legacy mod through their existing routes. Confirm their data remains available. The Reforged profile must remain blocked from the legacy engine launch path.

## Gameplay boundary

The pinned `Main/PosixMain.cpp` includes `SDL_main.h` and is a standalone process entry. On iPad the Hub already has the UIKit and SDL bootstrap. The standalone port sets `ZH_USER_DATA_DIR` and SDL touch hints. The upstream main also installs crash handlers, sets the locale, changes cwd, sets process-lifetime POSIX overlays and read-only policy, takes a single-instance lock, and enters synchronous `GameMain`. Its exception handlers route to `RELEASE_CRASH`. File-loss and startup failures in `GameEngine.cpp` and `Debug.cpp` can call `_exit`. Normal window release does not establish restartability. In particular, `shutdownMemoryManager` skips teardown after pre-main allocation, and debug initialization can register an `atexit` log writer. The iOS patch removes two pre-entry filesystem calls. Allocator symbol binding and the remaining engine initializers still require a device loader audit before enabling an engine preload in the Hub.

The Hub engine needs an explicit session context for its read-only retail root, reviewed Reforged overlay and separate writable Reforged state. `EarlyOptions.h` caches the user data directory on first access. `PosixMain.cpp` uses cwd as the retail root, and `Win32BIGFileSystem` enumerates top-level BIG files and gives `Patch*.big` an overwrite pass. The Online package builder merges parity data over the retail tree, including content under `GeneralsOnlineGameData`. The marker check cannot establish archive provenance, precedence or loose-file compatibility. The engine needs a filtered view of the existing files, with its archive order verified on the actual installed profile, to reuse the data without a second copy.

Make startup return errors to the host and unwind partially initialized subsystems. Convert synchronous gameplay and quit handling to a session the UIKit host can drive and stop on the main thread. Verify window, input, audio and foreground transitions and prove that quit, failed startup and a second launch all return control to Hub without terminating the process or corrupting the legacy engine's state. Keep the legacy engine and the Reforged session mutually exclusive until the shell can safely support the transition. The current probe exercises only the read-only data lookup and a scoped SDL/Metal session.
