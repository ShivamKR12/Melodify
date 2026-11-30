# Melodify — Engineering Working Rules

This is a **debug-stage application**. Backward compatibility with the old package id (`org.shivam.music.kivymusicapp`) is explicitly not a goal. Users must uninstall the old APK before installing a new one.

## 1. Naming (single canonical identity)

| Item | Value |
|---|---|
| Product / app / splash | **Melodify** |
| Workspace | `C:\Users\Shivam\Desktop\Melodify` |
| GitHub repository | `ShivamKR12/Melodify` |
| Android package id | `org.shivam.music.melodify` |
| Build artifact | `melodify-<version>-arm64-v8a-debug.apk` |
| Internal Python class | `MusicApp` (implementation identifier only, not product name) |
| Old `KivyMusicApp` / `Kivy Music` names | Historical docs only; never user-facing |

`tests/test_naming.py` enforces these values. If a new user-facing surface is added, it must use **Melodify**.

## 2. Versioning

- Semantic version `MAJOR.MINOR.PATCH`, currently `0.1.15`.
- **PATCH**: bug fix, telemetry fix, CI fix, test-only change that changes runtime behaviour.
- **MINOR**: new feature or substantial subsystem change (e.g. telemetry system).
- **MAJOR**: breaking change, renamed package/id, or UI contract change.
- Tags are `vX.Y.Z` (annotated). The tag, not a commit, triggers an APK build.
- Bump `version` in `buildozer.spec` only when preparing a release tag.

## 3. Commits and pushes

- Conventional Commits with scopes: `feat(audio):`, `fix(ui):`, `perf(dsp):`, `ci(build):`, `test(headless):`, `docs(review):`.
- One logical change per commit; include the test that proves it.
- Push to `origin/main` only after the headless battery passes. Do not push every WIP commit; batch related commits, then push.
- Never force-push `main`. Force-push only personal `ai/*` worktree branches when explicitly intended.
- CI builds are triggered by `v*` tags or manual `workflow_dispatch`. Ordinary pushes to `main` do **not** build an APK.

## 4. When to build an APK

Build when:
1. A user-visible fix or feature is ready for device verification.
2. A platform/lifecycle change (foreground service, permissions, audio routing) must be proven on hardware.
3. A performance change needs a device baseline.

Do not build when:
- Only docs/tests/config changed.
- A one-line change can be validated headlessly (wait and batch it with the next real change).
- The device is disconnected and no immediate verification is possible.

Build policy: `debug` only, `arm64-v8a` only for CI, no `buildozer clean`, warm global+local caches, one APK per tagged batch.

## 5. Worktrees and parallel work

- Use `./.opencode/scripts/worktree-swarm.sh <feature>` → sibling `../Melodify-<feature>`, branch `ai/<feature>`.
- Secrets (`.env*`, `cookies.txt`, `*.keystore`, `*.jks`) are copied locally and ignored by git. `.buildozer` is symlinked.
- Launch a separate session with `cd ../Melodify-<feature> && opencode`.
- Merge `ai/*` back via PR/ordinary merge; delete the worktree afterwards.

## 6. Dependency policy (Windows ↔ Ubuntu parity)

- `requirements.lock.txt` contains the exact Windows-verified versions of all shared runtime libraries. The Android `buildozer.spec` pins the same versions.
- CI pins `buildozer==1.5.0`, `cython<3.0`, Python 3.11 (build-host constraint from python-for-android), JDK 17, API 33 / min 21 / NDK API 21.
- Development host is Windows 11 / Python 3.13.3. The one deliberate difference is the CI build-host Python; every shared Python package version is identical.
- Do not loosen `kivy==2.3.1`, `kivymd==2.0.0`, `yt_dlp==2026.11.23`, or the pinned deps without a full rebuild and battery run.

## 7. Verification tiers

Every status report must separate:
1. **Unit** — pure algorithms/parsers/state math.
2. **Integration/Headless** — `python tests/run_all_tests.py`, real SQLite and mocked platform APIs; never proof of real audio or GPU pacing.
3. **Device** — real SM-A176B APK probe with screenshots/logcat.
4. **Performance Telemetry** — startup/TTFA/frame/RSS/DSP numbers with raw files saved.

Only mark a fix **Verified** when the exact code path was exercised in that tier. Save evidence into `Review_Package/` and refresh the ZIP for review handoff.

## 8. Research before change

Before any non-trivial change, write a short research/plan file under `docs/planning/`, read the vendored API docs in `docs/api/`, and state the intended verification. Do not guess Kivy/KivyMD/Buildozer APIs.
