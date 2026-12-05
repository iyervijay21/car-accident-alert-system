// Real-time accident alert on an ESP32.
//
// Sense:  MPU6050 at 50 Hz into a 2 s ring buffer; GPS (NEO-6M) on UART2.
// Decide: when the acceleration peak passes kGateG, run the INT8 LSTM
//         (TensorFlow Lite Micro). Probability >= kCrashThreshold -> crash.
// Act:    buzz for kCancelSeconds so the driver can cancel a false alarm,
//         then send an SMS (SIM800L) and an email (Wi-Fi) with the GPS position.

#include <Arduino.h>
#include <Wire.h>
#include <WiFi.h>
#include <MPU6050.h>
#include <TinyGPSPlus.h>
#include <ESP_Mail_Client.h>
#include <TensorFlowLite_ESP32.h>
#include "tensorflow/lite/micro/all_ops_resolver.h"
#include "tensorflow/lite/micro/micro_error_reporter.h"
#include "tensorflow/lite/micro/micro_interpreter.h"
#include "tensorflow/lite/schema/schema_generated.h"

#include "config.h"
#include "model_data.h"
#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif

MPU6050 imu;
TinyGPSPlus gps;
HardwareSerial gpsSerial(2);
HardwareSerial gsmSerial(1);
SMTPSession smtp;

float window_[kWindow][6];
int head = 0;
bool filled = false;

namespace {
tflite::MicroErrorReporter errorReporter;
tflite::AllOpsResolver resolver;
constexpr int kArenaSize = 60 * 1024;
alignas(16) uint8_t arena[kArenaSize];
tflite::MicroInterpreter* interpreter = nullptr;
}

void setupModel() {
  const tflite::Model* model = tflite::GetModel(g_crash_model);
  static tflite::MicroInterpreter staticInterpreter(model, resolver, arena, kArenaSize, &errorReporter);
  interpreter = &staticInterpreter;
  if (interpreter->AllocateTensors() != kTfLiteOk) {
    Serial.println("AllocateTensors failed: increase kArenaSize");
    while (true) delay(1000);
  }
}

// Copy the ring buffer (oldest first) into the int8 input tensor and run the model.
float crashProbability() {
  TfLiteTensor* in = interpreter->input(0);
  TfLiteTensor* out = interpreter->output(0);
  const float scale = in->params.scale;
  const int zero = in->params.zero_point;
  for (int i = 0; i < kWindow; i++) {
    const float* s = window_[(head + i) % kWindow];
    for (int c = 0; c < 6; c++) {
      int q = (int)lroundf(s[c] / scale) + zero;
      in->data.int8[i * 6 + c] = (int8_t)constrain(q, -128, 127);
    }
  }
  if (interpreter->Invoke() != kTfLiteOk) return 0.0f;
  return (out->data.int8[0] - out->params.zero_point) * out->params.scale;
}

float peakG() {
  float peak = 0;
  for (int i = 0; i < kWindow; i++) {
    float m = sqrtf(window_[i][0] * window_[i][0] + window_[i][1] * window_[i][1] + window_[i][2] * window_[i][2]);
    peak = max(peak, m);
  }
  return peak;
}

void readImu() {
  int16_t ax, ay, az, gx, gy, gz;
  imu.getMotion6(&ax, &ay, &az, &gx, &gy, &gz);
  // +-16 g range: 2048 LSB/g. +-2000 deg/s range: 16.4 LSB/(deg/s).
  float* s = window_[head];
  s[0] = ax / 2048.0f; s[1] = ay / 2048.0f; s[2] = az / 2048.0f;
  s[3] = gx / 16.4f / kGyroScale; s[4] = gy / 16.4f / kGyroScale; s[5] = gz / 16.4f / kGyroScale;
  head = (head + 1) % kWindow;
  if (head == 0) filled = true;
}

bool waitForCancel() {
  unsigned long until = millis() + kCancelSeconds * 1000UL;
  while (millis() < until) {
    digitalWrite(kBuzzerPin, (millis() / 250) % 2);
    if (digitalRead(kCancelButtonPin) == LOW) {
      digitalWrite(kBuzzerPin, LOW);
      return true;
    }
    while (gpsSerial.available()) gps.encode(gpsSerial.read());
    delay(10);
  }
  digitalWrite(kBuzzerPin, LOW);
  return false;
}

String alertText(float peak) {
  String where = gps.location.isValid()
      ? "https://maps.google.com/?q=" + String(gps.location.lat(), 6) + "," + String(gps.location.lng(), 6)
      : String("location unavailable");
  return "CRASH DETECTED (" + String(peak, 1) + " g impact). Location: " + where;
}

bool sendSms(const String& text) {
  gsmSerial.println("AT+CMGF=1");
  delay(300);
  gsmSerial.print("AT+CMGS=\"");
  gsmSerial.print(ALERT_PHONE);
  gsmSerial.println("\"");
  delay(300);
  gsmSerial.print(text);
  gsmSerial.write(26);  // Ctrl+Z sends the message
  unsigned long until = millis() + 10000;
  String reply;
  while (millis() < until) {
    while (gsmSerial.available()) reply += (char)gsmSerial.read();
    if (reply.indexOf("+CMGS") >= 0) return true;
    if (reply.indexOf("ERROR") >= 0) return false;
  }
  return false;
}

bool sendEmail(const String& text) {
  if (WiFi.status() != WL_CONNECTED) return false;
  Session_Config config;
  config.server.host_name = SMTP_HOST;
  config.server.port = SMTP_PORT;
  config.login.email = SMTP_USER;
  config.login.password = SMTP_PASSWORD;
  SMTP_Message message;
  message.sender.email = SMTP_USER;
  message.subject = "Crash alert";
  message.addRecipient("Contact", ALERT_EMAIL);
  message.text.content = text.c_str();
  if (!smtp.connect(&config)) return false;
  return MailClient.sendMail(&smtp, &message);
}

void setup() {
  Serial.begin(115200);
  pinMode(kCancelButtonPin, INPUT_PULLUP);
  pinMode(kBuzzerPin, OUTPUT);
  Wire.begin();
  imu.initialize();
  imu.setFullScaleAccelRange(MPU6050_ACCEL_FS_16);
  imu.setFullScaleGyroRange(MPU6050_GYRO_FS_2000);
  gpsSerial.begin(9600, SERIAL_8N1, kGpsRxPin, kGpsTxPin);
  gsmSerial.begin(9600, SERIAL_8N1, kGsmRxPin, kGsmTxPin);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  setupModel();
  Serial.println("Accident alert ready");
}

void loop() {
  static unsigned long nextSample = 0, nextCheck = 0;
  while (gpsSerial.available()) gps.encode(gpsSerial.read());
  if (millis() >= nextSample) {
    nextSample = millis() + 1000 / kSampleRateHz;
    readImu();
  }
  if (!filled || millis() < nextCheck) return;
  nextCheck = millis() + 250;  // evaluate the window 4 times per second

  float peak = peakG();
  if (peak < kGateG) return;               // gate: normal driving never reaches the model
  float p = crashProbability();
  Serial.printf("peak %.1f g, crash probability %.2f\n", peak, p);
  if (p < kCrashThreshold) return;

  if (waitForCancel()) {
    Serial.println("Alert cancelled by driver");
  } else {
    String text = alertText(peak);
    bool sms = sendSms(text);
    bool mail = sendEmail(text);
    Serial.printf("Alert sent: sms=%d email=%d\n", sms, mail);
  }
  filled = false;  // start a fresh window
  head = 0;
}
