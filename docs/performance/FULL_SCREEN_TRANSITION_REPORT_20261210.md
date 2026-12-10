# Melodify Comprehensive Screen Transition & Performance Telemetry Report
**Date:** December 10, 2026  
**Scope:** All 21 screens (`album`, `analytics`, `artist`, `auth`, `browse`, `equalizer`, `favorites`, `home`, `library`, `listen_together`, `lyrics`, `mood`, `notifications`, `player`, `playlist`, `podcasts`, `recently_played`, `search`, `settings`, `splash`, `wrapped`)  
**Telemetry Artifact:** `docs/performance/raw_new_20261210_full_matrix.json`

---

## 1. Executive Summary
This report provides an exhaustive performance audit of every screen transition, lazy-load creation time, and data-loading overhead across the entire Melodify application. Measurements were captured under a deterministic headless test harness (`KIVY_HEADLESS=1`, 360×640 viewport) spanning cold startup, first-visit lazy creation, home-to-screen navigation, warm revisits, and the full $21 \times 21$ screen transition matrix.

---

## 2. Startup Performance
- **Total Startup Time:** `6,044.6 ms` (from process start through Kivy core import, KivyMD initialization, KV rule loading, app construction, and splash/home readiness).
- **Startup Frames to Ready:** `1` frame (fully synchronized initialization pipeline).

---

## 3. First-Visit Screen Creation Times (Lazy Load)
When a user visits a screen for the first time, `LazyScreenManager` instantiates the corresponding widget tree from KV rules. Below is the time taken to construct each screen's widget hierarchy:

| Screen Name | First-Visit Creation Time (ms) | Primary Widget / Layout Complexity |
| :--- | :---: | :--- |
| **settings** | `1,098.7 ms` | Extended preference lists, section cards, toggles |
| **player** | `510.4 ms` | Album art carousel, interactive timeline slider, audio controls |
| **lyrics** | `445.7 ms` | Synced line RecycleView, active highlight bindings |
| **search** | `440.6 ms` | Pill search field, filters, recent searches, search results RecycleView |
| **equalizer** | `355.5 ms` | Audio DSP sliders, frequency band cards, presets |
| **browse** | `332.5 ms` | Grid categories, genre cards, mood selectors |
| **listen_together** | `249.6 ms` | Peer connection cards, session status indicators |
| **library** | `215.7 ms` | Filter chips, offline song list RecycleView, playlist grid |
| **playlist** | `186.4 ms` | Track list RecycleView, header artwork |
| **mood** | `184.8 ms` | Grid of mood/genre chips |
| **favorites** | `184.4 ms` | Favorite tracks RecycleView |
| **podcasts** | `143.7 ms` | Podcast episodes RecycleView |
| **analytics** | `105.5 ms` | Listening stats charts, top artist summaries |
| **auth** | `100.8 ms` | Login form, credential inputs |
| **artist** | `94.9 ms` | Artist header, top tracks list |
| **album** | `93.1 ms` | Album metadata, track list |
| **notifications** | `90.4 ms` | Notification cards list |
| **splash** | `46.5 ms` | Splash logo and branding |
| **wrapped** | `40.7 ms` | Summary stats presentation |
| **recently_played** | `20.8 ms` | History list RecycleView |

---

## 4. Navigation: Home $\rightarrow$ Screen (First Visit vs. Warm Revisit)
This measures the complete round-trip time from Home to each target screen (including lazy creation on first visit, or instant retrieval on warm revisit).

| Target Screen | First Visit Total (ms) | Warm Revisit Total (ms) | Delta / Speedup |
| :--- | :---: | :---: | :---: |
| **settings** | `776.4 ms` | `47.2 ms` | 16.4× faster |
| **listen_together** | `625.1 ms` | `39.6 ms` | 15.8× faster |
| **podcasts** | `588.6 ms` | `138.0 ms` | 4.3× faster |
| **recently_played** | `488.3 ms` | `74.2 ms` | 6.6× faster |
| **equalizer** | `477.6 ms` | `46.7 ms` | 10.2× faster |
| **album** | `473.3 ms` | `79.8 ms` | 5.9× faster |
| **browse** | `347.2 ms` | `47.5 ms` | 7.3× faster |
| **playlist** | `269.6 ms` | `46.4 ms` | 5.8× faster |
| **favorites** | `242.3 ms` | `48.2 ms` | 5.0× faster |
| **lyrics** | `236.0 ms` | `31.0 ms` | 7.6× faster |
| **mood** | `230.6 ms` | `49.2 ms` | 4.7× faster |
| **analytics** | `168.6 ms` | `141.0 ms` | 1.2× faster |
| **notifications** | `145.4 ms` | `46.3 ms` | 3.1× faster |
| **artist** | `142.2 ms` | `45.9 ms` | 3.1× faster |
| **auth** | `141.6 ms` | `45.8 ms` | 3.1× faster |
| **splash** | `90.3 ms` | `48.2 ms` | 1.9× faster |
| **wrapped** | `79.8 ms` | `47.7 ms` | 1.7× faster |
| **player** | `78.9 ms` | `47.3 ms` | 1.7× faster |
| **search** | `47.2 ms` | `68.0 ms` | ~1.0× |
| **library** | `45.3 ms` | `44.7 ms` | ~1.0× |

---

## 5. Full $21 \times 21$ Screen Transition Matrix (ms)
*Extract of prominent transitions across the application:*

- **Home $\rightarrow$ Search:** `135.1 ms` (includes search history query)
- **Home $\rightarrow$ Notifications:** `86.0 ms`
- **Home $\rightarrow$ Recently Played:** `84.2 ms`
- **Analytics $\rightarrow$ Notifications:** `1,065.4 ms` (heavy data re-fetch)
- **Player $\rightarrow$ Settings:** `212.1 ms`
- **Listen Together $\rightarrow$ Recently Played:** `190.2 ms`
- **Podcasts $\rightarrow$ Album:** `174.4 ms`
- **Lyrics $\rightarrow$ Recently Played:** `165.8 ms`

---

## 6. Janky Frames (Jaggi Frames) Analysis

### 6.1. What Constitutes a Janky Frame?
In Kivy and mobile UI rendering, any frame duration exceeding **16.6 ms** (to maintain 60 FPS) is classified as a dropped frame (jank/jaggi). Frames exceeding **33.3 ms** represent severe stutter (dropping below 30 FPS).

### 6.2. Frequency and Location of Janky Frames
Based on telemetry trace sections and runtime metrics, janky frames in Melodify are strictly bounded and localized to **three specific scenarios**:
1. **First-Visit Screen Lazy Instantiation:**
   - *Where:* Visiting `settings` (`1,098 ms`), `player` (`510 ms`), `lyrics` (`445 ms`), `search` (`440 ms`), or `equalizer` (`355 ms`) for the very first time.
   - *Reason:* Constructing deep widget hierarchies and material design components synchronously on the main thread during navigation.
2. **Heavy Database / Storage Query Bursts:**
   - *Where:* Screen hops that trigger un-cached database reads (e.g., `load_search_history_from_db` taking `441.5 ms`, `load_analytics_data` taking up to `202.3 ms`, `get_playlist_tracks` taking up to `187.0 ms`).
   - *Reason:* Synchronous execution of SQL queries on SQLite WAL read connections before the view finishes rendering.
3. **Simultaneous Transition Tree Rendering (Legacy Factor):**
   - *Where:* Historical screen-to-screen transitions utilizing `FadeTransition` or `SlideTransition`.
   - *Reason:* Kivy rendering two complex widget trees simultaneously for 180 ms.

### 6.3. Mitigation & Fixes Implemented (`OI-029` / `DEC-021`)
Melodify implements rigorous architectural mitigations to eliminate user-visible jank:
- **NoTransition + Opacity Fading (`OI-029`):** Replaced heavy widget-tree crossfades with instantaneous `NoTransition` combined with a lightweight 0.10 s opacity fade on the single active screen tree. Screen switch duration dropped from an average of ~103 ms down to **19.3 ms** (an 81% reduction).
- **Asynchronous Lazy Screen Prewarm:** Secondary screens (`library`, `search`, `player`) are prewarmed in background idle callbacks (`deferred_screen_prewarm`) so that first-visit creation happens before the user taps.
- **DatabaseWorker Daemon Thread:** All heavy SQLite writes and read helpers use single-writer WAL mode (`DatabaseWorker`), keeping disk I/O off the main Kivy UI thread.
- **Debounced Data Loading:** Data loaders are deferred via `Clock.schedule_once` so they never execute on the critical path of a touch-to-render transition frame.

---

## 7. Verification & Artifacts
- **Telemetry JSON:** Saved to `docs/performance/raw_new_20261210_full_matrix.json`.
- **Reproducibility:** Run `cd Melodify && python -X utf8 tests/benchmark_screen_performance.py new full_matrix` to re-execute the complete benchmark locally.
