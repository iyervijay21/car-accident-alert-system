"""Synthetic 6-axis IMU windows (accelerometer in g, gyroscope in deg/s).

The device is fixed in the car: x forward, y left, z up, sampled at 50 Hz.
A window is 2 s (100 samples). Classes are generated so the model has to
tell real crashes apart from events that also produce big spikes: potholes,
curbs, hard braking and rough roads.
"""
from __future__ import annotations

import numpy as np

RATE_HZ = 50
WINDOW = 100          # 2 s
GYRO_SCALE = 250.0    # deg/s -> roughly unit scale; must match the firmware
EVENTS = ["normal", "rough_road", "pothole", "curb", "hard_brake", "crash"]


def _drive(rng: np.random.Generator, n: int) -> np.ndarray:
    t = np.arange(n) / RATE_HZ
    acc = np.zeros((n, 3))
    acc[:, 0] = rng.uniform(-0.15, 0.15) + 0.05 * np.sin(2 * np.pi * rng.uniform(0.1, 0.5) * t)
    acc[:, 1] = 0.1 * np.sin(2 * np.pi * rng.uniform(0.05, 0.3) * t + rng.uniform(0, 6))
    acc[:, 2] = 1.0
    acc += rng.normal(0, 0.03, acc.shape)
    gyro = rng.normal(0, 2.0, (n, 3)) + np.array([0, 0, 10 * acc[:, 1].mean()])
    return np.hstack([acc, gyro])


def _spike(n: int, start: int, width: int, peak: float) -> np.ndarray:
    out = np.zeros(n)
    end = min(n, start + width)
    out[start:end] = peak * np.hanning(width + 2)[1:-1][: end - start]
    return out


def event_window(rng: np.random.Generator, event: str) -> np.ndarray:
    n = WINDOW
    x = _drive(rng, n)
    at = int(rng.integers(15, n - 30))
    if event == "rough_road":
        x[:, 2] += rng.normal(0, 0.35, n)
        x[:, 0] += rng.normal(0, 0.15, n)
    elif event == "pothole":
        for _ in range(rng.integers(1, 3)):
            k = int(rng.integers(10, n - 10))
            x[:, 2] += _spike(n, k, int(rng.integers(3, 6)), rng.uniform(1.2, 3.0) * rng.choice([-1, 1]))
            x[:, 4] += _spike(n, k, 4, rng.uniform(20, 80))
    elif event == "curb":
        x[:, 0] += _spike(n, at, 4, -rng.uniform(1.0, 2.5))
        x[:, 2] += _spike(n, at, 4, rng.uniform(1.0, 2.5))
        x[:, 5] += _spike(n, at, 6, rng.uniform(-60, 60))
    elif event == "hard_brake":
        ramp = np.clip((np.arange(n) - at) / 20, 0, 1) * rng.uniform(0.6, 1.0)
        x[:, 0] -= ramp * (np.arange(n) < at + 60)
        x[:, 4] += ramp * rng.uniform(5, 15)
    elif event == "crash":
        width = int(rng.integers(3, 9))
        direction = rng.uniform(0, 2 * np.pi)  # frontal, side or rear impact
        peak = rng.uniform(4.0, 12.0)
        x[:, 0] += _spike(n, at, width, -peak * np.cos(direction))
        x[:, 1] += _spike(n, at, width, peak * np.sin(direction))
        x[:, 2] += _spike(n, at, width, rng.uniform(-3, 3))
        for axis in (3, 4, 5):
            x[:, axis] += _spike(n, at, width + 6, rng.uniform(-500, 500))
        after = slice(min(n, at + width + 5), n)
        x[after, 0:2] = rng.normal(0, 0.03, (n - after.start, 2))  # the car stops: no more driving motion
        x[after, 3:6] = rng.normal(0, 1.0, (n - after.start, 3))
        if rng.random() < 0.25:  # rollover: gravity ends up on another axis
            x[after, 2] = rng.normal(0, 0.05, n - after.start)
            x[after, rng.integers(0, 2)] += rng.choice([-1.0, 1.0])
    elif event != "normal":
        raise ValueError(event)
    return x.astype(np.float32)


def normalize(window: np.ndarray) -> np.ndarray:
    out = window.copy()
    out[..., 3:6] /= GYRO_SCALE
    return out


def dataset(n: int, seed: int = 0, crash_share: float = 0.3) -> tuple[np.ndarray, np.ndarray, list[str]]:
    rng = np.random.default_rng(seed)
    others = [e for e in EVENTS if e != "crash"]
    events = [("crash" if rng.random() < crash_share else others[rng.integers(len(others))]) for _ in range(n)]
    x = np.stack([normalize(event_window(rng, e)) for e in events])
    y = np.array([1 if e == "crash" else 0 for e in events], dtype=np.float32)
    return x, y, events


def peak_g(window: np.ndarray) -> float:
    """Largest acceleration magnitude in the window, in g (un-normalized window)."""
    return float(np.linalg.norm(window[:, 0:3], axis=1).max())
