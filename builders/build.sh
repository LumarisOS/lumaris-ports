set -euo pipefail
umask 022
export LC_ALL=C TZ=UTC SOURCE_DATE_EPOCH=1 HOME="$PWD/home"
mkdir -p "$HOME"

mode=$1
python3 "$buildLib" setup "$settings" "$sdk" "${dependencies:-[]}" "$PWD/work"
sysroot="$PWD/work/sysroot"
export PATH="$PWD/work/bin:$PATH"
export CC=lumaris-cc CXX=lumaris-cxx AR=lumaris-ar LD=lumaris-ld
export RANLIB=lumaris-ranlib STRIP=lumaris-strip AS=lumaris-as NM=lumaris-nm
export CC_FOR_BUILD="$nativeCC" BUILD_CC="$nativeCC"
export CONFIG_SITE=/dev/null CONFIG_SHELL
CONFIG_SHELL=$(command -v bash)
export CFLAGS="-O2 -ffile-prefix-map=$NIX_BUILD_TOP=." CXXFLAGS="-O2 -ffile-prefix-map=$NIX_BUILD_TOP=."
unset CPATH C_INCLUDE_PATH CPLUS_INCLUDE_PATH LIBRARY_PATH PKG_CONFIG_DIR
# Limit pkgconf to target metadata so host libraries do not enter the build.
export PKG_CONFIG=pkgconf PKG_CONFIG_SYSROOT_DIR="$sysroot" PKG_CONFIG_PATH=
export PKG_CONFIG_LIBDIR
PKG_CONFIG_LIBDIR=$(cat work/pkgconfig)

if [[ "$mode" == sdk ]]; then
    python3 "$buildLib" smoke "$settings" "$out"
    exit
fi

export proto="$out/proto" licenses="$out/licenses"
export DESTDIR="$proto"
mkdir -p "$proto" "$licenses" src
if [[ -d "$source" ]]; then
    cp -R "$source"/. src/
    chmod -R u+w src
else
    tar -xf "$source" --strip-components=1 -C src
fi

read_array() {
    python3 "$buildLib" values "$recipeFile" "$1" > "$NIX_BUILD_TOP/recipe-values"
    mapfile -d '' -t "$2" < "$NIX_BUILD_TOP/recipe-values"
}

read_array patches patches
read_array configureFlags configure_flags
read_array licenses license_files
read_array required required_files
read_array backend backend
read_array hostTriplet host
read_array libDir libdir
cd src
for patch_file in "${patches[@]}"; do
    patch --batch --forward --fuzz=0 -p1 < "$patch_file"
done
for license_file in "${license_files[@]}"; do
    cp "$PWD/$license_file" "$licenses/"
done

case "${backend[0]}" in
    autotools)
        "$CONFIG_SHELL" ./configure --build="$buildTriplet" --host="${host[0]}" --prefix=/usr \
            --libdir="${libdir[0]}" --disable-dependency-tracking "${configure_flags[@]}"
        ;;
    zlib)
        # zlib uses CHOST instead of --host; staging must not run ldconfig.
        CHOST="${host[0]}" LDCONFIG=: "$CONFIG_SHELL" ./configure --prefix=/usr \
            --libdir="${libdir[0]}" "${configure_flags[@]}"
        ;;
    make) ;;
    *) printf 'Unsupported backend: %s\n' "${backend[0]}" >&2; exit 1 ;;
esac

make -j "${NIX_BUILD_CORES:-1}" SHELL="$CONFIG_SHELL"
make install SHELL="$CONFIG_SHELL" DESTDIR="$proto"
find "$proto" -type f -name '*.la' -delete
for required_file in "${required_files[@]}"; do
    test -e "$proto/$required_file" || { printf 'Missing installed file: %s\n' "$required_file" >&2; exit 1; }
done
python3 "$buildLib" inspect "$settings" "$recipeFile" "$out"
