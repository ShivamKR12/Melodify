"""Centralised `MDBottomSheet` lifecycle (OI-062).

KivyMD 2.0's `MDBottomSheet` is an `MDNavigationDrawer` subclass
(`kivymd/uix/bottomsheet/bottomsheet.py:610`) whose default `sheet_type` is
``"modal"``. `MDNavigationDrawer.on_touch_down()` returns ``True`` for *every*
touch while ``status != "closed"`` and performs no `collide_point()` check for
a modal drawer (`navigationdrawer.py:1423-1434`). A sheet left open across a
screen change therefore swallows the entire window's input and the app looks
frozen until it is force-closed.

Before this module, four of the six sheet sites added the widget straight to
`Window` without registering it on the app, so
`NavigationCoordinator._close_open_overlays()` (which only knows
``app.bottom_sheet`` / ``queue_sheet`` / ``lyrics_sheet``) could not dismiss
them. Every sheet must now go through `present_sheet()`, which (a) registers it
on the app, (b) removes it from `Window` once it finishes closing, and (c) is
findable by Back.
"""

from __future__ import annotations

from typing import Any

from kivy.clock import Clock
from kivy.core.window import Window

from services.logger import app_logger

# Grace period after `on_close` so the drawer's own close animation can settle
# before the widget is yanked out of the Window.
DISPOSE_DELAY = 0.2
# Backup sweep: a sheet whose animation was interrupted can stay at
# `open_progress == 0` while `status` is stuck on a "closing_*" value, which
# KivyMD never resolves to "closed" (and therefore never emits `on_close`).
FORCE_DISPOSE_DELAY = 1.0

OPENING_STATES = (
    "opening_with_swipe",
    "opening_with_animation",
    "opened",
    "closing_with_swipe",
    "closing_with_animation",
)
CLOSED_STATES = ("closed",)

TRACKED_ATTRS = ("bottom_sheet", "queue_sheet", "lyrics_sheet")


def _sheet_classes():
    """Lazily resolve the sheet/MDO class tuple (keeps import cost out of startup)."""
    from kivymd.uix.bottomsheet import MDBottomSheet

    return (MDBottomSheet,)


def is_sheet_open(sheet: Any) -> bool:
    """True while a sheet is open *or* animating closed.

    Closing states count as open on purpose: a Back press during the close
    animation must finish that close instead of navigating underneath it.
    """
    if sheet is None:
        return False
    if getattr(sheet, "state", None) == "open":
        return True
    return getattr(sheet, "status", None) in OPENING_STATES


def is_sheet_closed(sheet: Any) -> bool:
    """True only once the drawer has fully settled closed.

    `state` is not enough on its own: KivyMD leaves `state == "close"` while the
    *opening* animation runs, so a freshly opened sheet would look closed. Trust
    `status` first and fall back to `state`.
    """
    if sheet is None:
        return False
    status = getattr(sheet, "status", None)
    if status in CLOSED_STATES:
        return True
    if status in OPENING_STATES:
        return False
    return getattr(sheet, "state", None) == "close"


def _clear_ref(app: Any, sheet: Any, attr: str) -> None:
    if app is not None and attr and getattr(app, attr, None) is sheet:
        try:
            setattr(app, attr, None)
        except Exception:
            pass


def _bind_dispose(app: Any, sheet: Any, attr: str) -> None:
    """Bind a one-shot dispose + a guarded force-dispose backup to `on_close`."""
    if getattr(sheet, "_melodify_dispose_bound", False):
        return
    try:
        sheet._melodify_dispose_bound = True
    except Exception:
        return

    def _on_close(*_args):
        Clock.schedule_once(lambda _dt: dispose_sheet(app, sheet, attr), DISPOSE_DELAY)
        Clock.schedule_once(lambda _dt: _force_dispose(app, sheet, attr), FORCE_DISPOSE_DELAY)

    try:
        sheet.bind(on_close=_on_close)
    except Exception as exc:  # pragma: no cover - defensive for non-sheet stubs
        app_logger.debug(f"sheet on_close bind skipped: {exc}")


def _is_kept_cached(sheet: Any) -> bool:
    """True for the prewarmed Up Next drawer while it is closed.

    `sweep_sheets` already exempts `_melodify_cached` sheets, but the normal
    close path (`on_close` -> `dispose_sheet` / `_force_dispose`) did not: the
    queue drawer was removed a second after closing, and because
    `app._queue_render_key` still matched, the next open skipped row building and
    showed an empty drawer. Keeping a *closed* cached sheet is harmless - a
    closed modal drawer does not consume touches.
    """
    return bool(getattr(sheet, "_melodify_cached", False)) and is_sheet_closed(sheet)


def _force_dispose(app: Any, sheet: Any, attr: str) -> None:
    """Remove a sheet that finished closing but never emitted `on_close`."""
    if _is_kept_cached(sheet):
        return
    try:
        progress = float(getattr(sheet, "open_progress", 1.0) or 0.0)
    except Exception:
        progress = 1.0
    if is_sheet_closed(sheet) or progress <= 0.01:
        dispose_sheet(app, sheet, attr, force=True)


def present_sheet(app: Any, sheet: Any, attr: str = "bottom_sheet") -> Any:
    """Add, size, open and register `sheet`, replacing any previous one.

    Replacing instead of stacking is deliberate: two modal drawers on the
    `Window` at once is exactly the state that used to deadlock the UI.
    """
    if sheet is None:
        return None
    window = Window
    previous = getattr(app, attr, None) if app is not None else None
    if previous is not None and previous is not sheet:
        try:
            previous.set_state("close")
        except Exception:
            pass
        dispose_sheet(app, previous, attr, force=True)
    try:
        if sheet not in window.children:
            window.add_widget(sheet)
    except Exception as exc:
        app_logger.warning(f"present_sheet add_widget failed: {exc}")
        return None
    try:
        sheet.width = window.width
        sheet.x = 0
    except Exception:
        pass
    _bind_dispose(app, sheet, attr)
    if app is not None and attr:
        try:
            setattr(app, attr, sheet)
        except Exception:
            pass
    try:
        sheet.set_state("open")
    except Exception as exc:
        app_logger.debug(f"present_sheet open failed: {exc}")
    return sheet


def dispose_sheet(app: Any, sheet: Any, attr: str = "bottom_sheet", force: bool = False) -> bool:
    """Remove `sheet` from the Window once closed. Safe to call repeatedly."""
    if sheet is None:
        return False
    window = Window
    try:
        if sheet not in window.children:
            _clear_ref(app, sheet, attr)
            return False
    except Exception:
        return False
    if not force and not is_sheet_closed(sheet):
        return False
    # The cached Up Next drawer stays in the tree while closed so its built rows
    # survive; only an explicit `force=True` (replacement/orphan cleanup) removes it.
    if not force and _is_kept_cached(sheet):
        return False
    try:
        window.remove_widget(sheet)
    except Exception as exc:
        app_logger.debug(f"dispose_sheet remove_widget failed: {exc}")
        return False
    _clear_ref(app, sheet, attr)
    return True


def close_sheet(app: Any, sheet: Any, attr: str = "bottom_sheet") -> bool:
    """Request an idempotent close. Returns True if a close was requested.

    The guard lives here rather than in each caller: Back-dismissing a sheet and
    then tapping its X before the deferred dispose used to restart the close
    animation (the double-`set_state("close")` this module exists to prevent).
    """
    if sheet is None:
        return False
    if getattr(sheet, "_melodify_closing", False):
        return False
    try:
        sheet._melodify_closing = True
    except Exception:
        pass
    try:
        sheet.set_state("close")
    except Exception as exc:
        app_logger.debug(f"close_sheet failed: {exc}")
        return False
    Clock.schedule_once(lambda _dt: _force_dispose(app, sheet, attr), FORCE_DISPOSE_DELAY)
    return True


def find_untracked_open_sheet(app: Any) -> Any:
    """Return an *open* sheet on the Window that `app` has no reference to.

    This is the OI-062 freeze condition: a modal drawer that was added straight
    to the Window keeps swallowing every touch, yet `_close_open_overlays()`
    only knows the attributes it holds. Anything found here is a sheet that
    escaped `present_sheet()`.
    """
    try:
        classes = _sheet_classes()
    except Exception:
        return None
    tracked = [getattr(app, attr, None) for attr in TRACKED_ATTRS] if app is not None else []
    try:
        children = list(Window.children)
    except Exception:
        return None
    for child in children:
        if not isinstance(child, classes):
            continue
        if any(child is ref for ref in tracked if ref is not None):
            continue
        if is_sheet_closed(child):
            continue
        return child
    return None


def sweep_sheets(app: Any) -> int:
    """Remove any sheet left on the Window in a closed/closing state.

    Only closed sheets are touched: an open one is the user's current context.
    Sheets marked ``_melodify_cached`` (the prewarmed Up Next drawer, which is
    deliberately kept in the tree while closed so its rows stay built) are
    left alone.
    """
    window = Window
    removed = 0
    try:
        children = list(window.children)
    except Exception:
        return 0
    try:
        classes = _sheet_classes()
    except Exception:
        return 0
    for child in children:
        if not isinstance(child, classes):
            continue
        if getattr(child, "_melodify_cached", False) and is_sheet_closed(child):
            continue
        try:
            progress = float(getattr(child, "open_progress", 1.0) or 0.0)
        except Exception:
            progress = 1.0
        if not (is_sheet_closed(child) or progress <= 0.01):
            continue
        for attr in TRACKED_ATTRS:
            _clear_ref(app, child, attr)
        try:
            window.remove_widget(child)
            removed += 1
        except Exception:
            pass
    return removed
