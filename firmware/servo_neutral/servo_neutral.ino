// Find and save the neutral (level) position of two servos.
// Serial Monitor: 115200 baud, line ending Newline. Servo 1 = GPIO4, servo 2 = GPIO5.
#include <ESP32Servo.h>
#include <Preferences.h>
Servo s1, s2;
Preferences prefs;
const int MIN_US = 400, MAX_US = 2600;   // guard against typos only
int p1 = 1500, p2 = 1500;
int lo1 = 0, hi1 = 0, lo2 = 0, hi2 = 0;  // recorded ends (0 = not set)
int n1 = 1500, n2 = 1500;                // saved neutrals
const int steps[] = {5, 10, 20, 50, 100};
int si = 2;

void apply() {
  p1 = constrain(p1, MIN_US, MAX_US);
  p2 = constrain(p2, MIN_US, MAX_US);
  s1.writeMicroseconds(p1);
  s2.writeMicroseconds(p2);
  Serial.printf("servo1=%d  servo2=%d  step=%d\n", p1, p2, steps[si]);
}

void report() {
  Serial.printf("ends: servo1 low=%d high=%d | servo2 low=%d high=%d\n", lo1, hi1, lo2, hi2);
  Serial.printf("saved neutral: N1=%d  N2=%d\n", n1, n2);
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
  p1 = n1; p2 = n2;
  apply();
  Serial.println("MOVE:  q/a servo1 up/down   w/s servo2 up/down   +/- step size   c both 1500");
  Serial.println("SET:   '1 1200' servo1   '2 1800' servo2   'b 1500' both");
  Serial.println("ENDS:  L1 / H1 / L2 / H2 = record current position as low/high end of servo 1 / 2");
  Serial.println("NEUTRAL: M = go to middle of recorded ends   N = save current positions as neutral");
  Serial.println("         G = go to saved neutral   P = print values");
}

void loop() {
  if (!Serial.available()) return;
  String line = Serial.readStringUntil('\n');
  line.trim();
  if (line.length() == 0) return;
  int st = steps[si];
  if (line == "L1") { lo1 = p1; report(); return; }
  if (line == "H1") { hi1 = p1; report(); return; }
  if (line == "L2") { lo2 = p2; report(); return; }
  if (line == "H2") { hi2 = p2; report(); return; }
  if (line == "P")  { report(); apply(); return; }
  if (line == "G")  { p1 = n1; p2 = n2; apply(); return; }
  if (line == "M") {
    if (lo1 && hi1) p1 = (lo1 + hi1) / 2;
    if (lo2 && hi2) p2 = (lo2 + hi2) / 2;
    apply(); return;
  }
  if (line == "N") {
    n1 = p1; n2 = p2;
    prefs.putInt("n1", n1); prefs.putInt("n2", n2);
    Serial.printf("SAVED neutral N1=%d N2=%d (kept after power off)\n", n1, n2);
    return;
  }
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
