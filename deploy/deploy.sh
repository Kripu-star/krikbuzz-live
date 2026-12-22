#!/bin/bash
# Run on the server from the repo root: pull the latest main and restart what changed.
set -euo pipefail
cd "$(dirname "$0")/.."

git pull --ff-only
docker compose up -d --build --wait
docker image prune -f
docker compose ps
