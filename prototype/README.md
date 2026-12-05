# Research prototype: camera-based crash detection

An earlier exploration, kept for reference. It is **not** part of the device.

Pipeline: YOLOv8 finds vehicles in dashcam frames → per-vehicle masks are
stacked over 16 frames → a small ConvLSTM classifies the clip as crash / no crash.

It worked on recorded clips but needs a GPU, so the deployed system uses
the IMU + LSTM approach in `training/` and `firmware/`, which runs on a
microcontroller.
