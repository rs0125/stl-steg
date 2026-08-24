#!/usr/bin/env bash
# Download the real STL test models used by the experiments.
#
# All three come from the trimesh repository's models directory. Note the
# uppercase .STL extension upstream; we save them lowercase so the experiment
# scripts can load them by a uniform name.
#
# Verified sizes (binary STL is 84 + 50*facets bytes):
#   angle_block   704 facets    35,284 B
#   idler_riser  1572 facets    78,684 B
#   featuretype  3476 facets   173,884 B
set -euo pipefail

BASE="https://raw.githubusercontent.com/mikedh/trimesh/main/models"
OUT="test_models"
mkdir -p "$OUT"

for name in angle_block idler_riser featuretype; do
    if [ -f "$OUT/$name.stl" ]; then
        echo "$name.stl already present, skipping"
        continue
    fi
    echo "fetching $name.STL"
    curl -fsSL "$BASE/$name.STL" -o "$OUT/$name.stl"
    echo "  saved $(stat -c%s "$OUT/$name.stl") bytes"
done

echo
echo "Done. Next: python experiments/gen_meshes.py"
