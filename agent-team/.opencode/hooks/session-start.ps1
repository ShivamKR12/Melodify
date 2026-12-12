# session-start.ps1 — Session start: checks git status, memory/MEMORY.md, and clean context state
# Called automatically by the agent runtime on session initialization
#
# Software Factory Rules:
#   Rule 1 (Factory Loop)   — Verify environment before any forward velocity
#   Rule 10 (Context Hygiene) — Start each task with fresh research from docs/kb/; discard failed experiments

Write-Host "Software Factory: session starting — initializing workspace context..." -ForegroundColor Cyan

# 1. Verify workspace root
$WORKSPACE_ROOT = Get-Location
$REPO_ROOT = $WORKSPACE_ROOT
if (Test-Path "$WORKSPACE_ROOT\..\.git") {
    $REPO_ROOT = Resolve-Path "$WORKSPACE_ROOT\.."
}
Set-Location $REPO_ROOT

# 2. Git status (Rule 1: back pressure)
Write-Host "Git status:" -ForegroundColor Yellow
git status --short 2>$null || Write-Host "  (not a git repo or clean)"

# 3. Clean-context check (Rule 10)
Write-Host "Context hygiene check:" -ForegroundColor Yellow
$STALE = @()
foreach ($pat in @(".build_*", "*.part", "__pycache__", ".pytest_cache")) {
    if (Get-ChildItem -Path . -Filter $pat -Recurse -ErrorAction SilentlyContinue) {
        $STALE += $pat
    }
}
if ($STALE.Count -gt 0) {
    Write-Host "  WARNING stale artifacts present: $($STALE -join ', ')" -ForegroundColor Red
} else {
    Write-Host "  OK — no stale build/cache artifacts detected" -ForegroundColor Green
}

# 4. MEMORY.md check (Rule 10 + Rule 6)
$MEMORY_FILE = "$REPO_ROOT\agent-team\memory\MEMORY.md"
if (Test-Path $MEMORY_FILE) {
    Write-Host "Memory log found: $MEMORY_FILE"
    Write-Host "  Recent decisions/lessons:" -ForegroundColor Yellow
    Select-String -Path $MEMORY_FILE -Pattern "^### (DEC|LESSON|CONVENTION|EXPERIMENT|ANTI-PATTERN)" | Select-Object -Last 5
} else {
    Write-Host "  WARNING: memory/MEMORY.md not found" -ForegroundColor Red
}

# 5. Knowledge base index (Rule 10)
if (Test-Path "docs/kb/INDEX.md") {
    Write-Host "Knowledge base index found (docs/kb/INDEX.md)" -ForegroundColor Green
} else {
    Write-Host "  NOTE: docs/kb/INDEX.md not found here" -ForegroundColor Red
}

# 6. Open items
if (Test-Path "docs/kb/OPEN_ITEMS.md") {
    Write-Host "Open items:" -ForegroundColor Yellow
    Select-String -Path "docs/kb/OPEN_ITEMS.md" -Pattern "^### (OI|DEC)-" | Select-Object -First 5
}

# 7. Quick lint sanity (Rule 9)
Write-Host "Quick lint check:" -ForegroundColor Yellow
if (Get-Command "ruff" -ErrorAction SilentlyContinue) {
    ruff check --select E,F,W --quiet . 2>$null | Select-Object -First 10
} else {
    Write-Host "  (ruff not installed)"
}

Write-Host "`n==================================================" -ForegroundColor Cyan
Write-Host "Session ready"
Write-Host "  Workspace : $WORKSPACE_ROOT"
Write-Host "  Repo root : $REPO_ROOT"
Write-Host "  Python    : $(python --version 2>&1)"
Write-Host "  Branch    : $(git branch --show-current 2>$null)"
Write-Host "==================================================`n" -ForegroundColor Cyan
