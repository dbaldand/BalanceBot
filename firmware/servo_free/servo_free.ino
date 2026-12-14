// Free control of two servos from the Serial Monitor (115200 baud, line ending: Newline).
// Servo 1 on GPIO4, servo 2 on GPIO5. No automatic movement.
#include <ESP32Servo.h>
Servo s1, s2;
const int MIN_US = 400, MAX_US = 2600;   // only a guard against typos. Edit if you want.
int p1 = 1500, p2 = 1500;                // current pulse widths in microseconds
const int steps[] = {5, 10, 20, 50, 100};
int si = 2;                              // start with step 20

void apply() {
  p1 = constrain(p1, MIN_US, MAX_US);
  p2 = constrain(p2, MIN_US, MAX_US);
  s1.writeMicroseconds(p1);
  s2.writeMicroseconds(p2);
  Serial.printf("servo1=%d  servo2=%d  step=%d\n", p1, p2, steps[si]);
}

void setup() {
  Serial.begin(115200);
  Serial.setTimeout(50);
  s1.setPeriodHertz(50); s2.setPeriodHertz(50);
  s1.attach(4, MIN_US, MAX_US);
  s2.attach(5, MIN_US, MAX_US);
  apply();
  Serial.println("q/a = servo1 up/down   w/s = servo2 up/down   c = both centre (1500)");
  Serial.println("+/- = bigger/smaller step   '1 1200' = servo1 to 1200   '2 1800' = servo2   'b 1500' = both");
  Serial.println("Type then press Enter. Back off at once if a servo buzzes at its end.");
}

void loop() {
  if (!Serial.available()) return;
  String line = Serial.readStringUntil('\n');
  line.trim();
  if (line.length() == 0) return;
  int st = steps[si];
  if (line.length() == 1) {
    char k = line[0];
    if (k == 'q') p1 += st;
    else if (k == 'a') p1 -= st;
    else if (k == 'w') p2 += st;
    else if (k == 's') p2 -= st;
    else if (k == 'c') { p1 = 1500; p2 = 1500; }
    else if (k == '+') { if (si < 4) si++; }
    else if (k == '-') { if (si > 0) si--; }
  } else {
    char k = line[0];
    int v = line.substring(1).toInt();
    if (k == '1') p1 = v;
    else if (k == '2') p2 = v;
    else if (k == 'b') { p1 = v; p2 = v; }
  }
  apply();
}
