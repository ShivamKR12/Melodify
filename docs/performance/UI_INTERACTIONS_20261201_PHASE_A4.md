# UI interaction latency — 20261201 (PHASE_A4)

Headless, no audio. Cold start: 6609.8 ms.

| Interaction | OK | call→settled (ms) | frames |
|---|---|---:|---:|
| play_pause_toggle | True | 22.89 | 0 |
| favorite_toggle | True | 5.81 | 0 |
| shuffle_toggle | True | 50.53 | 0 |
| repeat_toggle | True | 30.15 | 0 |
| play_selected_track_optimistic | True | 568.01 | 0 |
| play_selected_track_continuation | True | 0.01 | 0 |
| tab_switch_search | True | 12.74 | 0 |
| tab_switch_library | True | 201.37 | 0 |
| tab_switch_home | True | 32.68 | 0 |
| search_clear | True | 1.06 | 0 |
| queue_sheet_open | True | 737.69 | 0 |
| queue_sheet_dismiss | True | 22.08 | 0 |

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

Raw: `ui_interactions_20261201_PHASE_A4.json`
