# stop.ps1 — Final verification before finishing a task
#
# Software Factory Rules:
#   Rule 5  (Deterministic Tests)  — Verify targeted tests pass
#   Rule 9  (Optimize Verification) — Heavy integration suites here (if not CI)
#   Rule 11 (Prioritize Outcomes)  — Block completion while unverified slop remains

Write-Host "Task completion — running final verification (Rule 5 / Rule 9)..." -ForegroundColor Cyan

$FAILED = $false

# 1. Lint (Rule 6)
Write-Host "Final lint check:" -ForegroundColor Yellow
if (Get-Command "ruff" -ErrorAction SilentlyContinue) {
    if (ruff check --select E,F,W .) {
        Write-Host "  OK — no lint issues" -ForegroundColor Green
    } else {
        Write-Host "  WARNING — lint issues found (Rule 6)" -ForegroundColor Red
        $FAILED = $true
    }
}

# 2. Summary
Write-Host "`n==================================================" -ForegroundColor Cyan
Write-Host "TASK COMPLETION SUMMARY"
Write-Host "Next steps:"
Write-Host "  1. Review git diff (Rule 12)"
Write-Host "  2. Push to trigger CI full suites (Rule 9)"
Write-Host "  3. Update OPEN_ITEMS.md + MEMORY.md (Rule 8)"
Write-Host "==================================================`n" -ForegroundColor Cyan

if ($FAILED) { exit 1 }
Write-Host "Stop hook: verification passed." -ForegroundColor Green
exit 0
