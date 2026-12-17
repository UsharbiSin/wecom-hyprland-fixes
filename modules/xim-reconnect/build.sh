#!/usr/bin/env bash
set -euo pipefail
module_dir=$(cd -- "$(dirname -- "$0")" && pwd)
build_root=${WECOM_XIM_BUILD_DIR:-"$module_dir/../../build/xim-source"}
output_dir=${1:-${WECOM_BUILD_DIR:-"$module_dir/artifacts"}}
mkdir -p "$build_root" "$output_dir"
build_root=$(cd "$build_root" && pwd)
output_dir=$(cd "$output_dir" && pwd)

fetch() {
    local url=$1 name=$2 sha=$3
    if [[ ! -f "$build_root/$name" ]]; then
        curl --fail --location --retry 2 "$url" -o "$work/$name"
        printf '%s  %s\n' "$sha" "$work/$name" | sha256sum --check --status
        mv "$work/$name" "$build_root/$name"
    fi
    printf '%s  %s\n' "$sha" "$build_root/$name" | sha256sum --check --status
}

profile_data=$(python3 "$module_dir/compatibility.py" select)
IFS=$'\t' read -r profile version source_sha patch_sha <<< "$profile_data"
build_root="$build_root/$version"
mkdir -p "$build_root"
work=$(mktemp -d "$build_root/compile.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
fetch "https://www.x.org/releases/individual/lib/libX11-$version.tar.xz" \
    "libX11-$version.tar.xz" "$source_sha"

# xtrans is a header-only build dependency.  Keep a missing dependency private
# rather than installing packages or replacing the system's X libraries.
if ! pkg-config --exists xtrans; then
    fetch https://www.x.org/releases/individual/lib/xtrans-1.6.0.tar.xz \
        xtrans-1.6.0.tar.xz \
        faafea166bf2451a173d9d593352940ec6404145c5d1da5c213423ce4d359e92
    tar -xf "$build_root/xtrans-1.6.0.tar.xz" -C "$work"
    (cd "$work/xtrans-1.6.0" &&
        ./configure --prefix="$work/deps" && make install)
    export PKG_CONFIG_PATH="$work/deps/share/pkgconfig"\
"${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"
fi

tar -xf "$build_root/libX11-$version.tar.xz" -C "$work"
patch_file="$module_dir/xim-instantiate-per-display.patch"
cp "$patch_file" "$work/xim.patch"
printf '%s  %s\n' "$patch_sha" "$work/xim.patch" | sha256sum --check --status
patch --directory="$work/libX11-$version" --strip=1 --fuzz=0 --batch \
    < "$work/xim.patch"
mkdir -p "$work/build"
(cd "$work/build" &&
    "../libX11-$version/configure" --prefix=/usr --libdir=/usr/lib \
        --disable-static --disable-specs --disable-devel-docs \
        --without-xmlto --without-fop &&
    make -j"${WECOM_BUILD_JOBS:-4}")
install -m 755 "$work/build/src/.libs/libX11.so.6.4.0" \
    "$output_dir/libX11.so.6.4.0"
python3 "$module_dir/compatibility.py" record --profile "$profile" \
    --patch-sha "$patch_sha" --library "$output_dir/libX11.so.6.4.0"
sha256sum "$output_dir/libX11.so.6.4.0"
