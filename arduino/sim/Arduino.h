#ifndef ARDUINO_SIM_H
#define ARDUINO_SIM_H

#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <queue>
#include <sstream>
#include <string>

#define HIGH 1
#define LOW 0
#define OUTPUT 1
#define INPUT 0
#define F(x) x

extern unsigned long simMillis;
extern unsigned long simMicros;
extern int simPinState[32];

unsigned long millis();
unsigned long micros();
void delayMicroseconds(unsigned int us);
void pinMode(int pin, int mode);
void digitalWrite(int pin, int value);
int digitalRead(int pin);

class SimSerial {
public:
  void begin(unsigned long baud);
  int available();
  char read();
  void print(const char *value);
  void print(const std::string &value);
  void print(int value);
  void print(unsigned int value);
  void println(const char *value);
  void println(int value);
  void inject(const std::string &line);
  std::string takeOutput();

private:
  std::queue<char> rx;
  std::ostringstream tx;
};

extern SimSerial Serial;

#endif
