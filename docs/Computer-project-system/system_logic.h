#ifndef MODULE_SYSTEM_LOGIC_H
#define MODULE_SYSTEM_LOGIC_H

/**
 * @file    system_logic.h
 * @brief   MOD-09 - System Logic - Public Interface
 *
 * Receives the AI inspection result from MOD-03, triggers MOD-07 sort
 * commands, and sends log_entry_t to MOD-04.
 *
 * Serial Port Ownership:
 *   MOD-09 owns the serial file descriptor (/dev/ttyACM0) and acts as
 *   the multiplexer. It reads incoming lines and dispatches them by
 *   prefix to the appropriate module:
 *     "BELT_*"   -> conveyor_pi_* (MOD-06)
 *     "SORT_*"   -> actuator_pi_process_message() (MOD-07)
 *     "TRIGGER"  -> sensor_pi_process_message() (MOD-08)
 *
 * Callback Registration (MOD-08):
 *   logic_on_trigger() takes void and returns logic_status_t, but
 *   sensor_trigger_cb_t expects (const sensor_event_t *) -> void.
 *   Use a thin wrapper - do NOT cast logic_on_trigger directly:
 *
 *     static void trigger_wrapper(const sensor_event_t *event) {
 *         (void)event;
 *         logic_on_trigger();
 *     }
 *     sensor_pi_set_callback(trigger_wrapper);
 *
 * @author  Sultan Azize Kuru
 * @date    2026-03-29
 * @version 0.3
 *
 * Changelog:
 *   v0.1 (2026-03-28) - Initial draft.
 *   v0.2 (2026-03-29) - Added serial multiplexer docs and callback wrapper pattern.
 *   v0.3 (2026-05-16) - Updated from color-threshold pipeline to AI cube inspection.
 */

#include <stdbool.h>
#include <stdint.h>

/* ================================================================ */
/*  CONSTANTS                                                       */
/* ================================================================ */

#define LOGIC_CV_TIMEOUT_MS  5000
#define LOGIC_SORT_HOLD_MS   500

/* ================================================================ */
/*  DATA TYPES                                                      */
/* ================================================================ */

typedef enum {
    LOGIC_OK                =  0,
    LOGIC_ERR_INIT          = -1,
    LOGIC_ERR_NOT_INIT      = -2,
    LOGIC_ERR_NULL_PTR      = -3,
    LOGIC_ERR_BUSY          = -4,
    LOGIC_ERR_TIMEOUT       = -5,
    LOGIC_ERR_INVALID_STATE = -6
} logic_status_t;

typedef enum {
    LOGIC_STATE_IDLE      = 0,
    LOGIC_STATE_CAPTURING = 1,
    LOGIC_STATE_DECIDING  = 2,
    LOGIC_STATE_SORTING   = 3,
    LOGIC_STATE_ERROR     = 4
} logic_state_t;

typedef enum {
    LOGIC_SORT_PASS   = 0,
    LOGIC_SORT_DEFECT = 1
} logic_sort_decision_t;

/* Sent to MOD-04 via REST API after each inspected cube. */
typedef struct {
    uint32_t product_id;
    logic_sort_decision_t decision;
    uint32_t timestamp_ms;
} log_entry_t;

/* ================================================================ */
/*  PUBLIC FUNCTIONS                                                */
/* ================================================================ */

/* Initialize the system logic module. */
logic_status_t logic_init(void);

/* Shut down the system logic module. */
void logic_deinit(void);

/* Handle a product-detection trigger from MOD-08. */
logic_status_t logic_on_trigger(void);

/* Receive AI inspection result from MOD-03.
 * is_defective is true if the AI model classifies the cube as bad.
 */
logic_status_t logic_on_inspection_result(bool is_defective);

/* Get the current state machine state. */
logic_status_t logic_get_state(logic_state_t *out_state);

/* Non-blocking tick; call from main loop. Handles timeout detection and
 * sort-hold expiry.
 */
logic_status_t logic_run_tick(void);

#endif /* MODULE_SYSTEM_LOGIC_H */
