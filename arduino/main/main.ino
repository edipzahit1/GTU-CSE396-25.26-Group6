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
 *     SORT_PASS\n             // accepted bin, servo 0 deg
 *     SORT_REJECT\n           // rejected bin, servo 90 deg
 *     STATUS\n                // query system state
 *
 *   Arduino -> Pi:
 *     BELT_OK\n
 *     SORT_OK\n
 *     SORT_READY\n
 *     TRIGGER\n               // valid debounced IR detection
 *     ERR:<reason>\n          // diagnostic only
 *
 * Flow used with CENG-Project-main Pi code:
 *   1. Pi starts belt with BELT_DIR/BELT_SPEED/BELT_START.
 *   2. Arduino IR sensor detects a product and sends TRIGGER.
 *   3. Belt keeps moving while the product stays in the camera view.
 *   4. Pi runs MOD-01/MOD-02/MOD-03 vision and sends SORT_PASS or SORT_REJECT
 *      before the product reaches the sorting point.
 *   5. Arduino moves the servo and sends SORT_READY after the servo settles.
 *
 * CSE396 — Group 6
 */

#include <Servo.h>

/* ===================== PIN CONFIG ===================== */
#define CONVEYOR_DIR_PIN       2
#define CONVEYOR_STEP_PIN      3
#define SENSOR_IR_PIN          4
#define CONVEYOR_ENABLE_PIN    5
#define ACTUATOR_SERVO_PIN     9

/* ===================== PROTOCOL CONFIG ===================== */
#define SERIAL_BAUD                115200

#define CONVEYOR_DEFAULT_SPEED_US  1000
#define CONVEYOR_MIN_SPEED_US      200
#define CONVEYOR_MAX_SPEED_US      5000

#define BIN_ACCEPTED_DEG       0
#define BIN_REJECTED_DEG       90
#define SERVO_SETTLE_MS        500

/* FC-51 sensors output LOW when obstacle is detected. */
#define SENSOR_DEBOUNCE_MS     50
#define SENSOR_RETRIGGER_MS    800

/* ===================== GLOBAL STATE ===================== */
Servo sorterServo;

bool          beltRunning     = false;
uint16_t      stepIntervalUs  = CONVEYOR_DEFAULT_SPEED_US;
unsigned long lastStepUs      = 0;
bool          stepPinState    = LOW;

uint8_t       currentServoAngle  = BIN_ACCEPTED_DEG;
bool          servoMoving        = false;
unsigned long servoMoveStartMs   = 0;

int           lastSensorStable = HIGH;
int           lastSensorRaw    = HIGH;
unsigned long lastDebounceMs   = 0;
unsigned long lastTriggerMs    = 0;

char    serialLine[64];
uint8_t serialIndex = 0;

/* ===================== UTILITY ===================== */

void sendErr(const char *reason) {
  Serial.print(F("ERR:"));
  Serial.println(reason);
}

void setBeltRunning(bool run) {
  beltRunning = run;
  if (run) {
    digitalWrite(CONVEYOR_ENABLE_PIN, LOW);   /* DRV8825 ENABLE is active LOW — enable motor */
    lastStepUs = micros();
    stepPinState = LOW;
    digitalWrite(CONVEYOR_STEP_PIN, LOW);
  } else {
    digitalWrite(CONVEYOR_STEP_PIN, LOW);
    stepPinState = LOW;
    digitalWrite(CONVEYOR_ENABLE_PIN, HIGH);  /* Disable motor */
  }
}

void updateStepper() {
  if (!beltRunning) return;

  unsigned long nowUs    = micros();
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
  }
}

void updateSensor() {
  int raw = digitalRead(SENSOR_IR_PIN);
  unsigned long nowMs = millis();

  if (raw != lastSensorRaw) {
    lastSensorRaw = raw;
    lastDebounceMs = nowMs;
  }

  if ((unsigned long)(nowMs - lastDebounceMs) >= SENSOR_DEBOUNCE_MS) {
    if (raw != lastSensorStable) {
      lastSensorStable = raw;

      /* FC-51 outputs LOW on detection */
      if (lastSensorStable == LOW &&
          (lastTriggerMs == 0 ||
           (unsigned long)(nowMs - lastTriggerMs) >= SENSOR_RETRIGGER_MS)) {
        lastTriggerMs = nowMs;
        Serial.print(F("TRIGGER\n"));
      }
    }
  }
}

void handleLine(char *line) {
  /* Trim CR/LF/spaces from end */
  size_t n = strlen(line);
  while (n > 0 && (line[n - 1] == '\r' || line[n - 1] == '\n' || line[n - 1] == ' ')) {
    line[n - 1] = '\0';
    n--;
  }

  if (strcmp(line, "BELT_START") == 0) {
    setBeltRunning(true);
    Serial.print(F("BELT_OK\n"));
  }
  else if (strcmp(line, "BELT_STOP") == 0) {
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

  pinMode(CONVEYOR_STEP_PIN,   OUTPUT);
  pinMode(CONVEYOR_DIR_PIN,    OUTPUT);
  pinMode(CONVEYOR_ENABLE_PIN, OUTPUT);
  pinMode(SENSOR_IR_PIN,       INPUT);

  digitalWrite(CONVEYOR_STEP_PIN,   LOW);
  digitalWrite(CONVEYOR_DIR_PIN,    LOW);
  digitalWrite(CONVEYOR_ENABLE_PIN, HIGH);  /* Motor disabled on boot */

  sorterServo.attach(ACTUATOR_SERVO_PIN);
  sorterServo.write(BIN_ACCEPTED_DEG);
  currentServoAngle = BIN_ACCEPTED_DEG;

  lastSensorRaw    = digitalRead(SENSOR_IR_PIN);
  lastSensorStable = lastSensorRaw;
}

void loop() {
  readSerialLines();
  updateSensor();
  updateServoReady();
  updateStepper();
}
