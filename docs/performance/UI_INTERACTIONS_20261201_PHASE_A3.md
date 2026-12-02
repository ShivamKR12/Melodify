# UI interaction latency — 20261201 (PHASE_A3)

Headless, no audio. Cold start: 7810.0 ms.

| Interaction | OK | call→settled (ms) | frames |
|---|---|---:|---:|
| play_pause_toggle | True | 31.74 | 0 |
| favorite_toggle | True | 8.18 | 0 |
| shuffle_toggle | True | 54.01 | 0 |
| repeat_toggle | True | 42.67 | 0 |
| play_selected_track_optimistic | True | 599.85 | 0 |
| play_selected_track_continuation | True | 0.01 | 0 |
| tab_switch_search | True | 14.66 | 0 |
| tab_switch_library | True | 203.31 | 0 |
| tab_switch_home | True | 33.22 | 0 |
| search_clear | True | 1.07 | 0 |
| queue_sheet_open | True | 1045.62 | 0 |
| queue_sheet_dismiss | True | 22.24 | 0 |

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

Raw: `ui_interactions_20261201_PHASE_A3.json`
