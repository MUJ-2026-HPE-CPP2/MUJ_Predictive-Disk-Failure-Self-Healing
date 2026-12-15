#!/usr/bin/env bash
# Package the standalone single-drive 90-day MAPE-K story demo as a tarball that
# installs and runs on any computer (`make demo-drive-package`).
#
#   scripts/package_drive_demo.sh [REV]
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

rev="${1:-HEAD}"
sha="$(git rev-parse --short "$rev")"
bundle="${DRIVE_STORY_DIR:-data/demo/q3_drive_story}"
name="q3-drive-story-demo-$sha"
out="dist/$name.tgz"

for f in meta.json drives.parquet timeseries.parquet events.parquet; do
    [[ -f "$bundle/$f" ]] || { echo "missing $bundle/$f: run make demo-drive-story" >&2; exit 1; }
done
[[ -e "$out" ]] && { echo "$out exists; remove it first" >&2; exit 1; }

stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
root="$stage/$name"
mkdir -p "$root/data/demo"

git archive "$rev" -- src data_contracts configs .streamlit \
    pyproject.toml uv.lock .python-version LICENSE README.md \
    | tar -x -C "$root"
cp -r "$bundle" "$root/data/demo/q3_drive_story"
cp scripts/drive_demo_package/INSTALL.md scripts/drive_demo_package/run_demo.sh "$root/"
chmod +x "$root/run_demo.sh"
printf '%s\n' "$(git rev-parse "$rev")" > "$root/VERSION"

mkdir -p dist
tar -czf "$out" -C "$stage" "$name"
echo "$out ($(du -h "$out" | cut -f1))"
