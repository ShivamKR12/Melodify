# Known problems, behaviour and engineering decisions

Everything below is honest about what is open vs resolved as of `v0.1.22` + OI-022 follow-up commits (`2026-12-07`).

## Resolved in `v0.1.16` -> `v0.1.22`
- **Library card taps, back navigation & hidden overlay touch blocking (`OI-001`, `OI-009`, `OI-012`):** **Resolved & Device-Verified** (`v0.1.18`–`v0.1.22`).
- **MiniPlayer swipe-down dismissal (`OI-002`):** **Resolved & Device-Verified** (`v0122_02_mini_before_swipe.png` -> `v0122_03_mini_after_swipe.png`); fixed two-pass `on_touch_up` fallthrough in `MiniPlayerCard`.
- **Hindi Devanagari lyrics & mixed-script row tofu (`OI-012`):** **Resolved & Device-Verified** (`v0122_07_hindi_lyrics_verified.png`, `v0122_04_library_downloaded.png`); fixed KivyMD 2.0 `theme_font_name='Custom'` override and put bundled `fonts/NotoSansDevanagari.ttf` first on Android.
- **YouTube live buffering spinner visual (`OI-012`):** **Verified on `SM_A176B`** (`v0122_06_yt_spinner_live.png`).
- **Foreground `MusicPlayback` service, `MediaSession` & `AudioEffect` EQ:** **Verified active on `SM_A176B`** (`Notification id=4109`, `KivyMusicSession`, `AndroidAudioFX` 5 bands).
- **Cross-OS DB isolation, cold Search/Library switch lag, Spotify import relocation, focus-gated Search history & filter dialog (`OI-020` / `DEC-025`):** **Resolved & Device-Verified** (`0` foreign OS rows, `android.allow_backup = False`, `20.88ms`/`25.53ms` headless switches, `17.2–44.4ms` warm Android switches).
- **Android `/Android/media/` SFX & WhatsApp voice-note pollution (`OI-021` / `DEC-027`):** **Resolved & Device-Verified** (`2` clean tracks in `Offline Songs`: `Game_Changer.mp3`, `Over_the_Horizon.m4a`; `0` excluded hits).
- **`OI-004` (`DEC-026`) adaptive bitrate, 64-entry LRU + disk `access.json`, keyset pagination & `MELODIFY_PERFETTO=1` Perfetto trace:** **Implemented & Device-Verified** (`PERFETTO_ANALYSIS_20261206.md`: `home_first_frame=22.758ms`, `first_tap=6.392ms`, 60Hz cadence).
- **OI-022 / DEC-028 five user-reported fixes (commits `3563287`, `84bc7e2`, `0774892` -> `v0.1.23`):** **Resolved & Device-Verified ✅** (`test_oi022_regressions.py` 6/6, `18/18` mutants killed, CI `47858389652` & APK `47858393625` GREEN). Verified live on `SM_A176B` (`06_Runtime_Evidence/device_pass_20261207_oi022_final/`): `00_warm_06.png` -> `02_home_warm_settled.png` (opaque top-pinned 4×2 Home skeleton), `41_yt_kesariya_search.png` (`Sony Music India`, `7clouds`, zero `Unknown Artist` & zero thumbnail overlap), `37_current_before_seek.png` (`01:52`) -> `38_lyrics_seeked_mid_playing.png` (`02:36`, immediate synced Devanagari lyrics + `MDIcon` `music-note` markers), `FINAL_LOGCAT_ERRORS=0`.

## Open items & deliberate trade-offs
| Item | Current behaviour | Classification |
|---|---|---|
| **Windows host MITM proxy TLS (`OI-005`)** | `test_07_youtube_provider_search` fails on Windows dev host through local proxy (`SSL: CERTIFICATE_VERIFY_FAILED`); GitHub Actions Linux CI passes cleanly | Dev environment quirk (production TLS kept strict) |
| **Navigation transition frame jank follow-up** | `melodify_final_0.1.20.perfetto-trace` recorded `109` janky-frame increments across an 18s window containing 3 `FadeTransition` switches (`PERFETTO_ANALYSIS_20261206.md`), while first-frame (`22.758ms`) and first-tap (`6.392ms`) are fast | Future polish backlog |
| **Search hint overlap on programmatic text** | When Search chip sets `search_input.text` programmatically (e.g. `"Trending Hits"`), `MDTextFieldHintText` stays overlaid on focusless fill (`23_yt_spinner_mid.png` observation) | Low-priority cosmetic issue |
| **Static-image GL memory under rapid image bursts** | Normal active memory on `SM_A176B` stays responsive, though rapid 16-thumbnail search decodes + `on_touch_up` edge cases should remain under long-session memory profiling (`meminfo`) | Long-session memory profiling pending |
| **Android progressive streaming** | Desktop PCM pipeline (`FFmpeg` -> DSP) is progressive; Android `SoundAndroidPlayer` downloads `.mp4`/audio file to cache before starting playback (~3-5s on cellular/Wi-Fi) | Deliberate Phase-1 trade-off (requires ExoPlayer/Media3 JNI rewrite to stream packets mid-download) |
| **CJK/Arabic/Gurmukhi/Hangul scripts** | `OI-022` added `app.font_for_text` per-script fallbacks for Punjabi/Tamil/Telugu/Bengali/Gujarati/Kannada/Malayalam/Arabic/CJK; bundled `NotoSansDevanagari.ttf` still covers Latin + Devanagari. Exotic-script glyph coverage depends on the device's installed fonts | Improved, not exhaustively device-verified |
| **Root `requirements.txt` vs `buildozer.spec`** | Root uses loose floors for desktop convenience; Android & GitHub Actions pin exact tested versions (`buildozer.spec`, `.github/workflows/test.yml`) | Deliberate separation |
