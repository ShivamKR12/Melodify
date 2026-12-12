# Feature Specification: Performance Measurement & Verification

**Feature Branch**: `003-performance-verification`

**Created**: 2026-12-12

**Status**: Draft

**Input**: User description: "Measure and verify lyrics highlight latency (OI-037), a one-hour playback memory soak (OI-038), and playback-start/search percentiles (OI-039) with committed device evidence."

## Context

The baseline specification defines measurable targets (SC-003, SC-004, SC-005,
SC-006) but the current evidence is qualitative: screen-transition timings and
screenshots show that lyrics resync and playback works, yet no artifact records
audio-position → highlight-apply latency, one-hour RSS growth, or p95 search and
playback-start durations. This feature adds bounded instrumentation, captures the
missing device runs, and records the numbers so the success criteria can be
marked verified or corrected.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Lyrics highlight within 100 ms (Priority: P1)

A listener follows synchronized lyrics. When playback crosses a line boundary,
the new line must be highlighted within 100 ms, including seeks and rapid
position updates.

**Why this priority**: The lyrics screen is a headline feature and the baseline
SC-006 target is currently unmeasured.

**Independent Test**: Emit a timestamp when the audio position crosses a line
and another when the highlight is applied; capture one device trace with at
least 50 transitions and compute p50/p95.

**Acceptance Scenarios**:

1. **Given** a track with LRC lyrics playing, **When** a line boundary is
   crossed, **Then** the highlight is applied and the measured delay is recorded.
2. **Given** a seek to a new line, **When** playback resumes, **Then** the
   highlight resynchronises and is included in the same measurement set.
3. **Given** 50 or more transitions on device, **When** the trace is analysed,
   **Then** the p95 delay is below 100 ms.

---

### User Story 2 - One-hour playback stays within the memory budget (Priority: P1)

A listener plays music continuously for an hour. Resident memory must not grow
monotonically or exceed the 50 MB growth budget defined by the baseline.

**Why this priority**: A slow leak is invisible in short passes and directly
affects long listening sessions.

**Independent Test**: Run one hour of continuous playback on device, sample RSS
every 30 seconds, export the series, and analyse the trend after warm-up.

**Acceptance Scenarios**:

1. **Given** continuous playback for 60 minutes, **When** RSS samples are
   plotted, **Then** growth from the post-warm-up baseline is below 50 MB.
2. **Given** the same run, **When** the trend is inspected, **Then** there is no
   sustained monotonic increase across the final 30 minutes.
3. **Given** a completed run, **When** the artifact is committed, **Then** it
   records device, build SHA, queue, and sampling interval.

---

### User Story 3 - Playback starts and searches meet their percentiles (Priority: P2)

A listener taps a cached track, a streamed track, or searches for a song. Cached
playback must start within 2 seconds, streamed playback within 5 seconds, and
95% of searches must complete within 3 seconds.

**Why this priority**: Responsiveness is the main perceived quality signal, and
the baseline currently has no percentile evidence.

**Independent Test**: Instrument search duration and playback-start duration,
run at least 100 searches and 10 cold/warm starts, and record p50/p95.

**Acceptance Scenarios**:

1. **Given** a warm cache, **When** a track is played, **Then** audio starts and
   the duration is recorded; p95 across 10 starts is below 2 seconds.
2. **Given** an uncached track, **When** it is streamed, **Then** audio starts
   and the duration is recorded; p95 across 10 starts is below 5 seconds.
3. **Given** 100 or more searches, **When** the durations are analysed, **Then**
   the 95th percentile is below 3 seconds.

### Edge Cases

- Device sleeps, dozes, or throttles during the one-hour run.
- The queue includes a mix of cached, streamed, and locally scanned tracks.
- Network conditions vary during the search/stream sample set.
- A track has no LRC file or malformed timestamps.
- Rapid seeks produce overlapping highlight updates.
- Instrumentation itself adds measurable overhead or unbounded log growth.
- RSS sampling is distorted by GC, artwork decoding, or a one-off cache fill.
- The app is backgrounded during playback and the foreground service owns audio.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The lyrics path MUST emit a bounded timestamp pair (audio position
  boundary → highlight applied) through the existing telemetry service, including
  a trace id and the track id.
- **FR-002**: One device trace MUST contain at least 50 lyric transitions,
  including at least one seek, and the analysis MUST report p50 and p95.
- **FR-003**: A one-hour continuous-playback run MUST sample RSS at a fixed
  interval, export the series, and report post-warm-up growth and the final
  30-minute trend.
- **FR-004**: Search duration MUST be recorded for at least 100 searches across
  cold and warm states, with p50/p95 reported.
- **FR-005**: Playback-start duration MUST be recorded for at least 10 starts,
  separated into cached and streamed, with p50/p95 reported.
- **FR-006**: Every artifact MUST be committed under `docs/performance/` with
  device serial, build SHA, date, queue or query set, and sampling parameters,
  and linked from the matching `OI-037`/`OI-038`/`OI-039` row.
- **FR-007**: Instrumentation MUST be bounded (no unbounded event growth), MUST
  NOT block the UI thread, and MUST be safe to leave enabled in debug builds.
- **FR-008**: Verification status MUST only be promoted when the measured
  artifact meets the target; a missed target becomes a new open item rather than
  a silent pass.
- **FR-009**: No user-facing behaviour or playback quality change is in scope;
  only instrumentation, analysis, and evidence are added.

### Key Entities

- **MeasurementSample**: One metric observation with name, value, unit,
  timestamp, trace id, device, build SHA, and tags (cached/streamed, cold/warm).
- **LatencyTrace**: An ordered pair or span (start event → end event) used to
  compute lyrics or start-up latency.
- **SoakRun**: A bounded one-hour playback session with an RSS series, queue
  description, and trend summary.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Lyrics highlight p95 is below 100 ms across at least 50 device
  transitions, with the trace committed.
- **SC-002**: One-hour playback RSS growth is below 50 MB after warm-up and shows
  no sustained monotonic increase in the final 30 minutes.
- **SC-003**: Cached playback-start p95 is below 2 s and streamed p95 is below
  5 s across at least 10 recorded starts.
- **SC-004**: Search p95 is below 3 s across at least 100 recorded searches.
- **SC-005**: OI-037, OI-038, and OI-039 each cite a committed artifact and carry
  a correct 4-tier status; zero promotions without measurement.

## Assumptions

- The Android test device (`RZCY91AQGKW`) is available for the one-hour run and
  the latency captures.
- Existing `services/telemetry_service.py` and `services/activity_telemetry.py`
  provide the bounded event sink; no new third-party dependency is required.
- A one-hour continuous run is acceptable and can be left unattended.
- CI can validate instrumentation and analysis code headlessly, but the numeric
  targets require the device run.
- The baseline targets remain authoritative; if a target proves unrealistic, the
  spec is amended with evidence rather than quietly relaxed.
