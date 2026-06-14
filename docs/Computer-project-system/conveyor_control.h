#ifndef MODULE_CONVEYOR_H
#define MODULE_CONVEYOR_H

/**
 * @file    conveyor_control.h
 * @brief   MOD-06 — Conveyor Control — Public Interface
 *
 * This module owns the low-level hardware control of the NEMA 17
 * stepper motor driving the conveyor belt via a DRV8825 driver:
 *
 * Verified project wiring used by this interface:
 *   - Controller board: Arduino Uno
 *   - DRV8825 DIR    -> Arduino D2
 *   - DRV8825 STEP   -> Arduino D3
 *   - DRV8825 ENABLE -> Arduino D5
 *   - DRV8825 RESET and SLEEP are tied to Arduino 5V
 *   - DRV8825 VMOT is powered from the external 12V / 5A PSU
 *   - A 100 uF electrolytic capacitor is placed across VMOT and GND
 *     close to the DRV8825 board
 *   - Motor model: NEMA 17 17HS4401
 *   - Coil mapping: A1=Red, A2=Blue, B1=Black, B2=Green
 *   - All grounds are shared with the Arduino, LM2596, servo, IR sensor,
 *     and Raspberry Pi USB link
 *   - Driver current limit was adjusted to about 700 mV VREF
 *     (approximately 1.4 A limit)
 *
 *   [Rasp Pi]  MOD-09 command → Serial TX ("BELT_START\n" / "BELT_STOP\n")
 *   [Arduino]  Serial RX → DRV8825 STEP/DIR GPIO → NEMA 17 stepper motor
 *
 * Scope boundaries (what this module does NOT own):
 *   - IR sensor trigger detection            → MOD-08 (Sensor Interface)
 *   - Sorting servo actuation                → MOD-07 (Sorting Actuator)
 *   - Image capture and CV inference          → MOD-01 (Image Acquisition)
 *   - "PASS\n" / "DEFECT\n" serial responses → MOD-09 (System Logic)
 *
 * Inter-Module Contract:
 *   MOD-09 (Pi)      --serial "BELT_*\n"--> MOD-06 (Arduino)
 *   MOD-06 (Arduino)  --serial "BELT_OK\n"--> MOD-09 (Pi)
 *
 * Serial Port Sharing:
 *   MOD-06, MOD-07, and MOD-08 all communicate over a single USB serial
 *   link between the Pi and Arduino. MOD-09 (System Logic) acts as the
 *   serial multiplexer on the Pi side, routing commands and parsing
 *   responses by their prefix ("BELT_*", "SORT_*", "TRIGGER").
 *   This module MUST NOT open the serial port independently on the Pi —
 *   all serial I/O goes through MOD-09's shared serial handle.
 *
 * @author  Husniddin Ramazanov
 * @date    2026-03-29
 * @version 0.4
 *
 * Changelog:
 *   v0.1 (2026-03-27) - Initial draft for DC motor with pigpio (Pi-only).
 *   v0.2 (2026-03-29) - Redesigned for Arduino+Pi serial architecture
 *                        with NEMA 17 stepper + DRV8825 driver.
 *   v0.3 (2026-03-29) - Added full two-part API, constants, error codes,
 *                        and inter-module contract.
 *   v0.4 (2026-03-29) - Added BELT_DIR command, clarified shared serial
 *                        port design, fixed is_running semantics.
 */

#include <stdint.h>
#include <stdbool.h>

/* ================================================================ */
/*  COMMON TYPES                                                     */
/* ================================================================ */

/**
 * @brief  Belt direction selection.
 */
typedef enum
{
    CONVEYOR_FORWARD = 0, /**< Objects move toward sorting gate (default) */
    CONVEYOR_REVERSE = 1  /**< Objects move in reverse direction          */
} conveyor_dir_t;

/* ================================================================ */
/*  PART A — ARDUINO SIDE (DRV8825 Stepper Control + Serial RX)     */
/* ================================================================ */

/* ---------- Arduino Constants ----------------------------------- */

#define CONVEYOR_STEP_PIN 3         /**< Arduino digital pin → DRV8825 STEP    */
#define CONVEYOR_DIR_PIN 2          /**< Arduino digital pin → DRV8825 DIR     */
#define CONVEYOR_ENABLE_PIN 5       /**< Arduino digital pin → DRV8825 ENABLE  */
#define CONVEYOR_DEFAULT_SPEED 1000 /**< Default step interval in µs (1 ms)    */
#define CONVEYOR_MIN_SPEED_US 200   /**< Minimum step interval (fastest safe)  */
#define CONVEYOR_MAX_SPEED_US 5000  /**< Maximum step interval (slowest)       */
#define CONVEYOR_SERIAL_BAUD 115200 /**< Must match Pi-side baud rate           */

/* ---------- Arduino Serial Commands ----------------------------- */

#define CONVEYOR_CMD_START "BELT_START\n"    /**< Start belt command           */
#define CONVEYOR_CMD_STOP "BELT_STOP\n"      /**< Stop belt command            */
#define CONVEYOR_CMD_SPEED_PFX "BELT_SPEED:" /**< Speed command prefix         */
#define CONVEYOR_CMD_DIR_PFX "BELT_DIR:"     /**< Direction command prefix     */
#define CONVEYOR_CMD_ACK "BELT_OK\n"         /**< Acknowledgement response     */

/* ---------- Arduino Status Codes -------------------------------- */

typedef enum
{
    CONVEYOR_ARD_OK = 0,               /**< Operation successful                  */
    CONVEYOR_ARD_ERR_INIT = -1,        /**< GPIO or Serial setup failed           */
    CONVEYOR_ARD_ERR_NOT_RUNNING = -2, /**< Command requires belt to be running   */
    CONVEYOR_ARD_ERR_BAD_CMD = -3      /**< Unrecognized serial command            */
} conveyor_ard_status_t;

/* ---------- Arduino API ----------------------------------------- */

/**
 * @brief  Initialize STEP, DIR, and ENABLE pins as OUTPUT.
 *         Open Serial at CONVEYOR_SERIAL_BAUD.
 *         DRV8825 ENABLE is set LOW (driver active).
 *         DIR pin is set to CONVEYOR_FORWARD by default.
 *         RESET and SLEEP must already be tied HIGH to Arduino 5V
 *         in the external wiring.
 *
 * Call once in Arduino setup().
 *
 * @return CONVEYOR_ARD_OK on success, CONVEYOR_ARD_ERR_INIT on failure.
 */
conveyor_ard_status_t conveyor_ard_init(void);

/**
 * @brief  Generate the next step pulse if the belt is running and
 *         the configured step interval has elapsed.
 *
 * Call this in every iteration of Arduino loop(). Uses micros()
 * for timing. No-op if belt is stopped.
 *
 * @return CONVEYOR_ARD_OK if a step was generated or belt is idle,
 *         CONVEYOR_ARD_ERR_NOT_RUNNING if explicitly queried while stopped.
 */
conveyor_ard_status_t conveyor_ard_update(void);

/**
 * @brief  Read and parse incoming serial commands from Raspberry Pi.
 *
 * Supported commands:
 *   "BELT_START\n"       → start belt at current speed & direction
 *   "BELT_STOP\n"        → stop belt immediately
 *   "BELT_SPEED:xxx\n"   → set step interval to xxx microseconds
 *   "BELT_DIR:0\n"       → set direction to FORWARD
 *   "BELT_DIR:1\n"       → set direction to REVERSE
 *
 * Sends "BELT_OK\n" as acknowledgement after each valid command.
 *
 * Call this in every iteration of Arduino loop().
 *
 * @note   On the real system, this function reads from the shared
 *         Serial line. The Arduino main loop is responsible for
 *         dispatching commands to MOD-06, MOD-07, and MOD-08 based
 *         on the command prefix.
 *
 * @return CONVEYOR_ARD_OK on success or no data available,
 *         CONVEYOR_ARD_ERR_BAD_CMD if unrecognized command received.
 */
conveyor_ard_status_t conveyor_ard_check_serial(void);

/**
 * @brief  Check if the belt motor is currently active.
 *
 * @return true if the belt is running, false otherwise.
 */
bool conveyor_ard_is_running(void);

/* ================================================================ */
/*  PART B — RASPBERRY PI SIDE (Serial Command TX + Status Query)   */
/* ================================================================ */

/*
 * IMPORTANT — Shared Serial Port Design:
 *
 * On the physical system, MOD-06, MOD-07, and MOD-08 all share a
 * single USB serial connection (/dev/ttyACM0) between the Pi and
 * Arduino. MOD-09 (System Logic) owns the serial file descriptor
 * and acts as the multiplexer.
 *
 * The conveyor_pi_* functions below accept a serial file descriptor
 * parameter (serial_fd) provided by MOD-09 rather than opening
 * the port themselves. This prevents conflicts with other modules.
 *
 * For standalone testing, pass a file descriptor opened with:
 *   int fd = open("/dev/ttyACM0", O_RDWR | O_NOCTTY);
 */

/* ---------- Pi Constants ---------------------------------------- */

#define CONVEYOR_PI_SERIAL_DEV "/dev/ttyACM0" /**< Default Arduino serial device  */
#define CONVEYOR_PI_BAUD 115200               /**< Must match Arduino baud rate   */
#define CONVEYOR_PI_ACK_TIMEOUT_MS 500        /**< Timeout for Arduino ACK (ms)   */

/* ---------- Pi Status Codes ------------------------------------- */

typedef enum
{
    CONVEYOR_PI_OK = 0,              /**< Operation successful                   */
    CONVEYOR_PI_ERR_INIT = -1,       /**< Serial port open/config failed         */
    CONVEYOR_PI_ERR_NOT_INIT = -2,   /**< Called before conveyor_pi_init()       */
    CONVEYOR_PI_ERR_NULL_PTR = -3,   /**< NULL pointer argument                  */
    CONVEYOR_PI_ERR_TIMEOUT = -4,    /**< No acknowledgement from Arduino        */
    CONVEYOR_PI_ERR_SPEED_RANGE = -5 /**< Speed value outside valid range        */
} conveyor_pi_status_t;

/* ---------- Pi API ---------------------------------------------- */

/**
 * @brief  Initialize the conveyor module with a shared serial file
 *         descriptor provided by MOD-09.
 *
 * For standalone testing, pass -1 to have this function open
 * CONVEYOR_PI_SERIAL_DEV internally.
 *
 * Must be called before any other conveyor_pi_* function.
 *
 * @param  serial_fd  Shared serial file descriptor from MOD-09,
 *                    or -1 for standalone mode.
 * @return CONVEYOR_PI_OK on success, CONVEYOR_PI_ERR_INIT on failure.
 */
conveyor_pi_status_t conveyor_pi_init(int serial_fd);

/**
 * @brief  Start the conveyor belt at the specified speed and direction.
 *
 * Sends "BELT_DIR:x\n" followed by "BELT_SPEED:xxx\n" and
 * "BELT_START\n" to Arduino.
 * Waits for "BELT_OK\n" acknowledgement within CONVEYOR_PI_ACK_TIMEOUT_MS.
 *
 * @param  speed_us  Step interval in microseconds. Must be between
 *                   CONVEYOR_MIN_SPEED_US and CONVEYOR_MAX_SPEED_US.
 * @param  dir       Belt direction (CONVEYOR_FORWARD or CONVEYOR_REVERSE).
 * @return CONVEYOR_PI_OK on success,
 *         CONVEYOR_PI_ERR_SPEED_RANGE if speed is out of bounds,
 *         CONVEYOR_PI_ERR_TIMEOUT if Arduino does not acknowledge.
 */
conveyor_pi_status_t conveyor_pi_start(uint16_t speed_us, conveyor_dir_t dir);

/**
 * @brief  Stop the conveyor belt.
 *
 * Sends "BELT_STOP\n" to Arduino. Waits for acknowledgement.
 *
 * @return CONVEYOR_PI_OK on success,
 *         CONVEYOR_PI_ERR_TIMEOUT if Arduino does not acknowledge.
 */
conveyor_pi_status_t conveyor_pi_stop(void);

/**
 * @brief  Update belt speed without stopping the motor.
 *
 * Sends "BELT_SPEED:xxx\n" to Arduino. The change takes effect
 * on the next step pulse.
 *
 * @param  speed_us  New step interval in microseconds.
 * @return CONVEYOR_PI_OK on success,
 *         CONVEYOR_PI_ERR_SPEED_RANGE if speed is out of bounds.
 */
conveyor_pi_status_t conveyor_pi_set_speed(uint16_t speed_us);

/**
 * @brief  Change belt direction without stopping the motor.
 *
 * Sends "BELT_DIR:x\n" to Arduino where x is 0 (forward) or
 * 1 (reverse). Direction change takes effect on the next step pulse.
 *
 * @param  dir  New belt direction.
 * @return CONVEYOR_PI_OK on success,
 *         CONVEYOR_PI_ERR_TIMEOUT if Arduino does not acknowledge.
 */
conveyor_pi_status_t conveyor_pi_set_direction(conveyor_dir_t dir);

/**
 * @brief  Check whether the belt is currently running.
 *
 * Returns a locally cached status updated by the last start/stop
 * command. Does NOT perform a serial round-trip to Arduino.
 *
 * @param  out_running  Pointer to store the result (true = running).
 * @return CONVEYOR_PI_OK on success,
 *         CONVEYOR_PI_ERR_NULL_PTR if out_running is NULL.
 */
conveyor_pi_status_t conveyor_pi_is_running(bool *out_running);

/**
 * @brief  Close the serial port (standalone mode only).
 *
 * If initialized with a shared file descriptor from MOD-09,
 * this function only clears internal state — it does NOT close
 * the shared descriptor.
 *
 * After this call, conveyor_pi_init() must be called again to
 * use any conveyor_pi_* function.
 */
void conveyor_pi_deinit(void);

#endif /* MODULE_CONVEYOR_H */
