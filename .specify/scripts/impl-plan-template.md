# Implementation Plan Template

## Technical Context
- **Language**: Python 3.13
- **Framework**: Kivy / KivyMD 2.0
- **Platform**: Android (API 21-33), Desktop (Windows/Linux/macOS)
- **Database**: SQLite (WAL mode, single-writer DatabaseWorker)
- **Architecture**: MVC with coordinators in pp_core/
- **Entry Point**: main.py (delegating shell, ~512 lines)

## Constitution Check
- [ ] No blocking operations on UI thread (use Clock.schedule_once)
- [ ] Hidden overlays must be disabled: True, not just transparent
- [ ] Explicit bar heights (dp(80)/dp(72)), no minimum_height
- [ ] daptive_size: True for centering controls
- [ ] DirectionalHorizontalScrollMixin for nested scroll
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
