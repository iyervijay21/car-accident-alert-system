#pragma once

// ---- Sampling (must match training/accident/imu.py) ----
constexpr int kSampleRateHz = 50;
constexpr int kWindow = 100;            // 2 s
constexpr float kGyroScale = 250.0f;    // deg/s divisor

// ---- Decision (must match training/accident/detector.py) ----
constexpr float kGateG = 2.5f;          // run the model only above this peak
constexpr float kCrashThreshold = 0.8f; // model probability
constexpr int kCancelSeconds = 10;      // driver can cancel a false alarm

// ---- Pins ----
constexpr int kCancelButtonPin = 0;     // BOOT button on most ESP32 dev boards
constexpr int kBuzzerPin = 25;
constexpr int kGpsRxPin = 16, kGpsTxPin = 17;     // UART2 <- GPS (NEO-6M)
constexpr int kGsmRxPin = 26, kGsmTxPin = 27;     // UART1 <- SIM800L
