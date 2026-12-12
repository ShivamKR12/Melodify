# Contract: Music Provider Interface

**Feature**: `001-baseline-specification` | **Date**: 2026-12-12

## Authority

`services/music_provider_base.py::BaseMusicProvider` is the single provider contract.
`services/music_provider_router.py::MusicProviderRouter` is the only arbitration point.

## Interface

```python
class BaseMusicProvider:
    def search(self, query, limit) -> list[TrackModel]
    def get_track_details(self, track_id) -> TrackModel
    def get_stream_url(self, track_id, quality=None) -> str
    def get_playlist(self, playlist_id) -> list[TrackModel]
```

## Implementations

| Provider | Audio | Role |
|---|---|---|
| `JioSaavnProvider` | 320 kbps (DES-decrypted URL) | Primary streaming source |
| `YouTubeProvider` | yt-dlp extraction (multi-client, PO-token hook) | Secondary streaming + direct-URL extraction |
| `SpotifyProvider` | **None (metadata only)** | Playlist import + metadata, resolved to JioSaavn/YouTube audio |

## Rules

1. **No screen or coordinator may call a provider directly** — always through `MusicProviderRouter`
   (keeps `GEMINI.md` §3 repository boundary; Rule 2 architectural integrity).
2. `MusicProviderRouter._timed_provider_call` wraps every provider call with timeout + telemetry;
   failures fall through to the next provider in arbitration order.
3. `SpotifyProvider.get_stream_url` must not return playable audio URLs; the router resolves Spotify
   metadata to JioSaavn/YouTube streams.
4. All provider output passes `utils/content_filters.py` (AI / tutorial / >15-min compilation gate)
   before entering any queue or shelf (FR-014).
5. All provider numeric metadata passes `_safe_int` guards in `TrackModel.from_dict()` (FR-024).
6. YouTube extraction hardening lives in `youtube_extractor.py`: multi-client selection
   (`ClientTier`), PO-token manager, signed-URL expiry refresh, secret redaction (FR-007).
7. Progressive buffering for streamed audio is owned by `BufferManager` (Range requests, playable
   buffer/safety metrics, atomic completion) — providers return URLs, not buffers (FR-006).

## Verification

- Contract tests: `tests/test_provider_contracts.py`, `tests/test_multi_source_providers.py`
  (live provider isolation in CI; Windows-host TLS proxy quirk tracked as OI-005, host-only).
- Buffering: `tests/test_youtube_buffering_and_progressive_streaming.py`.
- Extraction resilience: `tests/test_youtube_extraction_resilience.py`.
