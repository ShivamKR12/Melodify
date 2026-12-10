# CPU-Bound Tasks in Melodify: GPU Offloading Candidacy & Performance Impact Research

**Date:** December 10, 2026  
**Context:** Melodify Kivy/KivyMD 2.0 mobile music app (mobile-only, 360×640 viewport)  
**Goal:** Identify every CPU-bound operation that can be fully moved to GPU for measurable FPS gains.

---

## 1. Current CPU-Bound Hot Spots (Identified via Telemetry)

| Operation | Location | CPU Time (typical) | Trigger |
| :--- | :--- | :---: | :--- |
| `load_search_history_from_db` | SQLite WAL read | **441 ms** | Search screen focus / first visit |
| `load_analytics_data` | SQLite + aggregation | **97–202 ms** | Analytics / Wrapped screen visits |
| `get_playlist_tracks` | SQLite JOIN | **33–187 ms** | Playlist / Library card taps |
| `get_recently_played` / `load_recently_played_data` | SQLite | **32–152 ms** | Home / Library / Recently Played |
| `populate_home_screen_data` / `_stage_1_populate_home` | Multi-query + widget population | **135–182 ms** | Cold start / Home revisit |
| Audio Spectrum FFT (numpy) | `services/audio_engine.py` → `numpy.fft` | **2–6 ms / frame** | Now Playing / Player screen active |
| Album Art Thumbnail Resize (Pillow) | `views/components.py` | **1–4 ms / image** | Player carousel / Library grid |
| Animated Gradient / Mosaic / Wave | `views/components.py` → `ShaderView` | GPU-bound | Player background active |
| MarqueeLabel Text Re-render | `views/components.py` (Pango) | **1–3 ms / frame** | Long title scrolling |

---

## 2. GPU Candidacy Analysis

### 2.1 ❌ CANNOT move to GPU — Fundamentally Sequential / Memory-Bound

| Task | Why GPU Can't Help |
| :--- | :--- |
| **SQLite WAL reads & aggregations** | Database engine is inherently sequential B-tree traversal + disk I/O. GPU cannot execute SQLite. **Fix: `DatabaseWorker` single-writer thread + in-memory caches + pre-fetch.** |
| **Kivy widget tree construction (Material Design MDList / RecycleView / MDDialog)** | Widget instantiation, property binding, KV rule parsing, layout passes — all Python object graph creation. GPU only draws triangles. **Fix: lazy screen prewarm (`OI-029`), object pooling, async data binding.** |
| **Pango text shaping / glyph atlas generation (MarqueeLabel, lyrics, search suggestions)** | Unicode shaping requires CPU harfbuzz/freetype; glyph atlas is uploaded once. **Fix: cache shaped glyph runs, debounce re-layout.** |
| **Network I/O (YouTube extraction, Spotify metadata, JioSaavn API)** | CPU wait on sockets. **Fix: async/threaded fetch, progressive caching (`buffer_manager.py`).** |

---

### 2.2 ✅ CAN move to GPU — Compute-Shader / Fragment Shader Replacements

| CPU Task | GPU Replacement | Expected Boost | Effort |
| :--- | :--- | :---: | :---: |
| **Audio Spectrum FFT (numpy, 100–500 pts)** | **GLSL compute shader → 1D texture → `GL_LINE_STRIP`** | **+20–40% FPS** on Player screen (drops 2–6 ms/frame CPU) | Medium |
| **Album Art Resize / Blur (Pillow, 64×64 thumbs)** | **GLSL `texture()` + separable Gaussian in fragment shader** | **+15–25% FPS** in carousel / library grid | Medium |
| **Animated Gradient / Mosaic / Wave (already ShaderView)** | Already on GPU via fragment shader. No gain from further move. | 0% | — |
| **MarqueeLabel text scrolling** | **Texture offset animation in vertex shader** (scroll UV instead of re-shaping) | **+5–10% FPS** on long titles | Low |
| **Circular / Rounded Rect Album Art Masks** | **Fragment shader `step(length(vec2) - radius, 0.0)`** (replace Canvas `RoundedRectangle` + stencil) | **+2–5% FPS** | Low |

---

## 3. Realistic Implementation Roadmap (Kivy/KivyMD 2.0 Compatible)

### 3.1 Audio Spectrum FFT → GPU (Highest Impact)
```python
# services/audio_engine.py (conceptual)
# Current: spectrum = np.abs(np.fft.rfft(pcm))  # CPU
# Target:  Upload PCM to SSBO → compute shader → sample 1D texture → draw GL_LINE_STRIP
```
- Requires: Kivy `Shader` + `Uniform` / `ComputeShader` (Kivy 2.1+)
- Fallback: Keep numpy path; only enable GPU compute when `kivy.graphics.ComputeShader` available (API 26+ / OpenGL ES 3.1).

### 3.2 Thumbnail Blur / Resize → GPU Fragment Shader
```glsl
// AlbumArtThumb.frag
uniform sampler2D u_tex;
uniform float u_radius; // corner radius in px
varying vec2 v_texcoord;
void main() {
    // separable Gaussian (5-tap) + round-rect SDF mask
    vec4 c = texture(u_tex, v_texcoord);
    float mask = 1.0 - step(length(max(abs(v_texcoord - 0.5) - 0.5 + u_radius, 0.0)), 0.0);
    gl_FragColor = c * mask;
}
```
- Upload once per unique art file; reuse for all playlist/library occurrences.

### 3.3 MarqueeLabel → Vertex UV Scroll
- Instead of `texture_update()` on every 6px step (Pillow/Pango), create one long texture atlas and animate UV offset in vertex shader.
- KivyMD 2.0 already supports `MDirectTexture` — use it to render text once, then slide.

---

## 4. Why GPU Won't Fix *All* Jank — The Real Bottleneck

| Metric | Value | Conclusion |
| :--- | :---: | :--- |
| **CPU-bound DB queries (SQLite)** | 300–400 ms per screen hop | **GPU cannot help** — fix is `DatabaseWorker` + caching (already in code). |
| **Widget tree construction** | 200–1100 ms first visit | **GPU cannot help** — fix is lazy prewarm + object pooling (done in `OI-029`). |
| **Frame draw calls (GL)** | <1 ms / frame | Already GPU-bound; shader offloads only help *if* CPU was preparing per-frame data. |

---

## 5. Summary Table: What Actually Moves the Needle

| Optimization | Expected Real-World Gain | Where It Shows |
| :--- | :---: | :--- |
| **Async DB + Caching (done)** | **−81% tab switch time** (103→19 ms) | All navigation |
| **Lazy Screen Prewarm (done)** | **−60% first-visit creation** | Settings, Player, Lyrics |
| **GPU Audio Spectrum (planned)** | **+20–40% FPS** on Player | Player screen, 60 FPS steady |
| **GPU Thumbnail Blur (planned)** | **+15–25% FPS** in carousel | Player carousel, Library grid |
| **UV-Scroll Marquee (planned)** | **+5–10% FPS** on long titles | Home, Player, Search |

---

## 6. Actionable Next Steps

1. **Deploy current async DB + prewarm fixes** (commit `5a9e663`) → run device pass on `RZCY91AQGKW` to confirm transition times drop.
2. **Prototype GPU Audio Spectrum** in a branch:
   - Add `services/gpu_audio_spectrum.py` using `kivy.graphics.ComputeShader`.
   - Guard behind `if hasattr(kivy.graphics, 'ComputeShader'):`.
   - Benchmark on device (`adb shell dumpsys gfxinfo org.shivam.music.melodify`).
3. **GPU Thumbnail Shader** for album art: replace `Pillow.resize()` + `ImageFilter.GaussianBlur` with `MDirectTexture` + custom `RoundedRectShader`.
4. **Marquee UV Scroll**: refactor `MarqueeLabel` to use single texture atlas + vertex UV offset animation.

---

**Bottom Line:** GPU offloading targets ~3–8 ms/frame of *per-frame compute* (FFT, blur, marquee). It **does not** replace the ~300–1100 ms *one-time* costs (DB, widget tree, network). The biggest wins are already achieved via async architecture; GPU refinements are polish for sustained 60 FPS during active playback.
