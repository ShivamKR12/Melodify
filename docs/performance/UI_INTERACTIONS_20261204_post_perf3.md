# UI interaction latency — 20261204 (post_perf3)

Headless, no audio. Cold start: 6999.8 ms.

| Interaction | OK | call→settled (ms) | frames |
|---|---|---:|---:|
| play_pause_toggle | True | 15.78 | 0 |
| favorite_toggle | True | 138.48 | 0 |
| shuffle_toggle | True | 56.68 | 0 |
| repeat_toggle | True | 32.7 | 0 |
| play_selected_track_optimistic | True | 280.57 | 0 |
| play_selected_track_continuation | True | 0.01 | 0 |
| tab_switch_search | True | 20.0 | 0 |
| tab_switch_library | True | 852.99 | 0 |
| tab_switch_home | True | 13.11 | 0 |
| search_clear | True | 1.04 | 0 |
| queue_sheet_open | True | 5.15 | 0 |
| queue_sheet_dismiss | True | 17.9 | 0 |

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

Raw: `ui_interactions_20261204_post_perf3.json`
