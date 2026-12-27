#!/usr/bin/env bash
# print-labels.sh — find the newest pigstyle-purchase-*-labels*.zip in ~/Downloads,
# unzip it, and send each PNG to the QL-800 in filename order (one job per label).

set -euo pipefail

PRINTER="QL800"
PAGE_SIZE="38X1"

# Newest matching zip in ~/Downloads
zipfile=$(ls -t /home/arjan/Downloads/pigstyle-purchase-*-labels*.zip 2>/dev/null | head -n 1 || true)

if [ -z "${zipfile:-}" ]; then
    echo "No pigstyle-purchase-*-labels*.zip found in ~/Downloads"
    exit 1
fi

echo "Using: $zipfile"

dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT

unzip -q "$zipfile" -d "$dir"

# Zero-padded filenames sort into newest-first order
mapfile -t files < <(ls "$dir"/*.png 2>/dev/null | sort)

if [ "${#files[@]}" -eq 0 ]; then
    echo "No PNG files found inside $zipfile"
    exit 1
fi

echo "Printing ${#files[@]} label(s) to $PRINTER..."

for f in "${files[@]}"; do
    echo "  -> $(basename "$f")"
    lp -d "$PRINTER" -o "PageSize=$PAGE_SIZE" "$f"
done

echo "Done."
