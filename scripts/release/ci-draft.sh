#!/usr/bin/env bash
set -euo pipefail
tag="${GITHUB_REF_NAME:?}"
out="${RUNNER_TEMP:?}/release-preview"
python3 scripts/release/release.py "$tag" --out "$out"
mapfile -t names < "$out/assets.txt"
files=()
for name in "${names[@]}"; do files+=("mods-dist/$name"); done
gh release create "$tag" "${files[@]}" --verify-tag --draft \
    --title "${GITHUB_REPOSITORY##*/} $tag" --notes-file "$out/github.md"
