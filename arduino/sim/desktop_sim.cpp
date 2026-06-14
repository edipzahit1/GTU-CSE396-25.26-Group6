#include "Arduino.h"
#include <stdexcept>

unsigned long simMillis = 0;
unsigned long simMicros = 0;
int simPinState[32] = {0};
SimSerial Serial;

unsigned long millis() { return simMillis; }
unsigned long micros() { return simMicros; }

void delayMicroseconds(unsigned int us) {
  simMicros += us;
  simMillis = simMicros / 1000;
}

void pinMode(int pin, int mode) {
  (void)pin;
  (void)mode;
}

void digitalWrite(int pin, int value) {
  if (pin >= 0 && pin < 32) {
    simPinState[pin] = value;
  }
}

int digitalRead(int pin) {
  if (pin >= 0 && pin < 32) {
    return simPinState[pin];
  }
  return LOW;
}

void SimSerial::begin(unsigned long baud) {
  (void)baud;
}

int SimSerial::available() {
  return static_cast<int>(rx.size());
}

char SimSerial::read() {
  if (rx.empty()) {
    return 0;
  }
  char c = rx.front();
  rx.pop();
  return c;
}

void SimSerial::print(const char *value) {
  tx << value;
}

void SimSerial::print(const std::string &value) {
  tx << value;
}

void SimSerial::print(int value) {
  tx << value;
}

void SimSerial::print(unsigned int value) {
  tx << value;
}

void SimSerial::println(const char *value) {
  tx << value << '\n';
}

void SimSerial::println(int value) {
  tx << value << '\n';
}

void SimSerial::inject(const std::string &line) {
  for (char c : line) {
    rx.push(c);
  }
}

std::string SimSerial::takeOutput() {
  std::string out = tx.str();
  tx.str("");
  tx.clear();
  return out;
}

#if defined(ARDUINO_TEST_BELT_STOP)
#include "../variants/belt_stop/belt_stop.ino"
#else
#include "../main/main.ino"
#endif

static void advanceMs(unsigned long ms) {
  for (unsigned long i = 0; i < ms; ++i) {
    simMicros += 1000;
    simMillis = simMicros / 1000;
    loop();
  }
}

static void sendCommand(const std::string &cmd) {
  Serial.inject(cmd + "\n");
  advanceMs(1);
}

static void expectContains(const std::string &haystack, const std::string &needle) {
  if (haystack.find(needle) == std::string::npos) {
    throw std::runtime_error("Expected output to contain '" + needle + "', got: " + haystack);
  }
}

int main() {
  std::cout << "Starting Arduino desktop simulation...\n";
  simPinState[SENSOR_IR_PIN] = HIGH;
  setup();
  Serial.takeOutput();

  sendCommand("BELT_DIR:0");
  sendCommand("BELT_SPEED:1000");
  sendCommand("BELT_START");
  std::string startup = Serial.takeOutput();
  std::cout << startup;
  expectContains(startup, "BELT_OK\nBELT_OK\nBELT_OK\n");

  simPinState[SENSOR_IR_PIN] = LOW;
  advanceMs(60);
  std::string trigger = Serial.takeOutput();
  std::cout << trigger;
  expectContains(trigger, "TRIGGER\n");

  sendCommand("STATUS");
  std::string afterTriggerStatus = Serial.takeOutput();
  std::cout << afterTriggerStatus;
#if defined(ARDUINO_TEST_BELT_STOP)
  expectContains(afterTriggerStatus, "STATUS:BELT=STOP");
#else
  expectContains(afterTriggerStatus, "STATUS:BELT=RUN");
#endif

  sendCommand("SORT_REJECT");
  std::string sortAck = Serial.takeOutput();
  std::cout << sortAck;
  expectContains(sortAck, "SORT_OK\n");

  advanceMs(500);
  std::string ready = Serial.takeOutput();
  std::cout << ready;
  expectContains(ready, "SORT_READY\n");

  sendCommand("STATUS");
  std::string status = Serial.takeOutput();
  std::cout << status;
  expectContains(status, "STATUS:BELT=RUN");
  expectContains(status, "SERVO=90");
  expectContains(status, "READY=1");

  std::cout << "Arduino desktop simulation passed.\n";
  std::cout << "Final status: " << status;
  return 0;
}
