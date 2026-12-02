# UI interaction latency — 20261201 (PHASE_A2)

Headless, no audio. Cold start: 6674.5 ms.

| Interaction | OK | call→settled (ms) | frames |
|---|---|---:|---:|
| play_pause_toggle | True | 33.02 | 0 |
| favorite_toggle | True | 4.95 | 0 |
| shuffle_toggle | True | 52.92 | 0 |
| repeat_toggle | True | 23.45 | 0 |
| play_selected_track_optimistic | True | 660.88 | 0 |
| play_selected_track_continuation | True | 0.01 | 0 |
| tab_switch_search | True | 11.47 | 0 |
| tab_switch_library | True | 379.51 | 0 |
| tab_switch_home | True | 11.01 | 0 |
| search_clear | True | 0.77 | 0 |
| queue_sheet_open | True | 735.37 | 0 |
| queue_sheet_dismiss | True | 26.61 | 0 |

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

Raw: `ui_interactions_20261201_PHASE_A2.json`
