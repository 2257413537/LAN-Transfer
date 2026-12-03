#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"

python_bin="${LAN_TRANSFER_PYTHON:-}"
if [[ -z "$python_bin" ]]; then
    if [[ -x .venv/bin/python ]]; then
        python_bin=.venv/bin/python
    else
        python_bin=python3
    fi
fi

if [[ "$(uname -s)" != Darwin ]]; then
    echo "Run this script on macOS." >&2
    exit 1
fi

# PyInstaller uses the host's Python architecture for the resulting .app.
export PYINSTALLER_CONFIG_DIR="${PYINSTALLER_CONFIG_DIR:-$PWD/build/.pyinstaller}"
build_args=(
    --noconfirm --windowed
    --name 'LAN Transfer'
    --osx-bundle-identifier com.lantransfer.desktop
    --icon public/app.ico
    --add-data public:public
    --add-data VERSION:.
)

# The Codex Python distribution loads this distrust list next to ssl.py.
# Standard Python installations have no such file.
ssl_companion=$("$python_bin" -c 'import ssl; from pathlib import Path; print(Path(ssl.__file__).with_name("codex-rejected-cas.pem"))')
if [[ -f "$ssl_companion" ]]; then
    build_args+=(--add-data "$ssl_companion:.")
fi

"$python_bin" -m PyInstaller "${build_args[@]}" desktop.py
