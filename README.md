# Real-time Accident Alert System

An ESP32 in the car watches a 6-axis IMU. When it detects a crash, it gives
the driver 10 seconds to cancel, then sends an SMS and an email with the GPS
position to an emergency contact.

The detector is a small LSTM trained on IMU windows, quantized to INT8 and
run on the microcontroller with TensorFlow Lite Micro. It has to separate
real crashes from potholes, curbs, hard braking and rough roads, which also
produce large spikes.

```mermaid
flowchart LR
    IMU[MPU6050<br/>50 Hz, 2 s window] --> Gate{peak > 2.5 g?}
    Gate -- no --> IMU
    Gate -- yes --> LSTM[INT8 LSTM<br/>TFLite Micro]
    LSTM -- p < 0.8 --> IMU
    LSTM -- p ≥ 0.8 --> Cancel[Buzzer: 10 s<br/>to cancel]
    Cancel -- cancelled --> IMU
    Cancel -- no answer --> Alert[SMS via SIM800L<br/>+ email via Wi-Fi<br/>with GPS link]
```

## Repository

| Path | What it is |
| --- | --- |
| `training/accident/imu.py` | IMU window generator: normal driving, rough road, pothole, curb, hard brake, crash (frontal, side, rear, rollover) |
| `training/accident/model.py` | LSTM(24) → Dense(16) → sigmoid, unrolled so it uses only basic TFLite Micro ops |
| `training/accident/convert.py` | Full INT8 quantization, a reference int8 runner, and the C-array export |
| `training/accident/detector.py` | The device's gate / threshold / cancel logic, mirrored in Python and unit-tested |
| `training/accident/train.py` | Train → evaluate (float and INT8) → write `firmware/src/model_data.cc` |
| `firmware/` | PlatformIO project for an ESP32 dev board |
| `prototype/` | Earlier camera-based experiment (YOLOv8 + ConvLSTM), kept for reference |

## Train and export

```bash
cd training
pip install -r requirements.txt
python -m accident.train
pytest -q
```

This writes `training/artifacts/crash_model_int8.tflite`, `training/artifacts/metrics.json`
and the firmware's `model_data.cc` / `model_data.h`.

## Results

Held-out test set: 1,500 synthetic windows (`training/artifacts/metrics.json`).

| Model | Accuracy | Precision | Recall (crashes caught) | False alarms | Missed crashes |
| --- | --- | --- | --- | --- | --- |
| float32 (Keras) | 99.3% | 99.8% | 98.1% | 1 | 9 |
| **INT8 TFLite (deployed), threshold 0.8** | **99.5%** | **99.8%** | **98.5%** | **1** | **7** |

Alert rate per event type at the device threshold: crash 98.5%, pothole 0.5%,
curb / hard brake / rough road / normal driving 0%.

The model has 3,393 parameters. Because the LSTM is unrolled over the 100
time steps (so it needs only basic ops), the flatbuffer is about 630 KB. That
fits in the ESP32's default 1.3 MB app partition.

These numbers come from synthetic data, so expect lower accuracy on real
sensor data until the model is retrained on it.

## Hardware

| Part | Connection |
| --- | --- |
| ESP32 dev board | — |
| MPU6050 IMU | I²C (SDA 21, SCL 22), ±16 g, ±2000 °/s |
| NEO-6M GPS | UART2 (RX 16, TX 17) |
| SIM800L GSM | UART1 (RX 26, TX 27), own 4 V supply |
| Buzzer | GPIO 25 |
| Cancel button | GPIO 0 (the BOOT button) |

```bash
cd firmware
cp include/secrets.example.h include/secrets.h   # Wi-Fi, SMTP and the emergency contact
pio run -t upload && pio device monitor
```

## Limitations

- The model is trained on **synthetic** IMU data shaped after published crash
  pulses. Before relying on it, collect real driving data from the mounted
  device and retrain; the thresholds will need tuning for each vehicle.
- The firmware has not been compiled in CI or flashed for this release; the
  Python side (data, model, INT8 conversion, decision logic) is what the tests cover.
- The firmware has not been validated in a real crash. It is a project, not
  a safety device.

## License

MIT
