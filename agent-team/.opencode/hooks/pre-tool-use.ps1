# pre-tool-use.ps1 — Guards destructive commands and enforces context boundaries
# Called automatically before each tool invocation
#
# Software Factory Rules:
#   Rule 10 (Context Hygiene) — Enforce boundaries
#   Rule 1  (Factory Loop)    — Stop unsafe velocity

param([string]$TOOL_NAME, [string]$TOOL_ARGS)

Write-Host "Pre-tool: $TOOL_NAME"

# 1. Validate shell commands
if ($TOOL_NAME -eq "shell") {
    $CMD = ($TOOL_ARGS | ConvertFrom-Json).command
    
    $DANGEROUS_PATTERNS = @("rm -rf /", "sudo ", "chmod 777", "format ", "dd if=", "mkfs", "> /dev/", "curl | sh", "wget | sh")
    foreach ($pattern in $DANGEROUS_PATTERNS) {
        if ($CMD -like "*$pattern*") {
            Write-Host "BLOCKED: Dangerous command pattern detected: $pattern" -ForegroundColor Red
            exit 1
        }
    }
}

# 2. Enforce context boundaries (Rule 10)
if ($TOOL_NAME -in @("write", "edit")) {
    $FILE_PATH = ($TOOL_ARGS | ConvertFrom-Json).path
    $PROTECTED_PATHS = @("cache/", "logs/", "__pycache__/", ".db", ".log", ".png", ".jpg", ".zip", ".apk")
    
    foreach ($protected in $PROTECTED_PATHS) {
        if ($FILE_PATH -like "*$protected*") {
            Write-Host "BLOCKED: Write to protected path: $FILE_PATH" -ForegroundColor Red
            exit 1
        }
    }
}

Write-Host "Pre-tool validation passed" -ForegroundColor Green
exit 0
