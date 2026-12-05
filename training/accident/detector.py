"""The on-device decision logic, mirrored in Python so it can be tested.

1. Gate: only run the model when acceleration peaks above GATE_G (saves power,
   and normal driving never reaches the model).
2. Model: LSTM crash probability above THRESHOLD.
3. Confirm: the alert is armed, and the driver has CANCEL_S seconds to press
   the cancel button before it is sent.
"""
from __future__ import annotations

from dataclasses import dataclass

GATE_G = 2.5
THRESHOLD = 0.8
CANCEL_S = 10


@dataclass
class Decision:
    gated: bool
    probability: float | None
    crash: bool


def decide(peak_g: float, predict) -> Decision:
    """`predict` is called lazily, only when the gate opens."""
    if peak_g < GATE_G:
        return Decision(False, None, False)
    p = float(predict())
    return Decision(True, p, p >= THRESHOLD)


def alert_message(lat: float | None, lon: float | None, peak: float) -> str:
    where = f"https://maps.google.com/?q={lat:.6f},{lon:.6f}" if lat is not None and lon is not None else "location unavailable"
    return f"CRASH DETECTED ({peak:.1f} g impact). Location: {where}"
