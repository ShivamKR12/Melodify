# Unified telemetry verification

## Design (Implemented)
- `services/activity_telemetry.py`: structured events (`seq`, UTC time, monotonic time, session/event id, category, name, origin `file:line:function`, thread, trace/parent ids, duration, redacted attrs), bounded in-memory ring (5,000), rotating JSONL writer daemon (5 MB × 3), error/trace hooks, `snapshot()`, incremental `events_since()`, `export_zip()`.
- `services/telemetry_http.py`: token-protected `ThreadingHTTPServer` on `0.0.0.0:8765`, endpoints `/health`, `/snapshot`, `/events`, `/metrics.csv`, `/download`.
- Capture sources: KivyMD widget touch wrappers (`views/components.py`), parsed `app.<method>()` KV bindings (69 methods wrapped on device), lifecycle, navigation, search request/completion, periodic metric snapshots.
- Redaction reuses `services/youtube_extractor.py::redact_sensitive_text`; keys containing token/secret/cookie/signature/api_key are replaced.

## Headless proof (v0.1.14 source)
- `tests/test_activity_telemetry.py`: redaction, trace parent links, JSONL + ZIP export, all five HTTP endpoints with and without token, KV action hook — all pass.
- Master battery: 26/26 suites pass (see `Test_Execution.txt`).

## Device proof (v0.1.13, before action-hook completion)
Installed on SM-A176B; telemetry directory `files/telemetry/` contained `events.jsonl`, `metrics.jsonl`, `telemetry_token.txt`.
- Device Wi-Fi IP: **192.168.1.35**; from Windows 11 host: `Invoke-RestMethod "http://192.168.1.35:8765/health?token=<token>"` → `ok: True`, session id `2d81902a80c0`.
- `/snapshot`, `/events`, `/metrics.csv`, `/download` all returned valid data; exported files saved in this package (`device_telemetry_*`).
- Captured 9 events (lifecycle, trace, app_action), 13 metric snapshots, 0 errors; trace ids linked navigation and search request/completion; no redaction leaks in the snapshot.
- Gap: widget taps were not captured on v0.1.13 because monkeypatching C-level `EventDispatcher.dispatch` was ineffective. Fixed in v0.1.14 by Python-level widget wrappers + KV `app.<method>()` wrapping; device re-verification pending.

## Sharing instructions
1. Find token: `adb -s <serial> shell run-as org.shivam.music.kivymusicapp cat files/telemetry/telemetry_token.txt`.
2. Wi-Fi: `http://<device-ip>:8765/snapshot?token=<token>` (same network).
3. USB: `adb forward tcp:8765 tcp:8765`, then `http://127.0.0.1:8765/snapshot?token=<token>`.
4. Full bundle: `/download?token=<token>` returns a ZIP.

## Settings
`Activity & Performance Telemetry` and `Telemetry Sharing (Wi-Fi / ADB)` toggles in Settings → About & System; both default ON.
