"""Application Lifecycle Coordinator (Pause, Resume, Restore, Smooth Exit & Stop)."""

from __future__ import annotations

from typing import Any

from kivy.clock import Clock
from kivy.utils import platform

from models.database import flush_db_writes
from services.activity_telemetry import get_activity_telemetry
from services.android_system_state import get_android_system_state, shutdown_android_system_state
from services.logger import app_logger
from views.components import sync_widget_animations


class ApplicationLifecycle:
    """Coordinates Android/Desktop background lifecycle hooks and graceful shutdown."""

    def __init__(self, app: Any):
        self.app = app
        # Android can deliver on_resume more than once per foreground event
        # (permission dialogs, returning from another activity); coalesce the
        # expensive repaint pass.
        self._resume_repaint_scheduled = False

    def on_request_close(self, *args, **kwargs) -> bool:
        """Intercept window close requests to perform smooth exit sequence."""
        if not getattr(self.app, "_is_exiting", False):
            self.smooth_exit()
            return True
        return False

    def smooth_exit(self) -> None:
        """Gracefully fade out audio and UI before stopping the application."""
        app = self.app
        if getattr(app, "_is_exiting", False):
            return
        app._is_exiting = True

        if hasattr(app, "player_controller") and app.player_controller:
            try:
                app.player_controller.fade_out_and_stop(duration=0.25)
            except Exception as e:
                app_logger.debug(f"Audio fadeout error: {e}")

        from kivy.animation import Animation
        if hasattr(app, "root") and app.root:
            anim = Animation(opacity=0.0, duration=0.25, t="out_quad")

            def _finish_exit(*args):
                Clock.schedule_once(lambda dt: app.stop(), 0)

            anim.bind(on_complete=_finish_exit)
            anim.start(app.root)
            Clock.schedule_once(lambda dt: app.stop(), 0.35)
        else:
            app.stop()

    def _theme_clearcolor(self) -> list:
        """Return the clearcolor matching the current theme (never black)."""
        app = self.app
        try:
            bg = getattr(getattr(app, "theme_cls", None), "backgroundColor", None)
            if bg:
                return list(bg)
        except Exception:
            pass
        try:
            from app_core.early_startup import startup_clearcolor

            return startup_clearcolor()
        except Exception:
            return [0.98, 0.98, 0.98, 1.0]

    def _apply_theme_clearcolor(self) -> None:
        try:
            from kivy.core.window import Window

            Window.clearcolor = self._theme_clearcolor()
        except Exception as exc:
            app_logger.debug("clearcolor restore skipped: %s", exc)

    def _flush_db_writes_async(self) -> None:
        """Flush queued SQLite writes without stalling the Kivy thread (OI-063).

        `flush_db_writes(timeout=1.5)` used to run inline in `on_pause`, so a
        slow disk stalled the UI thread exactly when Android was taking its
        pause screenshot. A *short* bounded drain still runs inline: Android may
        reclaim a backgrounded process without ever calling `onDestroy`, so a
        pure fire-and-forget flush can lose the session's last writes.
        """
        try:
            flush_db_writes(timeout=0.2)
        except Exception as exc:
            app_logger.debug("pause DB drain skipped: %s", exc)

        def _run():
            try:
                flush_db_writes(timeout=3.0)
            except Exception as exc:
                app_logger.debug("background DB flush skipped: %s", exc)

        try:
            import threading

            threading.Thread(
                target=_run, name="melodify-pause-flush", daemon=True
            ).start()
        except Exception:
            _run()

    def _repaint_after_resume(self, dt=None) -> None:
        """Force a repaint and rebuild GL assets after backgrounding (OI-063).

        Nothing in the old resume path asked for a frame: the clearcolor was
        restored but, if the EGL surface was recreated while we were away,
        Kivy's shader/texture objects still pointed at the dead context and the
        window stayed black until the app was force-closed.
        """
        app = self.app
        self._resume_repaint_scheduled = False
        # Re-sync widget animations on resume so visible widgets resume their
        # animations instead of staying paused forever.
        if hasattr(app, "root") and app.root:
            try:
                sync_widget_animations(app.root, paused=False)
            except Exception as exc:
                app_logger.debug(f"widget animation resume sync skipped: {exc}")
        recycled = 0
        try:
            from views.components import recycle_gl_assets

            recycled = recycle_gl_assets()
        except Exception as exc:
            app_logger.debug("gl recycle skipped: %s", exc)
        for method in ("_refresh_home_header_texture", "_refresh_player_background_texture"):
            try:
                fn = getattr(app, method, None)
                if callable(fn):
                    fn()
            except Exception as exc:
                app_logger.debug(f"{method} on resume skipped: {exc}")
        try:
            from services.android_system_ui import refresh_system_bars

            refresh_system_bars(app, force=True)
        except Exception as exc:
            app_logger.debug("system bars on resume skipped: %s", exc)
        # OI-063: Force viewport update and cascaded canvas redraws to
        # recover from EGL context loss on resume. Coalesce additional
        # redraws at +0.10s and +0.30s to handle delayed surface recreation.
        try:
            from kivy.core.window import Window
            Window.update_viewport()
            if app.root:
                app.root.canvas.ask_update()
            Window.canvas.ask_update()
        except Exception as exc:
            app_logger.debug("resume repaint skipped: %s", exc)
        # Coalesced follow-up redraws for delayed surface recreation
        Clock.schedule_once(lambda dt: self._coalesced_resume_redraw(), 0.10)
        Clock.schedule_once(lambda dt: self._coalesced_resume_redraw(), 0.30)
        get_activity_telemetry().record(
            "lifecycle",
            "app_on_resume_repaint",
            attrs={"recycled": int(recycled)},
            origin="app_core/lifecycle.py:_repaint_after_resume",
        )

    def _coalesced_resume_redraw(self, dt=None) -> None:
        """Coalesced follow-up canvas redraw after resume."""
        try:
            from kivy.core.window import Window
            if self.app.root:
                self.app.root.canvas.ask_update()
            Window.canvas.ask_update()
        except Exception as exc:
            app_logger.debug("coalesced resume redraw skipped: %s", exc)

    def on_pause(self) -> bool:
        """
        Kivy/Android background lifecycle hook: persist active playback snapshot and
        sync ForegroundService + MediaSession while keeping audio alive (`return True`).
        """
        app = self.app
        telemetry = get_activity_telemetry()
        telemetry.set_app_paused(True)
        telemetry.record("lifecycle", "app_on_pause", origin="app_core/lifecycle.py:on_pause")
        try:
            # OI-063: never paint the window black here. `clearcolor` was set to
            # [0,0,0,1] on pause, and if the resume repaint failed the app came
            # back as a black rectangle. Keep the theme colour instead.
            from kivy.utils import platform
            if platform == "android":
                self._apply_theme_clearcolor()

            if hasattr(app, "player_controller") and app.player_controller:
                pc = app.player_controller
                pc.persist_session_snapshot(wait=False)
                if pc.active_track:
                    pc.media_lifecycle.sync_playback_state(
                        pc.active_track, pc.is_playing, pc.current_time, pc.duration, force=True
                    )
        except Exception as e:
            app_logger.debug("on_pause lifecycle sync skipped: %s", e)
        # Stop offscreen/hidden widget animations while the app is backgrounded
        # so they don't burn 60 FPS on the GL context.
        if hasattr(app, "root") and app.root:
            try:
                sync_widget_animations(app.root, paused=True)
            except Exception as exc:
                app_logger.debug(f"widget animation pause on pause skipped: {exc}")
        # Disk I/O must not run on the Kivy thread (OI-063).
        self._flush_db_writes_async()
        
        # Capture Android system state on pause (OI-064)
        try:
            android_state = get_android_system_state()
            android_state.capture_on_lifecycle("pause")
        except Exception:
            pass
        
        return True

    def on_resume(self) -> None:
        """Re-synchronize MediaSession, repaint and rebuild GL assets after background."""
        app = self.app
        telemetry = get_activity_telemetry()
        telemetry.set_app_paused(False)
        telemetry.record("lifecycle", "app_on_resume", origin="app_core/lifecycle.py:on_resume")
        self._apply_theme_clearcolor()
        # Repaint on the next frame, once Kivy has processed its own resume.
        if not self._resume_repaint_scheduled:
            self._resume_repaint_scheduled = True
            Clock.schedule_once(self._repaint_after_resume, 0)
        try:
            if hasattr(app, "player_controller") and app.player_controller:
                pc = app.player_controller
                if pc.active_track:
                    pc.media_lifecycle.sync_playback_state(
                        pc.active_track, pc.is_playing, pc.current_time, pc.duration, force=True
                    )
        except Exception as e:
            app_logger.debug("on_resume lifecycle sync skipped: %s", e)
        
        # Capture Android system state on resume (OI-064)
        try:
            android_state = get_android_system_state()
            android_state.capture_on_lifecycle("resume")
        except Exception:
            pass

    def restore_last_session(self):
        """Restore previously interrupted playback session snapshot into paused PlayerController."""
        app = self.app
        if not hasattr(app, "player_controller") or not app.player_controller:
            return None
        snap = app.player_controller.restore_session_snapshot()
        if snap and app.player_controller.active_track:
            app.mini_player_dismissed = False
            app.mini_player_visible = True
            app.sync_player_carousel_track(app.player_controller.active_track)
        return snap

    def on_stop(self) -> None:
        """Clean up audio streams, persist session, flush queued SQLite writes, and stop workers."""
        app = self.app
        get_activity_telemetry().record("lifecycle", "app_on_stop", origin="app_core/lifecycle.py:on_stop")
        try:
            Clock.unschedule(app._telemetry_sample_frame)
            Clock.unschedule(app._telemetry_sample_memory)
            # OI-059/OI-063: Unbind Window.on_flip frame hook
            if hasattr(app, "_telemetry_frame_hook"):
                try:
                    from kivy.core.window import Window
                    Window.unbind(on_flip=app._telemetry_frame_hook)
                except Exception:
                    pass
            if getattr(app, "_telemetry_metric_event", None):
                app._telemetry_metric_event.cancel()
            if getattr(app, "_telemetry_heartbeat_event", None):
                app._telemetry_heartbeat_event.cancel()
        except Exception:
            pass
        try:
            if getattr(app, "_telemetry_http", None):
                app._telemetry_http.stop()
        except Exception:
            pass
        if hasattr(app, "player_controller") and app.player_controller:
            app.player_controller.stop()
        try:
            flush_db_writes(timeout=3.0)
        except Exception:
            pass
        # Stop the Android state worker too (OI-064); telemetry stop halts
        # the platform bridge it feeds.
        try:
            shutdown_android_system_state()
        except Exception:
            pass
        get_activity_telemetry().stop()
