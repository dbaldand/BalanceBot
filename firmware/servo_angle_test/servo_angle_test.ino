// Servo angle test (deliverable O1.3): move servo(s) up from neutral in steps and record the real platform tilt from the IMU.
// IMU must be fixed on the moving platform. Base must stand still and level. Serial Monitor 115200, line ending Newline.
// MPU6050: VCC->3V3, GND->GND, SDA->GPIO8, SCL->GPIO9. Servo 1 = GPIO4, servo 2 = GPIO5.
#include <Wire.h>
#include <ESP32Servo.h>
#include <Preferences.h>

Servo s1, s2;
Preferences prefs;
const int SDA_PIN = 8, SCL_PIN = 9;
const uint8_t MPU = 0x68;
const int MIN_US = 400, MAX_US = 2600;

int n1 = 1500, n2 = 1500;               // neutral, from servo_neutral.ino
int maxDelta = 450, stepUs = 50, holdMs = 1500;
int dirSign = 1;                        // +1 = up in microseconds
float roll = 0, pitch = 0, gxOff = 0, gyOff = 0;
unsigned long tPrev = 0;
bool aborted = false;

bool readIMU(float &ax, float &ay, float &az, float &gx, float &gy, float &gz) {
  Wire.beginTransmission(MPU);
  Wire.write(0x3B);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom((int)MPU, 14) != 14) return false;
  int16_t v[7];
  for (int i = 0; i < 7; i++) {
    int16_t hi = Wire.read();
    int16_t lo = Wire.read();
    v[i] = (hi << 8) | lo;
  }
  ax = v[0] / 16384.0f; ay = v[1] / 16384.0f; az = v[2] / 16384.0f;
  gx = v[4] / 131.0f;   gy = v[5] / 131.0f;   gz = v[6] / 131.0f;
  return true;
}

void calibrateGyro() {
  Serial.println("Calibrating gyro: keep the platform still for 2 s...");
  float sx = 0, sy = 0; int n = 0;
  for (int i = 0; i < 500; i++) {
    float ax, ay, az, gx, gy, gz;
    if (readIMU(ax, ay, az, gx, gy, gz)) { sx += gx; sy += gy; n++; }
    delay(4);
  }
  if (n > 0) { gxOff = sx / n; gyOff = sy / n; }
  Serial.printf("gyro offsets: %.3f %.3f\n", gxOff, gyOff);
}

void updateIMU() {                       // waits for the next 5 ms tick, then updates roll and pitch
  while (micros() - tPrev < 5000) {}
  unsigned long now = micros();
  float dt = (now - tPrev) * 1e-6f;
  tPrev = now;
  float ax, ay, az, gx, gy, gz;
  if (!readIMU(ax, ay, az, gx, gy, gz)) return;
  float accRoll = atan2(ay, az) * 57.2958f;
  float accPitch = atan2(-ax, sqrt(ay * ay + az * az)) * 57.2958f;
  roll = 0.98f * (roll + (gx - gxOff) * dt) + 0.02f * accRoll;
  pitch = 0.98f * (pitch + (gy - gyOff) * dt) + 0.02f * accPitch;
}

void goNeutral() { s1.writeMicroseconds(n1); s2.writeMicroseconds(n2); }

void settle(int ms, float *rAvg, float *pAvg) {   // hold, then average the last 500 ms
  unsigned long t0 = millis();
  float sr = 0, sp = 0; int n = 0;
  while (millis() - t0 < (unsigned long)ms) {
    updateIMU();
    if (millis() - t0 > (unsigned long)(ms - 500)) { sr += roll; sp += pitch; n++; }
    if (Serial.available() && Serial.peek() == 'x') { Serial.read(); aborted = true; return; }
  }
  if (n > 0) { *rAvg = sr / n; *pAvg = sp / n; }
}

void sweep(bool m1, bool m2) {
  aborted = false;
  Serial.println("delta_us,servo1_us,servo2_us,roll_deg,pitch_deg,d_roll_deg,d_pitch_deg");
  goNeutral();
  float r0 = 0, p0 = 0, r = 0, p = 0;
  settle(2000, &r0, &p0);                          // settle at neutral, record the start
  for (int d = 0; d <= maxDelta && !aborted; d += stepUs) {
    int u1 = n1 + (m1 ? dirSign * d : 0);
    int u2 = n2 + (m2 ? dirSign * d : 0);
    s1.writeMicroseconds(constrain(u1, MIN_US, MAX_US));
    s2.writeMicroseconds(constrain(u2, MIN_US, MAX_US));
    settle(holdMs, &r, &p);
    if (d == 0) { r0 = r; p0 = p; }
    Serial.printf("%d,%d,%d,%.2f,%.2f,%.2f,%.2f\n", d, u1, u2, r, p, r - r0, p - p0);
  }
  goNeutral();
  Serial.println(aborted ? "ABORTED, back to neutral" : "done, back to neutral");
}

void setup() {
  Serial.begin(115200);
  Serial.setTimeout(50);
  prefs.begin("noma", false);
  n1 = prefs.getInt("n1", 1500);
  n2 = prefs.getInt("n2", 1500);
  s1.setPeriodHertz(50); s2.setPeriodHertz(50);
  s1.attach(4, MIN_US, MAX_US);
  s2.attach(5, MIN_US, MAX_US);
  goNeutral();
  Wire.begin(SDA_PIN, SCL_PIN);
  Wire.setClock(400000);
  Wire.beginTransmission(MPU); Wire.write(0x6B); Wire.write(0); Wire.endTransmission();
  Wire.beginTransmission(MPU); Wire.write(0x1A); Wire.write(3); Wire.endTransmission();
  delay(100);
  float ax, ay, az, gx, gy, gz;
  if (!readIMU(ax, ay, az, gx, gy, gz)) Serial.println("IMU NOT FOUND: check wiring");
  calibrateGyro();
  if (readIMU(ax, ay, az, gx, gy, gz)) {
    roll = atan2(ay, az) * 57.2958f;
    pitch = atan2(-ax, sqrt(ay * ay + az * az)) * 57.2958f;
  }
  tPrev = micros();
  Serial.printf("Neutral N1=%d N2=%d\n", n1, n2);
  Serial.println("r = sweep both servos up   r1 = servo 1 only   r2 = servo 2 only   x = abort");
  Serial.println("max 450 / stp 50 / hold 1500 = set values   dir = flip direction   n = neutral   p = print settings");
}

void loop() {
  updateIMU();
  if (!Serial.available()) return;
  String line = Serial.readStringUntil('\n');
  line.trim();
  if (line.length() == 0) return;
  int sp = line.indexOf(' ');
  String cmd = sp < 0 ? line : line.substring(0, sp);
  int val = sp < 0 ? 0 : line.substring(sp + 1).toInt();
  if (cmd == "r") sweep(true, true);
  else if (cmd == "r1") sweep(true, false);
  else if (cmd == "r2") sweep(false, true);
  else if (cmd == "max") maxDelta = constrain(val, 0, 800);
  else if (cmd == "stp") stepUs = constrain(val, 5, 200);
  else if (cmd == "hold") holdMs = constrain(val, 800, 5000);
  else if (cmd == "dir") dirSign = -dirSign;
  else if (cmd == "n") goNeutral();
  Serial.printf("max=%d stp=%d hold=%d dir=%d  N1=%d N2=%d  roll=%.2f pitch=%.2f\n", maxDelta, stepUs, holdMs, dirSign, n1, n2, roll, pitch);
}
