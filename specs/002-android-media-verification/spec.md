# Feature Specification: Android Media, Audio Effects & Listen Together Verification

**Feature Branch**: `002-android-media-verification`

**Created**: 2026-12-12

**Status**: Draft

**Input**: User description: "Verify the Android AudioEffect bridge (OI-034), the Listen Together LAN protocol (OI-035), and lock-screen media-button callbacks (OI-036) with automated suites and one batched device pass."

## Context

The baseline specification (`specs/001-baseline-specification/`) records Android
audio effects (FR-010), Listen Together (FR-020), and lock-screen/media-button
control (FR-012) as **Implemented**, not verified. The implementation exists and
is wired into playback, but there is no automated suite for the JNI bridge, no
loopback protocol test for the LAN service, and no device artifact proving
inbound hardware media-button callbacks. This feature closes those verification
gaps without changing user-facing behaviour.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Prove the Android equalizer and reverb actually apply (Priority: P1)

A listener changes the equalizer band levels or selects a reverb preset while a
track plays on Android. The audible output must demonstrably change, and the
system must prove it attached the platform `AudioEffect` objects rather than
only constructing a Python wrapper.

**Why this priority**: `AndroidAudioEffectBridge` is the only on-device DSP path.
If it silently fails to attach, the equalizer UI lies to the user.

**Independent Test**: Mock the JNI surface in a headless suite and assert attach,
band updates, reverb preset selection, and release. Then run one device pass
that logs the attached effect and band changes while audio is playing.

**Acceptance Scenarios**:

1. **Given** an Android device that can play audio, **When** the user moves an
   equalizer band, **Then** a logcat line shows the attached `Equalizer` with the
   new band level, and the audible difference is confirmed in the same pass.
2. **Given** a selected preset reverb, **When** playback starts, **Then**
   `PresetReverb` is attached with the expected preset and released on stop.
3. **Given** a desktop or headless run with no JNI, **When** the bridge is
   constructed, **Then** it degrades to a no-op without raising.

---

### User Story 2 - Prove Listen Together synchronises two clients (Priority: P2)

Two clients on the same LAN join a session, share the same room and current
playback state, and leave cleanly. A blocked port or missing peer must time out
and fall back to local playback instead of hanging the UI.

**Why this priority**: The service is a prototype with no protocol test; a bad
handshake could block playback or leak sockets.

**Independent Test**: Run a loopback handshake with a host and client, exchange a
playback update, drop one side, and assert the timeout/fallback path.

**Acceptance Scenarios**:

1. **Given** two loopback clients, **When** the client joins, **Then** both
   report the same room code and current playback payload.
2. **Given** a playback change on the host, **When** the client applies it and
   the update is repeated, **Then** it takes effect exactly once.
3. **Given** an unreachable host or blocked port, **When** the client connects,
   **Then** it raises a bounded timeout and playback continues locally.

---

### User Story 3 - Prove lock-screen and hardware media buttons work (Priority: P2)

While audio plays with the screen locked, the MediaStyle/Now Bar shows the
current track, and pressing play, pause, or next on a paired Bluetooth device
dispatches the matching `MediaSession.Callback` on Android.

**Why this priority**: The notification path is verified, but inbound hardware
callbacks are not; a regression would leave users unable to control playback
from headphones or the lock screen.

**Independent Test**: One batched device pass captures the locked-screen media
view and logcat lines for `onPlay`, `onPause`, and `onSkipToNext` triggered from
a paired Bluetooth device.

**Acceptance Scenarios**:

1. **Given** active playback and a locked screen, **When** the notification is
   expanded, **Then** title, artist, artwork, and transport controls are present.
2. **Given** a paired Bluetooth device, **When** play/pause/next is pressed,
   **Then** logcat shows the corresponding `MediaSession.Callback` and playback
   state changes accordingly.
3. **Given** the app is backgrounded, **When** a media button is pressed,
   **Then** the foreground service responds without reopening the UI.

### Edge Cases

- No Android device or emulator with audio is available during the change.
- JNI classes are absent (desktop/headless) or the platform rejects an effect.
- The device has no equalizer/reverb implementation for the active audio session.
- Listen Together port is occupied, firewalled, or the peer disappears mid-sync.
- Bluetooth is unpaired, disconnected, or sends a double play/pause event.
- Android API 21 (minimum) and API 33 (target) expose different effect behaviour.
- Headphones are unplugged while an effect is attached.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The test suite MUST exercise `AndroidAudioEffectBridge` with a
  mocked JNI surface covering attach, band-level updates, reverb preset
  selection, release, and the no-JNI no-op path.
- **FR-002**: One device pass MUST log `Equalizer`/`PresetReverb` attachment,
  at least two band changes, and release while audio plays, with before/after
  captures or a recorded audible check.
- **FR-003**: A loopback suite MUST cover the Listen Together handshake, join,
  current-track/position/paused sync, duplicate-update suppression at the
  applier, leave, and bounded timeout/fallback without leaking sockets.
- **FR-004**: One batched device pass MUST capture the locked-screen
  MediaStyle/Now Bar view and inbound `MediaSession.Callback` lines for play,
  pause, and next from a paired Bluetooth device.
- **FR-005**: Every artifact MUST be stored under `docs/performance/` or
  `docs/device_pass/` with build SHA, device serial, and date, and linked from
  the matching `OI-034`/`OI-035`/`OI-036` row.
- **FR-006**: Verification status MUST only be promoted when the cited artifact
  exists; a mocked or loopback pass alone never promotes a device tier.
- **FR-007**: New suites MUST be registered in `tests/run_all_tests.py` and run
  in GitHub Actions CI alongside the existing headless battery.
- **FR-008**: The change MUST NOT alter user-facing playback behaviour; only
  test seams, logging, and telemetry may be added.

### Key Entities

- **VerificationArtifact**: A committed suite result, logcat excerpt, JSONL
  event trace, or screenshot, identified by path, build SHA, device serial, and
  date.
- **DevicePass**: One batched run covering a set of open items, with the APK
  version, device, and ordered evidence.
- **MediaSessionEvent**: An inbound or outbound callback (`onPlay`, `onPause`,
  `onSkipToNext`, metadata change) with timestamp and source.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The mocked-JNI suite passes in CI with at least eight assertions
  spanning attach, band update, reverb, release, and no-JNI fallback.
- **SC-002**: One device log shows both `Equalizer` and `PresetReverb` attach
  events, at least two band changes, and a clean release.
- **SC-003**: The loopback suite passes join, current-playback sync, applier
  duplicate suppression, leave, and bounded timeout/fallback with zero open
  sockets.
- **SC-004**: One batched device pass captures the lock-screen/Now Bar view plus
  play, pause, and next callbacks from a paired Bluetooth device.
- **SC-005**: Each of OI-034, OI-035, and OI-036 cites its artifact and has a
  correct 4-tier status; zero status upgrades without evidence.

## Assumptions

- The Android test device (`RZCY91AQGKW`) is available for the device pass.
- CI runners are headless Linux and cannot exercise real JNI or Bluetooth; only
  mocked/loopback paths are CI-verified.
- The existing `AndroidAudioEffectBridge`, `ListenTogetherService`, and
  `MediaSessionBridge` implementations are the surfaces under test; no redesign
  is in scope.
- `ListenTogetherService` synchronises current track + elapsed + paused state
  only; it has no queue data model, and the host does not validate the room code
  on join. "Queue sync" here means that playback payload; cross-room rejection
  is recorded as a gap in `OI-035` instead of being implemented in this
  verification feature.
- A paired Bluetooth device is available for the media-button portion.
- No new third-party dependencies are required.
