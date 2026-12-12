# run.ps1 — Workspace Entrypoint
param([string]$cmd, [string]$arg)

$SCRIPT_DIR = Split-Path $MyInvocation.MyCommand.Path
$CLAUDE_DIR = Join-Path $SCRIPT_DIR ".opencode"

if ($cmd -eq "init") {
    Write-Host "Initializing workspace..."
    # Add verification logic
} elseif ($cmd -eq "task") {
    Write-Host "Router triage: $arg"
} elseif ($cmd -eq "verify") {
    & "$CLAUDE_DIR\hooks\stop.ps1"
} elseif ($cmd -eq "tree") {
    Get-ChildItem -Recurse -Path $SCRIPT_DIR
} else {
    Write-Host "Usage: .\run.ps1 {init|task|verify|tree}"
}
