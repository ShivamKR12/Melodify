# UI interaction latency — 20261206 (post_oi020)

Headless, no audio. Cold start: 7931.8 ms.

| Interaction | OK | call→settled (ms) | frames |
|---|---|---:|---:|
| play_pause_toggle | True | 23.02 | 0 |
| favorite_toggle | True | 16.21 | 0 |
| shuffle_toggle | True | 65.65 | 0 |
| repeat_toggle | True | 30.54 | 0 |
| play_selected_track_optimistic | True | 1215.5 | 0 |
| play_selected_track_continuation | True | 0.02 | 0 |
| tab_switch_search | True | 20.88 | 0 |
| tab_switch_library | True | 25.53 | 0 |
| tab_switch_home | True | 16.62 | 0 |
| search_clear | True | 11.58 | 0 |
| queue_sheet_open | True | 1.37 | 0 |
| queue_sheet_dismiss | True | 23.69 | 0 |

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

Raw: `ui_interactions_20261206_post_oi020.json`
