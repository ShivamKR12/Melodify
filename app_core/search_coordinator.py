"""Multi-Source Search, History, Autocomplete Suggestions & Direct URL Extraction Coordinator."""

from __future__ import annotations

import threading
import time
from typing import Any, Optional

from kivy.clock import Clock

from app_core.service_container import resolve_symbol
from models import database as db_mod
from models.track_model import TrackModel
from services.activity_telemetry import get_activity_telemetry
from services.logger import app_logger
from utils import media_utils
from utils.content_filters import filter_tracks


class SearchCoordinator:
    """Manages unified multi-source search, history persistence, URL resolvers & result rendering."""

    def __init__(self, app: Any):
        self.app = app
        self._suggest_event = None
        self._unfocus_event = None
        self._search_trace_id = None
        self._search_query = ""
        self._raw_search_entries: list = []
        self._raw_search_query: str = ""
        # Keystroke suggestions read this in-memory mirror, never SQLite.
        self._history_cache: list[str] = []

    def _reassert_search_bars(self) -> None:
        """Keep the top status bar light while the Search IME is up (OI-061).

        Opening the keyboard makes Android re-theme the window: the status bar
        used to follow the black IME backdrop and the whole top went dark. The
        bar policy is screen-scoped, so re-applying "search" (light bar, dark
        icons) after focus/blur wins that race.  On API 30+ the Samsung IME
        resets the appearance, so reapply the cached policy via the Java bridge
        so icons stay dark (OI-064).
        """
        app = self.app

        def _apply(_dt=None):
            try:
                from services.android_system_ui import get_android_system_ui, refresh_system_bars

                refresh_system_bars(app, force=True, screen_name="search")
                # OI-064: reapply the cached light/dark policy via the Java
                # bridge after refresh so the Samsung IME resetting APPEARANCE
                # doesn't leave icons in the wrong polarity over the light bar.
                try:
                    get_android_system_ui().reapply_last_policy()
                except Exception as exc:
                    app_logger.debug(f"reapply_last_policy search: {exc}")
            except Exception:
                pass

        for delay in (0.0, 0.25, 0.6):
            try:
                Clock.schedule_once(_apply, delay)
            except Exception:
                _apply()
                return

    def on_search_focus_change(self, focused: bool) -> None:
        """Show Recent Searches only while the Search bar is focused/active."""
        app = self.app
        if self._unfocus_event:
            self._unfocus_event.cancel()
            self._unfocus_event = None
        if focused:
            if not self._history_cache:
                self.load_search_history_from_db()
            app.search_history_visible = True
            self._reassert_search_bars()
            return

        # Keep rows interactive for 220ms on blur so taps on SearchHistoryItem or
        # "Clear all" complete on_release before the list collapses.
        def _collapse(_dt):
            self._unfocus_event = None
            still_focused = False
            try:
                if hasattr(app, "root") and app.root:
                    sm = app.root.ids.get("screen_manager")
                    if sm and sm.has_screen("search"):
                        screen = sm.get_screen("search")
                        if "search_input" in screen.ids:
                            still_focused = bool(screen.ids.search_input.focus)
            except Exception:
                pass
            if not still_focused:
                app.search_history_visible = False
                self.reset_search_field_feedback()
                self._reassert_search_bars()

        self._unfocus_event = Clock.schedule_once(_collapse, 0.22)

    def reset_search_field_feedback(self) -> None:
        """Clear the field's focus/hover state layer after blur.

        KivyMD keeps the text-field state layer painted after the keyboard
        closes on some Android IMEs, leaving a grey pill stuck behind the
        query. Resetting it here guarantees the search bar returns to its
        resting surface colour.
        """
        app = self.app
        try:
            if not (hasattr(app, "root") and app.root):
                return
            sm = app.root.ids.get("screen_manager")
            if not sm or not sm.has_screen("search"):
                return
            screen = sm.get_screen("search")
            field = screen.ids.get("search_input")
            if field is None:
                return
            from utils.interaction_state import reset_transient_feedback

            reset_transient_feedback(field)
        except Exception as exc:
            app_logger.debug(f"reset_search_field_feedback: {exc}")

    def clear_search_input(self) -> None:
        app = self.app
        if self._suggest_event:
            self._suggest_event.cancel()
            self._suggest_event = None
        try:
            if hasattr(app, "root") and app.root:
                sm = app.root.ids.get("screen_manager")
                if sm and sm.has_screen("search"):
                    screen = sm.get_screen("search")
                    if "search_input" in screen.ids:
                        screen.ids.search_input.text = ""
            app.clear_search_results()
        except Exception as e:
            app_logger.debug(f"clear_search_input error: {e}")

    def set_search_provider(self, provider: str) -> None:
        app = self.app
        app.active_search_provider = provider
        labels = {"all": "All Sources", "jiosaavn": "JioSaavn", "youtube": "YouTube"}
        msg = f"Search Source: {labels.get(provider, provider.upper())}"
        app.show_toast(msg)
        try:
            search_screen = app.root.ids.screen_manager.get_screen("search")
            if "search_input" in search_screen.ids:
                q = search_screen.ids.search_input.text.strip()
                if q:
                    app.perform_search(q)
        except Exception:
            pass

    def reapply_active_search_filters(self) -> None:
        """Re-apply content/AI filters immediately to active search results if displayed."""
        app = self.app
        if getattr(app, "search_state", "empty") == "results" and self._raw_search_entries and self._raw_search_query:
            self.on_search_results(list(self._raw_search_entries), self._raw_search_query)

    def show_search_filter_dialog(self) -> None:
        """Open Search Filter dialog with Source selection and AI content toggle."""
        app = self.app
        from kivymd.uix.boxlayout import MDBoxLayout
        from kivymd.uix.button import MDButton, MDButtonText
        from kivymd.uix.dialog import (
            MDDialog,
            MDDialogButtonContainer,
            MDDialogContentContainer,
            MDDialogHeadlineText,
            MDDialogSupportingText,
        )
        from kivymd.uix.divider import MDDivider
        from kivymd.uix.label import MDLabel
        from kivymd.uix.list import (
            MDListItem,
            MDListItemHeadlineText,
            MDListItemLeadingIcon,
            MDListItemSupportingText,
            MDListItemTrailingIcon,
        )
        from views.components import PassiveTrailingCheckbox

        prev = getattr(app, "search_filter_dialog", None)
        if prev and getattr(prev, "_is_open", False):
            prev.dismiss()

        provider_options = [
            ("all", "All Sources", "Search YouTube and JioSaavn", "music-box-multiple-outline"),
            ("jiosaavn", "JioSaavn", "High quality Hindi & regional tracks", "high-definition-box"),
            ("youtube", "YouTube", "Music videos, covers & podcasts", "youtube"),
        ]
        trailing_icons = {}
        content = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing="4dp")
        content.add_widget(
            MDLabel(text="MUSIC SOURCE", font_style="Label", role="medium", bold=True, adaptive_height=True)
        )

        def _sync_source_checks(selected: str) -> None:
            for pid, icon_w in trailing_icons.items():
                is_sel = (pid == selected)
                icon_w.icon = "radiobox-marked" if is_sel else "radiobox-blank"
                icon_w.icon_color = (
                    app.theme_cls.primaryColor if is_sel else app.theme_cls.onSurfaceVariantColor
                )

        for pid, title, subtitle, lead_icon in provider_options:
            active = (getattr(app, "active_search_provider", "all") == pid)
            trail = MDListItemTrailingIcon(
                icon="radiobox-marked" if active else "radiobox-blank",
                theme_icon_color="Custom",
                icon_color=app.theme_cls.primaryColor if active else app.theme_cls.onSurfaceVariantColor,
            )
            trailing_icons[pid] = trail

            def _pick(_inst, chosen=pid):
                app.set_search_provider(chosen)
                _sync_source_checks(chosen)

            content.add_widget(
                MDListItem(
                    MDListItemLeadingIcon(icon=lead_icon),
                    MDListItemHeadlineText(text=title),
                    MDListItemSupportingText(text=subtitle),
                    trail,
                    on_release=_pick,
                )
            )

        content.add_widget(MDDivider())
        content.add_widget(
            MDLabel(
                text="CONTENT FILTERS",
                font_style="Label",
                role="medium",
                bold=True,
                adaptive_height=True,
                padding=("0dp", "6dp", "0dp", "0dp"),
            )
        )
        ai_checkbox = PassiveTrailingCheckbox(active=bool(getattr(app, "show_ai_songs", False)))

        def _toggle_ai(_inst):
            app.toggle_show_ai_songs()
            ai_checkbox.active = bool(getattr(app, "show_ai_songs", False))

        content.add_widget(
            MDListItem(
                MDListItemLeadingIcon(icon="robot-outline"),
                MDListItemHeadlineText(text="Include AI content"),
                MDListItemSupportingText(text="Show AI-generated tracks in search & recommendations"),
                ai_checkbox,
                on_release=_toggle_ai,
            )
        )

        app.search_filter_dialog = MDDialog(
            MDDialogHeadlineText(text="Search Filters"),
            MDDialogSupportingText(text="Filter search results by source and content type:"),
            MDDialogContentContainer(content, orientation="vertical"),
            MDDialogButtonContainer(
                MDButton(
                    MDButtonText(text="DONE"),
                    style="text",
                    on_release=lambda *a: app.search_filter_dialog.dismiss(),
                ),
            ),
        )
        app.search_filter_dialog.open()

    def load_search_history_from_db(self) -> None:
        app = self.app
        def _bg():
            try:
                get_hist = resolve_symbol("get_search_history", db_mod.get_search_history)
                history = get_hist()
                if history:
                    self._history_cache = list(history)
                    data = [{"text": q} for q in history]
                    Clock.schedule_once(lambda dt: self._apply_search_history(data), 0)
            except Exception:
                pass
        threading.Thread(target=_bg, daemon=True).start()

    def _apply_search_history(self, data: list) -> None:
        try:
            app = self.app
            if hasattr(app, "root") and app.root:
                search_screen = app.root.ids.screen_manager.get_screen("search")
                if "search_history_list" in search_screen.ids:
                    search_screen.ids.search_history_list.data = data
        except Exception:
            pass

    def clear_search_history(self) -> None:
        app = self.app
        db_mod.clear_search_history_async()
        self._history_cache = []
        try:
            if hasattr(app, "root") and app.root:
                search_screen = app.root.ids.screen_manager.get_screen("search")
                if "search_history_list" in search_screen.ids:
                    search_screen.ids.search_history_list.data = []
        except Exception:
            pass

    def clear_search_results(self) -> None:
        app = self.app
        app.search_state = "empty"
        app.search_loading = False
        try:
            if hasattr(app, "root") and app.root:
                search_screen = app.root.ids.screen_manager.get_screen("search")
                if "search_input" in search_screen.ids:
                    search_screen.ids.search_input.text = ""
                if "search_results_list" in search_screen.ids:
                    search_screen.ids.search_results_list.data = []
                app.load_search_history_from_db()
        except Exception:
            pass

    def on_search_text_change(self, text: str) -> None:
        """Debounce suggestion computation so typing never stalls the UI thread."""
        app = self.app
        query = (text or "").strip()
        if self._suggest_event:
            self._suggest_event.cancel()
            self._suggest_event = None
        if not query:
            if app.search_state != "empty":
                app.search_state = "empty"
            return
        if app.search_state == "results":
            app.search_state = "suggestions"
        # 120 ms debounce: the keystroke handler itself is O(1).
        self._suggest_event = Clock.schedule_once(
            lambda dt, q=query: self._compute_suggestions(q), 0.12
        )

    def _compute_suggestions(self, query: str) -> None:
        """Build local history/library suggestions off the keystroke path."""
        self._suggest_event = None
        app = self.app
        if app.search_state == "results":
            return
        q_lower = query.lower()
        matches = []
        # In-memory mirror populated at startup/load; no DB read on a keystroke.
        for h in self._history_cache[:15]:
            if q_lower in h.lower() and h not in matches:
                matches.append(h)
        for t in getattr(app.playlist_model, "tracks", []):
            t_title = t.title or ""
            t_artist = t.artist or ""
            if q_lower in t_title.lower() and t_title not in matches:
                matches.append(t_title)
            if q_lower in t_artist.lower() and t_artist not in matches:
                matches.append(t_artist)
            if len(matches) >= 8:
                break
        try:
            if hasattr(app, "root") and app.root:
                search_screen = app.root.ids.screen_manager.get_screen("search")
                if "search_suggestions_list" in search_screen.ids:
                    search_screen.ids.search_suggestions_list.data = [
                        {"text": m, "query": m} for m in matches[:8]
                    ]
        except Exception:
            pass

    def perform_search(self, query: str) -> None:
        app = self.app
        if self._suggest_event:
            self._suggest_event.cancel()
            self._suggest_event = None
        if not query or not str(query).strip():
            return
        q = str(query).strip()
        telemetry = get_activity_telemetry()
        self._search_trace_id = telemetry.start_trace(f"search:{q}")
        self._search_query = q
        telemetry.record("app_action", "search_requested", trace_id=self._search_trace_id,
                         origin="app_core/search_coordinator.py:perform_search",
                         attrs={"query": q, "provider": getattr(app, "active_search_provider", "all")})
        app.search_state = "results"
        app.search_history_visible = False
        app.search_loading = True
        self._raw_search_entries = []
        self._raw_search_query = q
        db_mod.add_search_history_async(q)
        if q not in self._history_cache:
            self._history_cache.insert(0, q)
        try:
            search_screen = app.root.ids.screen_manager.get_screen("search")
            if "search_input" in search_screen.ids:
                search_screen.ids.search_input.text = q
            if "search_history_list" in search_screen.ids:
                rv = search_screen.ids.search_history_list
                if q.lower() not in [item["text"].lower() for item in rv.data]:
                    rv.data.insert(0, {"text": q})
        except Exception:
            pass

        if "open.spotify.com/" in q or q.startswith("spotify:"):
            try:
                search_screen = app.root.ids.screen_manager.get_screen("search")
                if "search_status_label" in search_screen.ids:
                    search_screen.ids.search_status_label.text = "Extracting Spotify metadata & tracks..."
            except Exception:
                pass
            app_logger.info(f"[THREAD START] MusicApp._async_spotify_extractor for URL: {q}")
            threading.Thread(target=app._async_spotify_extractor, args=(q,), daemon=True).start()
            return

        if "youtube.com/" in q or "youtu.be/" in q or (len(q) == 11 and " " not in q and q.isalnum()):
            try:
                search_screen = app.root.ids.screen_manager.get_screen("search")
                if "search_status_label" in search_screen.ids:
                    search_screen.ids.search_status_label.text = "Extracting video metadata..."
            except Exception:
                pass
            app_logger.info(f"[THREAD START] MusicApp._async_url_extractor for URL: {q}")
            threading.Thread(target=app._async_url_extractor, args=(q,), daemon=True).start()
            return

        local_matches = filter_tracks(
            [
                t for t in app.playlist_model.tracks
                if q.lower() in t.title.lower() or q.lower() in t.artist.lower()
            ],
            include_ai=bool(getattr(app, "show_ai_songs", False)),
        )
        try:
            search_screen = app.root.ids.screen_manager.get_screen("search")
            if local_matches:
                if "search_status_label" in search_screen.ids:
                    search_screen.ids.search_status_label.text = f"Local matches ({len(local_matches)})... Searching online..."
                if "search_results_list" in search_screen.ids:
                    search_screen.ids.search_results_list.data = [
                        {
                            "title": t.title,
                            "artist": f"{t.artist} • {t.formatted_duration}",
                            "artwork": t.album_art,
                            "source_icon": "high-definition-box" if getattr(t, "source", "") == "jiosaavn" else ("spotify" if getattr(t, "source", "") == "spotify" else "youtube"),
                            "source_icon_color": [0.11, 0.72, 0.33, 1.0] if getattr(t, "source", "") == "spotify" else ([0.90, 0.22, 0.21, 1.0] if getattr(t, "source", "") == "youtube" else [0.15, 0.65, 0.58, 1.0]),
                            "track_obj": t,
                        }
                        for t in local_matches
                    ]
            elif "search_status_label" in search_screen.ids:
                search_screen.ids.search_status_label.text = f"Searching online for '{q}'..."
            if "search_scroll" in search_screen.ids:
                search_screen.ids.search_scroll.scroll_y = 1.0
        except Exception:
            pass

        app_logger.info(f"[THREAD START] MusicApp._async_yt_search for: {q}")
        threading.Thread(target=app._async_yt_search, args=(q,), daemon=True).start()

    def async_url_extractor(self, url: str) -> None:
        app = self.app
        try:
            video_id = media_utils.extract_video_id(url)
            full_url = url if ("youtube.com" in url or "youtu.be" in url) else f"https://www.youtube.com/watch?v={video_id}"
            yt_meta = resolve_symbol("fetch_youtube_metadata", media_utils.fetch_youtube_metadata)
            info = yt_meta(full_url)
            meta = media_utils.parse_complete_media_metadata(info)
            if not meta or not meta.get("video_id"):
                meta = {
                    "video_id": video_id,
                    "title": info.get("title", "Unknown Title"),
                    "artist": info.get("uploader") or info.get("channel") or "Unknown Artist",
                    "url": full_url,
                    "duration": int(info.get("duration", 0) or 0),
                    "media_type": "podcast" if media_utils.is_podcast_item(info) else "song",
                }
            thumb = media_utils.get_thumbnail_path(video_id)
            meta["artwork"] = thumb or meta.get("artwork", "")

            db_mod.add_track(
                video_id=meta["video_id"],
                title=meta["title"],
                artist=meta["artist"],
                url=meta["url"],
                duration=meta["duration"],
                artwork=meta["artwork"],
                album=meta.get("album", ""),
                genre=meta.get("genre", ""),
                description=meta.get("description", ""),
                view_count=meta.get("view_count", 0),
                like_count=meta.get("like_count", 0),
                channel=meta.get("channel", ""),
                channel_id=meta.get("channel_id", ""),
                release_date=meta.get("release_date", ""),
                chapters=meta.get("chapters", ""),
                track_number=meta.get("track_number", 0),
                media_type=meta.get("media_type", "song"),
            )
            app_logger.info(f"[THREAD SUCCESS] _async_url_extractor completed for {video_id}: {meta['title']}")
            Clock.schedule_once(lambda dt: app._on_url_extracted(meta), 0)
        except Exception as e:
            err_msg = str(e)
            app_logger.error(f"[THREAD FAILED] _async_url_extractor error: {err_msg}")
            Clock.schedule_once(lambda dt, m=err_msg: app._on_search_error(f"Link extraction failed: {m}"), 0)

    def on_url_extracted(self, meta: dict) -> None:
        app = self.app
        is_pod = (meta.get("media_type") == "podcast")
        track_obj = TrackModel.from_dict(meta)
        if not is_pod:
            app.playlist_model.load_from_db()
            app.player_controller.rebuild_queue()
            existing = app.playlist_model.find_track(meta["video_id"])
            if existing:
                track_obj = existing
            else:
                app.playlist_model.add_track(track_obj)
        else:
            db_mod.add_playlist("Podcasts")
            db_mod.add_track_to_playlist("Podcasts", meta["video_id"])

        try:
            search_screen = app.root.ids.screen_manager.get_screen("search")
            if "search_status_label" in search_screen.ids:
                search_screen.ids.search_status_label.text = f"Ready: {track_obj.title}"
            if "search_results_list" in search_screen.ids:
                search_screen.ids.search_results_list.data = [
                    {
                        "title": track_obj.title,
                        "artist": f"{track_obj.artist} • {track_obj.formatted_duration}",
                        "artwork": track_obj.album_art,
                        "source_icon": "youtube",
                        "source_icon_color": [0.90, 0.22, 0.21, 1.0],
                        "track_obj": track_obj,
                    }
                ]
        except Exception:
            pass

        media_utils.download_artwork(
            track_obj.video_id,
            custom_url=track_obj.album_art,
            on_success=lambda p: app.on_artwork_downloaded(track_obj, p),
        )
        if not is_pod:
            app.populate_home_screen_data()
        app.play_selected_track(track_obj)

    def async_spotify_extractor(self, url: str) -> None:
        app = self.app
        try:
            from services.music_provider_router import MusicProviderRouter

            router = MusicProviderRouter()
            if "/track/" in url or "spotify:track:" in url:
                td = router.spotify.get_track_details(url)
                if td:
                    Clock.schedule_once(lambda dt: app._on_search_results([td], "Spotify Track"), 0)
                    Clock.schedule_once(lambda dt: app.show_toast(f"Found: {td['title']}"), 0)
                else:
                    Clock.schedule_once(lambda dt: app.show_toast("Could not resolve Spotify track"), 0)
            else:
                res = router.import_spotify_playlist(url)
                if res.get("success"):
                    title, count = res.get("title"), res.get("count")
                    Clock.schedule_once(lambda dt: app.show_toast(f"Imported '{title}' ({count} tracks)!"), 0)
                    Clock.schedule_once(lambda dt: app.playlist_model.load_from_db(), 0)
                    Clock.schedule_once(lambda dt: app.populate_home_screen_data(), 0)
                    Clock.schedule_once(lambda dt: app._on_search_results(res.get("tracks", []), title), 0)
                else:
                    Clock.schedule_once(lambda dt: app.show_toast(f"Spotify: {res.get('error')}"), 0)
        except Exception as e:
            err_msg = str(e)
            Clock.schedule_once(lambda dt, m=err_msg: app._on_search_error(f"Spotify extraction error: {m}"), 0)

    def async_yt_search(self, query: str, trace_id: Optional[str] = None) -> None:
        app = self.app
        telemetry = get_activity_telemetry()
        telemetry.bind_trace(trace_id or self._search_trace_id)
        try:
            from services.music_provider_router import MusicProviderRouter

            provider_filter = getattr(app, "active_search_provider", "all")
            entries = MusicProviderRouter().search(query, provider=provider_filter, limit=16)
            app_logger.info(f"[THREAD SUCCESS] MusicApp._async_yt_search for '{query}' -> {len(entries)} items")
            Clock.schedule_once(lambda dt: app._on_search_results(entries, query), 0)
        except Exception as e:
            err_msg = str(e)
            app_logger.error(f"[THREAD FAILED] MusicApp._async_yt_search error for '{query}': {err_msg}")
            Clock.schedule_once(lambda dt, m=err_msg: app._on_search_error(m), 0)

    def on_search_results(self, entries: list, query: str) -> None:
        app = self.app
        # A slower answer from an older query must never overwrite the newer
        # query's results or clear its loading flag (stale-while-revalidate).
        active_query = getattr(self, "_search_query", "")
        if query != active_query:
            app_logger.debug(
                f"Ignoring stale search results for '{query}' (active query: '{active_query}')"
            )
            return
        get_activity_telemetry().child_event(
            "app_action", "search_completed", parent_id=self._search_trace_id,
            origin="app_core/search_coordinator.py:on_search_results",
            attrs={"query": query, "result_count": len(entries)},
        )
        self._raw_search_entries = list(entries)
        self._raw_search_query = query
        entries = filter_tracks(
            entries, include_ai=bool(getattr(app, "show_ai_songs", False))
        )
        app.search_loading = False
        render_started = time.perf_counter()
        try:
            search_screen = app.root.ids.screen_manager.get_screen("search")
            if "search_status_label" in search_screen.ids:
                search_screen.ids.search_status_label.text = f"Results for '{query}' ({len(entries)})"

            rv_data = []
            for entry in entries:
                vid = entry.get("video_id") or entry.get("id", "")
                title = entry.get("title", "Unknown Title")
                artist = entry.get("artist") or entry.get("uploader") or entry.get("channel") or "Unknown Artist"
                thumb = entry.get("artwork") or (media_utils.get_thumbnail_path(vid) if vid else "album_art.png")
                source = entry.get("source", "youtube")

                track_obj = TrackModel.from_dict(entry)
                if not track_obj.album_art:
                    track_obj.album_art = thumb

                if track_obj.media_type == "podcast":
                    badge_str = f"Podcast • {artist} • {track_obj.formatted_duration}"
                    src_icon = "podcast"
                    src_color = [0.62, 0.38, 0.92, 1.0]
                elif source == "jiosaavn":
                    badge_str = f"JioSaavn • {artist} • {track_obj.formatted_duration}"
                    src_icon = "high-definition-box"
                    src_color = [0.15, 0.65, 0.58, 1.0]
                elif source == "spotify":
                    badge_str = f"Spotify • {artist} • {track_obj.formatted_duration}"
                    src_icon = "spotify"
                    src_color = [0.11, 0.72, 0.33, 1.0]
                else:
                    badge_str = f"YouTube • {artist} • {track_obj.formatted_duration}"
                    src_icon = "youtube"
                    src_color = [0.90, 0.22, 0.21, 1.0]

                rv_data.append({
                    "title": title,
                    "artist": badge_str,
                    "artwork": track_obj.album_art,
                    "source_icon": src_icon,
                    "source_icon_color": src_color,
                    "track_obj": track_obj,
                })

            if "search_results_list" in search_screen.ids:
                search_screen.ids.search_results_list.data = rv_data

            # Thumbnails for 100+ results used to enqueue one download per row,
            # which saturated the network on the frame that painted results and
            # caused the reported scroll jank/heat. Only visible-first rows are
            # prefetched; the rest warm up as the list recycles.
            ensure_dl = resolve_symbol("ensure_artworks_downloaded", media_utils.ensure_artworks_downloaded)
            ensure_dl([item["track_obj"] for item in rv_data][:24], on_track_updated=app.on_search_artwork_downloaded)
        except Exception as e:
            app_logger.error("Error rendering search results: %s", e)
        try:
            get_activity_telemetry().record(
                "performance", "search_results_render",
                origin="app_core/search_coordinator.py:on_search_results",
                duration_ms=(time.perf_counter() - render_started) * 1000.0,
                attrs={"rows": len(entries)},
            )
        except Exception:
            pass

    def on_search_artwork_downloaded(self, track, art_path: str) -> None:
        app = self.app
        track.album_art = art_path
        if hasattr(app, "root") and app.root:
            try:
                search_screen = app.root.ids.screen_manager.get_screen("search")
                if "search_results_list" in search_screen.ids:
                    rv = search_screen.ids.search_results_list
                    for item in rv.data:
                        if item.get("track_obj") == track:
                            item["artwork"] = art_path
                    rv.refresh_from_data()
            except Exception:
                pass

    def on_search_error(self, err_msg: str) -> None:
        app = self.app
        app.search_loading = False
        try:
            search_screen = app.root.ids.screen_manager.get_screen("search")
            if "search_status_label" in search_screen.ids:
                search_screen.ids.search_status_label.text = f"Search error ({err_msg[:30]})"
        except Exception:
            pass
