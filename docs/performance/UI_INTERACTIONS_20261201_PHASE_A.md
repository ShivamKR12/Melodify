# UI interaction latency — 20261201 (PHASE_A)

Headless, no audio. Cold start: 7786.1 ms.

| Interaction | OK | call→settled (ms) | frames |
|---|---|---:|---:|
| play_pause_toggle | False | 3829.68 | 30 |
| favorite_toggle | True | 8.34 | 0 |
| shuffle_toggle | True | 59.64 | 0 |
| repeat_toggle | True | 26.14 | 0 |
| play_selected_track_optimistic | True | 26.05 | 0 |
| play_selected_track_continuation | True | 0.01 | 0 |
| tab_switch_search | True | 19.05 | 0 |
| tab_switch_library | True | 220.11 | 0 |
| tab_switch_home | True | 34.88 | 0 |
| search_clear | True | 1.52 | 0 |
| queue_sheet_open | True | 1062.78 | 0 |
| queue_sheet_dismiss | True | 29.6 | 0 |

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

Raw: `ui_interactions_20261201_PHASE_A.json`
