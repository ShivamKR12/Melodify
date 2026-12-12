# UI interaction latency — 20261204 (post_unified_perf)

Headless, no audio. Cold start: 7832.8 ms.

| Interaction | OK | call→settled (ms) | frames |
|---|---|---:|---:|
| play_pause_toggle | True | 21.19 | 0 |
| favorite_toggle | True | 24.1 | 0 |
| shuffle_toggle | True | 165.55 | 0 |
| repeat_toggle | True | 34.33 | 0 |
| play_selected_track_optimistic | True | 269.96 | 0 |
| play_selected_track_continuation | True | 0.02 | 0 |
| tab_switch_search | True | 17.08 | 0 |
| tab_switch_library | True | 714.79 | 0 |
| tab_switch_home | True | 13.53 | 0 |
| search_clear | True | 13.15 | 0 |
| queue_sheet_open | True | 1.07 | 0 |
| queue_sheet_dismiss | True | 16.3 | 0 |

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

Raw: `ui_interactions_20261204_post_unified_perf.json`
