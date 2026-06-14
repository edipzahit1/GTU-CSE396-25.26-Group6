# MOD-08 — Sensor Interface Module

## Purpose

Owns the full product-detection trigger pipeline for the Automated Quality Control System. When the IR obstacle sensor detects a product arriving at the inspection station, this module handles everything from the physical GPIO read on the Arduino to delivering a timestamped event to the Raspberry Pi's system logic.

**Pipeline:**

```
[Arduino]  IR Sensor GPIO → debounce → Serial TX ("TRIGGER\n")
[Rasp Pi]  Serial RX ("TRIGGER\n") → callback notification → MOD-09
```

---

## Author

| Field       | Value                          |
|-------------|--------------------------------|
| Name        | Qais Waseem Mohammad Qasho'    |
| Student ID  | 210104004817           |

---

## Dependencies

| Dependency                | Side     | Purpose                                      |
|---------------------------|----------|----------------------------------------------|
| Arduino GPIO (digital)    | Arduino  | IR sensor pin reading                        |
| Arduino Serial (UART)     | Arduino  | Sending `"TRIGGER\n"` to Raspberry Pi        |
| Linux serial (`termios`)  | Pi       | Receiving trigger messages from Arduino       |
| POSIX threads (`pthread`) | Pi       | Background serial listener thread             |
| MOD-09 (System Logic)     | Pi       | Receives trigger callback to start inspection |

---

## Verified Hardware Wiring

This module is wired to the real sensor hardware as follows:

- Controller board: `Arduino Uno`
- IR sensor `OUT -> D4`
- IR sensor `VCC -> Arduino 5V`
- IR sensor `GND -> common ground`
- The module label printed on the sensor board must be followed because pin order can vary between boards
- The IR sensor ground is shared with the Arduino, DRV8825, LM2596, servo, PSU negative, and Raspberry Pi USB ground

---

## Scope Boundaries

What this module **owns**:

- IR sensor GPIO initialization and reading (Arduino)
- Debounce filtering to prevent false triggers (Arduino)
- Serial transmission of `"TRIGGER\n"` (Arduino)
- Serial reception and parsing of `"TRIGGER\n"` (Pi)
- Event metadata generation (event ID + timestamp) (Pi)
- Callback delivery to MOD-09 (Pi)
- Enable/disable mechanism for trigger suppression (Pi)

What this module **does NOT own**:

| Responsibility                        | Owner                          |
|---------------------------------------|--------------------------------|
| `"PASS\n"` / `"DEFECT\n"` responses  | MOD-09 (System Logic)          |
| Servo actuation for sorting           | MOD-07 (Sorting Actuator)      |
| Conveyor motor control                | MOD-06 (Conveyor Control)      |
| Image capture logic                   | MOD-01 (Image Acquisition)     |

---

## Inter-Module Contract

| From              | To                | Signal / Data       | Type               | Notes                              |
|-------------------|-------------------|---------------------|--------------------|------------------------------------|
| MOD-08 (Arduino)  | MOD-08 (Pi)       | `"TRIGGER\n"`       | Serial string      | Sent on valid debounced detection  |
| MOD-08 (Pi)       | MOD-09            | `sensor_event_t`    | Callback parameter | Contains `event_id` + `timestamp_us` |

> **Shared Serial Port:** MOD-06, MOD-07, and MOD-08 all share a single USB serial link. MOD-09 owns the serial file descriptor and dispatches `"TRIGGER\n"` messages to MOD-08 via `sensor_pi_process_message()`.

---

## Quick-Start Integration

### Arduino Side (`setup()` / `loop()`)

```c
#include "sensor_interface.h"

void setup() {
    sensor_ard_init();  // Configures IR pin + opens Serial
}

void loop() {
    sensor_ard_poll();  // Debounced read → sends "TRIGGER\n" if valid
}
```

### Raspberry Pi Side

```c
#include "sensor_interface.h"

void on_product_detected(const sensor_event_t *event) {
    // Called from listener thread — keep it fast
    printf("Product #%u detected at %lu us\n",
           event->event_id, event->timestamp_us);
    // Signal MOD-09 to begin inspection cycle
}

// --- Standalone mode (testing without MOD-09) ---
int main(void) {
    if (sensor_pi_init(-1) != SENSOR_PI_OK) {  // -1 = standalone
        return -1;  // Serial port failed
    }

    sensor_pi_set_callback(on_product_detected);

    // ... main loop ...

    sensor_pi_deinit();  // Cleanup on shutdown
    return 0;
}

// --- Integrated mode (with MOD-09) ---
// MOD-09 opens shared serial port and passes fd:
//   sensor_pi_init(shared_fd);
//   sensor_pi_set_callback(on_product_detected);
//
// In MOD-09's serial read loop:
//   if (line starts with "TRIGGER")
//       sensor_pi_process_message(line);
```

---

## API Summary

### Part A — Arduino Side

| Function              | Parameters | Return Type          | Description                                                        |
|-----------------------|------------|----------------------|--------------------------------------------------------------------|
| `sensor_ard_init`     | `void`     | `sensor_ard_status_t`| Initializes IR pin as INPUT and opens Serial at 115200 baud.       |
| `sensor_ard_poll`     | `void`     | `sensor_ard_status_t`| Debounced read; sends `"TRIGGER\n"` on valid detection.            |
| `sensor_ard_raw_read` | `void`     | `bool`               | Raw pin state for diagnostics. Does not send serial.               |

### Part B — Raspberry Pi Side

| Function                   | Parameters               | Return Type         | Description                                                         |
|----------------------------|--------------------------|---------------------|---------------------------------------------------------------------|
| `sensor_pi_init`           | `int serial_fd`          | `sensor_pi_status_t`| Opens serial (standalone: -1) or uses shared fd. Starts listener in standalone mode. |
| `sensor_pi_set_callback`   | `sensor_trigger_cb_t cb` | `sensor_pi_status_t`| Registers callback for trigger events. Pass `NULL` to clear.        |
| `sensor_pi_disable`        | `void`                   | `sensor_pi_status_t`| Suppresses trigger processing (e.g., during sorting/error).         |
| `sensor_pi_enable`         | `void`                   | `sensor_pi_status_t`| Resumes trigger processing after disable.                           |
| `sensor_pi_get_event_count`| `uint32_t *out_count`    | `sensor_pi_status_t`| Returns total valid triggers received since init.                   |
| `sensor_pi_process_message`| `const char *message`    | `sensor_pi_status_t`| Processes a `"TRIGGER\n"` message dispatched by MOD-09.             |
| `sensor_pi_deinit`         | `void`                   | `void`              | Stops listener thread (standalone) and clears internal state.       |

---

## Data Types

### `sensor_event_t` (Pi Side)

| Field          | Type       | Description                                   |
|----------------|------------|-----------------------------------------------|
| `event_id`     | `uint32_t` | Incremental counter, resets on `sensor_pi_init()` |
| `timestamp_us` | `uint64_t` | Microseconds since `sensor_pi_init()`         |

### `sensor_trigger_cb_t` (Pi Side)

```c
typedef void (*sensor_trigger_cb_t)(const sensor_event_t *event);
```

Called from the serial listener thread when a valid `"TRIGGER\n"` is received. The `event` pointer is valid only during the callback — copy data if needed.

---

## Constants

### Arduino Side

| Constant             | Value       | Description                              |
|----------------------|-------------|------------------------------------------|
| `SENSOR_IR_PIN`      | `4`         | Arduino digital pin for IR sensor        |
| `SENSOR_DEBOUNCE_MS` | `50`        | Debounce window in milliseconds          |
| `SENSOR_SERIAL_BAUD` | `115200`    | Serial baud rate (must match Pi side)    |
| `SENSOR_TRIGGER_MSG` | `"TRIGGER\n"` | Exact string transmitted over serial  |

### Raspberry Pi Side

| Constant                    | Value            | Description                          |
|-----------------------------|------------------|--------------------------------------|
| `SENSOR_PI_SERIAL_DEV`     | `"/dev/ttyACM0"` | Default Arduino USB serial device    |
| `SENSOR_PI_BAUD`           | `115200`          | Must match Arduino baud rate         |
| `SENSOR_PI_READ_TIMEOUT_MS`| `100`             | Serial read timeout in milliseconds  |

> **Note:** Both sides must use the same baud rate. If changed during testing (e.g., to 9600), update both `SENSOR_SERIAL_BAUD` and `SENSOR_PI_BAUD`.

---

## Error Codes

### Arduino (`sensor_ard_status_t`)

| Code                       | Value | Meaning                              |
|----------------------------|-------|--------------------------------------|
| `SENSOR_ARD_OK`            | `0`   | Operation successful                 |
| `SENSOR_ARD_ERR_INIT`      | `-1`  | GPIO or Serial setup failed          |
| `SENSOR_ARD_ERR_DEBOUNCE`  | `-2`  | Trigger rejected (within debounce)   |

### Raspberry Pi (`sensor_pi_status_t`)

| Code                       | Value | Meaning                              |
|----------------------------|-------|--------------------------------------|
| `SENSOR_PI_OK`             | `0`   | Operation successful                 |
| `SENSOR_PI_ERR_INIT`       | `-1`  | Serial port open/config failed       |
| `SENSOR_PI_ERR_NOT_INIT`   | `-2`  | Called before `sensor_pi_init()`     |
| `SENSOR_PI_ERR_NULL_PTR`   | `-3`  | NULL pointer argument                |
| `SENSOR_PI_ERR_TIMEOUT`    | `-4`  | No trigger received within timeout   |

---

## Known Limitations and TODOs

| # | Limitation / Risk                                                                 | Mitigation Strategy                                                    | Status |
|---|-----------------------------------------------------------------------------------|------------------------------------------------------------------------|--------|
| 1 | Strong ambient sunlight may cause false triggers in the IR receiver.              | Multi-sample verification: require N consecutive HIGH reads before trigger. | TODO   |
| 2 | USB serial device path (`/dev/ttyACM0`) may change if other USB devices are connected. | Add udev rule to assign a fixed symlink, or scan available ports on init. | TODO   |
| 3 | Callback runs in the listener thread — heavy processing could block the next trigger. | Callback should only set a flag; actual work done in MOD-09's main loop.  | Design |
| 4 | Baud rate mismatch between Arduino and Pi would silently break communication.      | Both constants defined in the same header; integration test on first boot. | Design |

---

## Version History

| Version | Date       | Changes                                                                  |
|---------|------------|--------------------------------------------------------------------------|
| v0.1    | 2026-03-27 | Initial draft for GPIO-based interrupt detection (Pi-only).              |
| v0.2    | 2026-03-28 | Added event metadata struct, enable/disable API.                         |
| v0.3    | 2026-03-28 | Redesigned for Arduino+Pi serial architecture. Split into two-part API.  |
| v0.4    | 2026-03-29 | Added shared serial_fd to Pi init, process_message() for MOD-09 dispatch.|
