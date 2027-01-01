#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else "Python 3.11+ required")'
  python3 -m venv .venv
fi
.venv/bin/python -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else "Python 3.11+ required; recreate old virtual environment")'
.venv/bin/python -m pip install -r requirements.txt
if [ ! -f frontend/dist/index.html ]; then
  (cd frontend && npm ci && npm run build)
fi
echo "Open http://127.0.0.1:8765 in your browser."
exec .venv/bin/python -m repolens
