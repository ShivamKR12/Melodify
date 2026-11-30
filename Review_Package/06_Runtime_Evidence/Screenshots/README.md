# Screenshots

`verified_android_v5_*.png` are historical captures from the previous device verification pass (2026-11-27, build v0.1.4/v0.1.5). They show Home, Player, Queue sheet and full-screen lyrics, including an earlier tofu-glyph issue.

They are **not** screenshots of v0.1.9. The v0.1.9 APK was downloaded but the phone was disconnected before install/screenshot capture. The search-bar pill screenshot explicitly requested in the last review is therefore still missing; see `01_Project_Overview/Known_Issues.md`.

Capture on the next device session:

```
adb shell screencap -p /sdcard/search_v019.png
adb pull /sdcard/search_v019.png .
```
