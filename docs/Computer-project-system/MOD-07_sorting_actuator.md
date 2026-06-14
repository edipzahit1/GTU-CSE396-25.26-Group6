# MOD-07 — Sorting Actuator

## Purpose

Controls the MG995 servo motor responsible for rotating the sorting carousel to route products into either the accepted or rejected bin. This module owns the servo PWM control on the Arduino side, with a serial command interface accessible from the Raspberry Pi's system logic.

**Pipeline:**

```
[Rasp Pi]  MOD-09 command → Serial TX ("SORT_PASS\n" / "SORT_REJECT\n")
[Arduino]  Serial RX → Servo PWM → MG995 servo motor → Carousel rotation
```

---

## Author

| Field       | Value                |
|-------------|----------------------|
| Name        | Edip Zahit Güney     |
| Student Num | 220104004042         |

---

## Dependencies

| Dependency                | Side     | Purpose                                          |
|---------------------------|----------|--------------------------------------------------|
| Arduino Servo.h library   | Arduino  | MG995 PWM control via `Servo.attach()` / `write()` |
| Arduino Serial (UART)     | Arduino  | Receiving `SORT_*` commands from Raspberry Pi    |
| Linux serial (`termios`)  | Pi       | Sending sort commands to Arduino                 |
| MOD-09 (System Logic)     | Pi       | Issues sort commands and owns the shared serial port |

---

## Verified Hardware Wiring

This module is wired to the real actuator hardware as follows:

- Controller board: `Arduino Uno`
- Servo model: `MG995`
- Servo signal `orange -> D9`
- Servo power `red -> LM2596 5V output`
- Servo ground `brown -> common ground`
- Servo is powered from the `LM2596`, not from the Arduino `5V` pin
- `LM2596` input comes from the shared `12V / 5A` supply
- `LM2596` output must be adjusted to about `5.0V +/- 0.2V` before the servo is connected
- A `100uF` electrolytic capacitor is connected in parallel across the servo `5V` and `GND` rails
- Servo ground is shared with the Arduino, DRV8825, IR sensor, PSU negative, and Raspberry Pi USB ground

---

## Scope Boundaries

What this module **owns:**

- MG995 servo PWM initialization and angle control (Arduino)
- Serial reception and parsing of `SORT_*` commands (Arduino)
- Serial command formatting and transmission for sorting (Pi)
- Servo readiness status tracking (both sides)

What this module **does NOT own:**

| Responsibility                       | Owner                          |
|--------------------------------------|--------------------------------|
| Defect classification logic          | MOD-03 (Defect Detection)      |
| Sort decision (pass/reject)          | MOD-09 (System Logic)          |
| IR trigger and product detection     | MOD-08 (Sensor Interface)      |
| Conveyor belt motor control          | MOD-06 (Conveyor Control)      |
| Serial port ownership on the Pi      | MOD-09 (System Logic)          |

---

## Serial Port Sharing

MOD-06, MOD-07, and MOD-08 all communicate over a **single USB serial link** between the Raspberry Pi and Arduino. To prevent conflicts:

- **Pi side:** MOD-09 (System Logic) owns the serial file descriptor and acts as the multiplexer. MOD-07's Pi-side functions accept a shared `serial_fd` from MOD-09 rather than opening the port independently. Commands are distinguished by their prefix (`BELT_*`, `SORT_*`, `TRIGGER`).
- **Arduino side:** The Arduino `loop()` reads each incoming line and dispatches it to the correct module handler based on prefix.
- **Standalone testing:** Pass `-1` to `actuator_pi_init()` to have it open `/dev/ttyACM0` internally for isolated testing.

---

## Inter-Module Contract

### Full Call-Flow Diagram

```
[MOD-08] IR trigger
    │
    │  sensor_pi_process_message("TRIGGER\n")
    ▼
[MOD-09] logic_on_trigger()
    │  → state: LOGIC_STATE_IDLE → LOGIC_STATE_CAPTURING
    │
    │  (MOD-01 captures frame, MOD-02/03 process it)
    │
    │  logic_on_inspection_result(bool is_defective)   ← called by MOD-03
    │  → state: LOGIC_STATE_DECIDING → LOGIC_STATE_SORTING
    │
    │  actuator_pi_move_to_bin(BIN_ACCEPTED | BIN_REJECTED)
    │  → Serial TX: "SORT_PASS\n" or "SORT_REJECT\n"
    ▼
[MOD-07] Arduino receives command → servo rotates carousel
    │  → Serial TX: "SORT_OK\n" (ACK)
    │  → Serial TX: "SORT_READY\n" (servo settled)
    │
    │  MOD-09 calls actuator_pi_is_ready()
    │  (after LOGIC_SORT_HOLD_MS = 500 ms)
    │  → state: LOGIC_STATE_SORTING → LOGIC_STATE_IDLE
    ▼
  Ready for next product
```

### Signal / Data Contract

| From   | To     | Signal / Data                   | Type          | Notes                                                        |
|--------|--------|---------------------------------|---------------|--------------------------------------------------------------|
| MOD-09 | MOD-07 | `"SORT_PASS\n"`                 | Serial string | Sort to accepted bin (servo → 0°)                            |
| MOD-09 | MOD-07 | `"SORT_REJECT\n"`               | Serial string | Sort to rejected bin (servo → 90°)                           |
| MOD-07 | MOD-09 | `"SORT_OK\n"`                   | Serial string | Acknowledgement of received command                          |
| MOD-07 | MOD-09 | `"SORT_READY\n"`                | Serial string | Servo has reached target position and settled                |

### MOD-09 State Machine — Relevant States

| MOD-09 State           | Value | What MOD-07 does                                                               |
|------------------------|-------|--------------------------------------------------------------------------------|
| `LOGIC_STATE_IDLE`     | 0     | No action. Carousel remains at last position.                                  |
| `LOGIC_STATE_CAPTURING`| 1     | No action. Waiting for MOD-03 result.                                          |
| `LOGIC_STATE_DECIDING` | 2     | No action. MOD-09 evaluating the AI inspection result.                         |
| `LOGIC_STATE_SORTING`  | 3     | **`actuator_pi_move_to_bin()` sends serial command here.** Must complete before IDLE. |
| `LOGIC_STATE_ERROR`    | 4     | **`actuator_pi_deinit()` is called.** Carousel parks at 0° (BIN_ACCEPTED).     |

### Error Propagation

If `actuator_pi_move_to_bin()` returns `ACTUATOR_PI_ERR_TIMEOUT` or `ACTUATOR_PI_ERR_STALL`, MOD-09 must transition to `LOGIC_STATE_ERROR`. MOD-07 does not call back into MOD-09 — error handling is the caller's responsibility.

### Sort Hold Timing

MOD-09 defines `LOGIC_SORT_HOLD_MS = 500` ms. After receiving `"SORT_OK\n"`, MOD-09 waits this duration (enforced in `logic_run_tick()`) before checking `actuator_pi_is_ready()` and transitioning back to `LOGIC_STATE_IDLE`.

---

## Quick-Start Integration

### Arduino Side (`setup()` / `loop()`)

```c
#include "sorting_actuator.h"

void setup() {
    actuator_ard_init();  // Attaches servo + opens Serial at 115200
}

void loop() {
    actuator_ard_check_serial();  // Reads incoming SORT_* commands from Pi
}
```

### Raspberry Pi Side (Integrated with MOD-09)

```c
#include "sorting_actuator.h"

// MOD-09 opens the shared serial port and passes fd to each module
int shared_fd = open("/dev/ttyACM0", O_RDWR | O_NOCTTY);
actuator_pi_init(shared_fd);

// After defect result is received:
actuator_bin_t bin = is_defective ? BIN_REJECTED : BIN_ACCEPTED;
actuator_pi_status_t result = actuator_pi_move_to_bin(bin);
if (result != ACTUATOR_PI_OK) {
    // transition to LOGIC_STATE_ERROR
}

// MOD-09 serial read loop dispatches SORT_* responses:
// actuator_pi_process_message("SORT_READY\n");

actuator_pi_deinit();  // Does NOT close shared_fd
close(shared_fd);      // MOD-09 closes it when shutting down
```

---

## API Summary

### Part A — Arduino Side

| Function                     | Parameters | Return Type              | Description                                                           |
|------------------------------|------------|--------------------------|-----------------------------------------------------------------------|
| `actuator_ard_init`          | `void`     | `actuator_ard_status_t`  | Attaches servo on pin 9, opens Serial at 115200, moves to home (0°).  |
| `actuator_ard_check_serial`  | `void`     | `actuator_ard_status_t`  | Reads and parses incoming `SORT_*` serial commands from Pi.           |
| `actuator_ard_is_ready`      | `void`     | `bool`                   | Returns `true` if the servo is at rest at its target angle.           |
| `actuator_ard_get_angle`     | `void`     | `uint8_t`                | Returns current servo angle in degrees (0–180).                       |

### Part B — Raspberry Pi Side

| Function                       | Parameters                | Return Type              | Description                                                          |
|--------------------------------|---------------------------|--------------------------|----------------------------------------------------------------------|
| `actuator_pi_init`             | `int serial_fd`           | `actuator_pi_status_t`   | Initializes module with shared serial fd, or `-1` for standalone.    |
| `actuator_pi_move_to_bin`      | `actuator_bin_t target`   | `actuator_pi_status_t`   | Sends `SORT_PASS\n` or `SORT_REJECT\n` to Arduino. Waits for ACK.   |
| `actuator_pi_is_ready`         | `bool *out_ready`         | `actuator_pi_status_t`   | Returns cached servo readiness (updated by process_message).         |
| `actuator_pi_process_message`  | `const char *message`     | `actuator_pi_status_t`   | Processes `SORT_*` responses dispatched by MOD-09.                   |
| `actuator_pi_get_angle`        | `void`                    | `uint8_t`                | Returns last-known servo angle (cached on Pi side).                  |
| `actuator_pi_deinit`           | `void`                    | `void`                   | Clears internal state. Only closes serial in standalone mode.        |

---

## Data Types

### `actuator_bin_t`

| Value          | Meaning                                         |
|----------------|-------------------------------------------------|
| `BIN_ACCEPTED` | Carousel → Normal bin (servo at 0°)             |
| `BIN_REJECTED` | Carousel → Defect bin (servo at 90°)            |

### `actuator_ard_status_t` (Arduino Side)

| Code                       | Value | Meaning                              |
|----------------------------|-------|--------------------------------------|
| `ACTUATOR_ARD_OK`          | `0`   | Operation successful                 |
| `ACTUATOR_ARD_ERR_INIT`    | `-1`  | Servo attach or Serial setup failed  |
| `ACTUATOR_ARD_ERR_BAD_CMD` | `-2`  | Unrecognized serial command          |
| `ACTUATOR_ARD_ERR_BUSY`    | `-3`  | Servo still moving from previous cmd |

### `actuator_pi_status_t` (Pi Side)

| Code                       | Value | Meaning                              |
|----------------------------|-------|--------------------------------------|
| `ACTUATOR_PI_OK`           | `0`   | Operation successful                 |
| `ACTUATOR_PI_ERR_INIT`     | `-1`  | Serial port open/config failed       |
| `ACTUATOR_PI_ERR_NOT_INIT` | `-2`  | Called before `actuator_pi_init()`   |
| `ACTUATOR_PI_ERR_NULL_PTR` | `-3`  | NULL pointer argument                |
| `ACTUATOR_PI_ERR_TIMEOUT`  | `-4`  | No acknowledgement from Arduino      |
| `ACTUATOR_PI_ERR_STALL`    | `-5`  | Servo did not reach target in time   |

---

## Constants

### Arduino Side

| Constant                    | Value    | Description                                      |
|-----------------------------|----------|--------------------------------------------------|
| `ACTUATOR_SERVO_PIN`        | `9`      | Arduino digital pin → MG995 PWM signal           |
| `ACTUATOR_BIN_ACCEPTED_DEG` | `0`      | Servo angle for accepted-product bin (°)          |
| `ACTUATOR_BIN_REJECTED_DEG` | `90`     | Servo angle for defective-product bin (°)         |
| `ACTUATOR_SERIAL_BAUD`      | `115200` | Serial baud rate (must match Pi side)             |

### Arduino Serial Commands

| Constant               | Value               | Description                          |
|------------------------|---------------------|--------------------------------------|
| `ACTUATOR_CMD_PASS`    | `"SORT_PASS\n"`     | Sort to accepted bin command         |
| `ACTUATOR_CMD_REJECT`  | `"SORT_REJECT\n"`   | Sort to rejected bin command         |
| `ACTUATOR_CMD_ACK`     | `"SORT_OK\n"`       | Acknowledgement response             |
| `ACTUATOR_CMD_READY`   | `"SORT_READY\n"`    | Servo reached target position        |

### Raspberry Pi Side

| Constant                       | Value            | Description                           |
|--------------------------------|------------------|---------------------------------------|
| `ACTUATOR_PI_SERIAL_DEV`      | `"/dev/ttyACM0"` | Default Arduino USB serial device     |
| `ACTUATOR_PI_BAUD`            | `115200`          | Must match Arduino baud rate          |
| `ACTUATOR_PI_ACK_TIMEOUT_MS`  | `500`             | Timeout waiting for Arduino ACK (ms)  |
| `ACTUATOR_PI_MOVE_TIMEOUT_MS` | `1000`            | Timeout for servo movement (ms)       |

> **Note:** Both sides must use the same baud rate. If changed during testing, update both `ACTUATOR_SERIAL_BAUD` and `ACTUATOR_PI_BAUD`.

---

## Hardware Wiring

### Servo: Tower Pro MG995

| Property          | Value                              |
|-------------------|------------------------------------|
| Control signal    | PWM                                |
| PWM frequency     | 50 Hz (20 ms period)               |
| Pulse width: 0°   | ~1.0 ms (5% duty cycle)            |
| Pulse width: 90°  | ~1.5 ms (7.5% duty cycle)          |
| Pulse width: 180° | ~2.0 ms (10% duty cycle)           |
| Operating voltage | 4.8 V – 6.0 V (separate rail)     |
| Stall torque      | ~8.5 kg·cm @ 4.8 V                 |

> ⚠️ **Power note:** The MG995 draws up to 1.5 A under load. It **must not** be powered from the Arduino's 5V pin (insufficient current). Use the LM2596-ADJ step-down converter (12V → 5V) as specified in the project design, and connect grounds.

### Arduino Wiring

| Signal        | Arduino Pin  | Notes                                       |
|---------------|-------------|----------------------------------------------|
| Servo PWM     | Digital 9    | Connected to MG995 signal wire (orange)      |
| Servo GND     | GND          | Shared ground with LM2596 output and Arduino |
| Servo VCC     | —            | 5V from LM2596-ADJ (NOT from Arduino 5V)    |

---

## Known Limitations and TODOs

| # | Limitation / Risk                                                                  | Mitigation Strategy                                                       | Status |
|---|------------------------------------------------------------------------------------|---------------------------------------------------------------------------|--------|
| 1 | No smooth ramping — servo jumps instantly between 0° and 90°.                     | Implement incremental angle stepping in `actuator_ard_check_serial()`.    | TODO   |
| 2 | MG995 powered from LM2596 — voltage must be verified with multimeter before use.  | Check LM2596 output is adjusted to 5.0V ± 0.2V during assembly.          | Design |
| 3 | Shared serial port with MOD-06 and MOD-08 — command collision possible.           | MOD-09 acts as serial multiplexer; commands distinguished by prefix.      | Design |
| 4 | No position feedback — servo is open-loop; `SORT_READY\n` is time-based estimate. | Consider adding a potentiometer or encoder for closed-loop verification.  | TODO   |
| 5 | `actuator_ard_is_ready()` uses a fixed delay estimate, not actual position sensing.| Calibrate delay to match MG995 transit time (0°→90° ≈ 200 ms).           | Design |

---

## Changelog

| Version | Date       | Author           | Description                                                                                            |
|---------|------------|------------------|--------------------------------------------------------------------------------------------------------|
| v0.1    | 2026-03-27 | Edip Zahit Güney | Initial draft for carousel positioning.                                                                |
| v0.2    | 2026-03-28 | Edip Zahit Güney | Merged dual drafts; unified naming; added `actuator_is_ready()`, `actuator_deinit()`.                  |
| v0.3    | 2026-03-29 | Edip Zahit Güney | Updated inter-module contract with verified MOD-09 state machine.                                      |
| v0.4    | 2026-03-29 | Edip Zahit Güney | Redesigned for Arduino+Pi serial architecture matching MOD-06/08. MG995. Two-part API. SORT_* commands.|
