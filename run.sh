#!/usr/bin/env bash
# First run installs what is needed; then the app opens at http://127.0.0.1:8000
set -euo pipefail
cd "$(dirname "$0")"
[ -d .venv ] || uv venv -p 3.12 .venv
uv pip install -q -p .venv/bin/python -r requirements.txt
mkdir -p data/voices
for f in fi_FI-harri-medium.onnx fi_FI-harri-medium.onnx.json; do
  if [ ! -f "data/voices/$f" ]; then
    curl -fL -o "data/voices/$f.part" \
      "https://huggingface.co/rhasspy/piper-voices/resolve/main/fi/fi_FI/harri/medium/$f"
    mv "data/voices/$f.part" "data/voices/$f"
  fi
done
echo "Open http://127.0.0.1:8000"
exec .venv/bin/uvicorn app:app --host 127.0.0.1 --port 8000
