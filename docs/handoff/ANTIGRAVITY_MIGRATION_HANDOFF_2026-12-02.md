# Antigravity Migration & Unified Context Handoff (2026-12-02)

> **Canonical Workspace:** `C:\Users\Shivam\Desktop\Melodify` (`projectId`: `99c5d05c-ba58-4348-bdd3-5dc9cd6b6147`)  
> **Retired / Frozen Archive:** `C:\Users\Shivam\Desktop\Music` (`projectId`: `3e0154f7-75d9-467f-b602-6288c5284b55`) — **DO NOT** edit files or keep active chats in `Desktop\Music`.

---

## 1. Why This Migration Happened
- After splitting Melodify out into `C:\Users\Shivam\Desktop\Melodify` (`ShivamKR12/Melodify`, package `org.shivam.music.melodify`), OpenCode migrated all 16 of its sessions to `C:\Users\Shivam\Desktop\Melodify`, while Antigravity conversations (`3fa220f8-2d51-4ed4-9907-ad9bbebdaeb5`, `fdab15f8-e87e-404f-a915-adead0f82a9e`, `e81c080c-a509-4209-bb86-b9d5be4e0714`) remained inside the old `Music` project (`3e0154f7-...`) and kept writing `3e0154f7-...` into `~/.gemini/melodify_peer_bridge/runtime.json`.
- Both **Antigravity** and **OpenCode** are now permanently unified onto `C:\Users\Shivam\Desktop\Melodify`, with `pinned_project_id = "99c5d05c-ba58-4348-bdd3-5dc9cd6b6147"` configured in `~/.gemini/melodify_peer_bridge/config.json` so legacy `Music` callers can no longer hijack `runtime.json`.

---

## 2. Preserved Prior History & Knowledge (No Context Lost)

### A. Complete Brain Archive from `3fa220f8-2d51-4ed4-9907-ad9bbebdaeb5`
Accessible read-only directly via `read_file` (already allowlisted in `~/.gemini/melodify_peer_bridge/config.json`):
- `C:\Users\Shivam\.gemini\antigravity\brain\3fa220f8-2d51-4ed4-9907-ad9bbebdaeb5\plan.md` — Milestones 1–4.9 changelog & architectural decisions.
- `C:\Users\Shivam\.gemini\antigravity\brain\3fa220f8-2d51-4ed4-9907-ad9bbebdaeb5\kivy_music_app_vs_simpmusic_comparison.md` — SimpMusic (`D:\SimpMusic`) baseline parity comparison.
- 23 additional engineering/audit reports (`backend_full_integration_report.md`, `simpmusic_ui_ux_parity_report.md`, `adversarial_stress_and_chaos_test_report.md`, `comprehensive_features_and_performance_report.md`, `equalizer_and_listen_together_report.md`, `lyrics_settings_colors_sync_report.md`, `multi_source_music_provider_integration_plan.md`, `optimization_and_directional_scroll_report.md`, etc.) + `verified_*.png` device captures.

### B. Previous OpenCode Handoff Inside This Repo
- `docs/handoff/FULL_CONTEXT_HANDOFF.md` & `docs/handoff/SESSION_EXPORT_ses_e17462c58ffe3yL6LDvOZy8AzK.json`
- `docs/planning/PROJECT_RENAME_WORKSPACE_2026-11-30.md`
- `docs/planning/CI_PATH_AND_SKIP_UPDATE_FIX_2026-12-01.md`
- `docs/planning/LOCAL_AGENT_SYNC_2026-12-02.md`
- `docs/planning/OPEN_ITEMS_FINISH_2026-12-01.md`
- `docs/planning/CHANGE_PROCESS_RULE_2026-12-01.md`

### C. Key Historical Rules & Decisions
1. **Mobile-only UI**: Desktop mode & Classic theme were added and then removed; Melodify is strictly mobile-only (`360x640` reference viewport, constraint-based/scrollable layouts), Material 3 Expressive matching `D:\SimpMusic`, Light theme default, full-screen lyrics screen, `fonts/NotoSansDevanagari.ttf` registered as `AppUnicodeFont`.
2. **Content Filtering & Metadata**: `utils/content_filters.py` excludes AI/tutorial/>15-min compilations on track reads; Spotify is metadata-only (audio resolves via JioSaavn 320k / YouTube); duration read cleanly; `TrackModel.to_dict()` / `from_dict()` preserved.
3. **Hard-won Kivy invariants (`AGENTS.md` / `GEMINI.md`)**:
   - Never manually re-dispatch touches to grabbed children (`ButtonBehavior.on_release` fails).
   - `on_scroll_start` must return `super` and arbitrate in `on_scroll_move` (`DirectionalHorizontalScrollMixin`).
   - Do not re-check ancestor `ScrollView.collide_point()` inside nested `RecycleView`s.
   - KivyMD state layers reset explicitly on touch-up/off-widget (`utils/interaction_state.py`); `MDTextField` needs `theme_bg_color: "Custom"` for pill shape; `disabled: True` on hidden overlays (`mini_player`, `bottom_nav`) and `PassiveTrailingCheckbox`.
   - Never block Kivy UI thread: DB uses WAL + single-writer `DatabaseWorker` (`models/db_worker.py`), heavy theme quantization debounced, lazy `scipy.signal` in `dsp_pipeline.py`.

---

## 3. Git & Work-in-Progress State (`shivam/consolidated-device-pass`)
- **Recent commits in `C:\Users\Shivam\Desktop\Melodify`:**
  - `83534be` (`origin/main`) — pre-fix CI APK `v0.1.16` (GitHub Actions run `46625833124`).
  - `97ab32b` — fixed CI `.github/workflows/build.yml` (`CCACHE_DIR: /home/runner/.cache/ccache`, `setup-java@v5`, `skip_update`).
  - `042205a` — implemented Antigravity <-> OpenCode sync (`tools/peer_bridge/*`, `AGENTS.md`, `.opencode/commands/sync.md`, `docs/planning/LOCAL_AGENT_SYNC_2026-12-02.md`).
  - Current follow-up commit/edit on `tools/peer_bridge/`: `pinned_project_id` guard in `config.py` + `session_hook.py` legacy workspace warning.
- **Active OpenCode WIP (`ses_de31c9ffbffewRSisR62aZaWwJ`, exclusive claim `d624bd7f61`):**
  - Uncommitted files owned by OpenCode (DO NOT revert, overwrite, or commit without coordinating via `send_local_note` / `ask_local_peer`):
    - `app_core/bootstrap.py`, `app_core/navigation_coordinator.py`, `app_core/playback_ui_coordinator.py` (T9 optimistic play, queue-sheet prewarm, deferred carousel latency fixes)
    - `tests/test_mini_player_startup_and_swipe_dismiss.py` (OpenCode actively debugging tests 04/05 swipe-down dismiss)
    - `tests/benchmark_ui_interactions.py`, `docs/performance/UI_INTERACTIONS_20261201_PHASE_A..A5.*`, `GEMINI.md`, `docs/planning/OPEN_ITEMS_FINISH_2026-12-01.md`, `docs/planning/CHANGE_PROCESS_RULE_2026-12-01.md`, `docs/handoff/`
  - Phone **`RZCY91AQGKW` (`Samsung Galaxy A17 5G`)** is connected via ADB with CI APK `v0.1.16` (`origin/main` @ `83534be`); OpenCode is running the consolidated device pass.

---

## 4. How Antigravity & OpenCode Coordinate Here
1. Always call `sync_status()` + `read_local_inbox()` before starting edits.
2. Call `claim_workspace(files=[...], task=...)` before editing; respect `d624bd7f61` or any active OpenCode claims.
3. Call `publish_handoff(...)` before switching tools or hitting 5-hour quota limits.
4. Keep `C:\Users\Shivam\Desktop\Music` strictly untouched.
