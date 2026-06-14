# MOD-01 - Image Acquisition Module

Captures stable top-view images of 3D printed cubes using a Raspberry Pi Camera Module v3 mounted above the conveyor. The camera is positioned to see the upper face of each cube only.

---

## Author

| Name | Student ID |
|------|------------|
| Enes ERSOY | 220104004083 |

---

## Dependencies

| Dependency | Version | Notes |
|---|---|---|
| OpenCV | 4.x | `libopencv-dev` |
| libcamera | latest (Pi 5 stack) | Raspberry Pi OS package |
| Raspberry Pi Camera Module v3 | - | Connected via CSI ribbon cable |

---

## Quick-Start Integration

```cpp
#include "image_acquisition.h"
#include <opencv2/opencv.hpp>

int main() {
    acq_status_t status = acq_init();
    if (status != ACQ_OK) {
        return -1;
    }

    cv::Mat frame;
    acq_frame_meta_t meta;
    status = acq_capture(&frame, &meta);
    if (status == ACQ_OK) {
        // pass frame to MOD-02: color_prepare_frame(frame, ...)
    }

    acq_deinit();
    return 0;
}
```

---

## API Summary

| Function | Parameters | Return Type | Description |
|---|---|---|---|
| `acq_init` | `void` | `acq_status_t` | Initializes the top-view camera and discards warm-up frames. |
| `acq_capture` | `cv::Mat *out_frame`, `acq_frame_meta_t *out_meta` | `acq_status_t` | Captures one stabilized BGR frame of the cube top face. |
| `acq_deinit` | `void` | `void` | Releases camera resources. |

### Status Codes (`acq_status_t`)

| Code | Value | Meaning |
|---|---|---|
| `ACQ_OK` | 0 | Success |
| `ACQ_ERR_INIT` | -1 | Camera could not be opened or configured |
| `ACQ_ERR_TIMEOUT` | -2 | Frame not delivered within `ACQ_CAPTURE_TIMEOUT_MS` |
| `ACQ_ERR_NULL_PTR` | -3 | A required pointer argument was `NULL` |
| `ACQ_ERR_NOT_INIT` | -4 | `acq_capture()` called before `acq_init()` |

### Data Structures

**`acq_frame_meta_t`** - attached to every captured frame and forwarded downstream:

| Field | Type | Description |
|---|---|---|
| `frame_id` | `uint32_t` | Monotonically increasing frame counter |
| `timestamp_us` | `uint64_t` | Microseconds since `acq_init()` |
| `width_px` | `uint16_t` | Actual frame width in pixels |
| `height_px` | `uint16_t` | Actual frame height in pixels |

---

## Interface Contract with Other Modules

| Produces | Consumed by | Data | Notes |
|---|---|---|---|
| `cv::Mat` (BGR frame) | MOD-02 | Raw top-view image | Used as the source frame for preprocessing |
| `acq_frame_meta_t` | MOD-02, MOD-03 | Frame metadata | Optional |

---

## Known Limitations and TODOs

- Limitation: The camera sees only the top face of the cube, so side and bottom defects are outside the inspection scope.
- Limitation: Capture latency can vary under low-light conditions as auto-exposure adjusts.
- TODO: Add a fixed camera mount and calibration note for repeatable top-view positioning.
- TODO: Add a configurable resolution setter for faster inference experiments.

---

## Version History

| Version | Date | Changes |
|---|---|---|
| v0.1 | 2026-03-27 | Initial draft - `acq_init`, `acq_capture`, `acq_deinit`; added `acq_frame_meta_t` and status enum. |
| v0.2 | 2026-05-16 | Updated for top-mounted cube inspection workflow. |
