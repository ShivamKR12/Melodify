# Melodify — Step-by-Step Build Guide

A personal, mobile-first music player built with **Python 3.13 + Kivy 2.3.1 + KivyMD 2.0**.
It streams from YouTube/Spotify/JioSaavn, keeps a local/offline library in SQLite,
plays audio through a decode → DSP → output pipeline, and targets Android via
python-for-android (Buildozer). Desktop uses a fixed **360×640** reference viewport.

This guide takes you from a fresh machine to a running app and an APK, and it
collects **every quirk** discovered the hard way. It is intentionally "just
enough to make it work" — do not try to turn this into a product-scale
architecture (no ViewModels, no WorkManager, no Paging 3, no DI framework).

---

## 1. Prerequisites

| Requirement | Notes |
|---|---|
| Python **3.13** | Required (modern Python 3.13 syntax only). |
| `pip` | Use a venv to avoid polluting system Python. |
| `ffmpeg` on `PATH` | Required for desktop audio handling (ffpyplayer backend). |
| Git | For the repo and hooks. |
| Linux/WSL or macOS for the **Android APK** | Buildozer does not run on Windows. |
| Java 17 + Android SDK (API 33) + Buildozer | For the APK; CI has all of this preinstalled. |
| A phone with USB debugging for device verification | Optional but recommended. |

Quick machine setup:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
# Enable the repo hooks (KB sync + claim guard) once per clone:
git config core.hooksPath .githooks
```

`requirements.txt` (dev) is loose; the Android build pins exact versions in
`buildozer.spec` (`kivy==2.3.1`, `kivymd==2.0.0`, `materialyoucolor==3.0.4`,
`asynckivy==0.6.4`, `pillow==11.2.1`, `requests==2.32.5`, `urllib3==2.5.0`,
`yt_dlp==2026.11.23`, `pyjnius`, `openssl`, `sqlite3`, `android`).

---

## 2. First run (desktop)

From the repository root:

```bash
python main.py
```

On desktop the window is fixed at **360×640** (set via Kivy `Config` in
`main.py`). The app boots to the **Home** screen, populates data in staged
startup (populate home → populate library/history → apply theme → background
tasks), and shows the bottom navigation + mini player when a track is active.

Headless mode (for tests only):

```bash
set KIVY_HEADLESS=1
python main.py   # or run a test script
```

`KIVY_HEADLESS=1` disables transition timers, background network polling and
real audio output. Tests set this themselves.

---

## 3. Project layout

| Path | Purpose |
|---|---|
| `main.py` | Thin delegating shell (`MusicApp`). No business logic; forwards to coordinators. |
| `app_core/` | Coordinators: bootstrap, state, service_container, lifecycle, navigation, settings, playback UI, lyrics, playlist options, catalog, search, plus `early_startup.py` (Android pre-Kivy) and `sheets.py` (modal registry). |
| `controllers/` | `PlayerController`: playback state, queue, favorites, repeat/shuffle, seek. |
| `services/` | Audio engine, decoder manager, DSP pipeline, buffer manager, audio output, yt-dlp extractor, multi-source providers (YouTube/Spotify/JioSaavn), telemetry, logger, Android bridges (`android_media_lifecycle`, `android_system_ui`, `android_audio_fx`, `android_system_state`, `platform_log_bridge`), sponsorblock, lyrics service, recommendation engine, listen-together, perfetto. |
| `models/` | `database.py` (SQLite schema + WAL worker), `db_worker.py` (daemon writer), `track_model.py` (serialization + safe numeric parsing). |
| `views/` | `main.kv` (includes `home.kv` upfront), the remaining screen `.kv` files in `views/screens/` (loaded lazily via `LazyScreenManager`), shared widgets in `views/components.py` and `views/screens.py`. |
| `utils/` | Theming (`theme_utils.py`), media/cache helpers (`media_utils.py`, `local_audio_utils.py`), content filters, haptics, interaction state, motion, `script_text.py` (multi-script text handling), text normalization. |
| `fonts/` | Bundled `NotoSansDevanagari.ttf` (OFL) for Latin + Devanagari; registered as `AppUnicodeFont`. |
| `assets/` | Presplash image. |
| `android_src/org/shivam/music/` | Java bridges: `MediaSessionBridge.java`, `SystemUiBridge.java`. |
| `service/main.py` | p4a foreground service (`MusicPlayback`) — notification + state mirroring (does not own audio). |
| `recipes/` | Local Buildozer recipes: `kivymd`, `materialshapes`, `materialyoucolor`. |
| `buildozer.spec` | Android packaging config (see §7). |
| `tools/` | Device pass (`consolidated_device_pass.py`, `android_dumpsys.py`, ...), KB sync, peer bridge, watchdog. |
| `docs/kb/` | Living knowledge base (start at `INDEX.md`). |
| `docs/device_pass/`, `docs/performance/` | Captured evidence (mostly local-only). |

---

## 4. Architecture principles (why it looks this way)

1. **Thin shell** — `main.py` is a ~500-line delegating shell. Never grow it with
   business logic; put logic in `app_core/` coordinators, one per concern.
2. **SQLite WAL + single writer** — `models/db_worker.py` runs a daemon thread
   that serializes all writes. UI reads use thread-local WAL connections.
   All writes go through the worker (`DatabaseWorker`), never from UI threads.
3. **UI thread discipline** — never block the Kivy UI thread. Heavy network,
   DB, and file I/O run off-thread; UI updates are marshaled via
   `Clock.schedule_once`. KivyMD state layers need explicit reset on
   touch-up/off-widget (`_state`, `state_layer_color`).
4. **KivyMD 2.0 API** — use `MDButton`, `MDButtonText`, `style="text"`. The
   stale `kivymd>=1.1.1` floor in `requirements.txt` is wrong; the app targets
   KivyMD 2.0.
5. **Mobile-only, single UI mode** — there is no desktop/classic theme switch
   anymore.

---

## 5. Database

* DB file: `Melodify/music_app.db` on desktop; Android resolves
  `user_data_dir`. WAL mode + `PRAGMA foreign_keys = ON`, `synchronous =
  NORMAL`, `busy_timeout = 5000`.
* Schema migrations are versioned (`PRAGMA user_version` + `schema_migrations`
  table). Current head is version 2 (v1 seeds core tables; v2 upgrades legacy
  `playlist_tracks` to `ON DELETE CASCADE` and scrubs orphan rows).
* `TrackModel` keeps `from_dict()`/`to_dict()` for thread/DB serialization.
* All numeric ingestion must use safe parsing (`_safe_int`) — never bare
  `int(...)` on scraped/cached metadata.
* `flush_db_writes()` drains pending worker writes before shutdown.

---

## 6. UI / KV notes

* Only `views/main.kv` is parsed upfront; the other screen KV files load
  lazily via `LazyScreenManager` on first visit.
* `views/main.kv` sets `NoTransition` for the screen manager (single-tree
  swaps).
* Mini player (floating capsule pill) and bottom nav visibility are driven by
  app properties (`mini_player_visible`, screen list).
* KivyMD rules that caused bugs before (do not regress):
  * Never combine `adaptive_height: True` with conditional `height:` in KV
    (`adaptive_height` forces `height: self.minimum_height`, overriding
    collapsed heights).
  * Hidden overlays must be `disabled: True`, not just transparent.
  * `ScrollView.on_touch_down()` must return the super result so nested
    chips/buttons receive touches.
  * Never manually re-dispatch touches to a grabbed child
    (`child.dispatch('on_touch_up', touch)` without
    `touch.grab_current` set → dead rows/buttons).

---

## 7. Android build (Buildozer)

`buildozer.spec` essentials:

```ini
source.dir = .
source.include_exts = py,png,jpg,jpeg,kv,atlas,ttf,otf,json,md
version = 0.1.24
presplash.filename = %(source.dir)s/assets/presplash.png
android.presplash_color = #FAFAFC
requirements = python3,kivy==2.3.1,kivymd==2.0.0,materialyoucolor==3.0.4,asynckivy==0.6.4,pillow==11.2.1,requests==2.32.5,urllib3==2.5.0,yt_dlp==2026.11.23,pyjnius,openssl,sqlite3,android
p4a.branch = master
p4a.local_recipes = ./recipes
orientation = portrait
fullscreen = 0
android.add_src = ./android_src
android.add_resources = ./android_res/drawable:drawable
services = MusicPlayback:service/main.py:foreground
android.permissions = INTERNET, ACCESS_NETWORK_STATE, FOREGROUND_SERVICE, FOREGROUND_SERVICE_MEDIA_PLAYBACK, WAKE_LOCK, POST_NOTIFICATIONS, READ_EXTERNAL_STORAGE, WRITE_EXTERNAL_STORAGE, READ_MEDIA_AUDIO, VIBRATE, BLUETOOTH_CONNECT
android.api = 33
android.minapi = 21
android.ndk_api = 21
android.archs = arm64-v8a
android.allow_backup = False
```

Build (Linux/WSL only):

```bash
buildozer android debug
# APK lands in bin/
```

**Quirk:** the debug signing key changes whenever `buildozer.spec` changes.
After changing the spec, do a full uninstall before reinstalling:

```bash
adb uninstall org.shivam.music.melodify
adb install -r bin/*.apk
```

---

## 8. Audio pipeline (desktop + Android)

Desktop pipeline: `AudioEngine` → `decoder_manager` (pure-Python PCM WAV decoder,
8/16/24/32-bit, stereo, 44.1 kHz float32) → `dsp_pipeline` (10-band EQ, reverb,
limiter, crossfade via lazy-imported SciPy second-order sections) → `audio_output`.
Android uses the same Python engine plus `AndroidAudioEffectBridge` (Java
equ effect) and a SoundLoader output path (with SoundAndroidPlayer prioritized on Android).

Extraction (`services/youtube_extractor.py`) tries multiple tiers
(default → web_clients → mobile_embedded → android_direct → PO-token), with
resilience fallbacks. Multi-source metadata comes from
`services/youtube_provider.py`, `spotify_provider.py`, `jiosaavn_provider.py`
behind `music_provider_router.py`. Cache + progressive buffering:
`services/buffer_manager.py` (LRU cap, header validation).

Known limitation: on Android, playback starts only after the full audio file
is downloaded to cache (~3–5 s); true packet streaming is not implemented.

---

## 9. Android runtime pieces (pre-Kivy / JNI)

* `app_core/early_startup.py` runs **before** Kivy's SDL creates the window:
  paints the window background and applies system bar policy
  (`apply_startup_system_bars()`, `apply_startup_clearcolor()`).
* `android_src/org/shivam/music/SystemUiBridge.java`: inset sampling
  (3 retries), display cutout handling, `SOFT_INPUT_ADJUST_NOTHING`,
  split status/nav bar colours.
* `android_src/org/shivam/music/MediaSessionBridge.java`: MediaSession/MediaStyle
  notification, AVRCP transport buttons.
* `service/main.py` (`MusicPlayback` foreground service): mirrors playback
  state from `playback_service_state.json` and posts/updates the notification.
* `services/android_media_lifecycle.py`: audio focus negotiation
  (ducking, transient interruptions), `ACTION_AUDIO_BECOMING_NOISY` handling,
  wake locks, process-recreation snapshot restore.

---

## 10. Testing & verification

Local (fast, allowed on any host):

```bash
ruff check <files>
python tests/test_<affected>.py
```

Tests are standalone scripts (each sets `KIVY_HEADLESS=1` and `sys.path` itself).
**Do not run `unittest discover` over all of `tests/` in one process** — that
causes Kivy App singleton pollution and false failures. The full suite runs on
GitHub Actions only (see `README.md` → Tests and CI).

Large suites (`run_all_tests.py --all`, unbounded Hypothesis, mutmut, pytest)
are CI-only.

Four verification tiers (tracked in `docs/kb/OPEN_ITEMS.md`):
1. **Unit** — single-module tests.
2. **Integration/Headless** — mocked coordinator/DB/state tests.
3. **Device** — real APK on a phone: taps, audio focus, rotation, logcat.
4. **Performance Telemetry** — bounded metrics, Perfetto (debug only).

Device evidence capture (use Python for binary screencaps — PowerShell `>`
corrupts them):

```bash
python -X utf8 tools/consolidated_device_pass.py --apk <apk> --phases=search_ime,background_resume,library_sheet --out-dir <dir>
```

---

## 11. Quirks and gotchas (the ones that bit us)

1. **Test discovery pollution** — running all `tests/test_*.py` in one process
   yields false failures (Kivy App, KV re-registration). Run each file
   separately or use the CI runner.
2. **`Window.parent` self-cycle** (OI-070) — Kivy's `Window.parent is Window`.
   Any unbounded parent walk spins and freezes the SDLThread on touch-up.
   Cycle-safe traversal is required in `_hidden_in_tree` and
   `dispatch_recycled_row_tap` (use `screen.walk(restrict=True)`).
3. **KivyMD `adaptive_height: True` + conditional `height:`** — they conflict.
   Use `size_hint_y: None` + explicit `height:` + `disabled:`.
4. **No Pango fallback in Kivy SDL2** — a single dual-coverage font is
   required for mixed-script labels. Melodify bundles
   `fonts/NotoSansDevanagari.ttf` and registers per-script fallbacks
   (`app_core/bootstrap.py: _discovered_font_for_script`).
5. **`scipy.signal` import cost** (~2.5 s cold start) — keep heavy DSP imports
   lazy.
6. **Devanagary shaping** — SDL2/Kivy lacks HarfBuzz shaping, so pre-base
   combining marks (e.g. `ि`) may render in the wrong order.
7. **Windows dev host** — outbound HTTPS can fail through a local MITM proxy
   (`SSL: CERTIFICATE_VERIFY_FAILED`). GitHub Actions Linux CI is clean.
8. **Buildozer signing** — changes with `buildozer.spec`; full uninstall
   required for reinstall.
9. **PowerShell `>` redirection** corrupts binary ADB screencaps.
   Use Python subprocess for `adb exec-out screencap -p`.
10. **Kotlin/Compose patterns do not transfer** — ViewModels, Paging 3,
    WorkManager, StateFlow, Room are Kotlin-Android concepts; Melodify's
    equivalent is coordinators + SQLite + Kivy properties.
11. **Do not grow `main.py`** — keep business logic in `app_core/`.
12. **Raw hex/dp values** in KV files; theming is partially centralized in
    `utils/theme_utils.py`. Not a blocker for a personal app.

---

## 12. Where to go next

* `AGENTS.md` (canonical rules) and `docs/kb/INDEX.md` (living knowledge base).
* `docs/kb/OPEN_ITEMS.md` — verification board (Designed / Implemented /
  Headless / Device).
* `Review_Package/` — curated review bundle with historical evidence.
