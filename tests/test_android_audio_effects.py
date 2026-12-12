"""
Spec 002 / OI-034 — Mocked-JNI verification for AndroidAudioEffectBridge.

Tier 1 (Unit) & Tier 2 (Mocked JNI integration):
- attach() binding to SoundAndroidPlayer._mediaplayer and session id
- attach() re-binding releases the previous native effect
- 10-band ISO gains -> Android hardware bands (milliHertz -> Hz, millibel clamp)
- PresetReverb creation, preset selection and enable/disable toggling
- release() disposal on cleanup, including effects that raise on release()
- failure containment: rejected effects, broken band queries, absent jnius

Physical Android attach and the audible response (spec 002 FR-002/SC-002) still
require the batched device pass; this suite only proves the Python/JNI contract.
"""

import os
import sys
import types
import unittest

os.environ["KIVY_HEADLESS"] = "1"
os.environ["KIVY_LOG_MODE"] = "PYTHON"

APP_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, APP_DIR)
os.chdir(APP_DIR)

import services.android_audio_fx as fx_module  # noqa: E402
from services.android_audio_fx import AndroidAudioEffectBridge  # noqa: E402

# Typical 5-band device layout. Android reports center frequencies in milliHertz.
_HW_CENTER_FREQS_MHZ = (60000, 230000, 910000, 3600000, 14000000)
_HW_LEVEL_RANGE_MB = (-1500, 1500)
_SESSION_ID = 417


class _FakeMediaPlayer:
    def __init__(self, session_id: int = _SESSION_ID):
        self._session_id = session_id

    def getAudioSessionId(self) -> int:
        return self._session_id


class _FakeSound:
    """Stands in for kivy.core.audio.SoundAndroidPlayer."""

    def __init__(self, session_id: int = _SESSION_ID):
        self._mediaplayer = _FakeMediaPlayer(session_id)


class _FakeEqualizer:
    instances = []
    center_freqs_mhz = _HW_CENTER_FREQS_MHZ
    level_range_mb = _HW_LEVEL_RANGE_MB
    fail_on_enable = False

    def __init__(self, priority, session_id):
        self.priority = priority
        self.session_id = session_id
        self.enabled = None
        self.released = False
        self.release_raises = False
        self.fail_get_number_of_bands = False
        self.band_levels = []
        type(self).instances.append(self)

    @classmethod
    def reset(cls):
        cls.instances = []
        cls.center_freqs_mhz = _HW_CENTER_FREQS_MHZ
        cls.level_range_mb = _HW_LEVEL_RANGE_MB
        cls.fail_on_enable = False

    def setEnabled(self, enabled):
        if type(self).fail_on_enable:
            raise RuntimeError("platform rejected the effect")
        self.enabled = bool(enabled)

    def getNumberOfBands(self):
        if self.fail_get_number_of_bands:
            raise RuntimeError("band query failed")
        return len(type(self).center_freqs_mhz)

    def getBandLevelRange(self):
        return type(self).level_range_mb

    def getCenterFreq(self, band):
        return type(self).center_freqs_mhz[band]

    def setBandLevel(self, band, level_mb):
        self.band_levels.append((band, level_mb))

    def release(self):
        if self.release_raises:
            raise RuntimeError("native release failed")
        self.released = True


class _FakePresetReverb:
    PRESET_SMALLROOM = 1
    instances = []
    fail_on_preset = False

    def __init__(self, priority, session_id):
        self.priority = priority
        self.session_id = session_id
        self.preset = None
        self.enabled = None
        self.released = False
        type(self).instances.append(self)

    @classmethod
    def reset(cls):
        cls.instances = []
        cls.fail_on_preset = False

    def setPreset(self, preset):
        if type(self).fail_on_preset:
            raise RuntimeError("preset rejected")
        self.preset = preset

    def setEnabled(self, enabled):
        self.enabled = bool(enabled)

    def release(self):
        self.released = True


class AndroidAudioEffectBridgeTests(unittest.TestCase):
    def setUp(self):
        self._orig_platform = fx_module.platform
        self._orig_jnius = sys.modules.get("jnius")
        _FakeEqualizer.reset()
        _FakePresetReverb.reset()
        self.bridge = AndroidAudioEffectBridge()

    def tearDown(self):
        _FakeEqualizer.reset()
        _FakePresetReverb.reset()
        fx_module.platform = self._orig_platform
        if self._orig_jnius is None:
            sys.modules.pop("jnius", None)
        else:
            sys.modules["jnius"] = self._orig_jnius

    def _use_android(self):
        fx_module.platform = "android"
        fake_jnius = types.ModuleType("jnius")

        def autoclass(name):
            if name == "android.media.audiofx.Equalizer":
                return _FakeEqualizer
            if name == "android.media.audiofx.PresetReverb":
                return _FakePresetReverb
            raise AssertionError(f"unexpected autoclass({name!r})")

        fake_jnius.autoclass = autoclass
        sys.modules["jnius"] = fake_jnius

    def _attach(self, session_id: int = _SESSION_ID):
        self._use_android()
        return self.bridge.attach(_FakeSound(session_id))

    # -- attach -----------------------------------------------------------

    def test_attach_is_a_noop_off_android(self):
        self.assertFalse(AndroidAudioEffectBridge().attach(_FakeSound()))
        self.assertIsNone(self.bridge._eq)

    def test_attach_without_player_or_mediaplayer_returns_false(self):
        self._use_android()
        no_mediaplayer = _FakeSound()
        no_mediaplayer._mediaplayer = None
        self.assertFalse(self.bridge.attach(None))
        self.assertFalse(self.bridge.attach(object()))
        self.assertFalse(self.bridge.attach(no_mediaplayer))
        self.assertEqual(_FakeEqualizer.instances, [])

    def test_attach_binds_equalizer_to_the_player_session(self):
        self.assertTrue(self._attach())
        self.assertEqual(len(_FakeEqualizer.instances), 1)
        eq = _FakeEqualizer.instances[0]
        self.assertEqual(eq.priority, 0)
        self.assertEqual(eq.session_id, _SESSION_ID)
        self.assertTrue(eq.enabled)
        self.assertIs(self.bridge._eq, eq)
        self.assertEqual(self.bridge._session_id, _SESSION_ID)

    def test_reattach_releases_the_previous_equalizer(self):
        self.assertTrue(self._attach())
        first = _FakeEqualizer.instances[0]
        self.assertTrue(self.bridge.attach(_FakeSound(99)))
        self.assertTrue(first.released)
        self.assertEqual(len(_FakeEqualizer.instances), 2)
        self.assertEqual(self.bridge._session_id, 99)

    def test_rejected_effect_is_released_and_state_stays_clean(self):
        self._use_android()
        _FakeEqualizer.fail_on_enable = True
        self.assertFalse(self.bridge.attach(_FakeSound()))
        self.assertEqual(len(_FakeEqualizer.instances), 1)
        self.assertTrue(
            _FakeEqualizer.instances[0].released,
            "a constructed native effect must be released when setEnabled fails",
        )
        self.assertIsNone(self.bridge._eq)
        self.assertIsNone(self.bridge._session_id)

    def test_missing_jnius_degrades_to_false(self):
        fx_module.platform = "android"
        sys.modules["jnius"] = None  # `from jnius import autoclass` -> ImportError
        self.assertFalse(self.bridge.attach(_FakeSound()))
        self.assertIsNone(self.bridge._eq)

    # -- apply ------------------------------------------------------------

    def test_apply_requires_an_attached_effect(self):
        self.assertFalse(self.bridge.apply([0.0] * 10))
        fx_module.platform = "android"
        self.assertFalse(self.bridge.apply([0.0] * 10))

    def test_apply_maps_iso_gains_onto_hardware_bands(self):
        self.assertTrue(self._attach())
        gains = [float(i) for i in range(1, 11)]
        self.assertTrue(self.bridge.apply(gains))
        eq = _FakeEqualizer.instances[0]
        # 60/230/910/3600/14000 Hz snap to ISO 64/250/1000/4000/16000 Hz.
        self.assertEqual(eq.band_levels, [(0, 200), (1, 400), (2, 600), (3, 800), (4, 1000)])

    def test_apply_clamps_to_the_device_millibel_range(self):
        self.assertTrue(self._attach())
        self.assertTrue(self.bridge.apply([-20.0] * 10))
        eq = _FakeEqualizer.instances[0]
        self.assertEqual([level for _, level in eq.band_levels], [-1500] * 5)

        eq.band_levels.clear()
        self.assertTrue(self.bridge.apply([20.0] * 10))
        self.assertEqual([level for _, level in eq.band_levels], [1500] * 5)

    def test_apply_tolerates_a_short_band_list(self):
        self.assertTrue(self._attach())
        self.assertTrue(self.bridge.apply([3.0]))
        eq = _FakeEqualizer.instances[0]
        self.assertEqual([level for _, level in eq.band_levels], [0] * 5)

    def test_apply_failure_is_contained_and_retryable(self):
        self.assertTrue(self._attach())
        eq = _FakeEqualizer.instances[0]
        eq.fail_get_number_of_bands = True
        self.assertFalse(self.bridge.apply([0.0] * 10))
        self.assertIs(self.bridge._eq, eq)
        eq.fail_get_number_of_bands = False
        self.assertTrue(self.bridge.apply([0.0] * 10))
        self.assertEqual(len(eq.band_levels), 5)

    # -- reverb -----------------------------------------------------------

    def test_reverb_preset_is_created_once_and_toggled(self):
        self.assertTrue(self._attach())
        self.assertTrue(self.bridge.apply([0.0] * 10, reverb=True))
        self.assertEqual(len(_FakePresetReverb.instances), 1)
        reverb = _FakePresetReverb.instances[0]
        self.assertEqual(reverb.priority, 0)
        self.assertEqual(reverb.session_id, _SESSION_ID)
        self.assertEqual(reverb.preset, _FakePresetReverb.PRESET_SMALLROOM)
        self.assertTrue(reverb.enabled)
        self.assertIs(self.bridge._reverb, reverb)

        self.assertTrue(self.bridge.apply([0.0] * 10, reverb=True))
        self.assertEqual(len(_FakePresetReverb.instances), 1)
        self.assertTrue(reverb.enabled)

        self.assertTrue(self.bridge.apply([0.0] * 10, reverb=False))
        self.assertFalse(reverb.enabled)

    def test_reverb_is_not_created_when_disabled(self):
        self.assertTrue(self._attach())
        self.assertTrue(self.bridge.apply([0.0] * 10, reverb=False))
        self.assertEqual(_FakePresetReverb.instances, [])
        self.assertIsNone(self.bridge._reverb)

    def test_rejected_preset_degrades_without_failing_apply(self):
        self.assertTrue(self._attach())
        _FakePresetReverb.fail_on_preset = True
        self.assertTrue(self.bridge.apply([0.0] * 10, reverb=True))
        self.assertIsNone(self.bridge._reverb)
        self.assertTrue(_FakePresetReverb.instances[0].released)

    # -- release ----------------------------------------------------------

    def test_release_disposes_both_effects_and_clears_session(self):
        self.assertTrue(self._attach())
        self.assertTrue(self.bridge.apply([0.0] * 10, reverb=True))
        eq = _FakeEqualizer.instances[0]
        reverb = _FakePresetReverb.instances[0]
        self.bridge.release()
        self.assertTrue(eq.released)
        self.assertTrue(reverb.released)
        self.assertIsNone(self.bridge._eq)
        self.assertIsNone(self.bridge._reverb)
        self.assertIsNone(self.bridge._session_id)
        self.bridge.release()  # idempotent

    def test_release_clears_state_even_if_native_release_raises(self):
        self.assertTrue(self._attach())
        eq = _FakeEqualizer.instances[0]
        eq.release_raises = True
        self.bridge.release()
        self.assertIsNone(self.bridge._eq)
        self.assertIsNone(self.bridge._session_id)


if __name__ == "__main__":
    unittest.main(verbosity=2)
