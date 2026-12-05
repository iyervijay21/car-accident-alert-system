import numpy as np
import pytest

from accident.detector import CANCEL_S, GATE_G, THRESHOLD, alert_message, decide
from accident.imu import EVENTS, WINDOW, dataset, event_window, peak_g


def test_dataset_shapes_and_labels():
    x, y, events = dataset(200, seed=3)
    assert x.shape == (200, WINDOW, 6) and x.dtype == np.float32
    assert set(np.unique(y)) <= {0.0, 1.0}
    assert all((label == 1) == (e == "crash") for label, e in zip(y, events))
    assert 0.15 < y.mean() < 0.45


@pytest.mark.parametrize("event", EVENTS)
def test_every_event_generates(event):
    w = event_window(np.random.default_rng(0), event)
    assert w.shape == (WINDOW, 6) and np.isfinite(w).all()


def test_crashes_pass_the_gate_and_normal_driving_does_not():
    rng = np.random.default_rng(1)
    assert all(peak_g(event_window(rng, "crash")) >= GATE_G for _ in range(100))
    assert all(peak_g(event_window(rng, "normal")) < GATE_G for _ in range(100))


def test_gate_skips_the_model():
    calls = []
    d = decide(1.2, lambda: calls.append(1) or 0.99)
    assert not d.gated and not d.crash and calls == []


def test_threshold_decides_after_gate():
    assert decide(6.0, lambda: THRESHOLD + 0.01).crash
    assert not decide(6.0, lambda: THRESHOLD - 0.01).crash


def test_alert_message():
    assert "maps.google.com/?q=49.006890,8.403653" in alert_message(49.00689, 8.403653, 7.25)
    assert "location unavailable" in alert_message(None, None, 5.0)
    assert CANCEL_S == 10


def test_model_converts_to_int8_and_runs():
    tf = pytest.importorskip("tensorflow")
    from accident.convert import tflite_predict, to_int8_tflite
    from accident.model import build_model

    tf.keras.utils.set_random_seed(0)
    x, _, _ = dataset(40, seed=4)
    tflite = to_int8_tflite(build_model(units=8), x)
    probs = tflite_predict(tflite, x[:5])
    assert probs.shape == (5,) and ((probs >= 0) & (probs <= 1)).all()
    interpreter = tf.lite.Interpreter(model_content=tflite)
    ops = {d["op_name"] for d in interpreter._get_ops_details()}
    assert "UNIDIRECTIONAL_SEQUENCE_LSTM" not in ops, ops  # only basic ops, for TFLite Micro
