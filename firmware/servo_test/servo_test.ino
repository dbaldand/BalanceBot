#include <ESP32Servo.h>
Servo s1, s2;
int lo = 1400, hi = 1600;   // safe range in microseconds (centre 1500)
int pos = 1500;             // current position, both servos
int dir = 5;
bool autoMode = true;

void go(int us) {
  pos = constrain(us, lo, hi);
  s1.writeMicroseconds(pos);
  s2.writeMicroseconds(pos);
}

void setup() {
  Serial.begin(115200);
  s1.setPeriodHertz(50); s2.setPeriodHertz(50);
  s1.attach(4, 500, 2500);
  s2.attach(5, 500, 2500);
  go(1500);
  Serial.println("a=auto on/off  w=up  s=down  c=centre  m=wider range  n=narrow range");
  delay(1000);
}

void loop() {
  if (Serial.available()) {
    char k = Serial.read();
    if (k == 'a') { autoMode = !autoMode; Serial.println(autoMode ? "auto ON" : "auto OFF"); }
    if (k == 'w') { autoMode = false; go(pos + 20); }
    if (k == 's') { autoMode = false; go(pos - 20); }
    if (k == 'c') { autoMode = false; go(1500); }
    if (k == 'm') { lo = 1300; hi = 1700; Serial.println("range 1300-1700"); }
    if (k == 'n') { lo = 1400; hi = 1600; Serial.println("range 1400-1600"); }
    Serial.println(pos);
  }
  if (autoMode) {
    pos += dir;
    if (pos >= hi || pos <= lo) dir = -dir;
    go(pos);
    delay(20);
  }
}
