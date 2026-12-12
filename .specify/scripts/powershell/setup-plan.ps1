#!/usr/bin/env pwsh
<#
.SYNOPSIS
Setup plan script for Melodify project - outputs JSON with project context for planning workflow.

.DESCRIPTION
This script gathers project information and outputs JSON for the planning workflow.
It identifies the feature spec, implementation plan template, feature directory, and branch name.

.OUTPUTS
JSON object with:
- FEATURE_SPEC: Path to feature specification
- IMPL_PLAN: Path to implementation plan template
- FEATURE_DIR: Directory for feature artifacts
- BRANCH: Current git branch name
#>

# Set strict mode
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# Get repository root
$repoRoot = (git rev-parse --show-toplevel 2>$null).Trim()
if (-not $repoRoot) {
    $repoRoot = $PSScriptRoot
    while (-not (Test-Path (Join-Path $repoRoot ".git")) -and $repoRoot -ne (Split-Path $repoRoot -Parent)) {
        $repoRoot = Split-Path $repoRoot -Parent
    }
}

# Get current branch
$branch = (git branch --show-current 2>$null).Trim()
if (-not $branch) {
    $branch = "main"
}

# Define paths relative to repo root
$specDir = Join-Path $repoRoot ".specify"
$scriptsDir = Join-Path $specDir "scripts"
$memoryDir = Join-Path $specDir "memory"
$featuresDir = Join-Path $specDir "features"

# Ensure directories exist
$null = New-Item -ItemType Directory -Path $scriptsDir -Force
$null = New-Item -ItemType Directory -Path $memoryDir -Force
$null = New-Item -ItemType Directory -Path $featuresDir -Force

# Feature spec path (for new features, this would be created)
$featureSpec = Join-Path $featuresDir "FEATURE_SPEC.md"

# Implementation plan template
$implPlanTemplate = Join-Path $scriptsDir "impl-plan-template.md"
if (-not (Test-Path $implPlanTemplate)) {
    # Create default implementation plan template
    @"
# Implementation Plan Template

## Technical Context
- **Language**: Python 3.13
- **Framework**: Kivy / KivyMD 2.0
- **Platform**: Android (API 21-33), Desktop (Windows/Linux/macOS)
- **Database**: SQLite (WAL mode, single-writer DatabaseWorker)
- **Architecture**: MVC with coordinators in `app_core/`
- **Entry Point**: `main.py` (delegating shell, ~512 lines)

## Constitution Check
- [ ] No blocking operations on UI thread (use Clock.schedule_once)
- [ ] Hidden overlays must be `disabled: True`, not just transparent
- [ ] Explicit bar heights (dp(80)/dp(72)), no `minimum_height`
- [ ] `adaptive_size: True` for centering controls
- [ ] `DirectionalHorizontalScrollMixin` for nested scroll
- [ ] Debounced theming (theme_utils.py)
- [ ] 4-tier verification: Unit -> Integration/Headless -> Device -> Performance

## Phase 0: Research
- [ ] Resolve all NEEDS CLARIFICATION items
- [ ] Document decisions in research.md

## Phase 1: Design & Contracts
- [ ] data-model.md: Entities, fields, relationships, validation
- [ ] contracts/: Interface definitions (if applicable)
- [ ] quickstart.md: Validation scenarios

## Phase 2: Implementation
- [ ] tasks.md: Detailed task breakdown
- [ ] Implementation following 8-Priority Execution Order

## Phase 3: Verification
- [ ] Unit tests (targeted, local)
- [ ] Integration/Headless tests (CI)
- [ ] Device tests (physical)
- [ ] Performance benchmarks

## Rollback Plan
- [ ] Document rollback steps
"@ | Set-Content -Path $implPlanTemplate -Encoding UTF8
}

# Feature directory for artifacts
$featureDir = Join-Path $featuresDir "$(Get-Date -Format 'yyyy-MM-dd')-feature"

# Output JSON
$output = @{
    FEATURE_SPEC = $featureSpec
    IMPL_PLAN = $implPlanTemplate
    FEATURE_DIR = $featureDir
    BRANCH = $branch
} | ConvertTo-Json -Depth 5 -Compress

Write-Output $output