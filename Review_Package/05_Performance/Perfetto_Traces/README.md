# Perfetto traces

No Perfetto capture is included in this handoff. The device was disconnected at package creation, and no noticeable UI stutter trace has been recorded yet.

To produce one for the next review:

```
adb shell perfetto -o /sdcard/kivy_ui_stutter.perfetto-trace \
  -t 15s sched freq idle am wm gfx view binder_driver hal dalvik camera input resample
# reproduce the stutter, then:
adb pull /sdcard/kivy_ui_stutter.perfetto-trace .
```

Currently available evidence is the frame-time distribution in `Rendering_Metrics.csv` and the jank count in `04_Test_Results/Device_Test_Results.md`. Neither identifies whether a stall originates in the Python thread, GPU rendering, or resource upload.
