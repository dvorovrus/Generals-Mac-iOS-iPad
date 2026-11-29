# Experimental Reforged iPadOS build

The opt-in Hub build embeds a lightweight diagnostics framework and adds a Metal and retail-layout check under **Diagnostics → Check Reforged graphics**. The standalone build remains available as a separate baseline.

## Source and rendering

The build pins [Reforged main at 2b331b2](https://github.com/olcayseygan/CnCGeneralsZH-Reforged/commit/2b331b2057577e158de724cb3d2b3fe574752bd2). The source identifies itself as v4.3.2. The published [v4.3.2 tag](https://github.com/olcayseygan/CnCGeneralsZH-Reforged/releases/tag/v4.3.2) is a different commit, `ab986646b3ab5a60e8379f775f945d5dc5eb4273`.

The Apple path uses the Reforged SDL3 GPU backend with Metal. Shader generators compile through glslang and SDL_shadercross with SPIRV-Cross to produce the Metal shader source at runtime. The Windows DX11 shader cache is specific to that backend. The build also uses Reforged's FreeType, miniaudio, and static FFmpeg Bink decoder path. It stages the upstream source overlay and skips downloadable art archives.

Reforged is GPL-3.0-or-later with EA's Section 7 terms. The bundle includes upstream notices, the port patch, and licenses selected from the libraries on the link line. Keep the matching source, port build scripts, and dependency sources available for any future distribution. [Upstream license](https://github.com/olcayseygan/CnCGeneralsZH-Reforged/blob/2b331b2057577e158de724cb3d2b3fe574752bd2/LICENSE.md) · [Upstream notices](https://github.com/olcayseygan/CnCGeneralsZH-Reforged/blob/2b331b2057577e158de724cb3d2b3fe574752bd2/NOTICE.md)

## Build the experimental Hub

An isolated [GitHub Actions workflow](../../.github/workflows/build-reforged-hub.yml) builds an unsigned combined Hub IPA when commits are pushed to `feature/reforged-ios` or when manually dispatched. It downloads the published Hub 1.4.15 shell only after verifying its pinned SHA-256, builds the diagnostics framework and checks the finished IPA. This does not publish or sign a release.

On macOS with Xcode, the iPhoneOS SDK, CMake, Ninja, Python 3, and the upstream vendor tools, build the diagnostics and use its printed `HubRuntime` directory when repackaging an unsigned Hub shell.

```sh
bash scripts/build/ios/build-reforged-ipados.sh --hub-runtime
GX_REFORGED_HUB_RUNTIME=/absolute/path/to/HubRuntime \
  bash scripts/build/ios/package-launcher-fast.sh /absolute/path/to/hub-shell.ipa \
  /absolute/path/to/GeneralsHub-Reforged-experimental.ipa
```

The launcher opens `ReforgedDiagnostics.framework` from the app bundle and calls its one versioned C function. The diagnostic links SDL and the upstream retail-layout validator with its POSIX file helpers. The shell owns the SDL UIKit bootstrap. The probe acquires and releases an SDL video reference, submits a Metal command buffer, and checks for the expected retail layout under `Documents/ReforgedRetail`. A passing Metal probe confirms command submission and completion. The retail result checks file presence, and Hub resource presence is reported separately. Gameplay stays disabled.

The engine framework in build `4f864816c` ran C++ static constructors inside `dlopen`. The registry's file-scope `AsciiString` started the legacy memory manager and its debug-log cleanup before the probe entry point. The iPad aborted in libsystem_malloc during path resolution for that cleanup. The diagnostic build excludes the engine and its startup code. Build and packaging checks enforce the diagnostic library set, inspect Mach-O loader sections and symbols for the unsafe engine allocator, and reject the old framework in the app. Ordinary C++ initializer sections in filesystem helpers are not inherently unsafe. The experimental packager continues to verify that the pinned SDL dylib exports every symbol exported by the shell's SDL before replacing it. Sign the embedded framework and dylibs along with the app.

### Cloud resources

The existing cloud mod download and installer support a reserved `reforged` profile with catalog field `runtime: reforged-data-v1`. Its archive must use the same value for `runtimeAdapter` in `manifest.json` and hold only top-level `profile/Reforged*.big` resources with the BIGF signature. Use the existing generic gxmod builder on a directory of reviewed resources, then check it with `verify-gxmod.py --package-bytes ... --sha256 ...`. Verify the source and redistribution terms for every input, including any retail-derived art, before approving a package.

An experimental launcher accepts a release only when `GX_REFORGED_DATA_SHA256` and `GX_REFORGED_DATA_BYTES` were provided to the packaging command and exactly match the catalog and download. The installer stages resources in the isolated Hub `Mods/reforged/profile` directory. The runtime check reports their presence and leaves them unopened. The pinned upstream art selection includes retail-derived work and no reviewed archive was available for this change. Catalog version 64 contains no Reforged entry.

## Build the standalone baseline

On macOS with Xcode and the iPhoneOS SDK, CMake, Ninja, Python 3, and upstream's vendor tools available:

```sh
bash scripts/build/ios/build-reforged-ipados.sh
```

The script creates a fresh run folder under `build/reforged-ipados/`. It fetches the pinned source, applies the port patch, builds a host-native fingerprint generator and the ARM64 device runtime, and checks the executable's architecture, Mach-O platform, and dynamic dependencies before publishing the local app bundle. The output is an unsigned `Reforged-iPad.app`.

At runtime the app expects an authorized retail install copied to its own Files app folder under `GameData`. The upstream validator looks for `INIZH.big` and the base game's `Textures.big` in one of its supported layouts, such as `GameData/ZH_Generals/Textures.big`. The runtime uses that install as a read-only root and keeps its registry, options, and saves under its own Application Support directory. Input starts with SDL's touch-to-mouse mapping and the upstream mouse and keyboard path.

## Validation still required

Standalone GitHub run [46181253294](https://github.com/dvorovrus/Generals-Mac-iOS-iPad/actions/runs/46181253294) built the unsigned baseline. The combined build still needs an iPhoneOS compile and link, packaging verification, and device testing. On iPad, run the check repeatedly with the retail directory absent and with a recognized layout. Confirm that it reports Metal, retail layout, and Hub resource presence separately, with gameplay disabled. Repeat after backgrounding and foregrounding the app. Then launch Zero Hour and installed mods through the Hub and confirm their resources remain available.

Gameplay is gated. Upstream's normal startup, archive-loss and error paths can terminate the process, and its standalone entry changes process-wide state. Gameplay needs a recoverable initialization and shutdown path, an isolated Reforged save directory, verified rendering, audio, input and background behavior, and a tested return to Hub.
