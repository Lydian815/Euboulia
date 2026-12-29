#!/bin/bash
# Usage: bash tools/package-macos.sh (from the source tree on a Mac)
set -euo pipefail
cd "$(dirname "$0")/.."
arch=${EUBOULIA_MAC_ARCH:-$(uname -m)}
case "$arch" in
  arm64) target=aarch64; digest=31560ea435133f1f81691492e56a84471e618ce242a835eb87e24c79c57c993c ;;
  x86_64) target=x86_64; digest=9e108fdb39f20ebcd1e618c3ece8d34e9b98731429e5f81729c867e94604b191 ;;
  *) echo 'Unsupported Mac architecture'; exit 1 ;;
esac
export MACOSX_DEPLOYMENT_TARGET=15.0
export HOMEBREW_NO_AUTO_UPDATE=1
mkdir -p out
tmp=$(mktemp -d "$PWD/out/mac-build.XXXXXXXX")
bundle="$tmp/Euboulia.app"
resources="$bundle/Contents/Resources"
app="$resources/Euboulia"
mkdir -p "$app" "$bundle/Contents/MacOS"
name="cpython-3.14.11%2B20261215-$target-apple-darwin-install_only_stripped.tar.gz"
curl --fail --location --retry 3 "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/$name" -o "$tmp/python.tar.gz"
echo "$digest  $tmp/python.tar.gz" | shasum -a 256 -c -
tar -xzf "$tmp/python.tar.gz" -C "$resources"
py="$resources/python/bin/python3.14"
hostpy="$py"
if [[ "$arch" == "$(uname -m)" ]]; then
    "$py" -IB -c 'import compression.zstd, sqlite3, platform; print(platform.machine(),sqlite3.sqlite_version)'
else
    # Intel build hosts cannot execute the arm64 interpreter. Use a host
    # interpreter for Info.plist only and compile zstd for the target CPU.
    [[ "$(uname -m)" == x86_64 && "$arch" == arm64 ]] || exit 1
    hostpy=$(command -v python3)
    curl --fail --location --retry 3 https://github.com/facebook/zstd/releases/download/v1.6.0/zstd-1.6.0.tar.gz -o "$tmp/zstd.tgz"
    echo "2ba599ae2a257976278e7e71e998433a387bfd18aa7b78678229fd5d84f5e9b8  $tmp/zstd.tgz" | shasum -a 256 -c -
    tar -xzf "$tmp/zstd.tgz" -C "$tmp"
    export EUBOULIA_ZSTD_PREFIX="$tmp/zstd-1.6.0"
    ln -s lib "$EUBOULIA_ZSTD_PREFIX/include"
    make -C "$EUBOULIA_ZSTD_PREFIX/lib" -j3 libzstd.a CC="clang -arch arm64" ZSTD_LEGACY_SUPPORT=0
fi
cp app/*.py app/*.eqt README.md LICENSE CASH-FORMATS.md "$app/"
cp -R app/web "$app/"
bash tools/build-native-macos.sh "$app"
zstd=${EUBOULIA_ZSTD_PREFIX:-$(brew --prefix zstd)}
for license in "$zstd/LICENSE" "$zstd/LICENSE.txt" "$zstd/LICENSE.md"; do
    if [[ -f "$license" ]]; then cp "$license" "$app/ZSTD-LICENSE.txt"; break; fi
done
test -s "$app/ZSTD-LICENSE.txt"
xcrun clang -arch "$arch" -Wall -Wextra -Os tools/macos-launch.c -o "$bundle/Contents/MacOS/Euboulia"

icons="$tmp/Euboulia.iconset"
mkdir "$icons"
for n in 16 32 128 256 512; do
    sips -s format png -z "$n" "$n" app/Euboulia.ico --out "$icons/icon_${n}x${n}.png" >/dev/null
    sips -s format png -z "$((n*2))" "$((n*2))" app/Euboulia.ico --out "$icons/icon_${n}x${n}@2x.png" >/dev/null
done
iconutil -c icns "$icons" -o "$resources/Euboulia.icns"
"$hostpy" -IB - "$bundle" <<'PY'
import plistlib,sys,runpy
from pathlib import Path
bundle=Path(sys.argv[1])
version=runpy.run_path('app/release_info.py')['SEMVER']
plist=dict(CFBundleName='Euboulia',CFBundleExecutable='Euboulia',CFBundlePackageType='APPL',
           CFBundleIdentifier='com.github.lydian815.euboulia',CFBundleIconFile='Euboulia',
           CFBundleShortVersionString=version,CFBundleVersion=version,
           LSMinimumSystemVersion='15.0',LSUIElement=True,NSHighResolutionCapable=True)
(bundle/'Contents/Info.plist').write_bytes(plistlib.dumps(plist))
PY
plutil -lint "$bundle/Contents/Info.plist"
codesign --force --sign - --timestamp=none "$bundle"
codesign --verify --strict "$bundle"
zip="$PWD/out/Euboulia-macOS-$arch.zip"
ditto -c -k --norsrc --keepParent "$bundle" "$zip"

# Run from a clean, relocated copy, not the development checkout.
qa="$tmp/QA with spaces"
mkdir -p "$qa/out"
ditto -x -k "$zip" "$qa"
bundle="$qa/Euboulia.app"
codesign --verify --strict "$bundle"
app="$bundle/Contents/Resources/Euboulia"
py="$bundle/Contents/Resources/python/bin/python3.14"
for binary in "$bundle/Contents/MacOS/Euboulia" "$py" "$app"/*.dylib; do
    xcrun lipo "$binary" -verify_arch "$arch"
done
if [[ "$arch" != "$(uname -m)" ]]; then
    echo "Cross build, verified architectures, exports and signature only."
    shasum -a 256 "$zip"
    exit 0
fi
ln -s "$app" "$qa/out/Euboulia"
ln -s "$app" "$qa/app"
cp -R tests "$qa/tests"
cp -R src "$qa/src"
cd "$qa"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$app"
export EUBOULIA_TEST_APP="$app"
"$py" -B -c 'import frames,store,fast_view,evmath; print("SQLite extension",frames.native(store.connect(":memory:")));fast_view.engine()'
for script in tests/*.py; do
    case "$script" in
        tests/managed_import.py) continue ;; # Windows managed launcher
        tests/mac_smoke.py) "$py" -IB "$script" "$app" ;;
        tests/line_sizes_test.py) "$py" -B "$script" --native "$app" ;;
        *) "$py" -B "$script" ;;
    esac
    echo "Passed $script"
done
codesign --verify --strict "$bundle"
shasum -a 256 "$zip"
