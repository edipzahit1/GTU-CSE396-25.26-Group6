/*
 * Automated Quality Control System - Arduino Main Controller
 * Modules covered on Arduino side:
 *   MOD-06 Conveyor Control  : NEMA17 + DRV8825
 *   MOD-07 Sorting Actuator  : MG995 Servo
 *   MOD-08 Sensor Interface  : FC-51 IR Sensor
 *
 * Serial protocol with Raspberry Pi / MOD-09:
 *   Pi -> Arduino:
 *     BELT_START\n
 *     BELT_STOP\n
 *     BELT_SPEED:<200..5000>\n
 *     BELT_DIR:0\n            // forward
 *     BELT_DIR:1\n            // reverse
 *     SORT_PASS\n            // accepted bin, servo 0 deg
 *     SORT_REJECT\n          // rejected bin, servo 90 deg
 *
 *   Arduino -> Pi:
 *     BELT_OK\n
 *     SORT_OK\n
 *     SORT_READY\n
 *     TRIGGER\n              // valid debounced IR detection
 *     ERR:<reason>\n          // diagnostic only
 *
 * Flow used with CENG-Project-main Pi code:
 *   1. Pi starts belt with BELT_DIR/BELT_SPEED/BELT_START.
 *   2. Arduino IR sensor detects a product and sends TRIGGER.
 *   3. Arduino pauses the belt so the Pi camera can capture a stable frame.
 *   4. Pi runs MOD-01/MOD-02/MOD-03 vision and sends SORT_PASS or SORT_REJECT.
 *   5. Arduino moves the servo, sends SORT_READY, then resumes the belt.
 */

#include <Servo.h>

/* ===================== PIN CONFIG ===================== */
#define CONVEYOR_DIR_PIN       2
#define CONVEYOR_STEP_PIN      3
#define SENSOR_IR_PIN          4
#define CONVEYOR_ENABLE_PIN    5
#define ACTUATOR_SERVO_PIN     9

/* Optional second IR sensor support. Keep 0 unless you really use D7. */
#define USE_SECOND_IR_SENSOR   0
#define SENSOR_IR2_PIN         7

/* ===================== PROTOCOL CONFIG ===================== */
#define SERIAL_BAUD            115200

#define CONVEYOR_DEFAULT_SPEED_US  1000
#define CONVEYOR_MIN_SPEED_US      200
#define CONVEYOR_MAX_SPEED_US      5000

#define BIN_ACCEPTED_DEG       0
#define BIN_REJECTED_DEG       90
#define SERVO_SETTLE_MS        500

/* FC-51 sensors usually output LOW when obstacle is detected. */
#define SENSOR_ACTIVE_LOW      1
#define SENSOR_DEBOUNCE_MS     50
#define SENSOR_RETRIGGER_MS    800

/* Stop-and-inspect mode: pause belt while Pi analyzes the camera frame. */
#define STOP_BELT_ON_TRIGGER   1

/* Set to 1 only for standalone Arduino test without Raspberry Pi. */
#define AUTO_START_BELT        0

/* ===================== GLOBAL STATE ===================== */
Servo sorterServo;

bool beltRunning = false;
bool beltPausedForInspection = false;
bool beltWasRunningBeforeTrigger = false;
uint16_t stepIntervalUs = CONVEYOR_DEFAULT_SPEED_US;
unsigned long lastStepUs = 0;
bool stepPinState = LOW;

uint8_t currentServoAngle = BIN_ACCEPTED_DEG;
bool servoMoving = false;
unsigned long servoMoveStartMs = 0;

int lastSensorStable = HIGH;
int lastSensorRaw = HIGH;
unsigned long lastDebounceMs = 0;
unsigned long lastTriggerMs = 0;

#if USE_SECOND_IR_SENSOR
int lastSensor2Stable = HIGH;
int lastSensor2Raw = HIGH;
unsigned long lastDebounce2Ms = 0;
unsigned long lastTrigger2Ms = 0;
#endif

char serialLine[64];
uint8_t serialIndex = 0;

/* ===================== UTILITY ===================== */
bool isObstacleState(int state) {
#if SENSOR_ACTIVE_LOW
  return state == LOW;
#else
  return state == HIGH;
#endif
}

void sendErr(const char *reason) {
  Serial.print(F("ERR:"));
  Serial.println(reason);
}

void setBeltRunning(bool run) {
  beltRunning = run;
  if (run) {
    digitalWrite(CONVEYOR_ENABLE_PIN, LOW);   // DRV8825 ENABLE is active LOW
    lastStepUs = micros();
    stepPinState = LOW;
    digitalWrite(CONVEYOR_STEP_PIN, LOW);
  } else {
    digitalWrite(CONVEYOR_STEP_PIN, LOW);
    stepPinState = LOW;
    // Keep driver enabled to hold position. Use HIGH here if you want freewheel.
    digitalWrite(CONVEYOR_ENABLE_PIN, LOW);
  }
}

void updateStepper() {
  if (!beltRunning) return;

  unsigned long nowUs = micros();
  unsigned long halfPeriod = stepIntervalUs / 2;

  if ((unsigned long)(nowUs - lastStepUs) >= halfPeriod) {
    lastStepUs = nowUs;
    stepPinState = !stepPinState;
    digitalWrite(CONVEYOR_STEP_PIN, stepPinState ? HIGH : LOW);
  }
}

void moveServoTo(uint8_t angle) {
  sorterServo.write(angle);
  currentServoAngle = angle;
  servoMoving = true;
  servoMoveStartMs = millis();
  Serial.print(F("SORT_OK\n"));
}

void updateServoReady() {
  if (servoMoving && (unsigned long)(millis() - servoMoveStartMs) >= SERVO_SETTLE_MS) {
    servoMoving = false;
    Serial.print(F("SORT_READY\n"));

    if (beltPausedForInspection && beltWasRunningBeforeTrigger) {
      beltPausedForInspection = false;
      beltWasRunningBeforeTrigger = false;
      setBeltRunning(true);
    }
  }
}

void sendTrigger(uint8_t sensorNo) {
#if STOP_BELT_ON_TRIGGER
  beltWasRunningBeforeTrigger = beltRunning;
  setBeltRunning(false);
  beltPausedForInspection = true;
#endif
  if (sensorNo == 1) {
    Serial.print(F("TRIGGER\n"));
  } else {
    // If the Pi side only accepts exact TRIGGER, keep this disabled.
    Serial.print(F("TRIGGER\n"));
  }
}

void updateSensor1() {
  int raw = digitalRead(SENSOR_IR_PIN);
  unsigned long nowMs = millis();

  if (raw != lastSensorRaw) {
    lastSensorRaw = raw;
    lastDebounceMs = nowMs;
  }

  if ((unsigned long)(nowMs - lastDebounceMs) >= SENSOR_DEBOUNCE_MS) {
    if (raw != lastSensorStable) {
      lastSensorStable = raw;

      if (isObstacleState(lastSensorStable) &&
          (lastTriggerMs == 0 ||
           (unsigned long)(nowMs - lastTriggerMs) >= SENSOR_RETRIGGER_MS)) {
        lastTriggerMs = nowMs;
        sendTrigger(1);
      }
    }
  }
}

#if USE_SECOND_IR_SENSOR
void updateSensor2() {
  int raw = digitalRead(SENSOR_IR2_PIN);
  unsigned long nowMs = millis();

  if (raw != lastSensor2Raw) {
    lastSensor2Raw = raw;
    lastDebounce2Ms = nowMs;
  }

  if ((unsigned long)(nowMs - lastDebounce2Ms) >= SENSOR_DEBOUNCE_MS) {
    if (raw != lastSensor2Stable) {
      lastSensor2Stable = raw;

      if (isObstacleState(lastSensor2Stable) &&
          (lastTrigger2Ms == 0 ||
           (unsigned long)(nowMs - lastTrigger2Ms) >= SENSOR_RETRIGGER_MS)) {
        lastTrigger2Ms = nowMs;
        sendTrigger(2);
      }
    }
  }
}
#endif

void handleLine(char *line) {
  // Trim CR/LF/spaces from end.
  size_t n = strlen(line);
  while (n > 0 && (line[n - 1] == '\r' || line[n - 1] == '\n' || line[n - 1] == ' ')) {
    line[n - 1] = '\0';
    n--;
  }

  if (strcmp(line, "BELT_START") == 0) {
    beltPausedForInspection = false;
    beltWasRunningBeforeTrigger = false;
    setBeltRunning(true);
    Serial.print(F("BELT_OK\n"));
  }
  else if (strcmp(line, "BELT_STOP") == 0) {
    beltPausedForInspection = false;
    beltWasRunningBeforeTrigger = false;
    setBeltRunning(false);
    Serial.print(F("BELT_OK\n"));
  }
  else if (strncmp(line, "BELT_SPEED:", 11) == 0) {
    long value = atol(line + 11);
    if (value < CONVEYOR_MIN_SPEED_US || value > CONVEYOR_MAX_SPEED_US) {
      sendErr("BAD_SPEED");
      return;
    }
    stepIntervalUs = (uint16_t)value;
    Serial.print(F("BELT_OK\n"));
  }
  else if (strncmp(line, "BELT_DIR:", 9) == 0) {
    int dir = atoi(line + 9);
    if (dir == 0) {
      digitalWrite(CONVEYOR_DIR_PIN, LOW);
      Serial.print(F("BELT_OK\n"));
    } else if (dir == 1) {
      digitalWrite(CONVEYOR_DIR_PIN, HIGH);
      Serial.print(F("BELT_OK\n"));
    } else {
      sendErr("BAD_DIR");
    }
  }
  else if (strcmp(line, "SORT_PASS") == 0 || strcmp(line, "PASS") == 0) {
    moveServoTo(BIN_ACCEPTED_DEG);
  }
  else if (strcmp(line, "SORT_REJECT") == 0 || strcmp(line, "DEFECT") == 0 || strcmp(line, "SORT_DEFECT") == 0) {
    moveServoTo(BIN_REJECTED_DEG);
  }
  else if (strcmp(line, "STATUS") == 0) {
    Serial.print(F("STATUS:BELT="));
    Serial.print(beltRunning ? F("RUN") : F("STOP"));
    Serial.print(F(",SPEED="));
    Serial.print(stepIntervalUs);
    Serial.print(F(",SERVO="));
    Serial.print(currentServoAngle);
    Serial.print(F(",READY="));
    Serial.print(servoMoving ? F("0") : F("1"));
    Serial.print(F("\n"));
  }
  else {
    sendErr("BAD_CMD");
  }
}

void readSerialLines() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();

    if (c == '\n') {
      serialLine[serialIndex] = '\0';
      if (serialIndex > 0) {
        handleLine(serialLine);
      }
      serialIndex = 0;
    }
    else if (c != '\r') {
      if (serialIndex < sizeof(serialLine) - 1) {
        serialLine[serialIndex++] = c;
      } else {
        serialIndex = 0;
        sendErr("LINE_TOO_LONG");
      }
    }
  }
}

/* ===================== ARDUINO ENTRY POINTS ===================== */
void setup() {
  Serial.begin(SERIAL_BAUD);

  pinMode(CONVEYOR_STEP_PIN, OUTPUT);
  pinMode(CONVEYOR_DIR_PIN, OUTPUT);
  pinMode(CONVEYOR_ENABLE_PIN, OUTPUT);
  pinMode(SENSOR_IR_PIN, INPUT);
#if USE_SECOND_IR_SENSOR
  pinMode(SENSOR_IR2_PIN, INPUT);
#endif

  digitalWrite(CONVEYOR_STEP_PIN, LOW);
  digitalWrite(CONVEYOR_DIR_PIN, LOW);
  digitalWrite(CONVEYOR_ENABLE_PIN, LOW);  // active LOW

  sorterServo.attach(ACTUATOR_SERVO_PIN);
  sorterServo.write(BIN_ACCEPTED_DEG);
  currentServoAngle = BIN_ACCEPTED_DEG;

  lastSensorRaw = digitalRead(SENSOR_IR_PIN);
  lastSensorStable = lastSensorRaw;
#if USE_SECOND_IR_SENSOR
  lastSensor2Raw = digitalRead(SENSOR_IR2_PIN);
  lastSensor2Stable = lastSensor2Raw;
#endif

#if AUTO_START_BELT
  setBeltRunning(true);
#else
  setBeltRunning(false);
#endif

  // Keep startup output minimal so Pi line parser is not confused.
  // Serial.print(F("ARDUINO_READY\n"));
}

void loop() {
  readSerialLines();
  updateSensor1();
#if USE_SECOND_IR_SENSOR
  updateSensor2();
#endif
  updateServoReady();
  updateStepper();
}
