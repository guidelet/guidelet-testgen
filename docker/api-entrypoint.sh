#!/bin/sh
set -eu

# A shared workspace is required because the sibling Docker daemon resolves
# bind-mount source paths in its own filesystem namespace.
cp -a /opt/testgen/. /workspace/
mkdir -p /workspace/output/api/jobs
cd /workspace
# Why: the package lives in src/ and must be imported from the shared workspace copy.
export PYTHONPATH="/workspace/src${PYTHONPATH:+:$PYTHONPATH}"

echo "Waiting for the judge Docker daemon..."
until docker info >/dev/null 2>&1; do
  sleep 2
done

echo "Waiting for Ollama model ${TESTGEN_OLLAMA_MODEL}..."
python - <<'PY'
import json
import os
import time
import urllib.request

base = os.environ["TESTGEN_OLLAMA_URL"].rstrip("/")
wanted = os.environ["TESTGEN_OLLAMA_MODEL"]
deadline = time.monotonic() + 1800
while time.monotonic() < deadline:
    try:
        with urllib.request.urlopen(base + "/api/tags", timeout=5) as response:
            names = {item["name"] for item in json.load(response).get("models", [])}
        if wanted in names or any(name.split(":")[0] == wanted for name in names):
            break
    except Exception:
        pass
    time.sleep(3)
else:
    raise SystemExit(f"Ollama model {wanted!r} was not ready after 30 minutes")
PY

echo "Starting Testcase Generator API on :8000"
exec python scripts/serve_api.py --host 0.0.0.0 --port 8000
