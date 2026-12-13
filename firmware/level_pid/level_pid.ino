// Level the platform with an MPU6050 and two PID loops (roll -> servo 1, pitch -> servo 2).
// First version for bench tests. Serial Monitor 115200, line ending Newline.
// MPU6050: VCC->3V3, GND->GND, SDA->GPIO8, SCL->GPIO9 (change below if needed). Servo 1 = GPIO4, servo 2 = GPIO5.
#include <Wire.h>
#include <ESP32Servo.h>
#include <Preferences.h>

Servo s1, s2;
Preferences prefs;
const int SDA_PIN = 8, SCL_PIN = 9;
const uint8_t MPU = 0x68;
const int MIN_US = 400, MAX_US = 2600;

int n1 = 1500, n2 = 1500;                // neutral (level) pulses, saved by servo_neutral.ino
float kp = 12.0, ki = 0.0, kd = 0.5;      // kp: us per degree, ki: us per degree-second, kd: us per degree/second
float lim = 450.0;                       // max correction either side of neutral, in us
const float ILIM = 50.0;                 // integrator limit in us
int sign1 = -1, sign2 = 1;                // flip with f1 / f2 if a servo corrects the wrong way
bool swapAxes = false;                   // sw: roll drives servo 2 and pitch drives servo 1
bool enabled = false;                    // control starts OFF
bool stream = true;

float roll = 0, pitch = 0;               // degrees, from complementary filter
float rollRate = 0, pitchRate = 0;       // degrees per second
float gxOff = 0, gyOff = 0;              // gyro offsets
float zRoll = 0, zPitch = 0;             // angles that count as level
float I1 = 0, I2 = 0, u1 = 0, u2 = 0;
unsigned long tPrev = 0, tPrint = 0;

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

void writeNeutral() { s1.writeMicroseconds(n1); s2.writeMicroseconds(n2); I1 = I2 = 0; }

void printParams() {
  Serial.printf("kp=%.2f ki=%.3f kd=%.3f lim=%.0f sign1=%d sign2=%d swap=%d enabled=%d\n",
                kp, ki, kd, lim, sign1, sign2, swapAxes, enabled);
  Serial.printf("neutral N1=%d N2=%d  level offsets roll=%.2f pitch=%.2f\n", n1, n2, zRoll, zPitch);
}

void setup() {
  Serial.begin(115200);
  Serial.setTimeout(50);
  prefs.begin("noma", false);
  n1 = prefs.getInt("n1", 1500);
  n2 = prefs.getInt("n2", 1500);
  zRoll = prefs.getFloat("zr", 0);
  zPitch = prefs.getFloat("zp", 0);
  s1.setPeriodHertz(50); s2.setPeriodHertz(50);
  s1.attach(4, MIN_US, MAX_US);
  s2.attach(5, MIN_US, MAX_US);
  writeNeutral();
  Wire.begin(SDA_PIN, SCL_PIN);
  Wire.setClock(400000);
  Wire.beginTransmission(MPU); Wire.write(0x6B); Wire.write(0); Wire.endTransmission();   // wake up
  Wire.beginTransmission(MPU); Wire.write(0x1A); Wire.write(3); Wire.endTransmission();   // low-pass filter about 44 Hz
  delay(100);
  float ax, ay, az, gx, gy, gz;
  if (!readIMU(ax, ay, az, gx, gy, gz)) Serial.println("IMU NOT FOUND: check VCC, GND, SDA, SCL wiring");
  calibrateGyro();
  if (readIMU(ax, ay, az, gx, gy, gz)) {
    roll = atan2(ay, az) * 57.2958f;
    pitch = atan2(-ax, sqrt(ay * ay + az * az)) * 57.2958f;
  }
  tPrev = micros();
  Serial.println("Control is OFF. Commands (Enter after each):");
  Serial.println(" e = control ON   x = control OFF   z = save current tilt as LEVEL   k = recalibrate gyro");
  Serial.println(" kp 6   ki 0   kd 0.3   lim 100 = set values    f1 / f2 = flip servo direction   sw = swap axes");
  Serial.println(" p = print settings   v = stream on/off");
  printParams();
}

void loop() {
  unsigned long now = micros();
  if (now - tPrev >= 5000) {                         // 200 Hz
    float dt = (now - tPrev) * 1e-6f;
    tPrev = now;
    float ax, ay, az, gx, gy, gz;
    if (readIMU(ax, ay, az, gx, gy, gz)) {
      rollRate = gx - gxOff;
      pitchRate = gy - gyOff;
      float accRoll = atan2(ay, az) * 57.2958f;
      float accPitch = atan2(-ax, sqrt(ay * ay + az * az)) * 57.2958f;
      roll = 0.98f * (roll + rollRate * dt) + 0.02f * accRoll;
      pitch = 0.98f * (pitch + pitchRate * dt) + 0.02f * accPitch;
      if (enabled) {
        float a1 = (swapAxes ? pitch - zPitch : roll - zRoll);
        float r1 = (swapAxes ? pitchRate : rollRate);
        float a2 = (swapAxes ? roll - zRoll : pitch - zPitch);
        float r2 = (swapAxes ? rollRate : pitchRate);
        I1 = constrain(I1 - a1 * dt * ki, -ILIM, ILIM);
        I2 = constrain(I2 - a2 * dt * ki, -ILIM, ILIM);
        u1 = constrain(-kp * a1 + I1 - kd * r1, -lim, lim);
        u2 = constrain(-kp * a2 + I2 - kd * r2, -lim, lim);
        s1.writeMicroseconds(constrain((int)(n1 + sign1 * u1), MIN_US, MAX_US));
        s2.writeMicroseconds(constrain((int)(n2 + sign2 * u2), MIN_US, MAX_US));
      }
    } else if (enabled) {
      enabled = false; writeNeutral();
      Serial.println("IMU read failed: control OFF, servos to neutral");
    }
  }
  if (stream && millis() - tPrint > 200) {
    tPrint = millis();
    Serial.printf("roll=%6.2f pitch=%6.2f | u1=%6.1f u2=%6.1f | %s\n", roll - zRoll, pitch - zPitch, u1, u2, enabled ? "ON" : "off");
  }
  if (Serial.available()) {
    String line = Serial.readStringUntil('\n');
    line.trim();
    if (line.length() == 0) return;
    int sp = line.indexOf(' ');
    String cmd = sp < 0 ? line : line.substring(0, sp);
    float val = sp < 0 ? 0 : line.substring(sp + 1).toFloat();
    if (cmd == "e") { I1 = I2 = 0; enabled = true; Serial.println("control ON"); }
    else if (cmd == "x") { enabled = false; writeNeutral(); u1 = u2 = 0; Serial.println("control OFF"); }
    else if (cmd == "z") { zRoll = roll; zPitch = pitch; prefs.putFloat("zr", zRoll); prefs.putFloat("zp", zPitch); Serial.println("level saved"); }
    else if (cmd == "k") { bool was = enabled; enabled = false; writeNeutral(); calibrateGyro(); enabled = was; }
    else if (cmd == "kp") kp = val;
    else if (cmd == "ki") ki = val;
    else if (cmd == "kd") kd = val;
    else if (cmd == "lim") lim = constrain(val, 0, 800);
    else if (cmd == "f1") sign1 = -sign1;
    else if (cmd == "f2") sign2 = -sign2;
    else if (cmd == "sw") swapAxes = !swapAxes;
    else if (cmd == "v") stream = !stream;
    else if (cmd == "p") printParams();
    if (cmd != "v" && cmd != "e" && cmd != "x" && cmd != "z" && cmd != "k") printParams();
  }
}
