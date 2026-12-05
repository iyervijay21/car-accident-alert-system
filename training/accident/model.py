"""LSTM crash classifier sized for an ESP32 (a few thousand parameters)."""
from __future__ import annotations

from .imu import WINDOW


def build_model(units: int = 24):
    import tensorflow as tf

    inputs = tf.keras.Input(shape=(WINDOW, 6), batch_size=1, name="imu")
    # unroll=True: the deployed graph uses only basic ops (FULLY_CONNECTED, TANH, LOGISTIC, MUL, ADD…)
    # that every TensorFlow Lite Micro port supports.
    x = tf.keras.layers.LSTM(units, unroll=True, name="lstm")(inputs)
    x = tf.keras.layers.Dense(16, activation="relu")(x)
    outputs = tf.keras.layers.Dense(1, activation="sigmoid", name="crash")(x)
    return tf.keras.Model(inputs, outputs)


def build_training_model(units: int = 24):
    """Same layers without the fixed batch size, for fast batched training."""
    import tensorflow as tf

    inputs = tf.keras.Input(shape=(WINDOW, 6), name="imu")
    x = tf.keras.layers.LSTM(units, name="lstm")(inputs)
    x = tf.keras.layers.Dense(16, activation="relu")(x)
    outputs = tf.keras.layers.Dense(1, activation="sigmoid", name="crash")(x)
    return tf.keras.Model(inputs, outputs)
