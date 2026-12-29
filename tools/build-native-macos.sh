#!/bin/bash
# Build for the current Mac architecture using Apple's command line tools.
# Usage: bash tools/build-native-macos.sh /path/to/Euboulia
set -euo pipefail
die() { printf '%s\n' "$*" >&2; exit 1; }
[[ $# == 1 && -n "$1" ]] || die "Usage: bash $0 <app directory>"
[[ $(uname -s) == Darwin ]] || die "The macOS build requires Apple Clang and the macOS SDK."
command -v brew >/dev/null || die "Install Homebrew to supply zstd."
root=$(cd "$(dirname "$0")/.." && pwd -P)
sdk=$(xcrun --sdk macosx --show-sdk-path)
mkdir -p "$1"
app=$(cd "$1" && pwd -P)
work=$(mktemp -d "$app/.native.XXXXXXXX")
trap 'rm -f "$work"/*.dylib; rmdir "$work"' EXIT

arch=${EUBOULIA_MAC_ARCH:-$(uname -m)}
if [[ -n "${EUBOULIA_ZSTD_PREFIX:-}" ]]; then
    zstd=$EUBOULIA_ZSTD_PREFIX
elif ! zstd=$(brew --prefix zstd) || [[ ! -f "$zstd/include/zstd.h" ]]; then
    brew install zstd
    zstd=$(brew --prefix zstd)
fi
flags=(-arch "$arch" -O2 -fPIC -fvisibility=hidden -ffp-contract=off -isysroot "$sdk" -I"$zstd/include")
# SQLite resolves its extension API from the calling connection. Do not
# link a second SQLite library or assume Python uses the system SQLite.
# Apple's SDK header may disable the extension API macros entirely.
# Use upstream SQLite headers even when the SDK ships sqlite3ext.h.
if ! sqlite=$(brew --prefix sqlite) || [[ ! -f "$sqlite/include/sqlite3ext.h" ]]; then
    brew install sqlite
    sqlite=$(brew --prefix sqlite)
fi
flags=(-I"$sqlite/include" "${flags[@]}")

# Prefer static linkage. If a Homebrew build only supplies the shared
# library, ship a local copy and link to its relative install name.
lib="$zstd/lib/libzstd.a"
if [[ ! -f "$lib" ]]; then
    lib="$work/libzstd.1.dylib"
    cp -L "$zstd/lib/libzstd.dylib" "$lib"
    chmod u+w "$lib"
    xcrun install_name_tool -id '@loader_path/libzstd.1.dylib' "$lib"
    codesign --force --sign - "$lib"
fi

build() {
    local name=$1 file=$2 cc=clang standard=c11
    local output="$work/$name.dylib"
    shift 2
    if [[ $file == *.cpp ]]; then
        cc=clang++
        standard=c++17
    fi
    printf 'Building %s (%s)\n' "$name" "$arch"
    xcrun --sdk macosx "$cc" -std="$standard" "${flags[@]}" -dynamiclib \
        -install_name "@rpath/$name.dylib" -Wl,-dead_strip \
        "$root/src/$file" "$@" -o "$output"
    # Refuse to ship a reference to a Cellar, user home or build directory.
    xcrun otool -L "$output" | awk '
        NR>1 && $1 ~ /^\// && $1 !~ /^\/(usr\/lib|System\/Library)\// {
            print "Non-system dependency: " $1 > "/dev/stderr"; bad=1
        }
        END {exit bad}'
}
build euframe euframe.c "$lib"
build euspeed euspeed.cpp "$lib"
# fee_query.cpp includes euquery.cpp and the HUD, quick and profit APIs.
build euquery_shares fee_query.cpp "$lib"
build euequity equity.cpp

exports() {
    local name=$1 symbols symbol
    shift
    symbols=$(xcrun nm -gjU "$work/$name.dylib")
    for symbol in "$@"; do
        grep -Fxq "_$symbol" <<< "$symbols" || die "Missing $symbol in $name.dylib"
    done
}
exports euframe sqlite3_euframe_init
exports euspeed eu_parse_buffer eu_index_open eu_gate_open
exports euquery_shares eq_error eq_shares basic_open basic_tables basic_filter quick_scan eq_profit_table
exports euequity eu_equity eu_dead
mv -f "$work"/*.dylib "$app/"
