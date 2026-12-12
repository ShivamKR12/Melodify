# Contract: Android Native Media Integration

**Feature**: `001-baseline-specification` | **Date**: 2026-12-12

## Authority

`android_src/org/shivam/music/MediaSessionBridge.java` + `service/main.py` (p4a foreground
service `MusicPlayback`) mirrored into Kivy via `services/android_media_lifecycle.py`
(`AndroidMediaLifecycleCoordinator`, `PlaybackSessionSnapshot`).

## Surface

| Capability | Provider | Kivy mirror |
|---|---|---|
| MediaSession + MediaStyle notification | `MediaSessionBridge.java` | `android_media_lifecycle.py` (bind, token broadcast) |
| Media3 / Now Bar metadata | `MediaSessionBridge.java` | snapshot written to service state path |
| Media-button callbacks (BT/headset) | `MediaSessionBridge.java` | dispatched to `PlayerController` |
| Background playback (foreground service) | `service/main.py` (`run_foreground_loop`) | `AudioEngine` Android SoundPool/SoundLoader path + `AndroidAudioEffectBridge` |
| Restore after process death | service state snapshot | `ApplicationLifecycle.restore_last_session` |

## Rules

1. **Foreground service required** for background audio; `FOREGROUND_SERVICE_MEDIA_PLAYBACK`
   type. Never assume the service survives without the notification (Android 14+ behavior).
2. **Permissions** (SDK-gated via `required_storage_permissions_for_sdk` /
   `required_notification_permissions_for_sdk`):
   - Always: `INTERNET`, `ACCESS_NETWORK_STATE`, `FOREGROUND_SERVICE`,
     `FOREGROUND_SERVICE_MEDIA_PLAYBACK`, `WAKE_LOCK`, `VIBRATE`, `BLUETOOTH_CONNECT`.
   - Storage: `READ_MEDIA_AUDIO` (API 33+) vs `READ/WRITE_EXTERNAL_STORAGE` (API 32 and below).
   - `POST_NOTIFICATIONS` (API 33+) — request at runtime before showing the MediaStyle notification.
3. **State snapshot** (`PlaybackSessionSnapshot.to_dict/from_dict`) is the single source for
   restore; written on pause/background and read on service start (FR-013).
4. **Content:// URIs**: Android local tracks may expose `content://media/external/audio/media/{id}`
   only; `resolve_android_content_uri_to_file()` maps to a file and playback stays local
   (no YouTube extraction fallback) — OI-023.
5. **DSP on device**: hardware `Equalizer`/`PresetReverb` via `AndroidAudioEffectBridge`
   (pyjnius `AudioEffect`) — never the desktop `dsp_pipeline.py` path on Android.
6. **Signing key**: `buildozer.spec` changes rotate the debug signing key → full `pm uninstall`
   before reinstall (`INSTALL_FAILED_UPDATE_INCOMPATIBLE` otherwise). Do not change
   `presplash.filename`/`android.presplash_color` (OI-030 / DEC-021).

## Verification

- Headless: `tests/test_android_media_lifecycle_and_mediastore.py` (mocked JNI/ContentResolver),
  `tests/test_mediastore_uri_playback.py`.
- Device (cited by reference, not re-run for this docs-only baseline): OI-003 consolidated pass —
  notification controls, lock screen/Now Bar, headset buttons, foreground service,
  `docs/device_pass/v0.1.18_final/`, `20261205_73d3d46/`, `20261206_oi020/`.
