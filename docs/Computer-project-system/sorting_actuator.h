#ifndef SORTING_ACTUATOR_H
#define SORTING_ACTUATOR_H

/**
 * @file    sorting_actuator.h
 * @brief   MOD-07 — Sorting Actuator — Public Interface
 *
 * Controls the MG995 servo motor responsible for rotating the sorting
 * carousel to route products into either the accepted or rejected bin.
 *
 * Verified project wiring used by this interface:
 *   - Controller board: Arduino Uno
 *   - MG995 signal (orange) -> Arduino D9
 *   - MG995 VCC (red) -> LM2596 5V output
 *   - MG995 GND (brown) -> common ground
 *   - LM2596 input is fed from the shared 12V / 5A PSU
 *   - LM2596 output must be adjusted to about 5.0V before connecting
 *     the servo
 *   - A 100 uF electrolytic capacitor is placed across the servo
 *     5V and GND rails
 *   - Servo power does not come from the Arduino 5V pin
 *
 * Architecture (Arduino + Pi serial, matching MOD-06 and MOD-08):
 *
 *   [Rasp Pi]  MOD-09 command → Serial TX ("SORT_PASS\n" / "SORT_REJECT\n")
 *   [Arduino]  Serial RX → Servo PWM control → MG995 servo motor
 *
 * Scope boundaries (what this module does NOT own):
 *   - Defect classification logic           → MOD-03 (Defect Detection)
 *   - Sort decision (pass/reject)           → MOD-09 (System Logic)
 *   - IR trigger and product detection      → MOD-08 (Sensor Interface)
 *   - Conveyor belt motor control           → MOD-06 (Conveyor Control)
 *
 * Inter-Module Contract:
 *   MOD-09 (Pi)      --serial "SORT_*\n"-->  MOD-07 (Arduino)
 *   MOD-07 (Arduino)  --serial "SORT_OK\n"-->  MOD-09 (Pi)
 *   MOD-07 (Arduino)  --serial "SORT_READY\n"--> MOD-09 (Pi)
 *
 * Serial Port Sharing:
 *   MOD-06, MOD-07, and MOD-08 all communicate over a single USB serial
 *   link between the Pi and Arduino. MOD-09 (System Logic) acts as the
 *   serial multiplexer on the Pi side, routing commands and parsing
 *   responses by their prefix ("BELT_*", "SORT_*", "TRIGGER").
 *   This module MUST NOT open the serial port independently on the Pi —
 *   all serial I/O goes through MOD-09's shared serial handle.
 *
 * @author  Edip Zahit Güney
 * @date    2026-03-29
 * @version 0.4
 *
 * Changelog:
 *   v0.1 (2026-03-27) - Initial draft for bin-based carousel positioning.
 *   v0.2 (2026-03-28) - Merged dual-draft; unified naming, added
 *                        actuator_is_ready() and actuator_get_angle();
 *                        expanded status codes and Doxygen coverage.
 *   v0.3 (2026-03-29) - Updated inter-module contract to match verified
 *                        MOD-09 spec.
 *   v0.4 (2026-03-29) - Redesigned for Arduino+Pi serial architecture
 *                        matching MOD-06/MOD-08 pattern. MG995 servo.
 *                        Added two-part API (Arduino + Pi).
 */

#include <stdint.h>
#include <stdbool.h>

/* ================================================================ */
/*  COMMON TYPES                                                     */
/* ================================================================ */

/**
 * @brief Target bin selection for the sorting carousel.
 *
 * Passed by MOD-09 to actuator_pi_move_to_bin() after the defect
 * decision is made.
 */
typedef enum {
    BIN_ACCEPTED = 0,   /**< Route product to the accepted/normal output bin.    */
    BIN_REJECTED = 1    /**< Route product to the defective/reject output bin.   */
} actuator_bin_t;

/* ================================================================ */
/*  PART A — ARDUINO SIDE (MG995 Servo Control + Serial RX)         */
/* ================================================================ */

/* ---------- Arduino Constants ----------------------------------- */

#define ACTUATOR_SERVO_PIN        9       /**< Arduino digital pin → MG995 PWM signal   */
#define ACTUATOR_BIN_ACCEPTED_DEG 0       /**< Servo angle (°) for accepted-product bin  */
#define ACTUATOR_BIN_REJECTED_DEG 90      /**< Servo angle (°) for rejected/defect bin   */
#define ACTUATOR_SERIAL_BAUD      115200  /**< Must match Pi-side baud rate              */

/* ---------- Arduino Serial Commands ----------------------------- */

#define ACTUATOR_CMD_PASS     "SORT_PASS\n"    /**< Sort to accepted bin           */
#define ACTUATOR_CMD_REJECT   "SORT_REJECT\n"  /**< Sort to rejected bin           */
#define ACTUATOR_CMD_ACK      "SORT_OK\n"      /**< Acknowledgement response       */
#define ACTUATOR_CMD_READY    "SORT_READY\n"   /**< Servo reached target position  */

/* ---------- Arduino Status Codes -------------------------------- */

typedef enum {
    ACTUATOR_ARD_OK           =  0,   /**< Operation successful                    */
    ACTUATOR_ARD_ERR_INIT     = -1,   /**< Servo attach or Serial setup failed     */
    ACTUATOR_ARD_ERR_BAD_CMD  = -2,   /**< Unrecognized serial command             */
    ACTUATOR_ARD_ERR_BUSY     = -3    /**< Servo still moving from previous cmd    */
} actuator_ard_status_t;

/* ---------- Arduino API ----------------------------------------- */

/**
 * @brief  Attach the servo on ACTUATOR_SERVO_PIN and move to the
 *         home position (ACTUATOR_BIN_ACCEPTED_DEG).
 *         Open Serial at ACTUATOR_SERIAL_BAUD.
 *         The servo's power rail must be provided by the external
 *         LM2596 5V supply with shared ground.
 *
 * Call once in Arduino setup().
 *
 * @return ACTUATOR_ARD_OK on success, ACTUATOR_ARD_ERR_INIT on failure.
 */
actuator_ard_status_t actuator_ard_init(void);

/**
 * @brief  Read and parse incoming serial commands from Raspberry Pi.
 *
 * Supported commands:
 *   "SORT_PASS\n"    → move servo to ACTUATOR_BIN_ACCEPTED_DEG
 *   "SORT_REJECT\n"  → move servo to ACTUATOR_BIN_REJECTED_DEG
 *
 * Sends "SORT_OK\n" immediately after receiving a valid command.
 * Sends "SORT_READY\n" when the servo has physically reached the
 * target position.
 *
 * Call this in every iteration of Arduino loop().
 *
 * @note   On the real system, the Arduino main loop dispatches
 *         commands to MOD-06, MOD-07, and MOD-08 based on prefix.
 *
 * @return ACTUATOR_ARD_OK on success or no data available,
 *         ACTUATOR_ARD_ERR_BAD_CMD if unrecognized command received.
 */
actuator_ard_status_t actuator_ard_check_serial(void);

/**
 * @brief  Check if the servo has finished its last movement.
 *
 * @return true if the servo is at rest at its target angle,
 *         false if motion is still in progress.
 */
bool actuator_ard_is_ready(void);

/**
 * @brief  Read the current servo position in degrees.
 *
 * @return Current angle in degrees (0–180).
 */
uint8_t actuator_ard_get_angle(void);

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
 * The actuator_pi_* functions below accept a serial file descriptor
 * parameter (serial_fd) provided by MOD-09 rather than opening
 * the port themselves. This prevents conflicts with other modules.
 *
 * For standalone testing, pass -1 to have this function open
 * /dev/ttyACM0 internally.
 */

/* ---------- Pi Constants ---------------------------------------- */

#define ACTUATOR_PI_SERIAL_DEV     "/dev/ttyACM0" /**< Default Arduino serial device  */
#define ACTUATOR_PI_BAUD           115200          /**< Must match Arduino baud rate   */
#define ACTUATOR_PI_ACK_TIMEOUT_MS 500             /**< Timeout for Arduino ACK (ms)   */
#define ACTUATOR_PI_MOVE_TIMEOUT_MS 1000           /**< Timeout for servo movement (ms)*/

/* ---------- Pi Status Codes ------------------------------------- */

typedef enum {
    ACTUATOR_PI_OK            =  0,   /**< Operation successful                    */
    ACTUATOR_PI_ERR_INIT      = -1,   /**< Serial port open/config failed          */
    ACTUATOR_PI_ERR_NOT_INIT  = -2,   /**< Called before actuator_pi_init()        */
    ACTUATOR_PI_ERR_NULL_PTR  = -3,   /**< NULL pointer argument                   */
    ACTUATOR_PI_ERR_TIMEOUT   = -4,   /**< No acknowledgement from Arduino         */
    ACTUATOR_PI_ERR_STALL     = -5    /**< Servo did not reach target in time       */
} actuator_pi_status_t;

/* ---------- Pi API ---------------------------------------------- */

/**
 * @brief  Initialize the actuator module with a shared serial file
 *         descriptor provided by MOD-09.
 *
 * For standalone testing, pass -1 to have this function open
 * ACTUATOR_PI_SERIAL_DEV internally.
 *
 * Must be called before any other actuator_pi_* function.
 *
 * @param  serial_fd  Shared serial file descriptor from MOD-09,
 *                    or -1 for standalone mode.
 * @return ACTUATOR_PI_OK on success, ACTUATOR_PI_ERR_INIT on failure.
 */
actuator_pi_status_t actuator_pi_init(int serial_fd);

/**
 * @brief  Command the carousel to move to the specified bin.
 *
 * Sends "SORT_PASS\n" or "SORT_REJECT\n" to Arduino.
 * Waits for "SORT_OK\n" acknowledgement within ACTUATOR_PI_ACK_TIMEOUT_MS.
 *
 * Called by MOD-09 when it transitions into LOGIC_STATE_SORTING.
 *
 * AI inspection result mapping (performed by MOD-09 before calling this function):
 *   is_defective == true  → BIN_REJECTED
 *   is_defective == false → BIN_ACCEPTED
 *
 * @param  target  The destination bin (BIN_ACCEPTED or BIN_REJECTED).
 * @return ACTUATOR_PI_OK on success,
 *         ACTUATOR_PI_ERR_NOT_INIT if actuator_pi_init() was not called,
 *         ACTUATOR_PI_ERR_TIMEOUT if Arduino does not acknowledge.
 *         On any non-OK return, MOD-09 must transition to LOGIC_STATE_ERROR.
 */
actuator_pi_status_t actuator_pi_move_to_bin(actuator_bin_t target);

/**
 * @brief  Query whether the servo has finished its last movement.
 *
 * Returns a locally cached status. MOD-09 should update this cache
 * by calling actuator_pi_process_message() when it reads "SORT_READY\n"
 * from the shared serial port.
 *
 * MOD-09 polls this inside logic_run_tick() during LOGIC_STATE_SORTING,
 * after the LOGIC_SORT_HOLD_MS (500 ms) hold period has elapsed.
 *
 * @param  out_ready  Pointer to store the result (true = servo at rest).
 * @return ACTUATOR_PI_OK on success,
 *         ACTUATOR_PI_ERR_NULL_PTR if out_ready is NULL.
 */
actuator_pi_status_t actuator_pi_is_ready(bool *out_ready);

/**
 * @brief  Process a serial message received by MOD-09's dispatcher.
 *
 * MOD-09 reads lines from the shared serial port. When it receives
 * a line starting with "SORT_", it calls this function to let MOD-07
 * update its internal state (e.g., mark servo as ready on "SORT_READY\n").
 *
 * @param  message  Null-terminated string received from serial.
 * @return ACTUATOR_PI_OK if message was processed,
 *         ACTUATOR_PI_ERR_NOT_INIT if not initialized.
 */
actuator_pi_status_t actuator_pi_process_message(const char *message);

/**
 * @brief  Read the last-known servo angle in degrees (cached on Pi side).
 *
 * Useful for diagnostics and status reporting to MOD-04 (Web Backend).
 *
 * @return Current angle in degrees (0–180), based on last command sent.
 */
uint8_t actuator_pi_get_angle(void);

/**
 * @brief  Release internal state. In standalone mode, closes the serial
 *         port. In shared mode, only clears internal state.
 *
 * Should be called by MOD-09 when it enters LOGIC_STATE_ERROR (value: 4)
 * or during graceful shutdown.
 */
void actuator_pi_deinit(void);

#endif /* SORTING_ACTUATOR_H */
