/**
 * @file sensor_ard.c
 * @brief MOD-08 — IR Sensor Interface (Arduino Implementation)
 *
 * Owner: Qais Waseem Mohammad Qasho' (210104004817)
 * CSE396 — Group 6
 */

#include "sensor_ard.h"

/* ── Internal State ── */
static unsigned long last_trigger_time = 0;
static bool          initialized = false;

sensor_ard_status_t sensor_ard_init(void) {
    pinMode(SENSOR_IR_PIN, INPUT);
    last_trigger_time = 0;
    initialized = true;
    /* Note: Serial.begin() is called once in main.ino, not here */
    return SENSOR_ARD_OK;
}

sensor_ard_status_t sensor_ard_poll(void) {
    if (!initialized) return SENSOR_ARD_ERR_INIT;

    /* IR obstacle sensors typically output LOW when object detected */
    bool detected = (digitalRead(SENSOR_IR_PIN) == LOW);

    if (!detected) {
        return SENSOR_ARD_OK; /* No object — nothing to do */
    }

    /* Debounce check */
    unsigned long now = millis();
    if ((now - last_trigger_time) < SENSOR_DEBOUNCE_MS) {
        return SENSOR_ARD_ERR_DEBOUNCE; /* Too soon, ignore */
    }

    /* Valid detection — send trigger */
    last_trigger_time = now;
    Serial.println(SENSOR_TRIGGER_MSG);

    return SENSOR_ARD_OK;
}

bool sensor_ard_raw_read(void) {
    return (digitalRead(SENSOR_IR_PIN) == LOW);
}
