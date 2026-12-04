# UI interaction latency — 20261204 (post_perf2)

Headless, no audio. Cold start: 7233.7 ms.

| Interaction | OK | call→settled (ms) | frames |
|---|---|---:|---:|
| play_pause_toggle | True | 14.86 | 0 |
| favorite_toggle | True | 22.58 | 0 |
| shuffle_toggle | True | 60.0 | 0 |
| repeat_toggle | True | 23.39 | 0 |
| play_selected_track_optimistic | True | 928.92 | 0 |
| play_selected_track_continuation | True | 0.01 | 0 |
| tab_switch_search | True | 14.74 | 0 |
| tab_switch_library | True | 17.7 | 0 |
| tab_switch_home | True | 9.9 | 0 |
| search_clear | True | 1.56 | 0 |
| queue_sheet_open | True | 0.8 | 0 |
| queue_sheet_dismiss | True | 13.45 | 0 |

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

Raw: `ui_interactions_20261204_post_perf2.json`
