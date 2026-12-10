# Run in the VS Code terminal (PowerShell) from the project folder:
#   powershell -ExecutionPolicy Bypass -File scripts\setup_graphify.ps1
# Installs graphify (PyPI package "graphifyy") and registers it for your AI assistants.
python -m pip install --upgrade graphifyy
python -m graphify install                 # Claude Code skill (/graphify)
python -m graphify vscode install          # VS Code Copilot Chat: writes .github/copilot-instructions.md
python -m graphify claude install          # CLAUDE.md rules + hook so Claude reads the graph first
Write-Host "Done. Now open your AI assistant in this folder and run:  /graphify ."
Write-Host "It creates graphify-out/ (GRAPH_REPORT.md, graph.json, graph.html). Commit graphify-out/ to the repo."
