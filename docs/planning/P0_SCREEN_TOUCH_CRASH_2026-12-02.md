# Research & Plan — P0: app crashes on every tap (device-verified 2026-12-02)

## 1. Research findings (device evidence, not headless)

CI APK `melodify-0.1.16-arm64-v8a-debug.apk` (workflow run `46625833124`, `origin/main` @ `83534be`)
was installed on `RZCY91AQGKW` (Galaxy A17 5G, Android 16 / SDK 37) and launched.

Three consecutive launches, three taps, three process deaths:

| pid | tap target | result |
|-----|-----------|--------|
| 32252 | Quick pick card (Home) | process gone, `EXIT_SELF status=255` |
| 3550 | Quick pick card (Home) | process gone, `EXIT_SELF status=255` |
| 4339 | Search tab (bottom nav) | process gone, `EXIT_SELF status=255` |

Not audio-specific, not a phone reboot (uptime 8.1 days, battery 28.6 C), not OOM
(all three are `reason=1 EXIT_SELF`, not `reason=6 LOW_MEMORY`).

The app's own rotating log at
`/sdcard/Android/data/org.shivam.music.melodify/files/logs/kivy_music_app.log`
gives the exact cause, repeated identically after each tap:

```
[CRITICAL] Crash: UNCAUGHT EXCEPTION
Traceback (most recent call last):
  ...
  File "kivy/core/window/__init__.py", line 1750, in on_touch_up
  File "kivy/uix/screenmanager.py", line 1220, in on_touch_up
  File "kivy/uix/widget.py", line 611, in on_touch_up
  File "views/screens.py", line 190, in _screen_touch_up
TypeError: dispatch_recycled_row_tap() missing 1 required positional argument: 'recycle_view_ids'
```

### Root cause

`views/screens.py:10` declares `dispatch_recycled_row_tap(screen, touch, start, recycle_view_ids)`
but `views/screens.py:190` calls it with three arguments. The exception is raised inside Kivy's
`ScreenManager.on_touch_up` dispatch chain, so it is uncaught by any UI-level handler, aborts the
Kivy mainloop and the process exits 255.

### Why the headless battery missed it

No suite dispatches a real `on_touch_down`/`on_touch_up` through a patched `MDScreen`.
Every existing gesture test calls app methods directly (`app.play_selected_track(...)`) or drives
widgets individually, so the module-level monkey-patch at `views/screens.py:195-201` was never
executed on a touch path.

### Regression origin

* `d35672a` introduced the fallback with a working `recycle_view_ids` loop.
* `694b91f` replaced that loop with `candidates = list(screen.walk())` and left the parameter in
  the signature — dead but still required. The caller was never updated, so the app has been
  crash-on-tap in `main` since `694b91f`.

`recycle_view_ids` is now referenced nowhere in the function body (verified by grep), so it is a
pure leftover.

## 2. Plan

### P0-1. Remove the dead parameter
`views/screens.py`: drop `recycle_view_ids` from the signature. Keep the docstring accurate.
No behaviour change to the fallback logic itself.

### P0-2. Regression test
New `tests/test_screen_touch_fallback.py`, headless, no audio:
* imports `views.screens`, asserts every patched screen class has the monkey-patched
  `on_touch_down`/`on_touch_up`.
* builds a real `MDScreen` subclass from the patched list, adds it to a `ScreenManager`,
  fakes a `DummyTouch` (same shape as `tests/test_mini_player_startup_and_swipe_dismiss.py`),
  and dispatches `on_touch_down` then `on_touch_up`.
* asserts no exception and that a tap that moved > `dp(10)` does **not** fire a release.
* asserts a real tap on a `ButtonBehavior` child that was swallowed by the screen fallback
  **does** fire exactly one `on_release`.
Register it in `tests/run_all_tests.py`.

### P0-3. Verification
* Targeted: `python tests/test_screen_touch_fallback.py`
* Full battery: `python tests/run_all_tests.py` (must be green)
* Device: reinstall the fixed APK and re-run the tap matrix
  (Home quick pick, Search tab, Library tab, mini-player swipe, player queue sheet).

### P0-4. Deployment
The fix must land on `main` and be rebuilt by CI before device re-verification, because the
currently installed APK still contains the crash. Until a new APK is installed and tapped
successfully, this item stays **Implemented, not Verified**.

## 3. Risks / rollback
* Removing a parameter is source-incompatible for any out-of-tree caller — grep confirms only
  `views/screens.py:190` calls it.
* Fallback logic unchanged, so no behaviour risk beyond the removed dead arg.
* Rollback: revert the commit; the crash returns, so rollback is only acceptable if the new
  test also fails for a different reason.

## 4. Status log
- [x] Research (device log + git archaeology)
- [x] P0-1 code (`views/screens.py` signature now `(screen, touch, start)`)
- [x] P0-2 regression test (`tests/test_screen_touch_fallback.py`, 6 tests; proven to reproduce the device `TypeError` when the 4th arg returns)
- [ ] P0-3 targeted + full battery (targeted green; final 32-suite battery running)
- [ ] P0-4 commit/push/CI/install/device re-verify
