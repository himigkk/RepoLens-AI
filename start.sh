#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else "Python 3.11+ required")'
  python3 -m venv .venv
fi
.venv/bin/python -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else "Python 3.11+ required; recreate old virtual environment")'
# First try installed dependencies without contacting a package index. On a
# fresh environment (or changed requirements) install the required packages.
if ! .venv/bin/python -m pip install --disable-pip-version-check --no-index -r requirements.txt >/dev/null 2>&1; then
  .venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt
fi
if [ ! -f frontend/dist/index.html ]; then
  (cd frontend && npm ci && npm run build)
fi
echo "Open http://127.0.0.1:8765 in your browser."
exec .venv/bin/python -m repolens
