# post-tool-use.ps1 — Runs auto-formatting, linters, or logging after edits
# Called automatically after each tool invocation
#
# Software Factory Rules:
#   Rule 6 (Lint Against Slop)      — Run linters/typecheckers after edits
#   Rule 9 (Optimize Verification)  — Fast checks on every edit

param([string]$TOOL_NAME, [string]$TOOL_ARGS, [string]$TOOL_RESULT)

Write-Host "Post-tool: $TOOL_NAME" -ForegroundColor Cyan

# 1. Rule 6 + Rule 9: fast lint/format after Python edits
if ($TOOL_NAME -in @("write", "edit")) {
    $FILE_PATH = ($TOOL_ARGS | ConvertFrom-Json).path
    
    if ($FILE_PATH.EndsWith(".py") -and (Test-Path $FILE_PATH)) {
        Write-Host "Rule 6/9: linting: $FILE_PATH" -ForegroundColor Yellow
        if (Get-Command "ruff" -ErrorAction SilentlyContinue) {
            ruff format $FILE_PATH
            ruff check --fix $FILE_PATH
        }
    }
}

# 2. KB sync nudge (Rule 8)
if ($TOOL_NAME -in @("write", "edit")) {
    $FILE_PATH = ($TOOL_ARGS | ConvertFrom-Json).path
    if ($FILE_PATH -like "*app_core/*" -or $FILE_PATH -like "*services/*" -or $FILE_PATH -eq "main.py") {
        Write-Host "Rule 8: source change — nudge KB sync" -ForegroundColor Yellow
    }
}

Write-Host "Post-tool actions completed" -ForegroundColor Green
exit 0
