#ifndef MODULE_SENSOR_H
#define MODULE_SENSOR_H

/**
 * @file    sensor_interface.h
 * @brief   MOD-08 — IR Sensor Interface — Public Interface
 *
 * This module owns the full product-detection trigger pipeline:
 *
 * Verified project wiring used by this interface:
 *   - Controller board: Arduino Uno
 *   - IR sensor OUT -> Arduino D4
 *   - IR sensor VCC -> Arduino 5V
 *   - IR sensor GND -> common ground
 *   - Sensor board pin order must be checked from the printed labels
 *     on the module, because physical left/right order can vary
 *
 *   [Arduino]  IR Sensor GPIO → debounce → Serial TX ("TRIGGER\n")
 *   [Rasp Pi]  Serial RX ("TRIGGER\n") → callback notification to MOD-09
 *
 * Scope boundaries (what this module does NOT own):
 *   - "PASS\n" / "DEFECT\n" serial responses   → MOD-09 (System Logic)
 *   - Servo actuation on sort decision          → MOD-07 (Sorting Actuator)
 *   - Conveyor motor control                    → MOD-06 (Conveyor Control)
 *   - Image capture logic                       → MOD-01 (Image Acquisition)
 *
 * Inter-Module Contract:
 *   MOD-08 (Arduino) --serial "TRIGGER\n"--> MOD-08 (Pi)
 *   MOD-08 (Pi)      --callback-----------> MOD-09 (System Logic)
 *
 * Serial Port Sharing:
 *   MOD-06, MOD-07, and MOD-08 all communicate over a single USB serial
 *   link between the Pi and Arduino. MOD-09 (System Logic) acts as the
 *   serial multiplexer on the Pi side, routing commands and parsing
 *   responses by their prefix ("BELT_*", "SORT_*", "TRIGGER").
 *   This module MUST NOT open the serial port independently on the Pi —
 *   all serial I/O goes through MOD-09's shared serial handle.
 *
 * @author  Qais Waseem M. Qasho'
 * @date    2026-03-29
 * @version 0.4
 *
 * Changelog:
 *   v0.1 (2026-03-27) - Initial draft for GPIO-based interrupt detection.
 *   v0.2 (2026-03-28) - Added event metadata and enable/disable API.
 *   v0.3 (2026-03-28) - Redesigned for Arduino+Pi serial architecture.
 *                        Split into Arduino-side and Pi-side interfaces.
 *   v0.4 (2026-03-29) - Added shared serial_fd parameter to Pi-side init
 *                        matching MOD-06 pattern. Added process_message().
 */

#include <stdint.h>
#include <stdbool.h>

/* ================================================================ */
/*  PART A — ARDUINO SIDE (IR Sensor Read + Serial Transmit)        */
/* ================================================================ */

/* ---------- Arduino Constants ----------------------------------- */

#define SENSOR_IR_PIN           4       /**< Arduino digital pin for IR sensor     */
#define SENSOR_DEBOUNCE_MS      50      /**< Debounce window to reject noise (ms)  */
#define SENSOR_SERIAL_BAUD      115200  /**< Must match Pi-side baud rate           */
#define SENSOR_TRIGGER_MSG      "TRIGGER\n"  /**< Exact string sent over serial    */

/* ---------- Arduino Status Codes -------------------------------- */

typedef enum {
    SENSOR_ARD_OK            =  0,   /**< Operation successful                    */
    SENSOR_ARD_ERR_INIT      = -1,   /**< GPIO or Serial setup failed             */
    SENSOR_ARD_ERR_DEBOUNCE  = -2    /**< Trigger rejected (within debounce)      */
} sensor_ard_status_t;

/* ---------- Arduino API ----------------------------------------- */

/**
 * @brief  Initialize the IR sensor pin as INPUT and open Serial at
 *         SENSOR_SERIAL_BAUD.
 *
 * Call once in Arduino setup().
 *
 * @return SENSOR_ARD_OK on success, SENSOR_ARD_ERR_INIT on failure.
 */
sensor_ard_status_t sensor_ard_init(void);

/**
 * @brief  Poll the IR sensor and send "TRIGGER\n" if a valid
 *         (debounced) detection occurs.
 *
 * Call this in every iteration of Arduino loop(). Internally tracks
 * the last trigger time and ignores repeated signals within
 * SENSOR_DEBOUNCE_MS.
 *
 * @return SENSOR_ARD_OK if trigger was sent,
 *         SENSOR_ARD_ERR_DEBOUNCE if rejected by debounce filter.
 */
sensor_ard_status_t sensor_ard_poll(void);

/**
 * @brief  Read the raw (unfiltered) state of the IR sensor pin.
 *
 * Useful for diagnostics only — does NOT send any serial message.
 *
 * @return true if an object is currently blocking the IR beam.
 */
bool sensor_ard_raw_read(void);


/* ================================================================ */
/*  PART B — RASPBERRY PI SIDE (Serial Receive + Callback)          */
/* ================================================================ */

/* ---------- Pi Constants ---------------------------------------- */

#define SENSOR_PI_SERIAL_DEV    "/dev/ttyACM0"  /**< Default Arduino serial device */
#define SENSOR_PI_BAUD          115200           /**< Must match Arduino baud rate  */
#define SENSOR_PI_READ_TIMEOUT_MS  100           /**< Serial read timeout (ms)      */

/* ---------- Pi Status Codes ------------------------------------- */

typedef enum {
    SENSOR_PI_OK             =  0,   /**< Operation successful                    */
    SENSOR_PI_ERR_INIT       = -1,   /**< Serial port open/config failed          */
    SENSOR_PI_ERR_NOT_INIT   = -2,   /**< Called before sensor_pi_init()          */
    SENSOR_PI_ERR_NULL_PTR   = -3,   /**< NULL pointer argument                   */
    SENSOR_PI_ERR_TIMEOUT    = -4    /**< No trigger received within timeout      */
} sensor_pi_status_t;

/* ---------- Pi Event Metadata ----------------------------------- */

/**
 * @brief  Metadata attached to each received trigger event.
 *
 * Provided to MOD-09 (System Logic) via callback so it can
 * coordinate MOD-01 image capture with a specific event.
 */
typedef struct {
    uint32_t event_id;        /**< Incremental counter (resets on init)           */
    uint64_t timestamp_us;    /**< Microseconds since sensor_pi_init()            */
} sensor_event_t;

/* ---------- Pi Callback Type ------------------------------------ */

/**
 * @brief  Callback invoked when a valid "TRIGGER\n" is received.
 *
 * @param  event  Metadata for this detection. Pointer valid only
 *                during callback execution — copy if needed.
 *
 * @note   Called from the serial listener thread. Implementation
 *         should be fast (set a flag / enqueue work for MOD-09).
 */
typedef void (*sensor_trigger_cb_t)(const sensor_event_t *event);

/* ---------- Pi API ---------------------------------------------- */

/**
 * @brief  Initialize the sensor module with a shared serial file
 *         descriptor provided by MOD-09.
 *
 * For standalone testing, pass -1 to have this function open
 * SENSOR_PI_SERIAL_DEV internally and start a background listener
 * thread.
 *
 * In shared mode (serial_fd >= 0), no listener thread is started.
 * MOD-09 reads from the shared serial port and calls
 * sensor_pi_process_message() when it receives a "TRIGGER" line.
 *
 * Must be called before any other sensor_pi_* function.
 *
 * @param  serial_fd  Shared serial file descriptor from MOD-09,
 *                    or -1 for standalone mode.
 * @return SENSOR_PI_OK on success, SENSOR_PI_ERR_INIT on failure.
 */
sensor_pi_status_t sensor_pi_init(int serial_fd);

/**
 * @brief  Register a callback for trigger events from Arduino.
 *
 * Only one callback is active at a time. Calling again replaces
 * the previous one. Pass NULL to clear.
 *
 * @param  cb  Function to call when "TRIGGER\n" is received.
 * @return SENSOR_PI_OK on success,
 *         SENSOR_PI_ERR_NOT_INIT if not initialized.
 */
sensor_pi_status_t sensor_pi_set_callback(sensor_trigger_cb_t cb);

/**
 * @brief  Temporarily ignore incoming trigger messages.
 *
 * Useful when MOD-09 enters STATE_SORTING or STATE_ERROR.
 * Messages received while disabled are silently discarded.
 *
 * @return SENSOR_PI_OK on success.
 */
sensor_pi_status_t sensor_pi_disable(void);

/**
 * @brief  Resume processing trigger messages after a disable call.
 *
 * @return SENSOR_PI_OK on success.
 */
sensor_pi_status_t sensor_pi_enable(void);

/**
 * @brief  Get the total number of valid triggers received since init.
 *
 * @param  out_count  Pointer to store the count.
 * @return SENSOR_PI_OK on success, SENSOR_PI_ERR_NULL_PTR if NULL.
 */
sensor_pi_status_t sensor_pi_get_event_count(uint32_t *out_count);

/**
 * @brief  Process a serial message received by MOD-09's dispatcher.
 *
 * In shared serial mode, MOD-09 reads lines from the shared serial
 * port. When it receives "TRIGGER\n", it calls this function so
 * MOD-08 can generate event metadata and invoke the registered
 * callback.
 *
 * @return SENSOR_PI_OK if trigger was processed,
 *         SENSOR_PI_ERR_NOT_INIT if not initialized.
 */
sensor_pi_status_t sensor_pi_process_message(const char *message);

/**
 * @brief  Stop the listener thread (standalone mode) and close the
 *         serial port. In shared mode, only clears internal state.
 *
 * After this call, sensor_pi_init() must be called again to
 * use any sensor_pi_* function.
 */
void sensor_pi_deinit(void);

#endif /* MODULE_SENSOR_H */
