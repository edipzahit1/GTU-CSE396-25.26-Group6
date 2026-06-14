# MOD-06 — Conveyor Control Module

## Purpose

Handles the low-level hardware control of the NEMA 17 stepper motor that drives the factory conveyor belt in the Automated Quality Control System. This module owns PWM stepping via the DRV8825 driver, speed regulation, direction control, and start/stop logic on the Arduino side, with a serial command interface accessible from the Raspberry Pi's system logic.

**Pipeline:**

```
[Rasp Pi]  MOD-09 command → Serial TX ("BELT_START\n" / "BELT_STOP\n")
[Arduino]  Serial RX → DRV8825 STEP/DIR GPIO → NEMA 17 stepper motor
```

---

## Author

| Field       | Value                          |
|-------------|--------------------------------|
| Name        | Husniddin Ramazanov            |
| Student ID  | 200104004802                   |

---


## Dependencies

| Dependency                     | Side     | Purpose                                           |
|--------------------------------|----------|---------------------------------------------------|
| Arduino GPIO (digital)         | Arduino  | STEP, DIR, and ENABLE pin control for DRV8825     |
| Arduino Timer / `micros()`     | Arduino  | Precise step pulse timing for speed regulation    |
| DRV8825 stepper driver         | Arduino  | Translates STEP/DIR signals into motor coil drive |
| 12V external PSU (VMOT)        | Hardware | Powers NEMA 17 via DRV8825                        |
| Linux serial (`termios`)       | Pi       | Sending belt commands to Arduino                  |
| MOD-09 (System Logic)          | Pi       | Issues movement commands and owns the shared serial port |

---

## Verified Hardware Wiring

This module is wired to the real conveyor hardware as follows:

- Controller board: `Arduino Uno`
- Driver: `DRV8825`
- Motor: `NEMA 17 17HS4401`
- `DIR -> D2`
- `STEP -> D3`
- `ENABLE -> D5`
- `RESET -> Arduino 5V`
- `SLEEP -> Arduino 5V`
- `VMOT -> 12V PSU positive`
- `DRV8825 motor GND -> 12V PSU negative / common ground`
- `DRV8825 logic GND -> Arduino GND / common ground`
- Motor coil pairs confirmed by multimeter:
- `A1 = Red`
- `A2 = Blue`
- `B1 = Black`
- `B2 = Green`

Power and protection details used in the actual build:

- The `12V / 5A` power supply is the conveyor motor power source.
- A `100uF` electrolytic capacitor is connected across `VMOT` and `GND` as close as possible to the `DRV8825`.
- All grounds are shared with the Arduino, servo supply, IR sensor, and Raspberry Pi USB connection.
- `DRV8825` current limit was adjusted to about `700mV VREF`, which is approximately a `1.4A` current limit.

---

## Scope Boundaries

What this module **owns**:

- DRV8825 STEP/DIR/ENABLE GPIO initialization and pulse generation (Arduino)
- Stepper speed regulation via configurable step interval (Arduino)
- Start, stop, direction change, and speed update of the conveyor belt (Arduino)
- Serial reception and parsing of `BELT_*` commands from Raspberry Pi (Arduino)
- Serial command formatting and transmission for belt control (Pi)
- Local belt status caching (Pi)

What this module **does NOT own**:

| Responsibility                        | Owner                          |
|---------------------------------------|--------------------------------|
| IR sensor trigger detection           | MOD-08 (Sensor Interface)      |
| Sorting servo actuation               | MOD-07 (Sorting Actuator)      |
| Image capture and CV inference        | MOD-01 (Image Acquisition)     |
| Overall system state machine          | MOD-09 (System Logic)          |
| `"PASS\n"` / `"DEFECT\n"` decisions  | MOD-09 (System Logic)          |
| Serial port ownership on the Pi       | MOD-09 (System Logic)          |

---

## Serial Port Sharing

MOD-06, MOD-07, and MOD-08 all communicate over a **single USB serial link** between the Raspberry Pi and Arduino. To prevent conflicts:

- **Pi side:** MOD-09 (System Logic) owns the serial file descriptor and acts as the multiplexer. MOD-06's Pi-side functions accept a shared `serial_fd` from MOD-09 rather than opening the port independently. Commands are distinguished by their prefix (`BELT_*`, `SORT_*`, `TRIGGER`).
- **Arduino side:** The Arduino `loop()` reads each incoming line and dispatches it to the correct module handler based on prefix.
- **Standalone testing:** Pass `-1` to `conveyor_pi_init()` to have it open `/dev/ttyACM0` internally for isolated testing.

---

## Inter-Module Contract

| From              | To                | Signal / Data          | Type               | Notes                                   |
|-------------------|-------------------|------------------------|--------------------|-----------------------------------------|
| MOD-09 (Pi)       | MOD-06 (Arduino)  | `"BELT_START\n"`       | Serial string      | Start belt at current speed & direction |
| MOD-09 (Pi)       | MOD-06 (Arduino)  | `"BELT_STOP\n"`        | Serial string      | Stop belt immediately                   |
| MOD-09 (Pi)       | MOD-06 (Arduino)  | `"BELT_SPEED:xxx\n"`   | Serial string      | Set step interval in microseconds       |
| MOD-09 (Pi)       | MOD-06 (Arduino)  | `"BELT_DIR:x\n"`       | Serial string      | Set direction (0 = forward, 1 = reverse)|
| MOD-06 (Arduino)  | MOD-09 (Pi)       | `"BELT_OK\n"`          | Serial string      | Acknowledgement of received command     |

---

## Quick-Start Integration

### Arduino Side (`setup()` / `loop()`)

```c
#include "conveyor_control.h"

void setup() {
    conveyor_ard_init();  // Configures STEP/DIR/ENABLE pins + opens Serial
}

void loop() {
    conveyor_ard_check_serial();  // Reads incoming commands from Pi
    conveyor_ard_update();        // Generates step pulses if belt is running
}
```

### Raspberry Pi Side (Standalone Testing)

```c
#include "conveyor_control.h"

int main(void) {
    // Standalone mode: pass -1 to open serial internally
    if (conveyor_pi_init(-1) != CONVEYOR_PI_OK) {
        return -1;  // Serial port failed
    }

    // Start belt at default speed, forward direction
    conveyor_pi_start(CONVEYOR_DEFAULT_SPEED, CONVEYOR_FORWARD);

    // ... run for a while ...

    conveyor_pi_stop();
    conveyor_pi_deinit();
    return 0;
}
```

### Raspberry Pi Side (Integrated with MOD-09)

```c
#include "conveyor_control.h"

// MOD-09 opens the shared serial port and passes fd to each module
int shared_fd = open("/dev/ttyACM0", O_RDWR | O_NOCTTY);
conveyor_pi_init(shared_fd);
conveyor_pi_start(CONVEYOR_DEFAULT_SPEED, CONVEYOR_FORWARD);

// ... MOD-09 logic_run_tick() coordinates everything ...

conveyor_pi_stop();
conveyor_pi_deinit();  // Does NOT close shared_fd
close(shared_fd);      // MOD-09 closes it when shutting down
```

---

## API Summary

### Part A — Arduino Side

| Function                    | Parameters | Return Type              | Description                                                              |
|-----------------------------|------------|--------------------------|--------------------------------------------------------------------------|
| `conveyor_ard_init`         | `void`     | `conveyor_ard_status_t`  | Initializes STEP/DIR/ENABLE pins and opens Serial at 115200 baud.        |
| `conveyor_ard_update`       | `void`     | `conveyor_ard_status_t`  | Generates next step pulse if belt is running and interval has elapsed.   |
| `conveyor_ard_check_serial` | `void`     | `conveyor_ard_status_t`  | Reads and parses incoming `BELT_*` serial commands from Pi.              |
| `conveyor_ard_is_running`   | `void`     | `bool`                   | Returns `true` if the belt motor is currently active.                    |

### Part B — Raspberry Pi Side

| Function                     | Parameters                                  | Return Type              | Description                                                       |
|------------------------------|---------------------------------------------|--------------------------|-----------------------------------------------------------------  |
| `conveyor_pi_init`           | `int serial_fd`                             | `conveyor_pi_status_t`   | Initializes module with shared serial fd, or `-1` for standalone. |
| `conveyor_pi_start`          | `uint16_t speed_us, conveyor_dir_t dir`     | `conveyor_pi_status_t`   | Sends direction, speed, and start commands to Arduino.            |
| `conveyor_pi_stop`           | `void`                                      | `conveyor_pi_status_t`   | Sends stop command to halt the belt.                              |
| `conveyor_pi_set_speed`      | `uint16_t speed_us`                         | `conveyor_pi_status_t`   | Updates belt speed without stopping. Unit: microseconds/step.     |
| `conveyor_pi_set_direction`  | `conveyor_dir_t dir`                        | `conveyor_pi_status_t`   | Changes belt direction without stopping.                          |
| `conveyor_pi_is_running`     | `bool *out_running`                         | `conveyor_pi_status_t`   | Returns locally cached belt status. No serial round-trip.         |
| `conveyor_pi_deinit`         | `void`                                      | `void`                   | Clears internal state. Only closes serial in standalone mode.     |

---

## Data Types

### `conveyor_dir_t`

| Value              | Meaning                                          |
|--------------------|--------------------------------------------------|
| `CONVEYOR_FORWARD` | Belt moves objects toward sorting gate (default)  |
| `CONVEYOR_REVERSE` | Belt moves objects in reverse direction            |

### `conveyor_ard_status_t` (Arduino Side)

| Code                          | Value | Meaning                              |
|-------------------------------|-------|--------------------------------------|
| `CONVEYOR_ARD_OK`             | `0`   | Operation successful                 |
| `CONVEYOR_ARD_ERR_INIT`       | `-1`  | GPIO or Serial setup failed          |
| `CONVEYOR_ARD_ERR_NOT_RUNNING`| `-2`  | Command requires belt to be running  |
| `CONVEYOR_ARD_ERR_BAD_CMD`    | `-3`  | Unrecognized serial command          |

### `conveyor_pi_status_t` (Pi Side)

| Code                          | Value | Meaning                              |
|-------------------------------|-------|--------------------------------------|
| `CONVEYOR_PI_OK`              | `0`   | Operation successful                 |
| `CONVEYOR_PI_ERR_INIT`        | `-1`  | Serial port open/config failed       |
| `CONVEYOR_PI_ERR_NOT_INIT`    | `-2`  | Called before `conveyor_pi_init()`   |
| `CONVEYOR_PI_ERR_NULL_PTR`    | `-3`  | NULL pointer argument                |
| `CONVEYOR_PI_ERR_TIMEOUT`     | `-4`  | No acknowledgement from Arduino      |
| `CONVEYOR_PI_ERR_SPEED_RANGE` | `-5`  | Speed value outside valid range      |

---

## Constants

### Arduino Side

| Constant                  | Value    | Description                                            |
|---------------------------|----------|--------------------------------------------------------|
| `CONVEYOR_STEP_PIN`       | `3`      | Arduino digital pin → DRV8825 STEP input               |
| `CONVEYOR_DIR_PIN`        | `2`      | Arduino digital pin → DRV8825 DIR input                |
| `CONVEYOR_ENABLE_PIN`     | `5`      | Arduino digital pin → DRV8825 ENABLE (active LOW)      |
| `CONVEYOR_DEFAULT_SPEED`  | `1000`   | Default step interval in microseconds (1 ms/step)      |
| `CONVEYOR_MIN_SPEED_US`   | `200`    | Minimum step interval (fastest safe speed)             |
| `CONVEYOR_MAX_SPEED_US`   | `5000`   | Maximum step interval (slowest speed)                  |
| `CONVEYOR_SERIAL_BAUD`    | `115200` | Serial baud rate (must match Pi side)                  |

### Arduino Serial Commands

| Constant                  | Value              | Description                         |
|---------------------------|--------------------|-------------------------------------|
| `CONVEYOR_CMD_START`      | `"BELT_START\n"`   | Start belt command                  |
| `CONVEYOR_CMD_STOP`       | `"BELT_STOP\n"`    | Stop belt command                   |
| `CONVEYOR_CMD_SPEED_PFX`  | `"BELT_SPEED:"`    | Speed command prefix                |
| `CONVEYOR_CMD_DIR_PFX`    | `"BELT_DIR:"`      | Direction command prefix            |
| `CONVEYOR_CMD_ACK`        | `"BELT_OK\n"`      | Acknowledgement response            |

### Raspberry Pi Side

| Constant                       | Value            | Description                           |
|--------------------------------|------------------|---------------------------------------|
| `CONVEYOR_PI_SERIAL_DEV`      | `"/dev/ttyACM0"` | Default Arduino USB serial device     |
| `CONVEYOR_PI_BAUD`            | `115200`          | Must match Arduino baud rate          |
| `CONVEYOR_PI_ACK_TIMEOUT_MS`  | `500`             | Timeout waiting for Arduino ACK (ms)  |

> **Note:** Both sides must use the same baud rate. If changed during testing, update both `CONVEYOR_SERIAL_BAUD` and `CONVEYOR_PI_BAUD`.

---

## Known Limitations and TODOs

| # | Limitation / Risk                                                                      | Mitigation Strategy                                                        | Status |
|---|----------------------------------------------------------------------------------------|----------------------------------------------------------------------------|--------|
| 1 | No soft-start/ramp-up logic — belt starts at full speed causing mechanical jerks.      | Implement acceleration ramp: linearly decrease step interval over N steps. | TODO   |
| 2 | DRV8825 requires a 100µF decoupling capacitor across VMOT/GND to prevent voltage spikes.| Capacitor must be soldered close to driver board; verify during assembly.  | Design |
| 3 | Shared serial port with MOD-07 and MOD-08 — command collision possible.                | MOD-09 acts as serial multiplexer; commands distinguished by prefix.       | Design |
| 4 | Step pulse timing depends on `micros()` — interrupt-heavy code may cause jitter.       | Consider using hardware Timer1 for step generation on Arduino.             | TODO   |
| 5 | DRV8825 ENABLE pin must be driven LOW to activate; floating pin may cause erratic behavior.| Pull-down resistor on ENABLE or explicit GPIO init to LOW in `conveyor_ard_init()`. | Design |
| 6 | Changing direction while belt is running at high speed could stress the motor/belt.     | Consider requiring a stop before direction change, or add deceleration ramp.| TODO  |

---

## Version History

| Version | Date       | Changes                                                                    |
|---------|------------|----------------------------------------------------------------------------|
| v0.1    | 2026-03-27 | Initial draft based on PDF specification (DC motor + pigpio approach).     |
| v0.2    | 2026-03-29 | Redesigned for Arduino+Pi serial architecture with NEMA 17 + DRV8825.     |
| v0.3    | 2026-03-29 | Added full two-part API, constants, error codes, and inter-module contract.|
| v0.4    | 2026-03-29 | Added BELT_DIR command, clarified shared serial port design, fixed         |
|         |            | is_running semantics, added serial_fd parameter to Pi init.               |
