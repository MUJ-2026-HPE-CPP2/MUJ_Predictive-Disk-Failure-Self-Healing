#!/usr/bin/env bash
# Package the recorded Q3 replay demo as a tarball that installs and runs in any folder or on
# another computer (`make demo-q3-package`; scripts/demo_package/INSTALL.md).
#
# Code, configs and figures come from a commit (HEAD by default: `git archive`, so local
# uncommitted edits are left out); the recorded bundle comes from data/demo/q3_replay
# (`make demo-q3-replay`). Out: dist/q3-replay-demo-<short sha>.tgz.
#
#   scripts/package_demo.sh [REV]
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

rev="${1:-HEAD}"
sha="$(git rev-parse --short "$rev")"
bundle="${DEMO_BUNDLE_DIR:-data/demo/q3_replay}"
name="q3-replay-demo-$sha"
out="dist/$name.tgz"

for f in meta.json days.parquet events.parquet drives.parquet risk.parquet states.npy; do
    [[ -f "$bundle/$f" ]] || { echo "missing $bundle/$f: run make demo-q3-replay" >&2; exit 1; }
done
[[ -e "$out" ]] && { echo "$out exists; remove it first" >&2; exit 1; }

stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
root="$stage/$name"
mkdir -p "$root/data/demo"

# What the playback pages import and read: the source packages, configs (demo, guardrails,
# data, resource limits), the Streamlit theme, the figures on "Under the hood", the lockfile.
git archive "$rev" -- src data_contracts configs .streamlit docs/figures/chrono_split \
    docs/demo_q3_replay.md pyproject.toml uv.lock .python-version LICENSE README.md \
    | tar -x -C "$root"
cp -r "$bundle" "$root/data/demo/q3_replay"
cp scripts/demo_package/INSTALL.md scripts/demo_package/run_demo.sh "$root/"
printf '%s\n' "$(git rev-parse "$rev")" > "$root/VERSION"

mkdir -p dist
tar -czf "$out" -C "$stage" "$name"
echo "$out ($(du -h "$out" | cut -f1))"
