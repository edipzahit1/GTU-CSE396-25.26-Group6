/**
 * @file sensor_ard.h
 * @brief MOD-08 — IR Sensor Interface (Arduino Side)
 *
 * Reads the IR obstacle sensor, debounces the signal, and sends
 * "TRIGGER\n" over serial when a product is detected.
 *
 * Owner: Qais Waseem Mohammad Qasho' (210104004817)
 * CSE396 — Group 6
 */

#ifndef SENSOR_ARD_H
#define SENSOR_ARD_H

#include <Arduino.h>

/* ──────────────────── Status Codes ──────────────────── */

typedef int sensor_ard_status_t;

#define SENSOR_ARD_OK              0
#define SENSOR_ARD_ERR_INIT       -1
#define SENSOR_ARD_ERR_DEBOUNCE   -2

/* ──────────────────── Constants ──────────────────── */

#define SENSOR_IR_PIN          4       /* Arduino digital pin for IR sensor */
#define SENSOR_DEBOUNCE_MS     50      /* Debounce window (ms)             */
#define SENSOR_SERIAL_BAUD     115200  /* Must match Pi side               */
#define SENSOR_TRIGGER_MSG     "TRIGGER"

/* ──────────────────── API Functions ──────────────────── */

/**
 * @brief Initialize IR sensor pin and serial
 * @return SENSOR_ARD_OK on success
 */
sensor_ard_status_t sensor_ard_init(void);

/**
 * @brief Poll the IR sensor with debouncing
 *        Sends "TRIGGER\n" over serial if valid detection
 * @return SENSOR_ARD_OK if trigger sent,
 *         SENSOR_ARD_ERR_DEBOUNCE if within debounce window
 */
sensor_ard_status_t sensor_ard_poll(void);

/**
 * @brief Raw IR pin read without debounce (diagnostics only)
 * @return true if object detected (pin LOW for most IR sensors)
 */
bool sensor_ard_raw_read(void);

#endif /* SENSOR_ARD_H */
