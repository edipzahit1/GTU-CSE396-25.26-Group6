/**
 * @file actuator_ard.h
 * @brief MOD-07 — Sorting Actuator (Arduino Side)
 *
 * Controls the MG995 servo motor that rotates the sorting carousel
 * to direct products into accepted (0°) or rejected (90°) bins.
 *
 * Owner: Edip Zahit Guney (220104004042)
 * CSE396 — Group 6
 */

#ifndef ACTUATOR_ARD_H
#define ACTUATOR_ARD_H

#include <Arduino.h>
#include <Servo.h>

/* ──────────────────── Status Codes ──────────────────── */

typedef int actuator_ard_status_t;

#define ACTUATOR_ARD_OK           0
#define ACTUATOR_ARD_ERR_INIT    -1
#define ACTUATOR_ARD_ERR_BAD_CMD -2
#define ACTUATOR_ARD_ERR_BUSY    -3

/* ──────────────────── Constants ──────────────────── */

#define ACTUATOR_SERVO_PIN          9    /* Arduino PWM pin for MG995     */
#define ACTUATOR_BIN_ACCEPTED_DEG   0    /* Servo angle: accepted bin     */
#define ACTUATOR_BIN_REJECTED_DEG   90   /* Servo angle: rejected bin     */
#define ACTUATOR_SERIAL_BAUD        115200
#define ACTUATOR_SETTLE_DELAY_MS    300  /* Time for servo to reach angle */

/* ──────────────────── API Functions ──────────────────── */

/**
 * @brief Initialize servo on pin 9, home to 0° (accepted bin)
 */
actuator_ard_status_t actuator_ard_init(void);

/**
 * @brief Check serial for SORT_* commands and actuate servo
 */
actuator_ard_status_t actuator_ard_check_serial(void);

/**
 * @brief Check if servo is at rest (not moving)
 */
bool actuator_ard_is_ready(void);

/**
 * @brief Get current servo angle
 */
uint8_t actuator_ard_get_angle(void);

#endif /* ACTUATOR_ARD_H */
