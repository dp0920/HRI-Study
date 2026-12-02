#!/bin/zsh
# Starts the Reachy Mini daemon with the Homebrew expat library on the path.
# Needed because Homebrew Python 3.14.10 expects a newer libexpat than macOS ships
# (otherwise: "Symbol not found: _XML_SetAllocTrackerActivationThreshold").
# One-time setup: brew install expat
#
# Python is called directly because the `reachy-mini-daemon` entry point starts with
# `#!/bin/sh`, and macOS strips DYLD_* variables when a protected shell launches.
# Use this script instead of running `reachy-mini-daemon` yourself.
cd "$(dirname "$0")"
# One daemon at a time: a second one fails with "address already in use" and "Device or resource busy".
pid=$(lsof -nP -iTCP:8000 -sTCP:LISTEN -t 2>/dev/null | head -1)
if [[ -n $pid ]]; then
  echo "A Reachy daemon is already running (process $pid), so there is nothing to start (python -m webui stops it when you quit)."
  echo "Use it as it is (python -m webui --backend reachy), or stop it first with:  kill -INT $pid"
  exit 0
fi
export DYLD_LIBRARY_PATH=/opt/homebrew/opt/expat/lib${DYLD_LIBRARY_PATH:+:$DYLD_LIBRARY_PATH}
if [[ -x .venv/bin/python ]]; then
  PY=.venv/bin/python
else
  PY=reachy-env/bin/python
fi
exec "$PY" -c "import sys; from reachy_mini.daemon.app.main import main; sys.exit(main())" "$@"
