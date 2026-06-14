/**
 * @file actuator_ard.c
 * @brief MOD-07 — Sorting Actuator (Arduino Implementation)
 *
 * Owner: Edip Zahit Guney (220104004042)
 * CSE396 — Group 6
 */

#include "actuator_ard.h"

/* ── Internal State ── */
static Servo         sorting_servo;
static uint8_t       current_angle = 0;
static bool          servo_ready = true;
static unsigned long move_start_time = 0;
static bool          initialized = false;

actuator_ard_status_t actuator_ard_init(void) {
    sorting_servo.attach(ACTUATOR_SERVO_PIN);
    sorting_servo.write(ACTUATOR_BIN_ACCEPTED_DEG); /* Home to accepted bin */

    current_angle = ACTUATOR_BIN_ACCEPTED_DEG;
    servo_ready = true;
    move_start_time = 0;
    initialized = true;

    return ACTUATOR_ARD_OK;
}

actuator_ard_status_t actuator_ard_check_serial(void) {
    if (!initialized) return ACTUATOR_ARD_ERR_INIT;

    /* Check if servo has settled (non-blocking) */
    if (!servo_ready && (millis() - move_start_time) >= ACTUATOR_SETTLE_DELAY_MS) {
        servo_ready = true;
        Serial.println("SORT_READY");
    }

    if (!Serial.available()) return ACTUATOR_ARD_OK;

    String cmd = Serial.readStringUntil('\n');
    cmd.trim();

    if (cmd == "SORT_PASS") {
        current_angle = ACTUATOR_BIN_ACCEPTED_DEG;
        sorting_servo.write(current_angle);
        servo_ready = false;
        move_start_time = millis();
        Serial.println("SORT_OK");
        return ACTUATOR_ARD_OK;
    }
    else if (cmd == "SORT_REJECT") {
        current_angle = ACTUATOR_BIN_REJECTED_DEG;
        sorting_servo.write(current_angle);
        servo_ready = false;
        move_start_time = millis();
        Serial.println("SORT_OK");
        return ACTUATOR_ARD_OK;
    }

    /* Not a SORT command — ignore */
    return ACTUATOR_ARD_OK;
}

bool actuator_ard_is_ready(void) {
    return servo_ready;
}

uint8_t actuator_ard_get_angle(void) {
    return current_angle;
}
