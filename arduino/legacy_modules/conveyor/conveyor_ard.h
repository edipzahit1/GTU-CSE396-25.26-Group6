/**
 * @file conveyor_ard.h
 * @brief MOD-06 — Conveyor Belt Control (Arduino Side)
 *
 * Drives the NEMA 17 stepper motor via DRV8825 driver.
 * Receives BELT_* commands over serial from the Raspberry Pi.
 *
 * Owner: Husniddin Ramazanov (200104004802)
 * CSE396 — Group 6
 */

#ifndef CONVEYOR_ARD_H
#define CONVEYOR_ARD_H

#include <Arduino.h>

/* ──────────────────── Status Codes ──────────────────── */

typedef int conveyor_ard_status_t;

#define CONVEYOR_ARD_OK               0
#define CONVEYOR_ARD_ERR_INIT        -1
#define CONVEYOR_ARD_ERR_NOT_RUNNING -2
#define CONVEYOR_ARD_ERR_BAD_CMD     -3

/* ──────────────────── Constants ──────────────────── */

#define CONVEYOR_STEP_PIN       3     /* Arduino pin → DRV8825 STEP    */
#define CONVEYOR_DIR_PIN        2     /* Arduino pin → DRV8825 DIR     */
#define CONVEYOR_ENABLE_PIN     5     /* Arduino pin → DRV8825 ENABLE  */
#define CONVEYOR_DEFAULT_SPEED  1000  /* Default step interval (µs)    */
#define CONVEYOR_MIN_SPEED_US   200   /* Minimum (fastest) interval    */
#define CONVEYOR_MAX_SPEED_US   5000  /* Maximum (slowest) interval    */
#define CONVEYOR_SERIAL_BAUD    115200

/* ──────────────────── API Functions ──────────────────── */

/**
 * @brief Initialize stepper pins and set ENABLE HIGH (motor disabled)
 */
conveyor_ard_status_t conveyor_ard_init(void);

/**
 * @brief Generate one step pulse if belt is running and interval has elapsed
 *        Call this in every loop() iteration
 */
conveyor_ard_status_t conveyor_ard_update(void);

/**
 * @brief Check serial for BELT_* commands and parse them
 *        Call this in every loop() iteration
 */
conveyor_ard_status_t conveyor_ard_check_serial(void);

/**
 * @brief Check if belt is currently running
 */
bool conveyor_ard_is_running(void);

#endif /* CONVEYOR_ARD_H */
