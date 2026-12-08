# Mutmut Fine-Grained Matrix Sharding & Worker Stability Plan

- **Status:** Implemented (Pending Linux CI matrix run)
- **Why:**
  1. GitHub Actions `bf0048b` runs showed `controllers_models` (`48033661225`) and `services_audio` (`48033661428`) hitting the 45-minute timeout, `services_platform` (`48033661230`, 5,858 mutants) running 44m43s and failing, and `utils` (`48033661259`, 3,178 mutants) failing after 21m, while small shards (`views` 4m16s, `app_core` 9m17s) succeeded cleanly.
  2. Inside `mutmut`'s `forkserver` workers (`MUTANT_UNDER_TEST`), `test_app_coordinators.py::test_musicapp_coordinator_instances` still booted a full KivyMD `MDApp` / SDL2 / OpenGL singleton (unlike the 13 isolated `MusicApp()` scripts in `conftest.py`), `test_multi_source_providers.py` lacked `AudioEngine.cleanup_player()` teardown, and tight wall-clock timing thresholds (`75ms`, `15%`, `25ms`) contended across 4 parallel workers.
- **Decision / Scope (zero mutation reduction):**
  - Partition all **53 modules** across **19 small shards** (1–9 modules each, grouping heavy single files like `models/database.py`, `controllers/player_controller.py`, `services/audio_engine.py`, `utils/des.py`, and `utils/local_audio_utils.py` into dedicated runners) via `strategy: matrix:` in the 5 multi-shard `.github/workflows/mutation-*.yml` workflows (keeping `mutation-views.yml` as 1 fast shard).
  - Keep 100% module coverage enforced in `tools/run_mutmut_shard.py` (`validate_shards`) and `tests/test_mutmut_shards.py`.
  - Skip full `MusicApp()` singleton boot inside `MUTANT_UNDER_TEST` in `tests/test_app_coordinators.py`, add `AudioEngine.cleanup_player()` teardown in `tests/test_multi_source_providers.py`, and use contention-safe thresholds under `MUTANT_UNDER_TEST` in `tests/test_audio_dsp_pipeline.py` and `tests/test_db_worker_wal_fk_unicode.py`.
- **Risks & Rollback:** Up to 19 concurrent GitHub-hosted runners per push touching code paths; safely revertible or tunable per matrix entry.
- **Verification Criteria:** `python tools/run_mutmut_shard.py --validate-only`, `tests/test_mutmut_shards.py`, affected unit tests locally, and full `Melodify Automated Test CI` + 6 workflow matrix shards on GitHub Actions. Device testing: not performed (CI/mutmut partitioning only).
