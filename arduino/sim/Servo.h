#ifndef SERVO_SIM_H
#define SERVO_SIM_H

class Servo {
public:
  void attach(int pin) { attachedPin = pin; }
  void write(int value) { angle = value; }
  int read() const { return angle; }
  int attachedPin = -1;
  int angle = 0;
};

#endif
