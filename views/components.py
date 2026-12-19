import os
import math
import random
import threading
import time
from kivy.lang import Builder
from kivy.properties import StringProperty, ObjectProperty, BooleanProperty, ColorProperty, NumericProperty, ListProperty
from kivymd.uix.list import MDListItem, MDListItemTrailingCheckbox
from kivymd.uix.card import MDCard
from kivymd.uix.chip import MDChip
from kivymd.uix.label import MDLabel
from kivymd.uix.button import MDIconButton, MDFabButton
from kivymd.uix.slider import MDSlider
from kivymd.uix.scrollview import MDScrollView, StretchOverScrollStencil
from kivy.uix.scrollview import ScrollView
from kivy.uix.stencilview import StencilView
from kivy.uix.widget import Widget
from kivy.uix.screenmanager import Screen
from kivymd.uix.screen import MDScreen
from kivy.graphics import Color, Ellipse, Rectangle, Mesh, Line, RoundedRectangle, PushMatrix, PopMatrix, Rotate
from kivy.core.image import Image as CoreImage
from kivy.animation import Animation
from kivy.clock import Clock
from kivy.uix.recycleview import RecycleView
from kivy.metrics import dp
from kivy.factory import Factory

from utils.script_text import build_script_markup


def _is_widget_effectively_visible(widget) -> bool:
    """Return True if widget and all its ancestors are effectively visible.

    Checks: widget.parent is None, widget.disabled, widget.opacity == 0,
    widget.width <= 0, widget.height <= 0, OR any ancestor has
    disabled=True, opacity == 0, width <= 0, height <= 0, OR an ancestor
    Screen/MDScreen has a .manager whose .current != screen.name.
    """
    if widget is None:
        return False
    if widget.parent is None:
        return False
    if getattr(widget, "disabled", False):
        return False
    if getattr(widget, "opacity", 1) == 0:
        return False
    if getattr(widget, "width", 0) <= 0:
        return False
    if getattr(widget, "height", 0) <= 0:
        return False

    # Check ancestors for visibility constraints
    node = widget.parent
    while node is not None and node is not node.parent:
        if getattr(node, "disabled", False):
            return False
        if getattr(node, "opacity", 1) == 0:
            return False
        if getattr(node, "width", 0) <= 0:
            return False
        if getattr(node, "height", 0) <= 0:
            return False
        # Check if ancestor is a Screen/MDScreen with manager that's not current
        if isinstance(node, (Screen, MDScreen)):
            manager = getattr(node, "manager", None)
            if manager is not None:
                current = getattr(manager, "current", None)
                if current is not None and current != node.name:
                    return False
        next_parent = getattr(node, "parent", None)
        if next_parent is node:
            break
        node = next_parent

    return True


def sync_widget_animations(root=None, paused: bool = False) -> int:
    """Pause or re-sync all MarqueeLabel, ShimmerLoading, and YouTubeLoadingCircle widgets.

    Args:
        root: Root widget to traverse (defaults to Window).
        paused: If True, pause all animations. If False, re-sync (restart if visible).

    Returns:
        Number of widgets processed.
    """
    try:
        from kivy.core.window import Window
    except Exception:
        return 0

    node = root if root is not None else Window
    try:
        stack = list(node.children)
    except Exception:
        return 0

    processed = 0
    seen_nodes = set()
    while stack and len(seen_nodes) < 4000:
        widget = stack.pop()
        wid = id(widget)
        if wid in seen_nodes:
            continue
        seen_nodes.add(wid)
        try:
            stack.extend(widget.children)
            if hasattr(widget, "screens") and isinstance(getattr(widget, "screens", None), (list, tuple)):
                stack.extend(widget.screens)
        except Exception:
            pass

        if isinstance(widget, MarqueeLabel):
            if paused:
                widget._stop_anim()
                widget._marquee_paused_by_sync = True
            else:
                widget._marquee_paused_by_sync = False
                widget._schedule_marquee()
            processed += 1
        elif isinstance(widget, ShimmerLoading):
            if paused:
                widget._stop_anim()
                widget._shimmer_paused_by_sync = True
            else:
                widget._shimmer_paused_by_sync = False
                widget._sync_anim_state()
            processed += 1
        elif isinstance(widget, YouTubeLoadingCircle):
            if paused:
                widget._stop_anims()
                widget._ytlc_paused_by_sync = True
            else:
                widget._ytlc_paused_by_sync = False
                widget._sync_anim_state()
            processed += 1

    return processed


# KivyMD 2.0 icon/FAB buttons use a rectangular ripple by default. Give them a
# radius so their state layer matches the circular/pill geometry everywhere.
if not hasattr(MDIconButton, "radius"):
    MDIconButton.radius = ListProperty([dp(24)])
if not hasattr(MDFabButton, "radius"):
    MDFabButton.radius = ListProperty([dp(28)])


def _drag_release(widget) -> bool:
    """True when this widget's release came from a scroll/swipe or already handled this touch."""
    from utils.interaction_state import tap_was_drag

    touch = getattr(widget, "last_touch", None)
    if tap_was_drag(touch):
        return True
    uid = getattr(touch, "uid", None)
    if uid is not None:
        if getattr(widget, "_last_handled_touch_uid", None) == uid:
            return True
        widget._last_handled_touch_uid = uid
    return False


def _rv_track_queue(widget) -> list:
    """Collect playable siblings from the nearest RecycleView ancestor.

    Rows only know their own ``track_obj``; without this the controller queue
    contained exactly one track, so Up Next always looked empty. Walking up to
    the owning RecycleView returns the whole visible shelf/list in order, which
    is what the user expects to see (and play) next.
    """
    node = getattr(widget, "parent", None)
    while node is not None and node is not node.parent:
        if isinstance(node, RecycleView):
            tracks = []
            for item in list(getattr(node, "data", None) or []):
                track = item.get("track_obj") if isinstance(item, dict) else None
                if track is not None:
                    tracks.append(track)
            return tracks
        node = getattr(node, "parent", None)
    return []


def _install_touch_feedback_reset(cls):
    """Reset KivyMD state layers on touch-up and when the finger leaves a row.

    KivyMD's StateLayerBehavior clears pressed state only in `_on_release()`;
    a grabbed touch that ends off-widget never dispatches that event, which is
    why highlights stayed lit until a later tap elsewhere.
    """
    if getattr(cls, "_kym_feedback_patch", False):
        return
    original_up = cls.on_touch_up
    original_move = cls.on_touch_move

    def on_touch_up(self, touch, *args):
        # ButtonBehavior only dispatches `on_release` for a gesture it owns.
        # A parent ScrollView that takes over the drag leaves `on_release`
        # undispatched, so stamping unconditionally made the screen-level
        # fallback in views/screens.py believe the row had already fired and
        # the tap was lost (device-verified 2026-12-02).
        #
        # The stamp must also share Kivy's clock: `touch.time_start` comes from
        # `time.time()`, while `time.monotonic()` uses a different epoch, so the
        # fallback's `_last_release_time >= touch.time_start` guard was always
        # false and every normal tap dispatched `on_release` twice.
        owns_gesture = getattr(touch, "grab_current", None) is self
        result = original_up(self, touch, *args)
        if owns_gesture:
            self._last_release_time = getattr(touch, "time_start", time.time())
        if getattr(touch, "grab_current", None) is self or (
            self.collide_point(*touch.pos) and not getattr(self, "disabled", False)
        ):
            try:
                from services.activity_telemetry import get_activity_telemetry

                get_activity_telemetry().record(
                    "user_action", f"{type(self).__name__}.tap",
                    origin=f"views/components.py:{type(self).__name__}.on_touch_up",
                    attrs={
                        "widget_id": getattr(self, "id", "") or getattr(self, "text", "") or "",
                        "class": type(self).__name__,
                    },
                )
            except Exception:
                pass
        from utils.interaction_state import reset_transient_feedback
        reset_transient_feedback(self)
        return result

    def on_touch_move(self, touch, *args):
        result = original_move(self, touch, *args)
        if not self.collide_point(*touch.pos):
            from utils.interaction_state import reset_transient_feedback
            reset_transient_feedback(self)
        return result

    cls.on_touch_up = on_touch_up
    cls.on_touch_move = on_touch_move
    if hasattr(cls, "always_release"):
        cls.always_release = True
    cls._kym_feedback_patch = True


for _feedback_cls in (MDIconButton, MDFabButton, MDListItem, MDCard, MDChip):
    _install_touch_feedback_reset(_feedback_cls)


class PreciseScrollEffect(StretchOverScrollStencil):
    """Stops scrolling the instant the finger stops (no fling, no stretch)."""

    scroll_friction = 1.0
    _should_absorb = False

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.friction = 1.0
        self.min_velocity = 1e9  # never continue after release

    def update_velocity(self, dt):
        self.velocity = 0
        return

    def convert_overscroll(self, touch):
        return  # no rubber-banding past the ends


_original_mdscroll_init = MDScrollView.__init__


def _precise_mdscroll_init(self, *args, **kwargs):
    _original_mdscroll_init(self, *args, **kwargs)
    # KivyMD overwrites `effect_cls` in its own __init__, so swap the live
    # instances afterwards (property assignment re-binds target_widget).
    for axis in ("x", "y"):
        effect = getattr(self, f"effect_{axis}")
        if not isinstance(effect, PreciseScrollEffect):
            setattr(self, f"effect_{axis}", PreciseScrollEffect())
            getattr(self, f"effect_{axis}").scale_axis = axis


if not getattr(MDScrollView, "_kym_precise_scroll_patch", False):
    MDScrollView.__init__ = _precise_mdscroll_init
    MDScrollView._kym_precise_scroll_patch = True


class TouchBlockingFabButton(MDFabButton):
    """FAB that always consumes its own touch (no pass-through to rows beneath)."""

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos) and not self.disabled:
            super().on_touch_down(touch)
            return True
        return super().on_touch_down(touch)

    def on_touch_up(self, touch):
        if self.collide_point(*touch.pos) and not self.disabled:
            super().on_touch_up(touch)
            return True
        return super().on_touch_up(touch)


Factory.register("TouchBlockingFabButton", cls=TouchBlockingFabButton)


class HiddenCollapseIconButton(MDIconButton):
    """Icon button that fully disappears (size + touches) while disabled/hidden.

    KivyMD's ``MDIcon`` resets ``size`` from its own KV rule, so a KV-side
    ``size: (0, 0) if hidden`` binding is unreliable. Enforcing it in Python
    also keeps a hidden disabled widget from swallowing taps in Kivy, where
    ``Widget.on_touch_down`` returns True for any disabled collider.

    Setting ``size`` alone is not enough either: MDIcon re-expands the widget to
    the icon texture size (24x24) after our assignment, which left a 24 dp
    touch blocker over the search field whenever a restored query had already
    populated it. ``size_hint`` of 0 keeps the parent layout from ever giving it
    an area again, and ``collide_point`` is the belt-and-braces guard.
    """

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bind(disabled=self._sync_hidden, opacity=self._sync_hidden)
        Clock.schedule_once(self._sync_hidden, 0)

    def _sync_hidden(self, *args):
        if self.disabled or self.opacity <= 0:
            self.size_hint = (0, 0)
            self.size = (0, 0)
        else:
            self.size_hint = (None, None)
            self.size = (dp(40), dp(40))

    def collide_point(self, x, y):
        if self.disabled or self.opacity <= 0:
            return False
        return super().collide_point(x, y)

    def on_touch_down(self, touch):
        if self.disabled or self.opacity <= 0:
            return False
        return super().on_touch_down(touch)

    def on_touch_up(self, touch):
        if self.disabled or self.opacity <= 0:
            return False
        return super().on_touch_up(touch)


Factory.register("HiddenCollapseIconButton", cls=HiddenCollapseIconButton)


class RoundedSettingsItem(MDListItem):
    """Settings row whose ripple follows the card's rounded top/bottom corners."""

    def on_parent(self, *args):
        Clock.schedule_once(lambda dt: self._sync_rounded_radius(), 0)

    def _sync_rounded_radius(self):
        parent = self.parent
        if parent is None:
            return
        try:
            siblings = [c for c in parent.children if isinstance(c, MDListItem)]
            if not siblings:
                return
            r = dp(20)
            if self is siblings[-1]:  # visually first row
                self.radius = [r, r, 0, 0]
            elif self is siblings[0]:  # visually last row
                self.radius = [0, 0, r, r]
            else:
                self.radius = [0, 0, 0, 0]
        except Exception:
            pass

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            self._sync_rounded_radius()
        return super().on_touch_down(touch)


Factory.register("RoundedSettingsItem", cls=RoundedSettingsItem)


class MarqueeLabel(ScrollView):
    """
    A single-line auto-scrolling label for song titles, artist names, and metadata:
    - Strictly constrained to a single line (prevents layout and container overflow).
    - If text fits within the available width:
        - When halign == 'center': centers the text cleanly.
        - When halign == 'left': aligns to the left edge.
    - If text exceeds the available width:
        - Smooth unidirectional right-to-left marquee animation (pauses at end for 3s, then restarts).
        - User can freely drag or swipe horizontally to read any part manually.
        - Animation pauses during user touch and automatically resumes on release.
    """
    text = StringProperty("")
    font_style = StringProperty("Body")
    role = StringProperty("medium")
    bold = BooleanProperty(False)
    text_color = ColorProperty(None, allownone=True)
    halign = StringProperty("left")
    speed = NumericProperty(28.0)
    touch_pass_through = BooleanProperty(False)

    def __init__(self, **kwargs):
        kwargs.setdefault('do_scroll_y', False)
        kwargs.setdefault('do_scroll_x', True)
        kwargs.setdefault('bar_width', 0)
        kwargs.setdefault('size_hint_y', None)
        kwargs.setdefault('effect_cls', 'ScrollEffect')
        super().__init__(**kwargs)
        if not self.height or self.height == 100:
            self.height = "24dp"
        from kivy.core.text import LabelBase
        # The base face always covers Latin + Devanagari; non-base scripts are
        # wrapped per run in [font=...] markup so mixed-language titles render
        # every glyph instead of showing tofu for one half.
        base_font = "AppUnicodeFont" if LabelBase._fonts.get("AppUnicodeFont") else "Roboto"
        self._anim = None
        self._marquee_start_event = None
        self._marquee_paused_by_sync = False
        self._label = MDLabel(
            text=self._display_text(),
            font_style=self.font_style,
            role=self.role,
            bold=self.bold,
            halign=self.halign,
            theme_font_name="Custom",
            font_name=base_font,
            markup=True,
            adaptive_size=True,
            height=self.height
        )
        self.bind(text=self._on_prop_change)
        self.bind(font_style=self._on_prop_change)
        self.bind(role=self._on_prop_change)
        self.bind(bold=self._on_prop_change)
        self.bind(halign=self._on_prop_change)
        self.bind(text_color=self._on_text_color)
        self.bind(width=self._schedule_marquee)
        self.bind(opacity=self._sync_anim_state)
        self.bind(disabled=self._sync_anim_state)
        self.bind(size=self._sync_anim_state)
        self._label.bind(texture_size=self._schedule_marquee)
        self.add_widget(self._label)
        self._schedule_marquee()

    def _script_alias(self, script: str):
        from kivymd.app import MDApp

        app = MDApp.get_running_app()
        fn = getattr(app, "script_font_for", None)
        return fn(script) if callable(fn) else None

    def _display_text(self) -> str:
        return build_script_markup(self.text, self._script_alias)

    def _on_prop_change(self, *args):
        self._label.text = self._display_text()
        self._label.font_style = self.font_style
        self._label.role = self.role
        self._label.bold = self.bold
        self._label.halign = self.halign
        self._schedule_marquee()

    def _on_text_color(self, *args):
        if self.text_color:
            self._label.theme_text_color = "Custom"
            self._label.text_color = self.text_color
        else:
            self._label.theme_text_color = "Primary"

    def _should_animate(self) -> bool:
        if getattr(self, "_marquee_paused_by_sync", False):
            return False
        return _is_widget_effectively_visible(self)

    def _schedule_marquee(self, *args):
        Clock.unschedule(self._update_marquee)
        Clock.schedule_once(self._update_marquee, 0.05)

    def _update_marquee(self, dt):
        if not self._should_animate():
            self._stop_anim()
            return
        if self._anim:
            try:
                self._anim.stop(self)
            except Exception:
                pass
            self._anim = None

        container_w = self.width
        self._label.text_size = (None, None)
        self._label.texture_update()
        tex_w = self._label.texture_size[0]

        if container_w <= 0:
            return

        if tex_w <= container_w:
            # Fits within view: size label to container so halign aligns properly
            self._label.adaptive_size = False
            self._label.size_hint = (None, None)
            self._label.width = container_w
            self._label.height = self.height
            self.scroll_x = 0
        else:
            # Overflows view: size label to text width and start right-to-left marquee animation
            self._label.adaptive_size = False
            self._label.size_hint = (None, None)
            self._label.width = tex_w
            self._label.height = self.height
            self.scroll_x = 0.0
            diff = tex_w - container_w
            dur = max(2.5, diff / float(self.speed))
            self._anim = (
                Animation(scroll_x=0.0, duration=2.5) +
                Animation(scroll_x=1.0, duration=dur, t='linear') +
                Animation(scroll_x=1.0, duration=3.0) +
                Animation(scroll_x=0.0, duration=0.0)
            )
            self._anim.repeat = True
            # Cancel any pending start callback
            if self._marquee_start_event:
                try:
                    Clock.unschedule(self._marquee_start_event)
                except Exception:
                    pass
            self._marquee_start_event = Clock.schedule_once(lambda d: self._anim.start(self) if self._anim else None, 0)

    def _stop_anim(self):
        if self._anim:
            try:
                self._anim.stop(self)
            except Exception:
                pass
            self._anim = None
        # Also cancel any pending start callback
        if self._marquee_start_event:
            try:
                Clock.unschedule(self._marquee_start_event)
            except Exception:
                pass
            self._marquee_start_event = None

    def _sync_anim_state(self, *args):
        if self._should_animate():
            self._schedule_marquee()
        else:
            self._stop_anim()

    def on_parent(self, instance, parent):
        if parent is None:
            self._stop_anim()
        else:
            self._sync_anim_state()

    def on_touch_down(self, touch):
        if self.touch_pass_through:
            return False
        if self.collide_point(*touch.pos):
            if self._anim:
                try:
                    self._anim.stop(self)
                except Exception:
                    pass
                self._anim = None
        return super().on_touch_down(touch)

    def on_touch_up(self, touch):
        res = super().on_touch_up(touch)
        if self.collide_point(*touch.pos):
            self._schedule_marquee()
        return res

Factory.register('MarqueeLabel', cls=MarqueeLabel)

class PassiveTrailingCheckbox(MDListItemTrailingCheckbox):
    """
    Trailing checkbox that visually reflects active state without intercepting touch events,
    allowing parent MDListItem to handle row activation reliably without double-toggle collisions.
    """
    def on_touch_down(self, touch):
        return False

    def on_touch_move(self, touch):
        return False

    def on_touch_up(self, touch):
        return False

Factory.register('PassiveTrailingCheckbox', cls=PassiveTrailingCheckbox)

class LyricsScrollView(MDScrollView):
    """
    Interactive scroll view for synchronized lyrics:
    - Smoothly animates active lyric line to remain centered at 50% viewport height.
    - Pauses auto-scrolling immediately when the user manually touches or scrolls.
    - Starts a 3-second inactivity timer once the user stops scrolling.
    - Resumes auto-scrolling and re-centers the current active lyric line once 3 seconds elapse.
    """
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.user_scrolling = False
        self.resume_event = None
        self.on_resume_callback = None

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            self.user_scrolling = True
            if self.resume_event:
                self.resume_event.cancel()
                self.resume_event = None
            try:
                Animation.stop_all(self, 'scroll_y')
            except Exception:
                pass
        return super().on_touch_down(touch)

    def on_touch_move(self, touch):
        if self.collide_point(*touch.pos):
            self.user_scrolling = True
            if self.resume_event:
                self.resume_event.cancel()
                self.resume_event = None
        return super().on_touch_move(touch)

    def on_touch_up(self, touch):
        res = super().on_touch_up(touch)
        if self.user_scrolling:
            def _resume(dt):
                self.user_scrolling = False
                self.resume_event = None
                if self.on_resume_callback:
                    self.on_resume_callback()
            if self.resume_event:
                self.resume_event.cancel()
            self.resume_event = Clock.schedule_once(_resume, 3.0)
        return res

Factory.register('LyricsScrollView', cls=LyricsScrollView)

from kivymd.uix.screenmanager import MDScreenManager

class LazyScreenManager(MDScreenManager):
    """
    High-performance ScreenManager that lazily loads KV rules and instantiates screens on-demand:
    - Keeps startup fast by parsing only home.kv upfront and loading other screens on first visit.
    - Transparent drop-in replacement for MDScreenManager.
    - Guarantees screen existence on get_screen() and switch_screen().
    """
    _screens_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "screens")

    @classmethod
    def _ensure_screen_kv_loaded(cls, name: str) -> None:
        kv_path = os.path.join(cls._screens_dir, f"{name}.kv")
        if not os.path.isfile(kv_path):
            return
        norm_kv = os.path.normcase(os.path.abspath(kv_path))
        loaded = {os.path.normcase(os.path.abspath(f)) for f in Builder.files}
        if norm_kv not in loaded:
            Builder.load_file(kv_path)

    def get_screen(self, name):
        if not self.has_screen(name):
            self._ensure_screen_kv_loaded(name)
            import views.screens as screens
            clean_name = name.replace("_", "").lower()
            candidates = {
                clean_name + "screen",
                clean_name.rstrip("s") + "screen",
                clean_name + "sscreen",
            }
            found_cls = None
            for attr in dir(screens):
                if attr.lower() in candidates:
                    found_cls = getattr(screens, attr)
                    break
            if found_cls:
                s = found_cls(name=name)
                self.add_widget(s)
            else:
                import logging
                logging.getLogger("kivy_music_app").warning(
                    f"LazyScreenManager: No class found for screen '{name}' (candidates: {candidates})"
                )
        return super().get_screen(name)

Factory.register('LazyScreenManager', cls=LazyScreenManager)

class DirectionalHorizontalScrollMixin:
    """
    Mixin for horizontal scroll containers (ScrollView, RecycleView) to enable
    bidirectional gesture arbitration in nested scrolling layouts:
    - Yields to parent vertical scroll container when user intent is vertical (|dy| > |dx|).
    - Smoothly absorbs and processes horizontal gestures when user intent is horizontal (|dx| > |dy|).
    - Delegates mouse wheel scrolling ('scrollup', 'scrolldown') to parent vertical scroll container.
    """
    def __init__(self, **kwargs):
        kwargs.setdefault('do_scroll_x', True)
        kwargs.setdefault('do_scroll_y', False)
        super().__init__(**kwargs)

    def on_scroll_start(self, touch, check_children=True):
        # 1. Forward desktop mouse wheel vertical scroll to parent vertical container
        if getattr(touch, "button", None) in ("scrollup", "scrolldown"):
            return False
        
        # 2. Track initial touch position for touch drag gesture arbitration
        touch.ud[f'{id(self)}_start_pos'] = (touch.x, touch.y)
        touch.ud[f'{id(self)}_locked'] = None
        
        # Keep ScrollView's True result: it must grab the touch and schedule
        # `_change_touch_mode`, otherwise taps never reach the chips inside.
        # Vertical-vs-horizontal arbitration happens later in on_scroll_move.
        return super().on_scroll_start(touch, check_children=check_children)

    def on_scroll_move(self, touch):
        start_pos = touch.ud.get(f'{id(self)}_start_pos')
        locked = touch.ud.get(f'{id(self)}_locked')

        if start_pos and locked is None:
            dx = abs(touch.x - start_pos[0])
            dy = abs(touch.y - start_pos[1])
            slop = dp(8)
            if dx > slop or dy > slop:
                if dy > dx * 1.1:
                    touch.ud[f'{id(self)}_locked'] = 'v'
                else:
                    touch.ud[f'{id(self)}_locked'] = 'h'

        if touch.ud.get(f'{id(self)}_locked') == 'v':
            # Yield to parent vertical scrollview so it scrolls smoothly
            return False

        return super().on_scroll_move(touch)

class DirectionalHorizontalScrollView(DirectionalHorizontalScrollMixin, MDScrollView):
    """Horizontal MDScrollView with directional gesture arbitration."""
    pass

class DirectionalHorizontalRecycleView(DirectionalHorizontalScrollMixin, RecycleView):
    """Horizontal RecycleView with directional gesture arbitration."""
    pass

class EmbeddedRecycleView(RecycleView):
    """
    RecycleView embedded inside a parent vertical ScrollView.
    - Seamlessly yields vertical and horizontal scroll gestures to parent scroll containers.
    - Preserves child touch dispatching (item click and ripple effects) without letting ScrollView grab touches.
    - Prevents scrolling lockups and snapping-back glitches in nested layouts.
    """
    def __init__(self, **kwargs):
        kwargs.setdefault('do_scroll_x', False)
        kwargs.setdefault('do_scroll_y', False)
        super().__init__(**kwargs)
        self._tap_starts = {}

    def on_touch_down(self, touch):
        # Do NOT re-check ancestor ScrollView bounds here: Kivy has already
        # transformed the touch into the parent's local coordinates before
        # `simulate_touch_down()` reaches this widget, so a second collide
        # check against the ancestor rejects every row tap. Manual dispatch is
        # also forbidden — it leaves `touch.grab_current` unset and therefore
        # `ButtonBehavior.on_release` never fires.
        if not self.collide_point(*touch.pos):
            return False
        self._tap_starts[touch.uid] = (touch.x, touch.y)
        return super().on_touch_down(touch)

    def on_touch_move(self, touch):
        return super().on_touch_move(touch)

    def on_touch_up(self, touch):
        start = self._tap_starts.pop(touch.uid, None)
        handled = super().on_touch_up(touch)
        if start is None:
            return handled
        dx = touch.x - start[0]
        dy = touch.y - start[1]
        if abs(dx) > dp(10) or abs(dy) > dp(10):
            return handled  # a scroll, not a tap
        # The parent ScrollView can consume the whole gesture before giving it
        # to a recycled row. If no row dispatched on_release itself, do it now.
        # Touch coordinates may be window- or parent-local depending on which
        # path delivered the event, so try both the release and press positions.
        for pos in (touch.pos, start):
            # Materialise the tree: `on_release` can close a sheet and remove
            # widgets while we iterate (OI-062).
            try:
                candidates = list(self.walk())
            except Exception:
                return handled
            for view in candidates:
                if not hasattr(view, "on_release") or getattr(view, "disabled", False):
                    continue
                if not (
                    getattr(view, "track_obj", None)
                    or isinstance(view, (TrackListItem, SearchHistoryItem, SearchSuggestionItem, PlaylistTileItem))
                ):
                    continue
                try:
                    if not view.collide_point(*pos):
                        continue
                except Exception:
                    continue
                if getattr(view, "_last_release_time", 0.0) >= touch.time_start:
                    return handled  # already fired through normal ButtonBehavior
                # Stamp before dispatching so the screen-level fallback in
                # views/screens.py does not replay this release. Also assign
                # the current touch: the row never grabbed it (no
                # ButtonBehavior.on_touch_up), so `last_touch` would still hold
                # the previous gesture and `_drag_release` could reject a tap.
                view.last_touch = touch
                view._last_release_time = getattr(touch, "time_start", time.time())
                try:
                    view.dispatch("on_release")
                except Exception as exc:
                    # Never let a handler exception escape into touch dispatch:
                    # it aborts the rest of the gesture pipeline for this frame.
                    try:
                        from services.logger import app_logger

                        app_logger.error(f"row release dispatch failed for {type(view).__name__}: {exc}")
                    except Exception:
                        pass
                    return handled
                return True
        return handled

    def on_scroll_start(self, touch, check_children=True):
        return False

    def on_scroll_move(self, touch):
        return False

    def on_scroll_stop(self, touch, check_children=True):
        return False

Factory.register('DirectionalHorizontalScrollView', cls=DirectionalHorizontalScrollView)
Factory.register('DirectionalHorizontalRecycleView', cls=DirectionalHorizontalRecycleView)
Factory.register('EmbeddedRecycleView', cls=EmbeddedRecycleView)

from kivymd.uix.fitimage import FitImage
from kivy.uix.recycleview.views import RecycleDataViewBehavior

class TrackListItem(RecycleDataViewBehavior, MDListItem):
    title = StringProperty("")
    artist = StringProperty("")
    artwork = StringProperty("album_art.png")
    source_icon = StringProperty("")
    source_icon_color = ColorProperty([0.45, 0.45, 0.50, 1.0])
    track_obj = ObjectProperty(None, allownone=True)
    index = NumericProperty(0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._swipe_reset()
        # A tap released just outside a recycled row must still dispatch on_release.
        self.always_release = True

    def _sync_containers(self, *args):
        parent_needs_layout = False
        lc = self.ids.get("leading_container")
        if lc is not None and lc.width != dp(40):
            lc.width = dp(40)
            parent_needs_layout = True
        tc_box = self.ids.get("trailing_container")
        target_tw = dp(24) if self.source_icon else 0
        if tc_box is not None and tc_box.width != target_tw:
            tc_box.width = target_tw
            parent_needs_layout = True
        text_box = self.ids.get("text_container")
        if lc is not None and text_box is not None and lc.width > 0 and text_box.x < lc.right:
            parent_needs_layout = True
        if parent_needs_layout:
            if hasattr(self, "do_layout"):
                self.do_layout()
            elif hasattr(self, "_trigger_layout"):
                self._trigger_layout()
            if text_box is not None and text_box.parent is not None and hasattr(text_box.parent, "do_layout"):
                text_box.parent.do_layout()
        if text_box is not None and text_box.width > 0 and text_box.children:
            if any(abs(c.x - text_box.x) > 2 or abs(c.width - text_box.width) > 2 for c in text_box.children):
                text_box._trigger_layout()

    def on_kv_post(self, base_widget):
        super().on_kv_post(base_widget)
        Clock.schedule_once(self._sync_containers, 0)

    def on_source_icon(self, *args):
        Clock.schedule_once(self._sync_containers, 0)

    def refresh_view_attrs(self, rv, index, data):
        self.index = index
        if "source_icon" not in data:
            self.source_icon = ""
        res = super().refresh_view_attrs(rv, index, data)
        Clock.schedule_once(self._sync_containers, 0)
        return res
    
    # ---- Swipe actions (right = like, left = play next) -----------------
    SWIPE_THRESHOLD = dp(56)

    def _swipe_reset(self):
        self._swipe_uid = None
        self._swipe_start = None
        self._swipe_claimed = False
        self._swipe_base_color = None

    def _restore_swipe_color(self):
        if getattr(self, "_swipe_base_color", None) is not None:
            self.md_bg_color = self._swipe_base_color
        self._swipe_base_color = None

    def _commit_swipe(self, dx):
        from kivymd.app import MDApp
        from utils import haptics
        from utils.interaction_state import clear_press_feedback

        app = MDApp.get_running_app()
        if not app:
            return
        track = self.track_obj
        if dx > 0:
            # Right swipe -> like/unlike this track.
            if not track:
                return
            target = not bool(getattr(track, "is_favorite", False))
            track.is_favorite = target
            if app.player_controller and app.player_controller.active_track == track:
                app.player_controller.is_favorite = target
            haptics.confirm()
            app.show_toast("Added to Favorites" if target else "Removed from Favorites")

            def _persist():
                try:
                    from models.database import toggle_favorite
                    toggle_favorite(getattr(track, "video_id", ""))
                except Exception:
                    pass

            threading.Thread(target=_persist, daemon=True).start()
        else:
            # Left swipe -> enqueue next.
            if not track or not app.player_controller:
                return
            ok = app.player_controller.enqueue_track(track)
            haptics.confirm()
            app.show_toast("Added to Up Next" if ok else "Already in queue")
        clear_press_feedback(self)

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos) and not self.disabled:
            self._swipe_uid = touch.uid
            self._swipe_start = (touch.x, touch.y)
            self._swipe_claimed = False
            try:
                self._swipe_base_color = list(self.md_bg_color)
            except Exception:
                self._swipe_base_color = None
        return super().on_touch_down(touch)

    def on_touch_move(self, touch):
        uid = getattr(self, "_swipe_uid", None)
        claimed = bool(getattr(self, "_swipe_claimed", False))
        start = getattr(self, "_swipe_start", None)
        if uid == touch.uid and not claimed and start is not None:
            dx = touch.x - start[0]
            dy = touch.y - start[1]
            if abs(dx) > dp(12) and abs(dx) > abs(dy) * 1.5:
                self._swipe_claimed = True
                claimed = True
        if claimed and start is not None:
            dx = touch.x - start[0]
            self.md_bg_color = (
                [1, 0.25, 0.5, 0.28] if dx > 0 else [0.30, 0.55, 1.0, 0.28]
            )
            return True
        return super().on_touch_move(touch)

    def on_touch_up(self, touch):
        claimed = bool(getattr(self, "_swipe_claimed", False)) and getattr(self, "_swipe_uid", None) == touch.uid
        start = getattr(self, "_swipe_start", None)
        dx = (touch.x - start[0]) if start else 0.0
        base_color = getattr(self, "_swipe_base_color", None)
        self._swipe_reset()
        if claimed:
            if base_color is not None:
                self.md_bg_color = base_color
            if abs(dx) >= self.SWIPE_THRESHOLD:
                self._commit_swipe(dx)
            return True
        return super().on_touch_up(touch)

    def on_release(self):
        from kivymd.app import MDApp
        from utils import haptics

        if _drag_release(self):
            return
        # Share the clock used by `touch.time_start` (see
        # _install_touch_feedback_reset): a monotonic stamp can never satisfy
        # the fallback's duplicate guard in views/screens.py.
        touch = getattr(self, "last_touch", None)
        if touch is not None:
            self._last_release_time = getattr(touch, "time_start", time.time())
        haptics.tick()
        app = MDApp.get_running_app()
        queue = _rv_track_queue(self)
        if self.track_obj:
            app.play_selected_track(self.track_obj, queue=queue)
        elif hasattr(app, "playlist_model") and app.playlist_model.tracks:
            matched = None
            if self.title:
                norm_title = self.title.strip().lower()
                for t in app.playlist_model.tracks:
                    if t.title.strip().lower() == norm_title:
                        matched = t
                        break
            if not matched:
                from models.track_model import TrackModel
                matched = TrackModel(
                    title=self.title or "Unknown Title",
                    artist=self.artist or "Unknown Artist",
                    album_art=self.artwork or "album_art.png",
                )
            app.play_selected_track(matched, queue=queue)


class QueueListItem(RecycleDataViewBehavior, MDListItem):
    """Virtualized Up Next row (RecycleView viewclass).

    The queue sheet used to build one MDListItem per track eagerly. With a
    350+ track library that cost ~25 s of KivyMD widget construction (ripple
    FBOs, theming, labels) and blocked the UI thread; RecycleView only builds
    the handful of rows that are actually visible.
    """

    title = StringProperty("")
    artist = StringProperty("")
    duration = StringProperty("")
    artwork = StringProperty("album_art.png")
    is_active = BooleanProperty(False)
    track_obj = ObjectProperty(None, allownone=True)

    def on_release(self):
        from kivymd.app import MDApp

        if _drag_release(self):
            return
        app = MDApp.get_running_app()
        try:
            if getattr(app, "queue_sheet", None):
                app.queue_sheet.set_state("close")
        except Exception:
            pass
        if self.track_obj:
            app.play_selected_track(self.track_obj, queue=_rv_track_queue(self))


Factory.register("QueueListItem", cls=QueueListItem)


class SearchHistoryItem(MDListItem):
    text = StringProperty("")

    def on_release(self):
        from kivymd.app import MDApp
        app = MDApp.get_running_app()
        if _drag_release(self):
            return
        if hasattr(app, "perform_search"):
            app.perform_search(self.text)
        elif hasattr(app, "root") and app.root and hasattr(app.root, "ids") and "screen_manager" in app.root.ids:
            try:
                search_screen = app.root.ids.screen_manager.get_screen("search")
                if "search_input" in search_screen.ids:
                    search_screen.ids.search_input.text = self.text
            except Exception:
                pass

class SearchSuggestionItem(MDListItem):
    text = StringProperty("")
    query = StringProperty("")

    def on_release(self):
        from kivymd.app import MDApp
        app = MDApp.get_running_app()
        if _drag_release(self):
            return
        q = self.query or self.text
        if hasattr(app, "perform_search"):
            app.perform_search(q)
        elif hasattr(app, "root") and app.root and hasattr(app.root, "ids") and "screen_manager" in app.root.ids:
            try:
                search_screen = app.root.ids.screen_manager.get_screen("search")
                if "search_input" in search_screen.ids:
                    search_screen.ids.search_input.text = q
            except Exception:
                pass

Factory.register('SearchSuggestionItem', cls=SearchSuggestionItem)

class HomeMoodChip(MDChip):
    """Home mood filter chip (SimpMusic listOfHomeChip): selected chip takes the
    primary fill; taps filter Home's Quick picks shelf in place."""
    mood = StringProperty("All")

    def on_release(self):
        from kivymd.app import MDApp
        app = MDApp.get_running_app()
        if _drag_release(self):
            return
        if hasattr(app, "select_mood_filter"):
            app.select_mood_filter(self, self.mood)

Factory.register('HomeMoodChip', cls=HomeMoodChip)

class MiniPlayerCard(MDCard):
    """
    Floating capsule mini player card with swipe-down dismissal arbitration.
    - Tap: Opens full-screen PlayerScreen (via on_release)
    - Swipe Down: Dismisses the mini player and pauses playback
    """
    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos):
            return super().on_touch_down(touch)
        touch.ud['mini_down_pos'] = touch.pos
        touch.ud['mini_swiped'] = False
        touch.ud['mini_dismissed'] = False
        return super().on_touch_down(touch)

    def on_touch_move(self, touch):
        if 'mini_down_pos' in touch.ud:
            ox, oy = touch.ud['mini_down_pos']
            dy_down = oy - touch.y  # In Kivy, y=0 is at bottom; dragging down yields positive dy_down
            dx = abs(touch.x - ox)
            if dy_down >= dp(18) and dy_down > dx * 0.9:
                touch.ud['mini_swiped'] = True
                touch.ud['mini_dismissed'] = True
                if hasattr(self, 'state'):
                    self.state = 'normal'
                from utils.interaction_state import clear_press_feedback
                clear_press_feedback(self)
        return super().on_touch_move(touch)

    def on_touch_up(self, touch):
        down_pos = touch.ud.get('mini_down_pos')
        if down_pos is not None:
            ox, oy = down_pos
            dy_down = oy - touch.y
            dx = abs(touch.x - ox)
            if touch.ud.get('mini_swiped') or (dy_down >= dp(18) and dy_down > dx * 0.9):
                touch.ud['mini_dismissed'] = True
        if touch.ud.get('mini_dismissed'):
            if hasattr(self, 'state'):
                self.state = 'normal'
            from utils.interaction_state import clear_press_feedback
            clear_press_feedback(self)
            if getattr(touch, 'grab_current', None) is self:
                touch.ungrab(self)
            if not touch.ud.get('mini_dismiss_acted'):
                touch.ud['mini_dismiss_acted'] = True
                from kivymd.app import MDApp
                app = MDApp.get_running_app()
                if app and hasattr(app, "dismiss_mini_player"):
                    app.dismiss_mini_player()
            return True
        return super().on_touch_up(touch)

Factory.register('MiniPlayerCard', cls=MiniPlayerCard)

class PlaylistTileItem(MDCard):
    """Recycled playlist tile for the Library Playlists grid (SimpMusic
    GridLibraryPlaylist pattern). Replaces ~138 eagerly built MDCards with ~10
    recycled cells; artwork/texture work is limited to visible cells."""
    name = StringProperty("")
    track_count = NumericProperty(0)
    artwork = StringProperty("")
    is_create = BooleanProperty(False)

    def on_release(self):
        from kivymd.app import MDApp
        app = MDApp.get_running_app()
        if _drag_release(self):
            return
        if self.is_create:
            app.show_add_playlist_dialog()
        else:
            app.open_playlist(self.name)

Factory.register('PlaylistTileItem', cls=PlaylistTileItem)

class HomePlaylistItem(MDCard):
    """Card for Home screen mood, category, and curated playlists."""
    name = StringProperty("Playlist")
    subtitle = StringProperty("Curated Mix")
    artwork = StringProperty("album_art.png")

    def on_release(self):
        from kivymd.app import MDApp
        app = MDApp.get_running_app()
        if _drag_release(self):
            return
        app.open_playlist(self.name)

Factory.register('HomePlaylistItem', cls=HomePlaylistItem)

class HomeCardItem(MDCard):
    title = StringProperty("Unknown Title")
    artist = StringProperty("Unknown Artist")
    artwork = StringProperty("album_art.png")
    text = StringProperty("")
    track_obj = ObjectProperty(None, allownone=True)

    def on_release(self):
        from kivymd.app import MDApp
        app = MDApp.get_running_app()
        if _drag_release(self):
            return
        queue = _rv_track_queue(self)
        if hasattr(self, "track_obj") and self.track_obj:
            app.play_selected_track(self.track_obj, queue=queue)
        elif hasattr(app, "playlist_model") and app.playlist_model.tracks:
            downloaded = [t for t in app.playlist_model.tracks if t.is_downloaded]
            track = downloaded[0] if downloaded else random.choice(app.playlist_model.tracks)
            app.play_selected_track(track, queue=queue)

Factory.register('HomeCardItem', cls=HomeCardItem)

class QuickPicksItem(MDCard):
    """Compact song row card for Home's Quick picks shelf (SimpMusic QuickPicksItem:
    rounded artwork + one-line marquee title + one-line artist)."""
    title = StringProperty("Unknown Title")
    artist = StringProperty("Unknown Artist")
    artwork = StringProperty("album_art.png")
    text = StringProperty("")
    track_obj = ObjectProperty(None, allownone=True)

    def on_release(self):
        from kivymd.app import MDApp
        app = MDApp.get_running_app()
        if _drag_release(self):
            return
        queue = _rv_track_queue(self)
        if getattr(self, "track_obj", None):
            app.play_selected_track(self.track_obj, queue=queue)
        elif hasattr(app, "playlist_model") and app.playlist_model.tracks:
            matched = None
            if self.title:
                norm_title = self.title.strip().lower()
                for t in app.playlist_model.tracks:
                    if t.title.strip().lower() == norm_title:
                        matched = t
                        break
            if matched:
                app.play_selected_track(matched, queue=queue)

Factory.register('QuickPicksItem', cls=QuickPicksItem)

class ArtistAlbumCard(MDCard):
    title = StringProperty("Unknown Album")
    subtitle = StringProperty("Album")
    artwork = StringProperty("album_art.png")
    artist = StringProperty("")
    album_tracks = ListProperty([])

    def on_release(self):
        from kivymd.app import MDApp
        app = MDApp.get_running_app()
        if _drag_release(self):
            return
        app.open_album(self.title, self.artist or app.active_artist_name, self.artwork, self.album_tracks)

Builder.load_string('''
<TrackListItem>:
    radius: [16, 16, 16, 16]
    md_bg_color: app.theme_cls.surfaceContainerColor
    ripple_behavior: True

    MDListItemLeadingAvatar:
        source: root.artwork if root.artwork else "album_art.png"
        radius: [dp(8), dp(8), dp(8), dp(8)]
        size_hint: None, None
        size: "40dp", "40dp"
        disabled: True

    MDListItemHeadlineText:
        text: root.title
        max_lines: 1
        shorten: True
        theme_font_name: "Custom"
        font_name: app.font_for_text(self.text)

    MDListItemSupportingText:
        text: root.artist
        max_lines: 1
        shorten: True
        theme_font_name: "Custom"
        font_name: app.font_for_text(self.text)

    MDListItemTrailingIcon:
        icon: root.source_icon if root.source_icon else ""
        theme_icon_color: "Custom" if root.source_icon else "Primary"
        icon_color: root.source_icon_color if root.source_icon else app.theme_cls.onSurfaceVariantColor
        opacity: 1 if root.source_icon else 0
        disabled: not bool(root.source_icon)
        size: (dp(24), dp(24)) if root.source_icon else (0, 0)
        width: dp(24) if root.source_icon else 0

<QueueListItem>:
    radius: [12, 12, 12, 12]
    md_bg_color: app.theme_cls.surfaceContainerHighestColor if root.is_active else app.theme_cls.surfaceContainerColor
    ripple_behavior: True

    MDListItemLeadingAvatar:
        source: root.artwork if root.artwork else "album_art.png"
        radius: [dp(8), dp(8), dp(8), dp(8)]
        size_hint: None, None
        size: "40dp", "40dp"
        disabled: True

    MDListItemHeadlineText:
        text: root.title
        bold: root.is_active
        max_lines: 1
        shorten: True
        theme_font_name: "Custom"
        font_name: app.font_for_text(self.text)
        theme_text_color: "Custom" if root.is_active else "Primary"
        text_color: app.theme_cls.primaryColor if root.is_active else app.theme_cls.onSurfaceColor

    MDListItemSupportingText:
        text: (root.artist + " • " + root.duration) if root.duration else root.artist
        max_lines: 1
        shorten: True
        theme_font_name: "Custom"
        font_name: app.font_for_text(self.text)

    MDListItemTrailingIcon:
        icon: "volume-high" if root.is_active else ""
        theme_icon_color: "Custom" if root.is_active else "Primary"
        icon_color: app.theme_cls.primaryColor if root.is_active else app.theme_cls.onSurfaceVariantColor
        opacity: 1 if root.is_active else 0
        disabled: not root.is_active
        size: (dp(24), dp(24)) if root.is_active else (0, 0)
        width: dp(24) if root.is_active else 0

<SearchHistoryItem>:
    MDListItemLeadingIcon:
        icon: "history"
    MDListItemHeadlineText:
        text: root.text
        theme_font_name: "Custom"
        font_name: app.font_for_text(self.text)
    MDListItemTrailingIcon:
        icon: "arrow-top-right"

<SearchSuggestionItem>:
    MDListItemLeadingIcon:
        icon: "magnify"
        theme_icon_color: "Custom"
        icon_color: app.theme_cls.primaryColor
    MDListItemHeadlineText:
        text: root.text
        theme_font_name: "Custom"
        font_name: app.font_for_text(self.text)
    MDListItemTrailingIcon:
        icon: "arrow-top-right"

<HomeMoodChip>:
    type: "filter"
    theme_bg_color: "Custom"
    md_bg_color: app.theme_cls.primaryColor if root.active else app.theme_cls.surfaceContainerHighestColor
    MDChipText:
        theme_text_color: "Custom"
        text: root.mood
        text_color: app.theme_cls.onPrimaryColor if root.active else app.theme_cls.onSurfaceColor

<PlaylistTileItem>:
    style: "elevated"
    theme_bg_color: "Custom"
    md_bg_color: app.theme_cls.primaryColor if root.is_create else app.theme_cls.surfaceContainerHighestColor
    radius: [dp(16)]
    ripple_behavior: True
    orientation: "vertical"
    size_hint: 1, 1
    padding: ["4dp", "4dp", "4dp", "4dp"]

    MDBoxLayout:
        orientation: "vertical"
        size_hint: 1, 1
        spacing: "2dp"

        MDBoxLayout:
            size_hint: 1, 1
            MDIcon:
                icon: "plus"
                icon_color: app.theme_cls.onPrimaryColor
                theme_icon_color: "Custom"
                font_size: "40sp"
                pos_hint: {"center_x": .5, "center_y": .5}
                opacity: 1 if root.is_create else 0
                disabled: not root.is_create
            FitImage:
                source: root.artwork if root.artwork else "album_art.png"
                size_hint: 1, 1
                radius: [dp(12), dp(12), dp(12), dp(12)]
                opacity: 0 if root.is_create else 1
                mipmap: False

        MDLabel:
            text: "Create" if root.is_create else root.name
            font_style: "Body"
            role: "small"
            bold: True
            halign: "center"
            adaptive_height: True
            text_color: app.theme_cls.onPrimaryColor if root.is_create else app.theme_cls.onSurfaceColor
            theme_text_color: "Custom"

        MDLabel:
            text: "" if root.is_create else f"{int(root.track_count)} tracks"
            font_style: "Body"
            role: "small"
            halign: "center"
            adaptive_height: True
            theme_text_color: "Custom"
            text_color: app.theme_cls.onPrimaryColor if root.is_create else app.theme_cls.onSurfaceVariantColor

<HomePlaylistItem>:
    style: "elevated"
    size_hint: None, None
    size: "140dp", "210dp"
    theme_bg_color: "Custom"
    md_bg_color: app.theme_cls.surfaceContainerColor
    radius: [dp(16)]
    ripple_behavior: True
    padding: ["8dp", "8dp", "8dp", "8dp"]

    MDBoxLayout:
        orientation: "vertical"
        size_hint: 1, 1
        spacing: "4dp"

        FitImage:
            source: root.artwork if root.artwork else "album_art.png"
            size_hint: 1, None
            height: "124dp"
            radius: [dp(12), dp(12), dp(12), dp(12)]
            mipmap: False

        MDLabel:
            text: root.name
            font_style: "Title"
            role: "small"
            bold: True
            max_lines: 1
            adaptive_height: True
            theme_text_color: "Custom"
            text_color: app.theme_cls.onSurfaceColor

        MDLabel:
            text: root.subtitle
            font_style: "Body"
            role: "small"
            max_lines: 1
            adaptive_height: True
            theme_text_color: "Custom"
            text_color: app.theme_cls.onSurfaceVariantColor

<HomeCardItem>:
    style: "elevated"
    size_hint: None, None
    size: "140dp", "210dp"
    theme_bg_color: "Custom"
    md_bg_color: app.theme_cls.surfaceContainerColor
    radius: [dp(16)]
    ripple_behavior: True
    padding: ["8dp", "8dp", "8dp", "8dp"]
    
    MDBoxLayout:
        orientation: "vertical"
        spacing: "6dp"
        size_hint: 1, 1
        
        FitImage:
            source: root.artwork if root.artwork else "album_art.png"
            size_hint: 1, None
            height: "124dp"
            radius: [dp(12), dp(12), dp(12), dp(12)]
            mipmap: False
            
        MDBoxLayout:
            orientation: "vertical"
            spacing: "2dp"
            size_hint_y: None
            height: "56dp"
            
            MDLabel:
                text: root.title if root.title else root.text
                font_style: "Title"
                role: "small"
                bold: True
                adaptive_height: True
                max_lines: 1
                shorten: True
                shorten_from: "right"
                theme_font_name: "Custom"
                font_name: app.font_for_text(self.text)

            MDLabel:
                text: root.artist
                font_style: "Body"
                role: "small"
                adaptive_height: True
                max_lines: 1
                shorten: True
                shorten_from: "right"
                theme_font_name: "Custom"
                font_name: app.font_for_text(self.text)
                theme_text_color: "Custom"
                text_color: app.theme_cls.onSurfaceVariantColor

<QuickPicksItem>:
    style: "filled"
    theme_bg_color: "Custom"
    size_hint: None, None
    size: "176dp", "64dp"
    md_bg_color: app.theme_cls.surfaceContainerLowColor
    radius: [dp(12)]
    ripple_behavior: True
    padding: ["8dp", "8dp", "8dp", "8dp"]
    MDBoxLayout:
        orientation: "horizontal"
        spacing: "10dp"
        size_hint: 1, 1

        FitImage:
            source: root.artwork if root.artwork else "album_art.png"
            size_hint: None, None
            size: "48dp", "48dp"
            radius: [dp(10), dp(10), dp(10), dp(10)]
            pos_hint: {"center_y": .5}
            mipmap: False

        MDBoxLayout:
            orientation: "vertical"
            spacing: "2dp"
            size_hint_x: 1
            height: "48dp"
            pos_hint: {"center_y": .5}

            MDLabel:
                text: root.title if root.title else root.text
                font_style: "Label"
                role: "large"
                bold: True
                adaptive_height: True
                max_lines: 1
                shorten: True
                shorten_from: "right"
                halign: "left"
                theme_font_name: "Custom"
                font_name: app.font_for_text(self.text)

            MDLabel:
                text: root.artist
                font_style: "Body"
                role: "small"
                adaptive_height: True
                max_lines: 1
                shorten: True
                shorten_from: "right"
                halign: "left"
                theme_font_name: "Custom"
                font_name: app.font_for_text(self.text)
                theme_text_color: "Custom"
                text_color: app.theme_cls.onSurfaceVariantColor

<ArtistAlbumCard>:
    style: "elevated"
    size_hint: None, None
    size: "140dp", "160dp"
    radius: [dp(16)]
    padding: "10dp"
    spacing: "6dp"
    orientation: "vertical"
    ripple_behavior: True
    md_bg_color: app.theme_cls.surfaceContainerLowColor

    FitImage:
        source: root.artwork if root.artwork else "album_art.png"
        size_hint: None, None
        size: "120dp", "95dp"
        radius: [dp(12)]
        pos_hint: {"center_x": .5}
    MDLabel:
        text: root.title
        font_style: "Label"
        role: "large"
        bold: True
        adaptive_height: True
        max_lines: 1
        shorten: True
        theme_font_name: "Custom"
        font_name: app.font_for_text(self.text)
        shorten_from: "right"
    MDLabel:
        text: root.subtitle
        font_style: "Body"
        role: "small"
        text_color: app.theme_cls.onSurfaceVariantColor
        adaptive_height: True
        max_lines: 1
''')


class PlayerTimelineSlider(MDSlider):
    """
    High-precision Material 3 timeline scrubber for music playback:
    - Binds smoothly with audio engine progress without state jumping.
    - Captures touch scrubbing gestures and updates start timer in real-time.
    - Dispatches atomic seek to player_controller upon release.
    - Visualizes YouTube-style buffering line advancing ahead of playhead.
    - Meets accessibility guidelines with 44dp touch target height.
    """
    is_seeking = BooleanProperty(False)
    buffer_progress = NumericProperty(0.0)
    buffer_color = ColorProperty([1, 1, 1, 0.35])

    def __init__(self, **kwargs):
        kwargs.setdefault('size_hint_y', None)
        kwargs.setdefault('height', dp(48))
        kwargs.setdefault('padding', dp(8))
        kwargs.setdefault('track_active_width', dp(4))
        kwargs.setdefault('track_inactive_width', dp(4))
        kwargs.setdefault('track_active_color', [1, 1, 1, 1.0])
        kwargs.setdefault('track_inactive_color', [1, 1, 1, 0.22])
        kwargs.setdefault('handle_anim_duration', 0)
        kwargs.setdefault('handle_anim_transition', 'linear')
        super().__init__(**kwargs)

    def on__handle(self, instance, value):
        if value:
            value.theme_bg_color = "Custom"
            value.md_bg_color = [1, 1, 1, 1.0]

    def on_value(self, instance, value):
        if self.is_seeking:
            from kivymd.app import MDApp
            app = MDApp.get_running_app()
            if app and hasattr(app, "player_controller") and app.player_controller:
                app.player_controller.current_time = float(value)
                sec = max(0, int(value or 0))
                m, s = divmod(sec, 60)
                app.player_controller.formatted_current_time = f"{m:02d}:{s:02d}"
                if app.player_controller.active_track:
                    app.player_controller.active_track.current_time = float(value)

    def on_touch_down(self, touch):
        if self.disabled or not self.collide_point(*touch.pos):
            return super().on_touch_down(touch)
        self.is_seeking = True
        touch.grab(self)
        from kivymd.app import MDApp
        app = MDApp.get_running_app()
        if app and hasattr(app, "player_controller") and app.player_controller:
            app.player_controller.is_seeking = True
        res = super().on_touch_down(touch)
        if not getattr(touch, "is_mouse_scrolling", False) and self.sensitivity != "handle":
            from kivy.animation import Animation
            Animation.stop_all(self, "value_pos")
            self.value_pos = touch.pos
        if app and hasattr(app, "player_controller") and app.player_controller:
            app.player_controller.current_time = float(self.value)
            sec = max(0, int(self.value or 0))
            m, s = divmod(sec, 60)
            app.player_controller.formatted_current_time = f"{m:02d}:{s:02d}"
            if app.player_controller.active_track:
                app.player_controller.active_track.current_time = float(self.value)
        return res

    def on_touch_move(self, touch):
        res = super().on_touch_move(touch)
        if (touch.grab_current == self or self.is_seeking):
            from kivymd.app import MDApp
            app = MDApp.get_running_app()
            if app and hasattr(app, "player_controller") and app.player_controller:
                app.player_controller.current_time = float(self.value)
                sec = max(0, int(self.value or 0))
                m, s = divmod(sec, 60)
                app.player_controller.formatted_current_time = f"{m:02d}:{s:02d}"
                if app.player_controller.active_track:
                    app.player_controller.active_track.current_time = float(self.value)
        return res

    def on_touch_up(self, touch):
        was_seeking = self.is_seeking or (touch.grab_current == self)
        res = super().on_touch_up(touch)
        if was_seeking:
            self.is_seeking = False
            if touch.grab_current == self:
                touch.ungrab(self)
            from kivymd.app import MDApp
            app = MDApp.get_running_app()
            if app and hasattr(app, "player_controller") and app.player_controller:
                app.player_controller.seek(float(self.value))
                Clock.schedule_once(lambda dt: setattr(app.player_controller, "is_seeking", False), 0.05)
        return res


class YouTubeLoadingCircle(Widget):
    """
    YouTube-style continuous rotating loading and buffering spinner:
    - Continuous 360-degree smooth linear rotation (no stutter, no dot-based jumping).
    - Polished circular open arc with rounded caps ('round').
    - Arc grows and shrinks like YouTube's buffering spinner (dasharray/dashoffset animation).
    - Fully reactive: starts rotation when active=True and visible; stops when inactive/hidden.
    - Adaptable sizing and colors (defaults to theme primaryColor or clean white).
    """
    angle = NumericProperty(0)
    arc_progress = NumericProperty(0)  # 0 to 1 for dash array animation
    arc_angle = NumericProperty(0)  # For dash_offset animation
    line_width = NumericProperty(dp(4.2))
    color = ColorProperty([1, 1, 1, 0.95])
    active = BooleanProperty(True)
    _anim_rot = None
    _anim_arc = None
    _anim_angle = None

    def __init__(self, **kwargs):
        kwargs.setdefault('size_hint', (None, None))
        kwargs.setdefault('size', (dp(58), dp(58)))
        super().__init__(**kwargs)
        self._anim_rot = None
        self._anim_arc = None
        self._anim_angle = None
        self.bind(
            active=self._sync_anim_state,
            opacity=self._sync_anim_state,
            parent=self._sync_anim_state,
            disabled=self._sync_anim_state,
            size=self._sync_anim_state,
        )
        Clock.schedule_once(lambda dt: self._sync_anim_state(), 0)

    def _should_animate(self) -> bool:
        if getattr(self, "_ytlc_paused_by_sync", False):
            return False
        if not self.active:
            return False
        return _is_widget_effectively_visible(self)

    def _sync_anim_state(self, *args):
        if self._should_animate():
            if not self._anim_rot:
                self._start_anims()
        else:
            self._stop_anims()

    def _start_anims(self):
        self._stop_anims()
        self.angle = 0
        self.arc_progress = 0
        self.arc_angle = 0
        # Continuous rotation (1.25s per full rotation like YouTube)
        self._anim_rot = Animation(angle=-360, duration=1.25, t='linear')
        self._anim_rot.repeat = True
        self._anim_rot.start(self)
        # Arc grow/shrink cycle (1.45s like YouTube)
        self._anim_arc = Animation(arc_progress=1, duration=1.45, t='in_out_cubic')
        self._anim_arc.repeat = True
        self._anim_arc.start(self)
        # Arc angle progression around circumference
        self._anim_angle = Animation(arc_angle=360, duration=1.45, t='linear')
        self._anim_angle.repeat = True
        self._anim_angle.start(self)

    def _stop_anims(self):
        if self._anim_rot:
            self._anim_rot.stop(self)
            self._anim_rot = None
        if self._anim_arc:
            self._anim_arc.stop(self)
            self._anim_arc = None
        if self._anim_angle:
            self._anim_angle.stop(self)
            self._anim_angle = None

    def _on_active(self, instance, value):
        if value and self.opacity > 0 and self.parent and not self.disabled:
            self._start_anims()
        else:
            self._stop_anims()

    def _on_visibility(self, instance, value):
        self._sync_anim_state()

    def _on_parent(self, instance, value):
        self._sync_anim_state()


Builder.load_string('''
<YouTubeLoadingCircle>:
    canvas:
        PushMatrix
        Rotate:
            angle: root.angle
            origin: root.center
        Color:
            rgba: root.color[:3] + [root.color[3] * 0.16]
        # Faint full track
        Line:
            circle: (root.center_x, root.center_y, max(dp(4), min(root.width, root.height) / 2 - root.line_width), 0, 360)
            width: root.line_width
            cap: 'round'
        Color:
            rgba: root.color
        # YouTube-style smooth growing/shrinking open arc with rounded caps (gapless along arc)
        Line:
            circle: (root.center_x, root.center_y, max(dp(4), min(root.width, root.height) / 2 - root.line_width), root.arc_angle, root.arc_angle + 45.0 + 215.0 * (1.0 - abs(2.0 * root.arc_progress - 1.0)))
            width: root.line_width
            cap: 'round'
            dashes: [max(dp(12), max(root.width, root.height) * 4.0), 0.001]
        PopMatrix

<ShimmerLoading>:
    # Symmetric rounded stencil mask with clamped radius so zero-size hidden widgets
    # never emit degenerate corner arcs in OpenGL ES (Android Adreno / Mali).
    canvas.before:
        Clear
        StencilPush
        RoundedRectangle:
            pos: self.pos
            size: (self.width, self.height) if (self.width > 2 and self.height > 2 and self.opacity > 0.01) else (0, 0)
            radius: [min(float(r), max(0.0, min(self.width, self.height) * 0.49)) for r in (root.radius if len(root.radius) == 4 else [root.radius[0]] * 4)] if (self.width > 2 and self.height > 2 and self.opacity > 0.01) else [0]
        StencilUse
    canvas:
        Color:
            rgba: root.base_color if (self.width > 2 and self.height > 2 and self.opacity > 0.01) else [0, 0, 0, 0]
        RoundedRectangle:
            pos: self.pos
            size: (self.width, self.height) if (self.width > 2 and self.height > 2 and self.opacity > 0.01) else (0, 0)
            radius: [min(float(r), max(0.0, min(self.width, self.height) * 0.49)) for r in (root.radius if len(root.radius) == 4 else [root.radius[0]] * 4)] if (self.width > 2 and self.height > 2 and self.opacity > 0.01) else [0]
        Color:
            rgba: root.highlight_color if (self.width > 2 and self.height > 2 and self.opacity > 0.01) else [0, 0, 0, 0]
        Rectangle:
            texture: root._shimmer_tex
            pos: (self.x - self.width * 0.5 + root._progress * self.width * 2.0), self.y
            size: (self.width * 0.5, self.height) if (self.width > 2 and self.height > 2 and self.opacity > 0.01) else (0, 0)
    canvas.after:
        Clear
        StencilUnUse
        RoundedRectangle:
            pos: self.pos
            size: (self.width, self.height) if (self.width > 2 and self.height > 2 and self.opacity > 0.01) else (0, 0)
            radius: [min(float(r), max(0.0, min(self.width, self.height) * 0.49)) for r in (root.radius if len(root.radius) == 4 else [root.radius[0]] * 4)] if (self.width > 2 and self.height > 2 and self.opacity > 0.01) else [0]
        StencilPop

<PlayerTimelineSlider>:
    canvas:
        Clear
        Color:
            rgba: self.track_inactive_color if self.track_inactive_color else [1, 1, 1, 0.22]
        SmoothRectangle:
            size: (max(0.0, self.width - self.padding * 2), dp(4)) if self.orientation == "horizontal" else (dp(4), max(0.0, self.height - self.padding * 2))
            pos: (self.x + self.padding, self.center_y - dp(2)) if self.orientation == "horizontal" else (self.center_x - dp(2), self.y + self.padding)
        Color:
            rgba: root.buffer_color if root.buffer_progress > 0 else [0, 0, 0, 0]
        SmoothRectangle:
            size: (max(0.0, (self.width - self.padding * 2) * min(1.0, max(0.0, root.buffer_progress))), dp(4)) if self.orientation == "horizontal" else (dp(4), max(0.0, (self.height - self.padding * 2) * min(1.0, max(0.0, root.buffer_progress))))
            pos: (self.x + self.padding, self.center_y - dp(2)) if self.orientation == "horizontal" else (self.center_x - dp(2), self.y + self.padding)
        Color:
            rgba: self.track_active_color if self.track_active_color else [1, 1, 1, 1.0]
        SmoothRectangle:
            size: (max(0.0, (self.width - self.padding * 2) * self.value_normalized), dp(4)) if self.orientation == "horizontal" else (dp(4), max(0.0, (self.height - self.padding * 2) * self.value_normalized))
            pos: (self.x + self.padding, self.center_y - dp(2)) if self.orientation == "horizontal" else (self.center_x - dp(2), self.y + self.padding)
        Color:
            rgba: self.track_active_color if self.track_active_color else [1, 1, 1, 1.0]
        Ellipse:
            size: (dp(14), dp(14)) if self.is_seeking else (dp(10), dp(10))
            pos: (self.x + self.padding + max(0.0, self.width - self.padding * 2) * self.value_normalized - (dp(7) if self.is_seeking else dp(5)), self.center_y - (dp(7) if self.is_seeking else dp(5))) if self.orientation == "horizontal" else (self.center_x - (dp(7) if self.is_seeking else dp(5)), self.y + self.padding + max(0.0, self.height - self.padding * 2) * self.value_normalized - (dp(7) if self.is_seeking else dp(5)))
''')

Factory.register('PlayerTimelineSlider', cls=PlayerTimelineSlider)
Factory.register('YouTubeLoadingCircle', cls=YouTubeLoadingCircle)


class AnimatedBackground(Widget):
    """
    Continuous, organic fluid animated background supporting multiple smooth visual variations:
    - 'gradient': Continuous chromatic gradient flow interpolating seamlessly across the viewport.
    - 'ripple': Water ripple effect with gentle concentric liquid undulations expanding outward.
    - 'aurora': Soft aurora wave curtains drifting harmonically across the screen.
    - 'off': Clean solid theme backdrop.
    Seamlessly harmonizes with album art color extraction or active theme colors, preserving text legibility.
    """
    is_active = BooleanProperty(True)
    variation = StringProperty("gradient") # "gradient", "ripple", "aurora", "off"
    speed = NumericProperty(1.0)
    intensity = NumericProperty(0.6)
    color_primary = ListProperty([0.48, 0.30, 1.0, 0.45])
    color_secondary = ListProperty([0.15, 0.60, 0.90, 0.40])
    color_tertiary = ListProperty([0.90, 0.25, 0.55, 0.35])

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.cols = 8
        self.rows = 8
        self._t = 0.0
        # Precompute the normalised grid once. A tick must not allocate ~81
        # sub-lists on the UI thread just to describe the same vertices.
        self._grid_uv = [
            (c / self.cols, r / self.rows)
            for r in range(self.rows + 1)
            for c in range(self.cols + 1)
        ]
        self._vertex_buf = [0.0] * (len(self._grid_uv) * 6)

        with self.canvas.before:
            self._bg_col = Color(0.08, 0.08, 0.12, 1.0)
            self._bg_rect = Rectangle(pos=self.pos, size=self.size)

            Color(1, 1, 1, 1)
            fmt = [(b'vPosition', 2, 'float'), (b'vColor', 4, 'float')]
            self.mesh = Mesh(fmt=fmt, mode='triangles')

            # Readability contrast overlay
            self._overlay_col = Color(0, 0, 0, 0.40)
            self._overlay_rect = Rectangle(pos=self.pos, size=self.size)

        # Precompute mesh triangle indices for (cols x rows) grid
        indices = []
        for r in range(self.rows):
            for c in range(self.cols):
                i0 = r * (self.cols + 1) + c
                i1 = i0 + 1
                i2 = (r + 1) * (self.cols + 1) + c
                i3 = i2 + 1
                indices.extend([i0, i1, i2, i1, i3, i2])
        self.mesh.indices = indices

        self._tick_event = None
        self._gpu_shader_active = False
        self._shader_ctx = None
        self._shader_rect = None
        self._init_gpu_shader()
        self.bind(pos=self._update_geom, size=self._update_geom)
        self.bind(color_primary=self._update_colors, color_secondary=self._update_colors, color_tertiary=self._update_colors)
        self.bind(is_active=self._on_active_change, variation=self._on_variation_change)
        Clock.schedule_once(lambda dt: self._sync_tick_state(), 0.5)

    def _init_gpu_shader(self):
        """Attach a procedural GLSL fragment shader on live OpenGL/GLES runs for zero-CPU per-frame waves."""
        if os.environ.get("KIVY_HEADLESS") == "1":
            return
        try:
            from kivy.graphics import RenderContext

            fs = """
$HEADER$
uniform float u_time;
uniform vec2 u_pos;
uniform vec2 u_size;
uniform vec4 u_c1;
uniform vec4 u_c2;
uniform vec4 u_c3;
uniform float u_mode;
void main(void) {
    vec2 res = max(u_size, vec2(10.0, 10.0));
    vec2 uv = clamp(tex_coord0, 0.0, 1.0);
    if (u_mode > 1.5 && u_mode < 2.5) {
        vec2 center = vec2(0.5, 0.55) * res;
        vec2 d = (uv * res) - center;
        float dist = length(d);
        float w1 = sin(dist * 0.015 - u_time * 2.0);
        float w2 = cos((d.x + d.y) * 0.01 + u_time * 1.2);
        float b = (w1 * 0.5 + 0.5) * 0.7 + (w2 * 0.5 + 0.5) * 0.3;
        vec3 col = vec3(
            u_c1.r * b + u_c2.r * (1.0 - b),
            u_c1.g * b + u_c2.g * (1.0 - b),
            u_c1.b * b + u_c3.b * (1.0 - b)
        );
        float a = min(0.65, (u_c1.a + u_c2.a) * 0.5 * (0.8 + 0.2 * w1));
        gl_FragColor = vec4(col, a);
    } else if (u_mode >= 2.5) {
        float rib = sin(uv.x * 3.5 + u_time * 0.8) + cos(uv.y * 2.0 - u_time * 0.6);
        float b = clamp(rib * 0.25 + 0.5, 0.0, 1.0);
        vec3 col = vec3(
            u_c1.r * b + u_c3.r * (1.0 - b),
            u_c2.g * b + u_c1.g * (1.0 - b),
            u_c3.b * b + u_c2.b * (1.0 - b)
        );
        float a = 0.45 + 0.15 * sin(u_time * 0.5 + uv.x * 2.0);
        gl_FragColor = vec4(col, a);
    } else {
        vec2 rot = vec2(0.5 + 0.25 * sin(u_time * 0.6), 0.5 + 0.25 * cos(u_time * 0.5));
        float b = clamp(1.0 - length(uv - rot), 0.0, 1.0);
        vec3 col = vec3(
            u_c1.r * uv.x + u_c2.r * (1.0 - uv.x),
            u_c2.g * uv.y + u_c3.g * (1.0 - uv.y),
            u_c3.b * b + u_c1.b * (1.0 - b)
        );
        gl_FragColor = vec4(col, 0.55);
    }
}
"""
            ctx = RenderContext(
                use_parent_projection=True,
                use_parent_modelview=True,
                use_parent_frag_modelview=True,
            )
            ctx.shader.fs = fs
            if not ctx.shader.success:
                return
            with ctx:
                Color(1, 1, 1, 1)
                self._shader_rect = Rectangle(pos=self.pos, size=self.size)
            overlay_idx = self.canvas.before.children.index(self._overlay_col)
            self.canvas.before.insert(overlay_idx, ctx)
            self._shader_ctx = ctx
            self._gpu_shader_active = True
            self._sync_shader_uniforms()
            self.mesh.vertices = []
        except Exception:
            self._shader_ctx = None
            self._gpu_shader_active = False

    def recycle_graphics_context(self) -> bool:
        """Rebuild the GPU shader after an EGL context loss (OI-063).

        Android can destroy and recreate the GL context while the app is
        backgrounded. A `RenderContext` compiled against the dead context then
        renders nothing, which is one of the ways the app came back black.
        Rebuilding is idempotent and cheap (one shader compile), so it is safe
        to call on every resume.
        """
        if os.environ.get("KIVY_HEADLESS") == "1":
            return False
        ctx = getattr(self, "_shader_ctx", None)
        if ctx is not None:
            try:
                if ctx in self.canvas.before.children:
                    self.canvas.before.remove(ctx)
            except Exception:
                pass
        self._shader_ctx = None
        self._shader_rect = None
        self._gpu_shader_active = False
        try:
            self._init_gpu_shader()
        except Exception:
            return False
        if self._gpu_shader_active:
            self._update_geom()
            self._sync_shader_uniforms()
        return bool(self._gpu_shader_active)

    def _sync_shader_uniforms(self):
        if not self._gpu_shader_active or self._shader_ctx is None:
            return
        mode = 2.0 if self.variation == "ripple" else (3.0 if self.variation == "aurora" else 1.0)
        self._shader_ctx["u_time"] = float(self._t)
        self._shader_ctx["u_pos"] = [float(self.x), float(self.y)]
        self._shader_ctx["u_size"] = [float(max(10, self.width)), float(max(10, self.height))]
        self._shader_ctx["u_c1"] = [float(x) for x in self.color_primary]
        self._shader_ctx["u_c2"] = [float(x) for x in self.color_secondary]
        self._shader_ctx["u_c3"] = [float(x) for x in self.color_tertiary]
        self._shader_ctx["u_mode"] = mode

    def _update_geom(self, *args):
        self._bg_rect.pos = self.pos
        self._bg_rect.size = self.size
        self._overlay_rect.pos = self.pos
        self._overlay_rect.size = self.size
        if self._shader_rect is not None:
            self._shader_rect.pos = self.pos
            self._shader_rect.size = self.size
        self._sync_shader_uniforms()

    def _update_colors(self, *args):
        self._sync_shader_uniforms()

    def _sync_tick_state(self):
        from kivymd.app import MDApp
        app = MDApp.get_running_app()
        is_player_current = False
        if app and hasattr(app, "root") and app.root and hasattr(app.root, "ids") and "screen_manager" in app.root.ids:
            is_player_current = (app.root.ids.screen_manager.current in ("player", "lyrics"))

        should_run = self.is_active and (self.variation != "off") and is_player_current
        if should_run and self._tick_event is None:
            self._tick_event = Clock.schedule_interval(self._tick_render, 1.0 / 30.0)
        elif not should_run and self._tick_event is not None:
            Clock.unschedule(self._tick_event)
            self._tick_event = None
            if not self.is_active or self.variation == "off":
                self.mesh.vertices = []

    def start_animation(self):
        if self._tick_event is None and self.is_active and self.variation != "off":
            self._tick_event = Clock.schedule_interval(self._tick_render, 1.0 / 30.0)

    def stop_animation(self):
        if self._tick_event is not None:
            Clock.unschedule(self._tick_event)
            self._tick_event = None

    def _on_variation_change(self, instance, variation):
        self._sync_shader_uniforms()
        self._sync_tick_state()

    def _on_active_change(self, instance, active):
        if not active or self.variation == "off":
            self.stop_animation()
            self.mesh.vertices = []
        else:
            self._sync_tick_state()
            self._tick_render(0.016)

    def _apply_extracted_colors(self, p, s, t):
        self.color_primary = p
        self.color_secondary = s
        self.color_tertiary = t

    def update_colors_from_theme(self, app=None):
        """Harmonizes backdrop colors with album art extraction or active theme palette."""
        if not app:
            from kivymd.app import MDApp
            app = MDApp.get_running_app()
        if not app:
            return

        from utils.theme_utils import get_active_palette, get_active_immersive_bg

        palette = get_active_palette()
        if palette and getattr(app, "extract_artwork_colors", True):
            imm = get_active_immersive_bg()
            self._bg_col.rgba = imm
            # Use ONE artwork-derived hue for every shader colour. The old
            # vibrant/muted/light_vibrant triple produced the muddy
            # green/yellow/pink overlay on Now Playing; a single dominant hue
            # keeps the backdrop a clean vertical gradient even if the user
            # re-enables the animation.
            base_rgb = (
                palette.get("dominant")
                or palette.get("dark_primary")
                or palette.get("light_primary")
                or [0.48, 0.30, 1.0]
            )
            self.color_primary = [base_rgb[0], base_rgb[1], base_rgb[2], 0.30 * self.intensity]
            self.color_secondary = [base_rgb[0], base_rgb[1], base_rgb[2], 0.22 * self.intensity]
            self.color_tertiary = [base_rgb[0], base_rgb[1], base_rgb[2], 0.14 * self.intensity]
            return

        bg = getattr(app.theme_cls, "backgroundColor", [0.08, 0.08, 0.12, 1.0])
        if bg and bg != [1, 1, 1, 1]:
            self._bg_col.rgba = bg

        # Fallback / Non-extraction mode: harmonize with active theme
        p = list(getattr(app.theme_cls, "primaryColor", [0.48, 0.30, 1.0, 1.0]))
        p = (p[:3] + [0.45 * self.intensity]) if p != [1, 1, 1, 1] else [0.48, 0.30, 1.0, 0.45 * self.intensity]
        s = list(getattr(app.theme_cls, "secondaryColor", [0.15, 0.60, 0.90, 1.0]))
        s = (s[:3] + [0.40 * self.intensity]) if s != [1, 1, 1, 1] else [0.15, 0.60, 0.90, 0.40 * self.intensity]
        t = list(getattr(app.theme_cls, "tertiaryColor", [0.90, 0.25, 0.55, 1.0]))
        t = (t[:3] + [0.35 * self.intensity]) if t != [1, 1, 1, 1] else [0.90, 0.25, 0.55, 0.35 * self.intensity]
        self.color_primary = p
        self.color_secondary = s
        self.color_tertiary = t

    def _tick_render(self, dt):
        """Run GPU fragment shader uniform updates when available, else fallback CPU mesh."""
        try:
            from kivymd.app import MDApp

            app = MDApp.get_running_app()
            if app is not None and getattr(app, "transition_in_progress", False):
                return  # DEC-031 step 5: never add GPU work during a transition
        except Exception:
            pass
        if not self.is_active or self.variation == "off":
            self.stop_animation()
            if self.mesh.vertices:
                self.mesh.vertices = []
            return
        if self._gpu_shader_active and self._shader_ctx is not None:
            from kivymd.app import MDApp

            app = MDApp.get_running_app()
            if app and hasattr(app, "root") and app.root and hasattr(app.root, "ids") and "screen_manager" in app.root.ids:
                if app.root.ids.screen_manager.current not in ("player", "lyrics"):
                    self.stop_animation()
                    return
            self._t += dt * self.speed
            self._sync_shader_uniforms()
            return
        self._tick(dt)

    def _tick(self, dt):
        if not self.is_active or self.variation == "off":
            self.stop_animation()
            if self.mesh.vertices:
                self.mesh.vertices = []
            return

        # Performance Preservation: Only calculate mesh vertices when player screen is current
        from kivymd.app import MDApp
        app = MDApp.get_running_app()
        if app and hasattr(app, "root") and app.root and hasattr(app.root, "ids") and "screen_manager" in app.root.ids:
            if app.root.ids.screen_manager.current not in ("player", "lyrics"):
                self.stop_animation()
                return
        self._t += dt * self.speed
        w, h = max(10, self.width), max(10, self.height)
        ox, oy = self.x, self.y
        t = self._t

        c1 = self.color_primary
        c2 = self.color_secondary
        c3 = self.color_tertiary

        cx, cy = ox + w * 0.5, oy + h * 0.55

        # Fill one preallocated buffer instead of allocating ~81 sub-lists per
        # tick. The formulas and their order are unchanged.
        vertices = self._vertex_buf
        for idx, (u, v) in enumerate(self._grid_uv):
            base_x = ox + u * w
            base_y = oy + v * h

            if self.variation == "ripple":
                # Gentle radial water ripple expanding outward
                dx = base_x - cx
                dy = base_y - cy
                dist = math.hypot(dx, dy)
                wave = math.sin(dist * 0.015 - t * 2.0)
                wave2 = math.cos((dx + dy) * 0.01 + t * 1.2)
                blend = (wave * 0.5 + 0.5) * 0.7 + (wave2 * 0.5 + 0.5) * 0.3

                r_col = c1[0] * blend + c2[0] * (1.0 - blend)
                g_col = c1[1] * blend + c2[1] * (1.0 - blend)
                b_col = c1[2] * blend + c3[2] * (1.0 - blend)
                a_col = min(0.65, (c1[3] + c2[3]) * 0.5 * (0.8 + 0.2 * wave))

                px = base_x + wave * 3.0
                py = base_y + wave2 * 3.0

            elif self.variation == "aurora":
                # Gentle vertical wave ribbons
                ribbon = math.sin(u * 3.5 + t * 0.8) + math.cos(v * 2.0 - t * 0.6)
                blend = (ribbon * 0.25 + 0.5)
                blend = max(0.0, min(1.0, blend))

                r_col = c1[0] * blend + c3[0] * (1.0 - blend)
                g_col = c2[1] * blend + c1[1] * (1.0 - blend)
                b_col = c3[2] * blend + c2[2] * (1.0 - blend)
                a_col = 0.45 + 0.15 * math.sin(t * 0.5 + u * 2.0)
                px = base_x + math.sin(v * 4.0 + t) * 4.0
                py = base_y

            else: # "gradient" (Smooth continuous flowing gradient)
                rot_x = 0.5 + 0.25 * math.sin(t * 0.6)
                rot_y = 0.5 + 0.25 * math.cos(t * 0.5)
                dist_to_center = math.hypot(u - rot_x, v - rot_y)
                blend = max(0.0, min(1.0, 1.0 - dist_to_center))

                r_col = c1[0] * u + c2[0] * (1.0 - u)
                g_col = c2[1] * v + c3[1] * (1.0 - v)
                b_col = c3[2] * blend + c1[2] * (1.0 - blend)
                a_col = 0.50
                px = base_x
                py = base_y

            j = idx * 6
            vertices[j] = px
            vertices[j + 1] = py
            vertices[j + 2] = r_col
            vertices[j + 3] = g_col
            vertices[j + 4] = b_col
            vertices[j + 5] = a_col

        # A new list object is required so Kivy's ListProperty sees the change
        # and re-uploads the mesh; that is one allocation per tick, not 81.
        self.mesh.vertices = vertices.copy()

Factory.register('AnimatedBackground', cls=AnimatedBackground)


class SleeveFanWidget(Widget):
    """SimpMusic-style fanned artwork preview: up to `slots` covers fanned out from the widget
    center, each tilted `tilt` degrees and spaced `spread_dp` further out, the newest artwork on
    top. With no artwork it draws dashed empty sleeves so a fresh library still shows the shapes
    waiting to be filled (ports SimpMusic's LibraryTilingBox SleeveFan to Kivy canvas drawing).
    Canvas-only drawing means the whole fan never intercepts touches.
    """
    artworks = ListProperty([])
    slots = NumericProperty(3)
    sleeve_dp = NumericProperty(62)
    spread_dp = NumericProperty(32)
    tilt = NumericProperty(11)
    round_covers = BooleanProperty(False)
    ring_color = ColorProperty(None, allownone=True)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._textures = []
        self._rebuild_retries = 0
        for prop in ("artworks", "ring_color", "round_covers"):
            self.bind(**{prop: self._schedule_rebuild})
        self.bind(pos=self._schedule_rebuild, size=self._schedule_rebuild)
        # OI-069: Rebuild synchronously if dimensions are already valid,
        # avoiding a frame of lag from Clock.schedule_once.
        if self.width > 0 and self.height > 0:
            self._rebuild()
        else:
            Clock.schedule_once(self._rebuild, 0)

    def _schedule_rebuild(self, *args):
        # OI-069: If we have valid dimensions, rebuild synchronously to avoid frame lag.
        # Only defer if widget hasn't been laid out yet.
        if self.width > 0 and self.height > 0:
            self._rebuild()
        else:
            Clock.unschedule(self._rebuild)
            Clock.schedule_once(self._rebuild, 0)

    _TEX_CACHE = {}

    def _load_textures(self):
        """Loads textures for existing artwork files only; newest first (DB rows come newest first)."""
        covers = []
        for path in (self.artworks or [])[:self.slots]:
            try:
                if not path:
                    continue
                tex = self._TEX_CACHE.get(path)
                if tex is None and os.path.exists(path):
                    tex = CoreImage(path).texture
                    if len(self._TEX_CACHE) < 128:
                        self._TEX_CACHE[path] = tex
                if tex is not None:
                    covers.append(tex)
            except Exception:
                pass
        return covers

    def _rebuild(self, *args):
        if self.width <= 0 or self.height <= 0:
            self._rebuild_retries += 1
            if self._rebuild_retries <= 20:
                Clock.schedule_once(lambda dt: self._rebuild(), 0.05)
            return
        self._rebuild_retries = 0
        self.canvas.clear()
        covers = self._load_textures()
        ring = self.ring_color or [0, 0, 0, 0]
        sleeve = dp(self.sleeve_dp)
        spread = dp(self.spread_dp)
        radius = [sleeve / 2.0] if self.round_covers else [dp(8)]
        if covers:
            count = min(len(covers), self.slots)
            ordered = list(reversed(covers[:count]))  # Oldest first, so the newest is drawn last and lands on top.
        else:
            count = self.slots
            ordered = [None] * count
        n = len(ordered)
        with self.canvas:
            for i in range(n):
                step = i - (n - 1) / 2.0
                cx = self.center_x + spread * step
                cy = self.center_y
                half = sleeve / 2.0
                PushMatrix()
                Rotate(angle=self.tilt * step, origin=(cx, cy))
                tex = ordered[i]
                if tex is not None:
                    # Ring border under the cover so stacked artwork reads as separated sleeves.
                    inset = dp(2)
                    Color(r=ring[0], g=ring[1], b=ring[2], a=ring[3])
                    RoundedRectangle(
                        pos=(cx - half - inset, cy - half - inset),
                        size=(sleeve + 2 * inset, sleeve + 2 * inset),
                        radius=[r + inset for r in radius],
                    )
                    Color(1, 1, 1, 1)
                    RoundedRectangle(texture=tex, pos=(cx - half, cy - half), size=(sleeve, sleeve), radius=radius)
                else:
                    Color(0.5, 0.5, 0.5, 0.06)
                    RoundedRectangle(pos=(cx - half, cy - half), size=(sleeve, sleeve), radius=radius)
                    Color(0.6, 0.6, 0.6, 0.35)
                    Line(
                        rounded_rectangle=(cx - half, cy - half, sleeve, sleeve, radius[0]),
                        width=dp(1.5),
                        dash_length=dp(4),
                        dash_offset=dp(3.5),
                    )
                PopMatrix()


class ShimmerLoading(StencilView):
    """Skeleton placeholder with a looping shimmer sweep.

    A small pre-baked gradient texture provides the soft highlight band, so the
    effect needs no shader/RenderContext at runtime and stays cheap on Android.
    The band sweeps left-to-right on a configurable loop and stops when the
    widget is detached or explicitly disabled via ``auto_start``.
    """

    base_color = ColorProperty([0.141, 0.141, 0.141, 1.0])
    highlight_color = ColorProperty([1, 1, 1, 0.12])
    radius = ListProperty([dp(6)])
    sweep_duration = NumericProperty(1.65)
    auto_start = BooleanProperty(True)
    _progress = NumericProperty(0)
    _shimmer_tex = ObjectProperty(None)
    _anim = None

    _SHIMMER_TEX_CACHE = {}

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # The demo is dark-only; use neutral light-theme surfaces when the app
        # is in Light mode so skeletons don't read as dark blocks on a light UI.
        from kivymd.app import MDApp

        app = MDApp.get_running_app()
        theme = getattr(app, "theme_cls", None)
        if (
            theme is not None
            and getattr(theme, "theme_style", "Light") == "Light"
            and "base_color" not in kwargs
        ):
            self.base_color = [0.87, 0.87, 0.89, 1.0]
            self.highlight_color = [1, 1, 1, 0.55]
        self._shimmer_tex = self._build_shimmer_texture()
        self.bind(
            base_color=self._on_colors,
            highlight_color=self._on_colors,
            opacity=self._sync_anim_state,
            disabled=self._sync_anim_state,
            size=self._sync_anim_state,
            auto_start=self._sync_anim_state,
        )
        Clock.schedule_once(lambda dt: self._sync_anim_state(), 0)

    def _build_shimmer_texture(self):
        """Load the pre-baked 64x1 shimmer band texture once, falling back to procedural build."""
        cached = self._SHIMMER_TEX_CACHE.get("band")
        if cached is not None:
            return cached

        band_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "shimmer_band.png")
        if os.path.isfile(band_path):
            try:
                tex = CoreImage(band_path).texture
                if tuple(tex.size) == (64, 1):
                    self._SHIMMER_TEX_CACHE["band"] = tex
                    return tex
            except Exception:
                pass

        from kivy.graphics.texture import Texture

        width = 64
        buf = bytearray()
        for i in range(width):
            t = i / (width - 1)
            alpha = (1.0 - abs(2.0 * t - 1.0)) ** 1.5
            buf.extend((255, 255, 255, int(alpha * 255)))
        tex = Texture.create(size=(width, 1), colorfmt="rgba")
        tex.blit_buffer(bytes(buf), colorfmt="rgba", bufferfmt="ubyte")
        self._SHIMMER_TEX_CACHE["band"] = tex
        return tex

    @classmethod
    def clear_texture_cache(cls) -> None:
        """Drop the cached shimmer band so the next build re-uploads it (OI-063).

        A texture created against a destroyed EGL context uploads to nothing;
        clearing the cache forces a fresh `Texture`/`CoreImage` on the new
        context after a background->foreground cycle.
        """
        cls._SHIMMER_TEX_CACHE.clear()

    def _on_colors(self, instance, value):
        pass

    def _should_animate(self) -> bool:
        if getattr(self, "_shimmer_paused_by_sync", False):
            return False
        if not self.auto_start:
            return False
        return _is_widget_effectively_visible(self)

    def _sync_anim_state(self, *args):
        if self._should_animate():
            if not self._anim:
                self._start_anim()
        else:
            self._stop_anim()

    def _start_anim(self):
        self._stop_anim()
        self._progress = 0
        self._anim = Animation(
            _progress=1, duration=max(0.1, self.sweep_duration), t="in_out_cubic"
        )
        self._anim.repeat = True
        self._anim.start(self)

    def _stop_anim(self):
        if self._anim:
            self._anim.stop(self)
            self._anim = None

    def on_parent(self, instance, parent):
        if parent is None:
            self._stop_anim()
        else:
            Clock.schedule_once(lambda dt: self._sync_anim_state(), 0)


Factory.register('ShimmerLoading', cls=ShimmerLoading)


def recycle_gl_assets(root=None) -> int:
    """Rebuild GL-context-bound widgets after an EGL context loss (OI-063).

    Android may destroy the EGL context while the app is backgrounded. Anything
    that compiled a shader (`AnimatedBackground`) or uploaded a texture
    (`ShimmerLoading`, the pre-baked header/player gradients) afterwards points
    at objects the dead context owned, and the app comes back black until it is
    force-closed. Rebuilding them is cheap and idempotent, so the resume path
    can simply call this every time.

    Returns the number of widgets recycled.
    """
    try:
        from kivy.core.window import Window
    except Exception:
        return 0
    node = root if root is not None else Window
    try:
        stack = list(node.children)
    except Exception:
        return 0
    shimmer_cleared = False
    recycled = 0
    seen_nodes = set()
    while stack and len(seen_nodes) < 4000:
        widget = stack.pop()
        wid = id(widget)
        if wid in seen_nodes:
            continue
        seen_nodes.add(wid)
        try:
            stack.extend(widget.children)
            if hasattr(widget, "screens") and isinstance(getattr(widget, "screens", None), (list, tuple)):
                stack.extend(widget.screens)
        except Exception:
            pass
        if isinstance(widget, AnimatedBackground):
            try:
                widget.recycle_graphics_context()
                recycled += 1
            except Exception:
                pass
        elif isinstance(widget, ShimmerLoading):
            try:
                if not shimmer_cleared:
                    ShimmerLoading.clear_texture_cache()
                    shimmer_cleared = True
                widget._shimmer_tex = widget._build_shimmer_texture()
                recycled += 1
            except Exception:
                pass
    return recycled


# Reusable skeleton primitives matching the shimmer demo (hero / thumbnail /
# avatar / text lines). Registered after ShimmerLoading so the dynamic classes
# can resolve their base at parse time.
Builder.load_string('''
<MelodifyShimmerLine@ShimmerLoading>:
    size_hint: None, None
    height: dp(10)
    radius: [dp(5)]

<MelodifyShimmerThumb@ShimmerLoading>:
    size_hint: None, None
    size: dp(56), dp(56)
    radius: [dp(8)]

<MelodifyShimmerAvatar@ShimmerLoading>:
    size_hint: None, None
    size: dp(34), dp(34)
    radius: [dp(17)]

<MelodifyShimmerTrackRow@MDBoxLayout>:
    orientation: "horizontal"
    adaptive_height: True
    padding: ["16dp", "6dp", "16dp", "6dp"]
    spacing: "12dp"
    MelodifyShimmerThumb:
    MDBoxLayout:
        orientation: "vertical"
        adaptive_height: True
        spacing: "6dp"
        pos_hint: {"center_y": .5}
        MelodifyShimmerLine:
            width: dp(180)
        MelodifyShimmerLine:
            width: dp(110)
            height: dp(8)

<MelodifyShimmerTrackList@MDBoxLayout>:
    orientation: "vertical"
    size_hint_y: None
    spacing: dp(8)
    MelodifyShimmerTrackRow:
    MelodifyShimmerTrackRow:
    MelodifyShimmerTrackRow:
    MelodifyShimmerTrackRow:

<MelodifyShimmerCard@MDBoxLayout>:
    orientation: "vertical"
    size_hint_x: None
    width: dp(140)
    adaptive_height: True
    spacing: dp(8)
    ShimmerLoading:
        size_hint: None, None
        size: dp(140), dp(80)
        radius: [dp(10)]
    MDBoxLayout:
        orientation: "horizontal"
        adaptive_height: True
        spacing: dp(8)
        MelodifyShimmerAvatar:
        MDBoxLayout:
            orientation: "vertical"
            adaptive_height: True
            spacing: dp(6)
            pos_hint: {"center_y": .5}
            MelodifyShimmerLine:
                width: dp(80)
            MelodifyShimmerLine:
                width: dp(52)
                height: dp(8)

<MelodifyShimmerQuickRow@MDBoxLayout>:
    orientation: "horizontal"
    size_hint_y: None
    height: dp(64)
    spacing: dp(12)
    MDBoxLayout:
        orientation: "horizontal"
        size_hint_x: 0.56
        spacing: dp(10)
        ShimmerLoading:
            size_hint: None, None
            size: dp(48), dp(48)
            pos_hint: {"center_y": .5}
            radius: [dp(8)]
        MDBoxLayout:
            orientation: "vertical"
            adaptive_height: True
            pos_hint: {"center_y": .5}
            spacing: dp(6)
            MelodifyShimmerLine:
                width: dp(104)
            MelodifyShimmerLine:
                width: dp(72)
                height: dp(8)
    MDBoxLayout:
        orientation: "horizontal"
        size_hint_x: 0.44
        spacing: dp(10)
        ShimmerLoading:
            size_hint: None, None
            size: dp(48), dp(48)
            pos_hint: {"center_y": .5}
            radius: [dp(8)]
        MDBoxLayout:
            orientation: "vertical"
            adaptive_height: True
            pos_hint: {"center_y": .5}
            spacing: dp(6)
            MelodifyShimmerLine:
                width: dp(76)
            MelodifyShimmerLine:
                width: dp(48)
                height: dp(8)

<MelodifyShimmerShelf@MDBoxLayout>:
    orientation: "horizontal"
    size_hint_y: None
    height: dp(148)
    padding: ["16dp", "0dp", "16dp", "0dp"]
    spacing: dp(12)
    MelodifyShimmerCard:
    MelodifyShimmerCard:
''')


