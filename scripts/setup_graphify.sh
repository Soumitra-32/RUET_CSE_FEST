#!/usr/bin/env bash
# macOS/Linux/Git-Bash equivalent of setup_graphify.ps1
set -e
python3 -m pip install --upgrade graphifyy || pipx install graphifyy
python3 -m graphify install
python3 -m graphify vscode install || true
python3 -m graphify claude install || true
echo "Done. Open your AI assistant here and run:  /graphify ."
