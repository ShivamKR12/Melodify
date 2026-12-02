# UI interaction latency — 20261201 (PHASE_A5)

Headless, no audio. Cold start: 6606.0 ms.

| Interaction | OK | call→settled (ms) | frames |
|---|---|---:|---:|
| play_pause_toggle | True | 46.45 | 0 |
| favorite_toggle | True | 16.5 | 0 |
| shuffle_toggle | True | 57.47 | 0 |
| repeat_toggle | True | 56.32 | 0 |
| play_selected_track_optimistic | True | 32.85 | 0 |
| play_selected_track_continuation | True | 0.01 | 0 |
| tab_switch_search | True | 28.33 | 0 |
| tab_switch_library | True | 240.11 | 0 |
| tab_switch_home | True | 32.35 | 0 |
| search_clear | True | 0.72 | 0 |
| queue_sheet_open | True | 1.25 | 0 |
| queue_sheet_dismiss | True | 25.55 | 0 |

## Encoded durations
```json
{
  "tab_transition": {
    "class": "MDSharedAxisTransition",
    "duration": 0.2,
    "is_fade": false
  },
  "queue_sheet": {
    "opening_time": 0.2,
    "closing_time": 0.15
  }
}
```

Raw: `ui_interactions_20261201_PHASE_A5.json`
