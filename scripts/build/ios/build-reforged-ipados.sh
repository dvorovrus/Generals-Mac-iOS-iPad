#!/usr/bin/env bash
# GeneralsX @build Codex 27/11/2026 Build the isolated Reforged device runtime.
# Build the optional Reforged ARM64 device app on a Mac with Xcode, CMake and Ninja.
# Usage: bash scripts/build/ios/build-reforged-ipados.sh [--hub-runtime|--engine-candidate|--hub-engine]
set -euo pipefail

hub_runtime=OFF
engine_candidate=OFF
hub_engine=OFF
case "${1:-}" in
  --hub-runtime) hub_runtime=ON ;;
  --engine-candidate) hub_runtime=ON; engine_candidate=ON ;;
  --hub-engine) hub_runtime=ON; hub_engine=ON ;;
  "") ;;
  *) echo "Usage: $0 [--hub-runtime|--engine-candidate|--hub-engine]" >&2; exit 2 ;;
esac
[[ $# -le 1 ]]

if [[ "$(uname -s)" != Darwin ]]; then
  echo "Reforged device builds require macOS and the Xcode iPhoneOS SDK." >&2
  exit 1
fi

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
port="$root/ios/reforged"
upstream=https://github.com/olcayseygan/CnCGeneralsZH-Reforged.git
revision=2b331b2057577e158de724cb3d2b3fe574752bd2
sdk="$(xcrun --sdk iphoneos --show-sdk-path)"
min_ios=16.0

mkdir -p "$root/build/reforged-ipados"
workspace="$(mktemp -d "$root/build/reforged-ipados/run.XXXXXX")"
echo "Reforged build workspace: $workspace"
REPO="$workspace/upstream"
CODE="$REPO/GeneralsMD/Code"
BUILD="$workspace/device"
git init -q "$REPO"
git -C "$REPO" fetch --no-tags --depth 1 "$upstream" "$revision"
git -C "$REPO" -c core.autocrlf=false checkout --detach FETCH_HEAD
[[ "$(git -C "$REPO" rev-parse HEAD)" == "$revision" ]]
git -C "$REPO" apply --check "$port/ipados.patch"
git -C "$REPO" apply "$port/ipados.patch"
targets=(generals zh_overlay)
if [[ "$hub_runtime" == ON ]]; then
  git -C "$REPO" apply "$port/hub-runtime.patch"
  cp "$port"/ReforgedHubRuntime.{h,cpp} "$CODE/Main/"
  targets=(ReforgedDiagnostics)
  cp "$port"/{ReforgedEngine.h,ReforgedEngine.cpp,ReforgedEngineHarness.cpp} "$CODE/Main/"
  if [[ "$engine_candidate" == ON ]]; then
    targets=(ReforgedEngineHarness zh_overlay)
  elif [[ "$hub_engine" == ON ]]; then
    targets=(ReforgedDiagnostics ReforgedEngine)
  fi
fi
if [[ "$hub_engine" == ON ]]; then
  # Check every upstream in-game Options widget, catalog key and localization
  # remains consistent. The iPad-specific launcher saves to the same Options.ini.
  (cd "$CODE" && python3 Tools/optionsmenu_layout.py selfcheck)
fi
SDKROOT="$(xcrun --sdk macosx --show-sdk-path)" \
  python3 "$root/scripts/qa/ios/test-reforged-minilog.py" "$REPO" --compiler "$(xcrun --sdk macosx --find clang++)"
mkdir "$workspace/vendor-tmp"
TMPDIR="$workspace/vendor-tmp" ZH_SKIP_ART=1 bash "$CODE/Tools/vendor.sh"

# This generator runs on the build machine even when the game targets a device.
SDKROOT="$(xcrun --sdk macosx --show-sdk-path)" xcrun --sdk macosx clang++ -std=c++17 -O2 \
  "$CODE/Tools/fingerprint/build_fingerprint.cpp" -o "$workspace/build_fingerprint"
cmake -S "$CODE" -B "$BUILD" -G Ninja \
  -DCMAKE_SYSTEM_NAME=iOS -DCMAKE_OSX_SYSROOT="$sdk" \
  -DCMAKE_OSX_ARCHITECTURES=arm64 -DCMAKE_OSX_DEPLOYMENT_TARGET="$min_ios" \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_EXPORT_COMPILE_COMMANDS=ON -DCMAKE_EXE_LINKER_FLAGS=-Wl,-no_adhoc_codesign \
  -DZH_HOST_FINGERPRINT="$workspace/build_fingerprint" -DZH_HUB_RUNTIME="$hub_runtime"
if [[ "$hub_runtime" == ON ]]; then
  python3 "$root/scripts/qa/ios/test-reforged-debug-init.py" "$BUILD/compile_commands.json"
fi
cmake --build "$BUILD" --target "${targets[@]}"

# GeneralsX @bugfix Codex 27/11/2026 CMake's iOS MACOSX_BUNDLE target places the executable inside generals.app.
binary="$BUILD/generals.app/generals"
link_rule='generals[.]app/generals: CXX_EXECUTABLE_LINKER'
if [[ "$engine_candidate" == ON || "$hub_engine" == ON ]]; then
  binary="$BUILD/ReforgedEngine.framework/ReforgedEngine"
  link_rule='ReforgedEngine[.]framework/ReforgedEngine: CXX_SHARED_LIBRARY_LINKER'
elif [[ "$hub_runtime" == ON ]]; then
  binary="$BUILD/ReforgedDiagnostics.framework/ReforgedDiagnostics"
  link_rule='ReforgedDiagnostics[.]framework/ReforgedDiagnostics: CXX_SHARED_LIBRARY_LINKER'
fi
if [[ ! -f "$binary" ]]; then
  echo "Expected Reforged iPadOS binary not found: $binary" >&2
  exit 1
fi
[[ "$(xcrun lipo -archs "$binary")" == arm64 ]]
xcrun vtool -show-build "$binary" | awk '$1 == "platform" && $2 == "IOS" { found=1 } END { exit !found }'
if [[ "$hub_runtime" != ON ]]; then
  xcrun otool -L "$binary" | awk '
    NR > 1 && $1 !~ /^\/(System\/Library\/|usr\/lib\/)/ { bad=1 }
    END { exit (NR < 2 || bad) }'
fi

# Use upstream's link-line license inventory so every static dependency is covered.
. "$CODE/Tools/package-common.sh"
# GeneralsX @bugfix Codex 28/11/2026 The upstream helper expects the desktop target name.
# Isolate the actual iOS executable rule and normalize its name in an inventory-only
# copy. Keep all LINK_LIBRARIES values intact and never alter the generated build.
link_manifest="$workspace/package-link.ninja"
awk -v rule="$link_rule" '
  $0 ~ "^build " rule {
    sub(/^build [^:]+: CXX_(EXECUTABLE|SHARED_LIBRARY)_LINKER/, "build generals: CXX_EXECUTABLE_LINKER")
    capture=1
  }
  capture && NF { print }
  capture && !NF { capture=0 }
' "$BUILD/build.ninja" > "$link_manifest"
if [[ "$(grep -c '^build generals: CXX_EXECUTABLE_LINKER' "$link_manifest" || true)" != 1 ]]; then
  echo "Expected exactly one iOS executable linker rule in $BUILD/build.ninja" >&2
  exit 1
fi
libraries="$(package_link_libraries "$link_manifest" "$workspace/link-libs.txt")"
[[ -n "$libraries" ]]
library_names=()
while IFS= read -r library; do library_names+=("$library"); done <<< "$libraries"
# GeneralsX @bugfix Codex 28/11/2026 Account for the pinned upstream postprocess target.
# CMake builds it from WW3D2/postprocess.cpp and postshader.cpp (GPL-3.0-or-later,
# covered by the game's LICENSE.md). The desktop inventory omits this target.
license_table="$workspace/ipados-licenses.txt"
cp "$CODE/Tools/macos-app-licenses.txt" "$license_table"
printf '\npostprocess game\n' >> "$license_table"
printf 'Linked static libraries:\n%s\n' "$libraries"
entries="$(package_license_entries "$license_table" "${library_names[@]}")" || {
  echo "Missing license inventory entries: $entries" >&2
  exit 1
}

# GeneralsX @build Codex 29/11/2026 Stage the actual engine for an isolated harness.
if [[ "$engine_candidate" == ON ]]; then
  candidate="$workspace/staging/ReforgedEngineHarness.app"
  mkdir -p "$candidate/Frameworks" "$candidate/Licenses"
  cp "$BUILD/ReforgedEngineHarness.app/ReforgedEngineHarness" "$candidate/ReforgedEngineHarness"
  cp "$port/Info.plist" "$candidate/Info.plist"
  plutil -replace CFBundleExecutable -string ReforgedEngineHarness "$candidate/Info.plist"
  plutil -replace CFBundleIdentifier -string org.generalsx.reforged.engine-harness "$candidate/Info.plist"
  plutil -replace CFBundleDisplayName -string "Reforged Engine Harness" "$candidate/Info.plist"
  plutil -lint "$candidate/Info.plist"
  plutil -lint "${binary%/*}/Info.plist"
  cp -R "${binary%/*}" "$candidate/Frameworks/"
  cp -L "$BUILD/SDL3/libSDL3.0.dylib" "$candidate/Frameworks/"
  test -d "$BUILD/overlay"
  cp -R "$BUILD/overlay" "$candidate/Overlay"
  python3 "$root/scripts/build/ios/verify-reforged-images.py" --engine-candidate "$candidate" \
    | tee "$workspace/engine-images.json"
  while IFS= read -r entry; do license_entry "$entry" "$candidate/Licenses"; done <<< "$entries"
  license_entry sdl3 "$candidate/Licenses"
  cp "$REPO/NOTICE.md" "$port"/{ipados.patch,hub-runtime.patch,ReforgedEngine.cpp,ReforgedEngine.h,ReforgedEngineHarness.cpp} "$candidate/Licenses/"
  printf 'Upstream source: %s\nRevision: %s\n' "$upstream" "$revision" > "$candidate/Licenses/Source.txt"
  mv "$candidate" "$workspace/ReforgedEngineHarness.app"
  echo "Unsigned engine harness: $workspace/ReforgedEngineHarness.app"
  exit 0
fi

if [[ "$hub_runtime" == ON ]]; then
  # GeneralsX @bugfix Codex 29/11/2026 Limit the diagnostic to the retail validator's
  # static dependency closure. The engine and renderer require a separate startup path.
  if [[ "$hub_engine" != ON ]]; then
    for library in "${library_names[@]}"; do
      case "$library" in
        installroot|wwlib|wwdebug) ;;
        *) echo "Unexpected static library in Reforged diagnostics: $library" >&2; exit 1 ;;
      esac
    done
  fi
  sdl="$BUILD/SDL3/libSDL3.0.dylib"
  runtime="$workspace/HubRuntime"
  mkdir -p "$runtime/Licenses"
  cp -R "$BUILD/ReforgedDiagnostics.framework" "$runtime/"
  cp -L "$sdl" "$runtime/"
  # GeneralsX @build Codex 29/11/2026 Stage the engine image without the unreviewed overlay.
  if [[ "$hub_engine" == ON ]]; then
    cp -R "${binary%/*}" "$runtime/"
    cp "$port"/{ReforgedEngine.cpp,ReforgedEngine.h} "$runtime/Licenses/"
    set -- --with-engine
  else
    set --
  fi
  python3 "$root/scripts/build/ios/verify-reforged-images.py" "$@" "$runtime" \
    | tee "$workspace/hub-images.json"
  while IFS= read -r entry; do license_entry "$entry" "$runtime/Licenses"; done <<< "$entries"
  license_entry sdl3 "$runtime/Licenses"
  cp "$REPO/NOTICE.md" "$port"/{ipados.patch,hub-runtime.patch,ReforgedHubRuntime.cpp,ReforgedHubRuntime.h} "$runtime/Licenses/"
  printf 'Upstream source: %s\nRevision: %s\n' "$upstream" "$revision" > "$runtime/Licenses/Source.txt"
  echo "Unsigned Hub runtime: $runtime"
  exit 0
fi

app="$workspace/staging/Reforged-iPad.app"
mkdir -p "$app/Licenses"
cp "$binary" "$app/generals"
cp "$port/Info.plist" "$app/Info.plist"
plutil -lint "$app/Info.plist"
cp -R "$BUILD/overlay" "$app/Overlay"
while IFS= read -r entry; do license_entry "$entry" "$app/Licenses"; done <<< "$entries"
cp "$REPO/NOTICE.md" "$app/Licenses/NOTICE.md"
cp "$port/ipados.patch" "$app/Licenses/ipados.patch"
printf 'Upstream source: %s\nRevision: %s\n' "$upstream" "$revision" > "$app/Licenses/Source.txt"
mv "$app" "$workspace/Reforged-iPad.app"
echo "Unsigned device bundle: $workspace/Reforged-iPad.app"
