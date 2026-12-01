# Loading Effects — YouTube Spinner + Shimmer Skeletons (2026-12-01)

## Research (source demos)

- `C:\Users\Shivam\Downloads\youtube_loading_spinner_demo.html`
  - 58px SVG ring, `rotate 1.25s linear infinite`.
  - Arc `stroke-dasharray` animates `3 → 92 → 3` with `stroke-dashoffset 0 → -24 → -120`
    over `1.45s ease-in-out`, rounded line caps, caption `BUFFERING`.
  - Reduced-motion fallback slows the animation to 4s.
- `C:\Users\Shivam\Downloads\shimmer_loading_demo.html`
  - Dark skeleton base `#242424`, highlight rgba white up to `.12`.
  - Gradient sweep `translateX(-100% → 100%)` over `1.65s ease-in-out infinite`.
  - Shapes: hero banner, section title, thumbnail, avatar, 2 text lines.
  - `overflow: hidden` clips the sweep; pause + 2x speed controls; reduced-motion disables it.

## Kivy 2.3.1 API findings (verified against installed library)

- `Line` exposes `dashes` / `dash_offset` / `dash_length` — **not** `dash`.
  Using `dash:` raises `AttributeError` during KV canvas application.
- `kivy.graphics.Scissor` is **not** exported in this build. Clipping is done by
  subclassing `StencilView` and drawing the sweep in `canvas.after`, so its stencil
  masks the moving highlight band to the skeleton bounds.
- A `RenderContext`+`Gradient` is not a `Texture`; assigning it to
  `Rectangle.texture` is invalid. The highlight is instead a pre-baked 64x1
  `Texture.create()` with a triangular alpha ramp (peak = `highlight_color.a`).
- Kivy applies `<Class>:` rules at instantiation, so `Factory.register()` order
  relative to `Builder.load_string()` is safe; dynamic `@` classes are declared in
  a separate load string *after* `ShimmerLoading` is registered.
- `Widget.disabled` propagates to children, so the search skeleton only becomes
  interactive when `search_state == "results"` (matching the real coordinator).

## Implemented

### Spinner (`views/components.py` — `YouTubeLoadingCircle`)
- 58dp ring, 4.2dp rounded arc, 1.25s linear rotation + 1.45s grow/shrink arc
  (`arc_progress`, `arc_angle` -> `dashes`/`dash_offset`).
- Animations start/stop reactively on `active`, `opacity` and `parent` — no idle
  CPU/battery drain while hidden.
- Applied automatically wherever `YouTubeLoadingCircle` already existed
  (player badge, mini player, search, album, podcasts, lyrics).
- Player badge now carries the `BUFFERING` caption under the ring.

### Shimmer (`views/components.py` — `ShimmerLoading`)
- `StencilView` skeleton with rounded base, clipped 1.65s `in_out_cubic` sweep,
  theme-aware `base_color`/`highlight_color`/`radius`, and the same pause-on-detach
  lifecycle as the spinner. Light mode uses neutral light surfaces instead of the
  demo's dark skeleton colors, while explicit KV `base_color` values are preserved.
- Reusable Factory primitives: `MelodifyShimmerLine`, `MelodifyShimmerThumb`,
  `MelodifyShimmerAvatar`, `MelodifyShimmerTrackRow`, `MelodifyShimmerTrackList`,
  `MelodifyShimmerCard`, `MelodifyShimmerShelf`.

### Screen bindings
- Search / album / podcasts: skeleton rows replace empty lists while loading.
- Home: `app.home_loading` set around `CatalogCoordinator.prefetch_home_db_async()`
  in `bootstrap.py`; full-page skeleton shown until the DB snapshot lands.
- Lyrics: `LyricsScreen.lyrics_loading` toggled in `LyricsCoordinator` around
  `fetch_lyrics_async()`; centered line skeleton while fetching.
- Hidden skeletons are always `disabled=True` (no touch-stealing invariant).

## Verification status

- **Unit / Integration (headless):** `tests/test_loading_effects.py` (8 checks) passes.
- **Integration:** full `tests/run_all_tests.py` — 28/28 suites pass (new suite included).
- **Designed / Implemented:** reduced-motion and pause/speed controls from the demos are
  **not** ported; Kivy has no CSS media query and the app has no loading settings UI.
  Animation stops when hidden/detached, which covers the battery concern.
- **Device:** not verified. Real sweep clipping, frame pacing and glyph rendering need
  an `adb` pass on the next APK (see OPEN_ITEMS_COMPLETION_2026-12-01.md).
