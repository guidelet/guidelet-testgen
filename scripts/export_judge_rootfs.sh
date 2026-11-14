#!/bin/bash
# Export the judge images' root filesystems for the bwrap (DMOJ-style) judge.
# Usage: scripts/export_judge_rootfs.sh <dest>   then  export TESTGEN_BWRAP_ROOTFS=<dest>
# Re-run after rebuilding an image; <dest>/<image>.image-id records which build was exported.
set -euo pipefail
DEST=${1:?destination directory}
mkdir -p "$DEST"
for tag in $(python3 -c "import json;print(' '.join(i['tag'] for i in json.load(open('config/runtimes.json'))['images'].values()))"); do
  dir="$DEST/${tag%%:*}"
  [ -e "$dir" ] && mv "$dir" "$dir.old-$(date +%s)"
  mkdir -p "$dir"
  cid=$(docker create "$tag" true)
  docker export "$cid" | tar -x -C "$dir"
  docker rm "$cid" >/dev/null
  mkdir -p "$dir/src" "$dir/work"   # bind-mount points (the root is mounted read-only)
  docker inspect --format '{{json .Config.Env}}' "$tag" > "$dir.env.json"
  docker image inspect --format '{{.Id}}' "$tag" > "$dir.image-id"
  echo "$tag -> $dir"
done
