"""Train, evaluate, quantize and export the crash model.

    python -m accident.train            # from the training/ folder
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from .convert import tflite_predict, to_int8_tflite, write_c_array
from .imu import dataset
from .model import build_model, build_training_model

ROOT = Path(__file__).resolve().parents[2]


def metrics(y_true: np.ndarray, prob: np.ndarray, threshold: float = 0.5) -> dict[str, float]:
    pred = prob >= threshold
    tp = int((pred & (y_true == 1)).sum())
    fp = int((pred & (y_true == 0)).sum())
    fn = int((~pred & (y_true == 1)).sum())
    tn = int((~pred & (y_true == 0)).sum())
    return {"accuracy": (tp + tn) / len(y_true), "precision": tp / max(1, tp + fp),
            "recall": tp / max(1, tp + fn), "false_alarms": fp, "missed_crashes": fn}


def main() -> None:
    import tensorflow as tf

    parser = argparse.ArgumentParser()
    parser.add_argument("--train", type=int, default=6000)
    parser.add_argument("--test", type=int, default=1500)
    parser.add_argument("--epochs", type=int, default=15)
    args = parser.parse_args()

    tf.keras.utils.set_random_seed(0)
    x_train, y_train, _ = dataset(args.train, seed=1)
    x_test, y_test, events = dataset(args.test, seed=2)

    trainer = build_training_model()
    trainer.compile(optimizer=tf.keras.optimizers.Adam(1e-3), loss="binary_crossentropy", metrics=["accuracy"])
    trainer.fit(x_train, y_train, validation_split=0.1, epochs=args.epochs, batch_size=64, verbose=2)

    model = build_model()  # batch size 1, as on the device
    model.set_weights(trainer.get_weights())
    float_prob = trainer.predict(x_test, verbose=0)[:, 0]

    tflite = to_int8_tflite(model, x_train)
    int8_prob = tflite_predict(tflite, x_test)

    out = ROOT / "training" / "artifacts"
    out.mkdir(exist_ok=True)
    (out / "crash_model_int8.tflite").write_bytes(tflite)
    write_c_array(tflite, ROOT / "firmware" / "src" / "model_data.cc", ROOT / "firmware" / "include" / "model_data.h")

    per_event = {e: float(np.mean((int8_prob[[i for i, ev in enumerate(events) if ev == e]] >= 0.8)))
                 for e in sorted(set(events))}
    report = {
        "float32": metrics(y_test, float_prob),
        "int8_tflite": metrics(y_test, int8_prob),
        "int8_tflite_at_device_threshold_0.8": metrics(y_test, int8_prob, 0.8),
        "alert_rate_per_event_at_0.8": per_event,
        "model_bytes": len(tflite),
        "parameters": int(trainer.count_params()),
        "test_windows": int(len(y_test)),
    }
    (out / "metrics.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
