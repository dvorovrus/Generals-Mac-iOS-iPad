#!/bin/bash
# Rebuild only the native iOS launcher dylib and inject it into an existing
# unsigned GeneralsXZH shell IPA. No engine/DXVK/SDL rebuild is performed.
# GX_REFORGED_HUB_RUNTIME optionally points to the build script's HubRuntime directory.
# GX_REFORGED_DATA_SHA256 and GX_REFORGED_DATA_BYTES pin a reviewed data-only release.
set -euo pipefail

if [[ $# -ne 2 ]]; then
  echo "Usage: $0 <base-shell.ipa> <output.ipa>" >&2
  exit 2
fi

BASE_IPA="$1"
OUTPUT_IPA="$2"
REFORGED_RUNTIME="${GX_REFORGED_HUB_RUNTIME:-}"
REFORGED_FLAGS=()
REFORGED_AUDIT_FLAGS=()
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
LAUNCHER_SRC="${PROJECT_ROOT}/GeneralsMD/Code/Main/IOSProfileLauncher.mm"
LAUNCHER_HEADER="${PROJECT_ROOT}/GeneralsMD/Code/Main/IOSProfileLauncher.h"
MOD_MANAGER_SRC="${PROJECT_ROOT}/GeneralsMD/Code/Main/IOSModManager.mm"
MOD_MANAGER_HEADER="${PROJECT_ROOT}/GeneralsMD/Code/Main/IOSModManager.h"
HUB_CATALOG="${PROJECT_ROOT}/ios/hub/HubCatalog.json"
LAUNCHER_WEB="${PROJECT_ROOT}/launcher_web"
VERSION_FILE="${PROJECT_ROOT}/ios/version.env"

PROJECT_VERSION="0.0.0"
ENGINE_VERSION="0.0.0"
LAUNCHER_VERSION="0.0.0"
BUILD_NUMBER="${GX_BUILD_NUMBER:-1}"
if [[ -f "${VERSION_FILE}" ]]; then
  # shellcheck disable=SC1090
  source "${VERSION_FILE}"
fi

test -f "${BASE_IPA}" || { echo "ERROR: base shell IPA not found: ${BASE_IPA}" >&2; exit 1; }
test -f "${LAUNCHER_SRC}" || { echo "ERROR: launcher source not found: ${LAUNCHER_SRC}" >&2; exit 1; }
test -f "${LAUNCHER_HEADER}" || { echo "ERROR: launcher header not found: ${LAUNCHER_HEADER}" >&2; exit 1; }
test -f "${MOD_MANAGER_SRC}" || { echo "ERROR: mod manager source not found: ${MOD_MANAGER_SRC}" >&2; exit 1; }
test -f "${MOD_MANAGER_HEADER}" || { echo "ERROR: mod manager header not found: ${MOD_MANAGER_HEADER}" >&2; exit 1; }

# GeneralsX @build Codex 28/11/2026 Enable the experimental launcher only with a staged runtime.
REFORGED_FRAMEWORK="ReforgedDiagnostics.framework/ReforgedDiagnostics"
if [[ -n "$REFORGED_RUNTIME" ]]; then
  test -f "$REFORGED_RUNTIME/$REFORGED_FRAMEWORK"
  test -f "$REFORGED_RUNTIME/ReforgedDiagnostics.framework/Info.plist"
  test -f "$REFORGED_RUNTIME/libSDL3.0.dylib"
  test -f "$REFORGED_RUNTIME/Licenses/Source.txt"
  REFORGED_FLAGS=(-DGX_EXPERIMENTAL_REFORGED=1 -Wl,-no_adhoc_codesign)
fi
if [[ -n "${GX_REFORGED_DATA_SHA256:-}${GX_REFORGED_DATA_BYTES:-}" ]]; then
  if [[ -z "$REFORGED_RUNTIME" || ! "${GX_REFORGED_DATA_SHA256:-}" =~ ^[[:xdigit:]]{64}$ ||
        ! "${GX_REFORGED_DATA_BYTES:-}" =~ ^[1-9][0-9]{0,11}$ ]]; then
    echo "Reforged data requires a runtime, a 64-digit SHA-256 and a positive byte count." >&2
    exit 2
  fi
  REFORGED_FLAGS+=("-DGX_REFORGED_DATA_SHA256=\"${GX_REFORGED_DATA_SHA256}\""
                   "-DGX_REFORGED_DATA_BYTES=${GX_REFORGED_DATA_BYTES}ULL")
  if [[ -f "$REFORGED_RUNTIME/ReforgedEngine.framework/ReforgedEngine" ]]; then
    # GeneralsX @build Codex 29/11/2026 A pinned package and a real engine enable beta Play.
    REFORGED_FLAGS+=(-DGX_REFORGED_BETA_PLAY=1)
  fi
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
EXTRACTED="${TMP}/ipa"
LAUNCHER_LIB="${TMP}/libGeneralsXLauncher.dylib"
mkdir -p "${EXTRACTED}"

LAUNCHER_COMMIT="${GX_LAUNCHER_COMMIT:-${GITHUB_SHA:-unknown}}"
ENGINE_COMMIT="${GX_ENGINE_COMMIT:-unknown}"
BASE_SHELL_RUN="${GX_BASE_SHELL_RUN:-unknown}"
LAUNCHER_RUN="${GX_LAUNCHER_RUN:-${GITHUB_RUN_ID:-unknown}}"

echo "==> Compiling native launcher only"
echo "    launcher commit: ${LAUNCHER_COMMIT}"
echo "    engine commit:   ${ENGINE_COMMIT}"
echo "    base shell run:  ${BASE_SHELL_RUN}"
xcrun --sdk iphoneos clang++ \
  "${REFORGED_FLAGS[@]+"${REFORGED_FLAGS[@]}"}" \
  -target arm64-apple-ios16.0 \
  -std=c++17 \
  -fobjc-arc \
  -fblocks \
  -dynamiclib \
  "-DGX_PROJECT_VERSION=\"${PROJECT_VERSION}\"" \
  "-DGX_ENGINE_VERSION=\"${ENGINE_VERSION}\"" \
  "-DGX_LAUNCHER_VERSION=\"${LAUNCHER_VERSION}\"" \
  "-DGX_LAUNCHER_COMMIT=\"${LAUNCHER_COMMIT}\"" \
  "-DGX_ENGINE_COMMIT=\"${ENGINE_COMMIT}\"" \
  "-DGX_BASE_SHELL_RUN=\"${BASE_SHELL_RUN}\"" \
  "-DGX_LAUNCHER_RUN=\"${LAUNCHER_RUN}\"" \
  -Wl,-install_name,@rpath/libGeneralsXLauncher.dylib \
  -framework Foundation \
  -framework UIKit \
  -framework WebKit \
  -framework CoreGraphics \
  -framework UniformTypeIdentifiers \
  -lobjc \
  "${MOD_MANAGER_SRC}" \
  "${LAUNCHER_SRC}" \
  -o "${LAUNCHER_LIB}"

file "${LAUNCHER_LIB}" | grep -q "Mach-O"
lipo -info "${LAUNCHER_LIB}" | grep -q "arm64"
otool -D "${LAUNCHER_LIB}" | grep -q "@rpath/libGeneralsXLauncher.dylib"

echo "==> Opening base shell IPA"
ditto -x -k "${BASE_IPA}" "${EXTRACTED}"
APP="$(find "${EXTRACTED}/Payload" -maxdepth 1 -type d -name '*.app' -print -quit)"
test -n "${APP}" && test -d "${APP}" || {
  echo "ERROR: no .app bundle found in base shell IPA" >&2
  exit 1
}

ENGINE="${APP}/GeneralsXZH"
TARGET_LIB="${APP}/Frameworks/libGeneralsXLauncher.dylib"
test -f "${ENGINE}" || { echo "ERROR: GeneralsXZH executable missing from base shell" >&2; exit 1; }
test -d "${APP}/Frameworks" || { echo "ERROR: Frameworks directory missing from base shell" >&2; exit 1; }

# Fonts are not in the standalone Hub shell or retail .big archives. iPadOS has no
# macOS Supplemental Arial.ttf, so without these every GUI label is invisible.
if [[ -n "$REFORGED_RUNTIME" ]]; then
  font_source="${GX_REFORGED_FONTS:-${HOME}/GeneralsX/ios-staging/fonts}"
  font_destination="$APP/ReforgedFonts"
  mkdir -p "$font_destination"
  for font in arial.ttf arialbold.ttf couriernew.ttf timesnewroman.ttf OFL.txt; do
    test -s "$font_source/$font" || {
      echo "ERROR: missing required Reforged font or license $font in $font_source" >&2
      exit 1
    }
    cp "$font_source/$font" "$font_destination/$font"
  done
fi

otool -L "${ENGINE}" | grep -q "@rpath/libGeneralsXLauncher.dylib" || {
  echo "ERROR: base engine is not linked to @rpath/libGeneralsXLauncher.dylib" >&2
  exit 1
}

echo "==> Replacing libGeneralsXLauncher.dylib"
cp "${LAUNCHER_LIB}" "${TARGET_LIB}"
if [[ -n "$REFORGED_RUNTIME" ]]; then
  frameworks="$APP/Frameworks"
  sdl_id="@rpath/libSDL3.0.dylib"
  app_bundles=("$EXTRACTED"/Payload/*.app)
  [[ "${#app_bundles[@]}" == 1 ]]
  test -f "$frameworks/libSDL3.0.dylib"
  test ! -e "$frameworks/ReforgedDiagnostics.framework"
  test ! -e "$frameworks/ReforgedRuntime.framework"
  test ! -e "$frameworks/ReforgedEngine.framework"
  test ! -e "$APP/AutoLaunchProfile.txt"
  xcrun otool -D "$frameworks/libSDL3.0.dylib" | awk -v id="$sdl_id" 'NR == 2 && $1 == id { ok=1 } END { exit !ok }'
  # GeneralsX @build Codex 29/11/2026 Stage only the known framework files
  # and audit the resulting app before writing the archive.
  plutil -lint "$REFORGED_RUNTIME/ReforgedDiagnostics.framework/Info.plist"

  # Every SDL export used by the shell must still exist in the replacement.
  # Compare the export sets to cover DXVK/SDL_image as well as the executable.
  LC_ALL=C xcrun nm -gjU "$frameworks/libSDL3.0.dylib" | LC_ALL=C sort -u > "$TMP/shell-sdl.txt"
  LC_ALL=C xcrun nm -gjU "$REFORGED_RUNTIME/libSDL3.0.dylib" | LC_ALL=C sort -u > "$TMP/hub-sdl.txt"
  LC_ALL=C comm -23 "$TMP/shell-sdl.txt" "$TMP/hub-sdl.txt" > "$TMP/missing-sdl.txt"
  if [[ -s "$TMP/missing-sdl.txt" ]]; then
    echo "Experimental SDL is missing shell exports:" >&2
    cat "$TMP/missing-sdl.txt" >&2
    exit 1
  fi

  cp "$REFORGED_RUNTIME/libSDL3.0.dylib" "$frameworks/libSDL3.0.dylib"
  mkdir "$frameworks/ReforgedDiagnostics.framework"
  cp "$REFORGED_RUNTIME/$REFORGED_FRAMEWORK" "$frameworks/$REFORGED_FRAMEWORK"
  cp "$REFORGED_RUNTIME/ReforgedDiagnostics.framework/Info.plist" \
    "$frameworks/ReforgedDiagnostics.framework/Info.plist"
  # GeneralsX @build Codex 29/11/2026 Embed the audited engine only in opt-in builds.
  engine=ReforgedEngine.framework
  if [[ -d "$REFORGED_RUNTIME/$engine" ]]; then
    plutil -lint "$REFORGED_RUNTIME/$engine/Info.plist"
    mkdir "$frameworks/$engine"
    cp "$REFORGED_RUNTIME/$engine/"{ReforgedEngine,Info.plist} "$frameworks/$engine/"
    REFORGED_AUDIT_FLAGS=(--with-engine)
  fi
  cp -R "$REFORGED_RUNTIME/Licenses" "$APP/ReforgedLicenses"
fi
if [[ -f "${HUB_CATALOG}" ]]; then
  cp "${HUB_CATALOG}" "${APP}/HubCatalog.json"
fi
if [[ -d "${LAUNCHER_WEB}" ]]; then
  rm -rf "${APP}/Launcher"
  mkdir -p "${APP}/Launcher"
  cp -R "${LAUNCHER_WEB}/." "${APP}/Launcher/"
fi

PLIST="${APP}/Info.plist"
if [[ -f "${PLIST}" ]]; then
  if [[ -z "$REFORGED_RUNTIME" ]]; then
    /usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString ${PROJECT_VERSION}" "${PLIST}"
  fi
  /usr/libexec/PlistBuddy -c "Set :CFBundleVersion ${BUILD_NUMBER}" "${PLIST}"
fi

# The artifact must remain unsigned. Sideloadly/AltStore/etc. signs the final IPA.
find "${APP}" -name "_CodeSignature" -type d -prune -exec rm -rf {} + 2>/dev/null || true
rm -f "${APP}/embedded.mobileprovision"

echo "==> Auditing launcher runtime"
if [[ -n "$REFORGED_RUNTIME" ]]; then
  python3 "$SCRIPT_DIR/verify-reforged-images.py" --app \
    "${REFORGED_AUDIT_FLAGS[@]+"${REFORGED_AUDIT_FLAGS[@]}"}" "$APP"
fi
while IFS= read -r dependency; do
  [[ -n "${dependency}" ]] || continue
  if [[ "${dependency}" == @rpath/* ]]; then
    relative="${dependency#@rpath/}"
    candidate="${APP}/Frameworks/${relative}"
    [[ -e "${candidate}" ]] || {
      echo "ERROR: launcher dependency is not embedded: ${dependency}" >&2
      exit 1
    }
  fi
done < <(otool -L "${TARGET_LIB}" | tail -n +2 | awk '{ print $1 }')

mkdir -p "$(dirname "${OUTPUT_IPA}")"
OUTPUT_IPA="$(cd "$(dirname "${OUTPUT_IPA}")" && pwd)/$(basename "${OUTPUT_IPA}")"
rm -f "${OUTPUT_IPA}"
(
  cd "${EXTRACTED}"
  /usr/bin/zip -qry "${OUTPUT_IPA}" Payload
)

test -f "${OUTPUT_IPA}"
echo "==> Fast launcher IPA ready: ${OUTPUT_IPA}"
du -h "${OUTPUT_IPA}"
