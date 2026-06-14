# MOD-09 - System Logic Module

Receives the AI inspection result from MOD-03, commands MOD-07 to sort the cube, and sends a `log_entry_t` to MOD-04. It acts as the central state machine coordinating the inspection cycle.

---

## Author

| Name | Student ID |
|------|------------|
| Sultan Azize Kuru | 220104004060 |

---

## Dependencies

| Dependency | Notes |
|------------|-------|
| MOD-03 | Provides AI inspection result (`good` or `defective`) after model inference |
| MOD-07 | Receives sort command via `actuator_pi_move_to_bin()` |
| MOD-04 | Receives `log_entry_t` via REST API |
| MOD-06 | Belt control via `conveyor_pi_start()` / `conveyor_pi_stop()` |
| MOD-08 | Trigger callback via `sensor_pi_process_message()` |

---

## Quick-Start Integration

```c
#include "system_logic.h"

int main(void) {
    logic_init();

    while (1) {
        logic_run_tick();
    }

    logic_deinit();
    return 0;
}
```

**Registering trigger from MOD-08:**
```c
static void trigger_wrapper(const sensor_event_t *event) {
    (void)event;
    logic_on_trigger();
}

sensor_pi_set_callback(trigger_wrapper);
```

**Delivering result from MOD-03:**
```c
logic_on_inspection_result(true);   /* true = defective, false = good */
```

**Serial dispatcher loop (MOD-09 owns the serial port):**
```c
int shared_fd = open("/dev/ttyACM0", O_RDWR | O_NOCTTY);
conveyor_pi_init(shared_fd);
actuator_pi_init(shared_fd);
sensor_pi_init(shared_fd);

char line[64];
while (read_line(shared_fd, line, sizeof(line))) {
    if (strncmp(line, "BELT_", 5) == 0)   { /* handle belt ACK */ }
    if (strncmp(line, "SORT_", 5) == 0)   { actuator_pi_process_message(line); }
    if (strncmp(line, "TRIGGER", 7) == 0) { sensor_pi_process_message(line); }
}
```

---

## System Flow

1. The IR sensor detects that a cube has reached the inspection point.
2. MOD-09 receives the trigger and changes state from `IDLE` to `CAPTURING`.
3. MOD-01 captures a top-view image of the cube.
4. MOD-02 prepares the frame for inference and can compute optional color-consistency data.
5. MOD-03 runs the AI/YOLO model and decides whether the cube is good or defective.
6. MOD-09 receives that result and chooses the sorting destination.
7. MOD-07 moves the servo to the accepted or rejected path.
8. MOD-09 logs the result through MOD-04 for dashboard display.

---

## API Summary

| Function | Parameters | Return Type | Description |
|---|---|---|---|
| `logic_init` | `void` | `logic_status_t` | Initializes state machine and counters. |
| `logic_deinit` | `void` | `void` | Shuts down module and releases resources. |
| `logic_on_trigger` | `void` | `logic_status_t` | Receives trigger from MOD-08 and transitions `IDLE -> CAPTURING`. |
| `logic_on_inspection_result` | `bool is_defective` | `logic_status_t` | Receives final AI inspection result from MOD-03. |
| `logic_get_state` | `logic_state_t *out_state` | `logic_status_t` | Returns current state machine state. |
| `logic_run_tick` | `void` | `logic_status_t` | Non-blocking tick for timeout and sort-hold handling. |

### Status Codes (`logic_status_t`)

| Code | Value | Meaning |
|---|---|---|
| `LOGIC_OK` | 0 | Success |
| `LOGIC_ERR_INIT` | -1 | Initialization failed |
| `LOGIC_ERR_NOT_INIT` | -2 | Called before `logic_init()` |
| `LOGIC_ERR_NULL_PTR` | -3 | NULL pointer argument |
| `LOGIC_ERR_BUSY` | -4 | Trigger received while not in `IDLE` |
| `LOGIC_ERR_TIMEOUT` | -5 | Vision pipeline did not respond in time |
| `LOGIC_ERR_INVALID_STATE` | -6 | Transition not allowed in current state |

### Data Structures

**`log_entry_t`** - sent to MOD-04 after each inspected cube:

| Field | Type | Description |
|---|---|---|
| `product_id` | `uint32_t` | Incremental cube counter |
| `decision` | `logic_sort_decision_t` | `LOGIC_SORT_PASS` or `LOGIC_SORT_DEFECT` |
| `timestamp_ms` | `uint32_t` | Milliseconds since `logic_init()` |

---

## Known Limitations and TODOs

- Limitation: Only one cube is processed at a time; triggers arriving while busy are dropped.
- Limitation: Final decision quality depends on the trained AI model and top-view visibility.
- TODO: Add queueing for back-to-back cubes at higher conveyor speeds.
- TODO: Add a confidence-aware mode so low-confidence cubes can be handled separately.

---

## Version History

| Version | Date | Changes |
|---|---|---|
| v0.1 | 2026-03-28 | Initial draft. |
| v0.2 | 2026-03-29 | Added serial multiplexer docs and callback wrapper pattern. |
| v0.3 | 2026-05-16 | Updated from red-mask pipeline to AI cube inspection workflow. |
