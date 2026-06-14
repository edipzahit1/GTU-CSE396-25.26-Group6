/**
 * @file conveyor_ard.c
 * @brief MOD-06 — Conveyor Belt Control (Arduino Implementation)
 *
 * Owner: Husniddin Ramazanov (200104004802)
 * CSE396 — Group 6
 */

#include "conveyor_ard.h"

/* ── Internal State ── */
static bool          belt_running = false;
static bool          belt_direction = false;  /* false=forward, true=reverse */
static uint16_t      step_interval_us = CONVEYOR_DEFAULT_SPEED;
static unsigned long last_step_time = 0;
static bool          initialized = false;

conveyor_ard_status_t conveyor_ard_init(void) {
    pinMode(CONVEYOR_STEP_PIN, OUTPUT);
    pinMode(CONVEYOR_DIR_PIN, OUTPUT);
    pinMode(CONVEYOR_ENABLE_PIN, OUTPUT);

    /* DRV8825 ENABLE is active LOW — set HIGH to disable motor initially */
    digitalWrite(CONVEYOR_ENABLE_PIN, HIGH);
    digitalWrite(CONVEYOR_DIR_PIN, LOW);  /* Forward */
    digitalWrite(CONVEYOR_STEP_PIN, LOW);

    belt_running = false;
    belt_direction = false;
    step_interval_us = CONVEYOR_DEFAULT_SPEED;
    last_step_time = 0;
    initialized = true;

    return CONVEYOR_ARD_OK;
}

conveyor_ard_status_t conveyor_ard_update(void) {
    if (!initialized) return CONVEYOR_ARD_ERR_INIT;
    if (!belt_running) return CONVEYOR_ARD_OK;

    unsigned long now = micros();
    if ((now - last_step_time) >= step_interval_us) {
        /* Generate one step pulse */
        digitalWrite(CONVEYOR_STEP_PIN, HIGH);
        delayMicroseconds(2);  /* Minimum 1.9µs pulse width for DRV8825 */
        digitalWrite(CONVEYOR_STEP_PIN, LOW);
        last_step_time = now;
    }

    return CONVEYOR_ARD_OK;
}

conveyor_ard_status_t conveyor_ard_check_serial(void) {
    if (!initialized) return CONVEYOR_ARD_ERR_INIT;
    if (!Serial.available()) return CONVEYOR_ARD_OK;

    String cmd = Serial.readStringUntil('\n');
    cmd.trim();

    if (cmd == "BELT_START") {
        belt_running = true;
        digitalWrite(CONVEYOR_ENABLE_PIN, LOW);  /* Enable motor (active LOW) */
        last_step_time = micros();
        Serial.println("BELT_OK");
        return CONVEYOR_ARD_OK;
    }
    else if (cmd == "BELT_STOP") {
        belt_running = false;
        digitalWrite(CONVEYOR_ENABLE_PIN, HIGH); /* Disable motor */
        Serial.println("BELT_OK");
        return CONVEYOR_ARD_OK;
    }
    else if (cmd.startsWith("BELT_SPEED:")) {
        uint16_t speed = cmd.substring(11).toInt();
        if (speed >= CONVEYOR_MIN_SPEED_US && speed <= CONVEYOR_MAX_SPEED_US) {
            step_interval_us = speed;
            Serial.println("BELT_OK");
            return CONVEYOR_ARD_OK;
        }
        return CONVEYOR_ARD_ERR_BAD_CMD;
    }
    else if (cmd.startsWith("BELT_DIR:")) {
        int dir = cmd.substring(9).toInt();
        belt_direction = (dir == 1);
        digitalWrite(CONVEYOR_DIR_PIN, belt_direction ? HIGH : LOW);
        Serial.println("BELT_OK");
        return CONVEYOR_ARD_OK;
    }

    /* Not a BELT command — might be for another module, ignore */
    return CONVEYOR_ARD_OK;
}

bool conveyor_ard_is_running(void) {
    return belt_running;
}
