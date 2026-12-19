"""
Tests for SafeSense's REAL fusion engine.

Written against the actual API in backend/app/services/fusion_engine.py:
    class MultimodalFusionEngine
        process(video_result: dict, audio_result: dict) -> dict
            returns combined_score, video_score, audio_score,
                    severity, is_alert, detected_classes, fusion_mode
        set_weights(video_weight, audio_weight, threshold)

Real contract being tested (from app/config.py + fusion_engine.py):
    combined = 0.6 * smooth_video + 0.4 * audio   (audio is NOT smoothed)
    video smoothing = EMA over a 1.5s time window
    boost: if smooth_video > 0.85 or audio > 0.85:
               combined = max(combined, 0.90 * max(smooth_video, audio))
    severity: NORMAL < 0.45 <= WARNING < 0.70 <= HIGH < 0.80 <= CRITICAL
    ALERT fires at combined >= 0.70  (HIGH), NOT at 0.80.
    The 5-second alert rate limit lives in stream.py, not in this engine,
    so it is deliberately not tested here.

How to run (Windows PowerShell, from the SafeSense_Final folder):
    cd backend
    ..\\venv\\Scripts\\python.exe -m pip install pytest
    $env:PYTHONPATH = "."
    ..\\venv\\Scripts\\python.exe -m pytest tests\\test_fusion_engine.py -v

(Put this file in backend\\tests\\ first. No camera, mic, models or
server needed -- these tests only exercise the fusion maths.)
"""

import pytest

from app.services.fusion_engine import MultimodalFusionEngine


def run(v, a, engine=None):
    """One process() call on a fresh engine unless one is passed in."""
    e = engine or MultimodalFusionEngine()
    return e.process({"score": v}, {"score": a})


# ---------------------------------------------------------------- severity

@pytest.mark.parametrize(
    "score,expected_severity,expected_alert",
    [
        (0.00, "NORMAL", False),
        (0.44, "NORMAL", False),
        (0.45, "WARNING", False),   # warning threshold is inclusive
        (0.69, "WARNING", False),
        (0.70, "HIGH", True),       # <-- alert fires HERE, at 0.70
        (0.75, "HIGH", True),       # HIGH band: must alert (threshold is 0.70, not 0.80)
        (0.79, "HIGH", True),
        (0.80, "CRITICAL", True),   # critical threshold is inclusive
        (1.00, "CRITICAL", True),
    ],
)
def test_severity_and_alert_boundaries(score, expected_severity, expected_alert):
    # v == a == score, so combined == score (no boost below/at 0.85 except
    # 1.00, where the boost gives max(1.0, 0.9) = 1.0 anyway).
    r = run(score, score)
    assert r["combined_score"] == pytest.approx(score, abs=0.001)
    assert r["severity"] == expected_severity
    assert r["is_alert"] is expected_alert


def test_alert_threshold_is_070_not_080():
    """Regression test: HIGH severity must alert (threshold 0.70, not 0.80)."""
    r = run(0.72, 0.72)
    assert r["severity"] == "HIGH"
    assert r["is_alert"] is True


# ------------------------------------------------------------------- maths

def test_weighted_fusion_formula():
    # 0.6*0.5 + 0.4*0.25 = 0.30 + 0.10 = 0.40, no boost (both <= 0.85)
    r = run(0.5, 0.25)
    assert r["combined_score"] == pytest.approx(0.40, abs=0.001)
    assert r["video_score"] == pytest.approx(0.5, abs=0.001)
    assert r["audio_score"] == pytest.approx(0.25, abs=0.001)
    assert r["severity"] == "NORMAL"
    assert r["is_alert"] is False


def test_video_only_and_audio_only():
    assert run(0.5, 0.0)["combined_score"] == pytest.approx(0.30, abs=0.001)
    assert run(0.0, 0.5)["combined_score"] == pytest.approx(0.20, abs=0.001)


# ------------------------------------------------------------------- boost

def test_boost_from_video_alone():
    # raw = 0.6*0.90 = 0.54, but boost lifts it to 0.90*0.90 = 0.81
    r = run(0.90, 0.0)
    assert r["combined_score"] == pytest.approx(0.81, abs=0.001)
    assert r["severity"] == "CRITICAL"
    assert r["is_alert"] is True


def test_boost_from_audio_alone():
    # raw = 0.4*1.0 = 0.40, boost lifts it to 0.90*1.0 = 0.90
    # (a lone scream can alert even with a calm picture -- by design)
    r = run(0.0, 1.0)
    assert r["combined_score"] == pytest.approx(0.90, abs=0.001)
    assert r["severity"] == "CRITICAL"
    assert r["is_alert"] is True


def test_boost_trigger_is_strictly_above_085():
    # exactly 0.85 does NOT trigger the boost: combined stays 0.6*0.85 = 0.51
    r = run(0.85, 0.0)
    assert r["combined_score"] == pytest.approx(0.51, abs=0.001)
    assert r["severity"] == "WARNING"
    assert r["is_alert"] is False


def test_boost_never_lowers_the_score():
    # raw = 0.6*1.0 + 0.4*0.5 = 0.80; boost candidate = 0.90 -> 0.90 wins.
    # And when raw is already higher, raw is kept:
    r = run(1.0, 1.0)
    assert r["combined_score"] == pytest.approx(1.0, abs=0.001)


# --------------------------------------------------------------- smoothing

def test_video_is_ema_smoothed_audio_is_not():
    e = MultimodalFusionEngine()
    run(0.0, 1.0, e)                 # audio spike...
    r = run(0.0, 0.0, e)             # ...gone next call: audio is raw
    assert r["audio_score"] == 0.0
    assert r["combined_score"] == 0.0

    e2 = MultimodalFusionEngine()
    run(0.0, 0.0, e2)
    r2 = run(1.0, 0.0, e2)
    # EMA weights for [0.0, 1.0] are exp(-1), exp(0) normalised
    # -> smooth video = 0.731, combined = 0.6*0.731 = 0.439 (no boost)
    assert r2["video_score"] == pytest.approx(0.731, abs=0.002)
    assert r2["combined_score"] == pytest.approx(0.439, abs=0.002)
    assert r2["severity"] == "NORMAL"


def test_steady_video_converges_to_input():
    e = MultimodalFusionEngine()
    r = None
    for _ in range(10):
        r = run(0.8, 0.8, e)
    assert r["video_score"] == pytest.approx(0.8, abs=0.001)
    assert r["combined_score"] == pytest.approx(0.8, abs=0.001)
    assert r["severity"] == "CRITICAL"


# ------------------------------------------------------------ set_weights

def test_set_weights_from_settings_page():
    e = MultimodalFusionEngine()
    e.set_weights(0.5, 0.5, 0.60)    # equal weights, lower alert threshold
    r = run(0.6, 0.6, e)
    assert r["combined_score"] == pytest.approx(0.6, abs=0.001)
    assert r["severity"] == "HIGH"   # HIGH follows the custom threshold
    assert r["is_alert"] is True


# -------------------------------------------------------------- robustness

def test_missing_score_keys_default_to_zero():
    e = MultimodalFusionEngine()
    r = e.process({}, {})
    assert r["combined_score"] == 0.0
    assert r["severity"] == "NORMAL"
    assert r["is_alert"] is False


def test_detected_classes_are_merged_and_deduplicated():
    e = MultimodalFusionEngine()
    r = e.process(
        {"score": 0.9, "detected_classes": ["person", "fight"]},
        {"score": 0.9, "detected_classes": ["scream", "fight"]},
    )
    assert sorted(r["detected_classes"]) == ["fight", "person", "scream"]


def test_combined_score_is_clipped_to_one():
    r = run(2.0, 2.0)               # nonsense input must not exceed 1.0
    assert r["combined_score"] == 1.0
    assert r["severity"] == "CRITICAL"
