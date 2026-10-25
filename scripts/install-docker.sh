#!/bin/sh
set -eu

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" 2>/dev/null && pwd || true)"
if [ -n "${TESTGEN_INSTALL_DIR:-}" ]; then
  INSTALL_DIR="$TESTGEN_INSTALL_DIR"
elif [ -n "$SCRIPT_DIR" ] && [ -d "$SCRIPT_DIR/../.git" ]; then
  INSTALL_DIR="$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)"
else
  INSTALL_DIR="$PWD/CPTestcaseGenerator"
fi
BRANCH="${TESTGEN_BRANCH:-Standard}"
REPO_URL="https://github.com/ktoxz/CPTestcaseGenerator.git"

command -v docker >/dev/null 2>&1 || {
  echo "Docker Engine with the Compose plugin is required: https://docs.docker.com/engine/install/" >&2
  exit 1
}
docker info >/dev/null 2>&1 || {
  echo "Docker is installed but its daemon is not running or is not accessible." >&2
  exit 1
}

if [ ! -d "$INSTALL_DIR/.git" ]; then
  command -v git >/dev/null 2>&1 || {
    echo "Git is required to download the repository." >&2
    exit 1
  }
  git clone --branch "$BRANCH" "$REPO_URL" "$INSTALL_DIR"
fi

cd "$INSTALL_DIR"
if [ "${TESTGEN_GPU:-0}" = "1" ]; then
  docker compose -f compose.yaml -f compose.gpu.yaml up -d --build --wait
else
  docker compose up -d --build --wait
fi

echo "Testcase API: http://localhost:${TESTGEN_API_PORT:-8000}/v1/jobs"
echo "Swagger UI:    http://localhost:${TESTGEN_API_PORT:-8000}/docs"
