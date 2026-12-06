# OI-020 / DEC-025 Device Verification (partial)

**Device:** RZCY91AQGKW (SM-A176B, Android 16 / SDK 37)
**APK:** built by GitHub Actions run `47611412027`, commit `432ba0c`
**Date:** 2026-12-06
**Important:** Antigravity landed `46bcc33` after this APK (3-button dialog overflow fix,
Rule-12 collapse on `history_header_box`, tinted filter button, Mood-card FBO reduction).
The captures below therefore show the **pre-polish** layout; re-verify the polished
dialog on device when the active phone call ends.

## Verified visually
- `02_search_idle.png` — Search shows only "Explore & Discover" + "Moods & Genres"; provider chips and top-right Spotify button are gone; filter button present.
- `04_filter_dialog.png` — "Search Filters" dialog with All Sources (selected), JioSaavn, YouTube radio options + "Include AI content" checkbox + DONE button.
- `06_new_playlist_dialog.png` — Library → "+" → New Playlist dialog now includes **IMPORT SPOTIFY** alongside CANCEL/CREATE.
- Telemetry: `app.show_search_filter_dialog`, `app.on_search_focus_change` recorded.

## Not verified (blocked by device state)
- Focus-gated Recent Searches **with actual history entries** — no history existed in the fresh DB, and a subsequent attempt was disrupted by an **active phone call** on the device, which intercepted ADB taps (one tap landed in the Phone dialer app).
- Source-radio selection and AI-toggle re-filtering on device.

## Rule learned
Before any ADB tap batch, check the status bar / `dumpsys telecom` for an active call. An active call silently redirects taps to the Phone app, producing false "app unresponsive" conclusions.

## Evidence files
`01_home.png`, `02_search_idle.png`, `03_search_focused.png`, `04_filter_dialog.png`,
`05_library.png`, `06_new_playlist_dialog.png`, `07_after_search.png`,
`08_history_on_focus.png`, `09_youtube_selected.png` (last three affected by the call).
