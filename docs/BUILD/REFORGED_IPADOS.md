# Experimental Reforged iPadOS build

The opt-in Hub build embeds Reforged in the same app and adds a Metal and retail-layout check under **Diagnostics → Check Reforged runtime**. The standalone build remains available as a separate baseline.

## Source and rendering

The build pins [Reforged main at 2b331b2](https://github.com/olcayseygan/CnCGeneralsZH-Reforged/commit/2b331b2057577e158de724cb3d2b3fe574752bd2). The source identifies itself as v4.3.2. The published [v4.3.2 tag](https://github.com/olcayseygan/CnCGeneralsZH-Reforged/releases/tag/v4.3.2) is a different commit, `ab986646b3ab5a60e8379f775f945d5dc5eb4273`.

The Apple path uses the Reforged SDL3 GPU backend with Metal. Shader generators compile through glslang and SDL_shadercross with SPIRV-Cross to produce the Metal shader source at runtime. The Windows DX11 shader cache is specific to that backend. The build also uses Reforged's FreeType, miniaudio, and static FFmpeg Bink decoder path. It stages the upstream source overlay and skips downloadable art archives.

Reforged is GPL-3.0-or-later with EA's Section 7 terms. The bundle includes upstream notices, the port patch, and licenses selected from the libraries on the link line. Keep the matching source, port build scripts, and dependency sources available for any future distribution. [Upstream license](https://github.com/olcayseygan/CnCGeneralsZH-Reforged/blob/2b331b2057577e158de724cb3d2b3fe574752bd2/LICENSE.md) · [Upstream notices](https://github.com/olcayseygan/CnCGeneralsZH-Reforged/blob/2b331b2057577e158de724cb3d2b3fe574752bd2/NOTICE.md)

## Build the experimental Hub

An isolated [GitHub Actions workflow](../../.github/workflows/build-reforged-hub.yml) builds an unsigned combined Hub IPA when commits are pushed to `feature/reforged-ios` or when manually dispatched. It downloads the published Hub 1.4.15 shell only after verifying its pinned SHA-256, builds the Reforged framework and checks the finished IPA. This does not publish or sign a release.

On macOS with Xcode, the iPhoneOS SDK, CMake, Ninja, Python 3, and the upstream vendor tools, build the runtime and use its printed `HubRuntime` directory when repackaging an unsigned Hub shell.

```sh
bash scripts/build/ios/build-reforged-ipados.sh --hub-runtime
GX_REFORGED_HUB_RUNTIME=/absolute/path/to/HubRuntime \
  bash scripts/build/ios/package-launcher-fast.sh /absolute/path/to/hub-shell.ipa \
  /absolute/path/to/GeneralsHub-Reforged-experimental.ipa
```

The framework exposes one versioned C function through a fixed app-bundle path. The shell owns the SDL UIKit bootstrap, and the framework and shell share the pinned SDL dylib. Packaging checks the shared library's install name and exported symbols before replacing the shell's SDL. The runtime initializes and releases an SDL video reference and submits a Metal command buffer. Its retail validator checks the user's authorized installation under `Documents/ReforgedRetail`. The probe leaves the working directory, environment, and existing game settings alone. Installation of this one Hub app requires signing its embedded framework and dylibs along with the app.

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

Standalone GitHub run [46181253294](https://github.com/dvorovrus/Generals-Mac-iOS-iPad/actions/runs/46181253294) built the unsigned baseline. The combined build still needs an iPhoneOS compile and link, packaging verification, and device testing. Verify repeated checks, returning to the launcher, foreground and background transitions, and legacy DXVK launches after the Reforged check.

Gameplay is gated. Upstream's normal startup, archive-loss and error paths can terminate the process, and its standalone entry changes process-wide state. Gameplay needs a recoverable initialization and shutdown path, an isolated Reforged save directory, verified rendering, audio, input and background behavior, and a tested return to Hub.
