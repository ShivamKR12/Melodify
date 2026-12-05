# UI interaction latency — 20261205 (post_dec023)

Headless, no audio. Cold start: 2411.8 ms.

| Interaction | OK | call→settled (ms) | frames |
|---|---|---:|---:|
| play_pause_toggle | True | 5.1 | 0 |
| favorite_toggle | True | 34.44 | 0 |
| shuffle_toggle | True | 42.48 | 0 |
| repeat_toggle | True | 13.31 | 0 |
| play_selected_track_optimistic | True | 12.41 | 0 |
| play_selected_track_continuation | True | 0.0 | 0 |
| tab_switch_search | True | 140.49 | 0 |
| tab_switch_library | True | 199.69 | 0 |
| tab_switch_home | True | 3.15 | 0 |
| search_clear | True | 0.58 | 0 |
| queue_sheet_open | True | 0.53 | 0 |
| queue_sheet_dismiss | True | 4.76 | 0 |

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

Raw: `ui_interactions_20261205_post_dec023.json`
