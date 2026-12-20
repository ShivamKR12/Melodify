"""Modular core coordinators for Melodify.

Breaks the monolithic MusicApp God-object cleanly into single-responsibility
components matching GEMINI.md Sections 3 and 25:
- AppState: Settings schema, defaults, preset tables, and DB state hydration
- ServiceContainer & MusicRepository: Model/service/controller/provider lifecycle
- AppBootstrap: Font resolution, Kivy theme/textures, cooperative splash warmup
- ApplicationLifecycle: Pause/resume/session-restore/smooth-exit/stop handling
- NavigationCoordinator: ScreenManager stack, transitions, hardware back & nav bar
- SettingsCoordinator, PlaybackUICoordinator, LyricsCoordinator,
  PlaylistOptionsCoordinator, CatalogCoordinator, SearchCoordinator

Exports are resolved lazily (PEP 562). Eager imports here used to pull the whole
KivyMD widget stack (and `models.database`, which constructs the DB worker) the
moment *any* `app_core` submodule was imported. `main.py` needs
`app_core.early_startup` before the first frame (OI-059), and that path must stay
free of heavy imports, so each name is imported on first access instead.
"""

from __future__ import annotations

import importlib
from typing import Any

_LAZY_EXPORTS = {
    "AppBootstrap": "app_core.bootstrap",
    "resolve_and_register_system_fonts": "app_core.bootstrap",
    "CatalogCoordinator": "app_core.catalog_coordinator",
    "ApplicationLifecycle": "app_core.lifecycle",
    "LyricsCoordinator": "app_core.lyrics_coordinator",
    "NavigationCoordinator": "app_core.navigation_coordinator",
    "PlaybackUICoordinator": "app_core.playback_ui_coordinator",
    "PlaylistOptionsCoordinator": "app_core.playlist_options_coordinator",
    "SearchCoordinator": "app_core.search_coordinator",
    "MusicRepository": "app_core.service_container",
    "ServiceContainer": "app_core.service_container",
    "SettingsCoordinator": "app_core.settings_coordinator",
    "AppState": "app_core.state",
}

__all__ = list(_LAZY_EXPORTS)


def __getattr__(name: str) -> Any:
    module_path = _LAZY_EXPORTS.get(name)
    if module_path is None:
        raise AttributeError(f"module 'app_core' has no attribute {name!r}")
    module = importlib.import_module(module_path)
    value = getattr(module, name)
    globals()[name] = value
    return value


def __dir__() -> list:
    return sorted(set(list(globals()) + __all__))
