set -euo pipefail

if [[ $# -lt 4 ]]; then
    printf 'usage: package.sh PKG5_BIN TARGET_IMAGE NEW_OUTPUT_DIR PROTOTYPE [PROTOTYPE ...]\n' >&2
    exit 2
fi

pkg5_bin=$(cd -- "$1" && pwd -P)
target_image=$(cd -- "$2" && pwd -P)
output=$3
shift 3
if [[ -e "$output" || -L "$output" ]]; then
    printf 'output already exists: %s\n' "$output" >&2
    exit 1
fi
work=$(mktemp -d "$(dirname "$output")/.lumaris-ips.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
export LC_ALL=C PKG_IMAGE="$target_image"

for tool in pkg pkgsend pkgdepend pkglint pkgrepo pkgrecv; do
    test -x "$pkg5_bin/$tool" || { printf 'pkg5 tool is missing: %s\n' "$pkg5_bin/$tool" >&2; exit 1; }
done

support="$(dirname "$0")/../scripts/build_support.py"
mkdir "$work/manifests" "$work/result"
"$pkg5_bin/pkg" -R "$target_image" variant -H -F tsv variant.arch > "$work/result/reference-architecture.tsv"
metadata=() packages=()
for input in "$@"; do
    package=$(cd -- "$input" && pwd -P)
    packages+=("$package")
    metadata+=("$package/install-metadata.json")
done
python3 "$support" check-ips-inputs "$work/result/reference-architecture.tsv" "${metadata[@]}"
"$pkg5_bin/pkg" -R "$target_image" list -Hv > "$work/result/reference-packages.txt"
"$pkg5_bin/pkg" version > "$work/result/pkg5-version.txt"
dependencies=() resolved=() fmris=()
for index in "${!packages[@]}"; do
    stem="$work/manifests/$index"
    fmri=$(python3 "$support" manifest "${metadata[index]}" "$stem.p5m")
    "$pkg5_bin/pkgdepend" generate -d "${packages[index]}/proto" -m "$stem.p5m" > "$stem.dep"
    fmris+=("$fmri")
    dependencies+=("$stem.dep")
    resolved+=("$stem.dep.res")
done
if [[ $(printf '%s\n' "${fmris[@]}" | sort -u | wc -l) -ne ${#fmris[@]} ]]; then
    printf 'duplicate package FMRI in archive inputs\n' >&2
    exit 1
fi
# Resolve the entire batch so file dependencies can point to sibling packages.
"$pkg5_bin/pkgdepend" -R "$target_image" resolve -m -s .res "${dependencies[@]}"
"$pkg5_bin/pkglint" "${resolved[@]}"

"$pkg5_bin/pkgrepo" create "$work/repo"
"$pkg5_bin/pkgrepo" -s "$work/repo" add-publisher lumaris
for index in "${!packages[@]}"; do
    package=${packages[index]}
    "$pkg5_bin/pkgsend" -s "$work/repo" publish -d "$package/proto" -d "$package/licenses" "${resolved[index]}"
    cp "$package/install-metadata.json" "$work/manifests/$index.metadata.json"
done
"$pkg5_bin/pkgrecv" -s "$work/repo" -a -d "$work/result/package.p5p" "${fmris[@]}"
cp -R "$work/manifests" "$work/result/"
python3 "$support" digests "$work/result"
mv "$work/result" "$output"
