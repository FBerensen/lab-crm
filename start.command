#!/bin/bash
set -e
cd "$(dirname "$0")"

# Finder может открыть Terminal без путей Homebrew и nvm.
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
for bin in "${NVM_DIR:-$HOME/.nvm}"/versions/node/v24.*/bin; do
    if [[ -x "$bin/node" ]]; then
        export PATH="$bin:$PATH"
    fi
done

if [[ -x backend/.venv/bin/python ]]; then
    exec backend/.venv/bin/python start.py
elif command -v python3.12 >/dev/null; then
    exec python3.12 start.py
else
    exec python3 start.py
fi
