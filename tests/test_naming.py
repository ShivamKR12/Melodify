"""Verify the unified Melodify identity and pinned dependency contract."""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Under mutmut, tests are copied into <repo>/mutants/tests without buildozer.spec
# or the source tree; inspect the authoritative checkout instead.
if not os.path.isfile(os.path.join(ROOT, "buildozer.spec")):
    ROOT = os.path.dirname(ROOT)


def _read(rel):
    with open(os.path.join(ROOT, rel), "r", encoding="utf-8") as fh:
        return fh.read()


def test_buildozer_identity():
    import configparser

    spec = _read("buildozer.spec")
    assert "title = Melodify" in spec
    assert "package.name = melodify" in spec
    assert "package.domain = org.shivam.music" in spec
    assert re.search(r"^version = \d+\.\d+\.\d+$", spec, re.MULTILINE)
    assert "org.shivam.music.kivymusicapp" not in spec

    cfg = configparser.ConfigParser()
    cfg.read(os.path.join(ROOT, "buildozer.spec"), encoding="utf-8")
    source_dir = cfg.get("app", "source.dir")
    assert source_dir == ".", f"Expected root source.dir='.', got {source_dir!r}"
    assert os.path.isfile(os.path.join(ROOT, source_dir, "main.py"))

    for key in ("p4a.local_recipes", "android.add_src"):
        rel = cfg.get("app", key).strip()
        assert os.path.isdir(os.path.join(ROOT, rel)), f"Missing {key}: {rel}"

    res_entry = cfg.get("app", "android.add_resources").strip().split(":")[0]
    assert os.path.isdir(os.path.join(ROOT, res_entry)), f"Missing resource dir: {res_entry}"

    skip_update = cfg.get("app", "android.skip_update", fallback="False").strip().lower()
    assert skip_update in ("false", "0", "no"), (
        f"android.skip_update must be False so cold CI installs build-tools/aidl, got {skip_update!r}"
    )

    excludes = {d.strip() for d in cfg.get("app", "source.exclude_dirs").split(",") if d.strip()}
    for required_exclude in ("Review_Package", "tools", "tests", ".github", ".opencode"):
        assert required_exclude in excludes, f"Missing {required_exclude} from source.exclude_dirs"

    print("[PASS] Buildozer title, package id, root paths, exclusions, skip_update and version format")


def test_splash_and_source_naming():
    assert 'text: "Melodify"' in _read(os.path.join("views", "screens", "splash.kv"))
    sources = []
    for folder in ("app_core", "controllers", "models", "services", "utils", "views"):
        for root, _dirs, files in os.walk(os.path.join(ROOT, folder)):
            for name in files:
                if name.endswith((".py", ".kv")):
                    sources.append(os.path.join(root, name))
    for path in sources:
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
        assert "KivyMusicApp" not in text, path
        assert "Kivy Music" not in text, path
        assert "kivymusicapp" not in text, path
    print("[PASS] Splash and source use the Melodify name exclusively")


def test_lock_and_workflow_pins():
    lock = _read("requirements.lock.txt")
    for pin in ("kivy==2.3.1", "kivymd==2.0.0", "yt-dlp==2026.11.23",
                "ffpyplayer==4.5.4", "buildozer==1.5.0"):
        assert pin in lock, pin
    workflow = _read(os.path.join(".github", "workflows", "build.yml"))
    assert "buildozer==1.5.0" in workflow
    # DEC-024: tag-triggered release builds must never be cancelled mid-build;
    # only manual/branch builds are cancellable.
    assert "cancel-in-progress: ${{ !startsWith(github.ref, 'refs/tags/') }}" in workflow
    assert "Melodify-APK" in workflow or "Melodify" in workflow
    print("[PASS] Dependency lock and CI pins")


if __name__ == "__main__":
    test_buildozer_identity()
    test_splash_and_source_naming()
    test_lock_and_workflow_pins()
    print("ALL MELODIFY NAMING TESTS PASSED")
