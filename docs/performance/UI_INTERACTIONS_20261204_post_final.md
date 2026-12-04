# UI interaction latency — 20261204 (post_final)

Headless, no audio. Cold start: 10191.1 ms.

| Interaction | OK | call→settled (ms) | frames |
|---|---|---:|---:|
| play_pause_toggle | True | 21.33 | 0 |
| favorite_toggle | True | 32.9 | 0 |
| shuffle_toggle | True | 154.25 | 0 |
| repeat_toggle | True | 32.87 | 0 |
| play_selected_track_optimistic | True | 45.32 | 0 |
| play_selected_track_continuation | True | 0.01 | 0 |
| tab_switch_search | True | 321.91 | 0 |
| tab_switch_library | True | 1059.46 | 0 |
| tab_switch_home | True | 22.06 | 0 |
| search_clear | True | 1.08 | 0 |
| queue_sheet_open | True | 0.95 | 0 |
| queue_sheet_dismiss | True | 37.15 | 0 |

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

Raw: `ui_interactions_20261204_post_final.json`
