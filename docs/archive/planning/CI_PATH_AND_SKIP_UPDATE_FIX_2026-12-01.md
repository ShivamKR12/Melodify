# Research & Plan — Fix `buildozer.spec` Paths & CI `android.skip_update` on `Melodify` (2026-12-01)

## Research (verified against run `46492631427` & workspace layout)
- After the `git subtree split --prefix=KivyMusicApp` into `C:\Users\Shivam\Desktop\Melodify` (`ShivamKR12/Melodify`), `main.py`, `service/`, `recipes/`, `android_src/`, and `android_res/` sit at the repository root `.`.
- `eeb2773` set `source.dir = ./Melodify`, `android.add_src = ./Melodify/android_src`, and `android.add_resources = ./Melodify/android_res/drawable:drawable`, which do not exist inside the split repo.
- `buildozer.spec` also set `android.skip_update = True`, causing `v0.1.16` CI run `46492631427` to fail in 41s of build time:
  `# Skipping update to build tools 37.0.0 due to spec setting` -> `Aidl not found, please install it.` because the fresh `ShivamKR12/Melodify` repository had no cached `~/.buildozer` SDK/build-tools yet.
- Additionally, `Review_Package`, `tools`, `telemetry`, `.agents`, `.github`, and `.opencode` now live at `.` and were not listed in `source.exclude_dirs`, and `hashFiles('buildozer.spec')` in `.github/workflows/build.yml` invalidated cache keys on `version =` bumps.

## Plan
1. Update `buildozer.spec`:
   - Fix `source.dir = .`, `android.add_src = ./android_src`, `android.add_resources = ./android_res/drawable:drawable`.
   - Set `android.skip_update = False` so Buildozer always installs missing SDK/build-tools/platform components when needed while still reusing cached files.
   - Exclude non-runtime folders/archives (`Review_Package`, `tools`, `telemetry`, `.agents`, `.github`, `.opencode`, `*.zip`, `*.apk`).
2. Update `.github/workflows/build.yml`:
   - Add a `Compute Toolchain Hash` step hashing `buildozer.spec` (excluding `version =`) + `recipes/**` for cache keys so version bumps don't miss toolchain caches.
   - Expand `Verify buildozer.spec and Recipes` to fail fast if `source.dir`, `main.py`, `service/main.py`, `android_src`, `android_res/drawable`, or custom recipes are missing.
   - Export `MAKEFLAGS: -j4` alongside `USE_CCACHE=1` in the timed Buildozer step.
   - Parse-validate `.github/workflows/build.yml` YAML locally.
3. Extend `tests/test_naming.py` to verify `buildozer.spec` paths exist, `android.skip_update` is `False`, and non-app dirs are excluded.
4. Run `python tests/test_naming.py`, `python tests/test_android_media_lifecycle_and_mediastore.py`, and `python tests/run_all_tests.py` in `C:\Users\Shivam\Desktop\Melodify`.

## Verification tier
- **Unit / Integration (headless):** `tests/test_naming.py`, `tests/test_android_media_lifecycle_and_mediastore.py`, full `tests/run_all_tests.py` (`30/30` passed in `299.28s` at `2686219`), and local YAML validation.
- **CI (Ubuntu 22.04):**
  - Run `46625833124` (`workflow_dispatch`, cold cache) **succeeded** in `17m14s` (`Build with Buildozer (timed)`: `15m38.228s`), producing `melodify-0.1.16-arm64-v8a-debug.apk` (`31,592,993` bytes) and saving global + local `.buildozer` caches.
  - Follow-up log audit of `46625833124` caught two CI-only issues:
    1. `CCACHE_DIR: ~/.cache/ccache` was not tilde-expanded inside quotes (`mkdir -p "$CCACHE_DIR"` / p4a subdirs), resulting in `0/0` ccache hits/misses and an `actions/cache@v4` `Path Validation Error` when saving ccache. Fixed in `.github/workflows/build.yml` using explicit `/home/runner/.cache/ccache`.
    2. `actions/setup-java@v4` logged a deprecation warning; bumped to `actions/setup-java@v5`.
  - A warm-cache CI run after pushing this workflow patch is needed to measure warm speed + ccache hit rate.
- **Device:** APK install and on-device runtime pass remain pending (`adb devices` unattached).
