# MOD-02 - Image Preparation and Color Check Module

Prepares raw BGR frames from MOD-01 for AI inspection. This module crops the top-view region of interest, normalizes lighting, resizes the image to the model input size, and optionally computes a simple color-consistency summary for the cube surface.

---

## Author

| Name | Student ID |
|------|------------|
| Halit Batuhan ASLAN | 220104004003 |

---

## Dependencies

| Dependency | Version | Notes |
|---|---|---|
| OpenCV | 4.x | `libopencv-dev` |
| MOD-01 | v0.1+ | Provides the input `cv::Mat` frame via `acq_capture()` |

---

## Quick-Start Integration

```cpp
#include "image_acquisition.h"
#include "color_processing.h"
#include <opencv2/opencv.hpp>

int main() {
    acq_init();

    cv::Mat frame;
    acq_capture(&frame, nullptr);

    cv::Mat prepared;
    color_result_t result;
    color_status_t status = color_prepare_frame(frame, &prepared, &result);

    if (status == COLOR_OK) {
        // Forward prepared frame to MOD-03
        // Optional: use result.color_warning for diagnostics
    }

    acq_deinit();
    return 0;
}
```

---

## API Summary

| Function | Parameters | Return Type | Description |
|---|---|---|---|
| `color_prepare_frame` | `const cv::Mat &input`, `cv::Mat *output`, `color_result_t *result` | `color_status_t` | Crops, normalizes, resizes, and prepares the frame for AI inference. |
| `color_normalize_frame` | `cv::Mat *frame` | `color_status_t` | Applies in-place normalization to improve consistency across captures. |
| `color_set_reference_profile` | `const color_reference_config_t *cfg` | `color_status_t` | Sets the reference color profile used for optional color checks. |

### Status Codes (`color_status_t`)

| Code | Value | Meaning |
|---|---|---|
| `COLOR_OK` | 0 | Success |
| `COLOR_ERR_NULL_PTR` | -1 | A required pointer argument was `NULL` |
| `COLOR_ERR_EMPTY` | -2 | Input `cv::Mat` was empty |
| `COLOR_ERR_INTERNAL` | -3 | Unexpected internal OpenCV failure |

### Data Structures

**`color_result_t`** - optional summary forwarded to MOD-03 or MOD-09:

| Field | Type | Description |
|---|---|---|
| `color_warning` | `bool` | `true` if cube color differs noticeably from the reference |
| `mean_brightness` | `float` | Average brightness of the prepared frame |
| `color_distance` | `float` | Distance from the configured reference color |

**`color_reference_config_t`** - runtime reference profile:

| Field | Type | Description |
|---|---|---|
| `ref_r` | `uint8_t` | Reference red channel value |
| `ref_g` | `uint8_t` | Reference green channel value |
| `ref_b` | `uint8_t` | Reference blue channel value |
| `tolerance` | `uint8_t` | Allowed deviation around the reference |

---

## Interface Contract with Other Modules

| Consumes | From | Data | Notes |
|---|---|---|---|
| `cv::Mat` (BGR frame) | MOD-01 | Raw image | Must not be empty |

| Produces | Consumed by | Data | Notes |
|---|---|---|---|
| `cv::Mat` (prepared frame) | MOD-03 | Primary output | Input to AI inference |
| `color_result_t` | MOD-03, MOD-09 (optional) | Auxiliary summary | Can support diagnostics and logging |

---

## Known Limitations and TODOs

- Limitation: If lighting changes too much, color-consistency values may drift even when the cube is acceptable.
- Limitation: This module does not make the final good/bad decision; it only prepares input and optional color features.
- TODO: Add automatic cube ROI alignment for slightly shifted conveyor positions.
- TODO: Add histogram equalization or white-balance calibration mode.
- TODO: Save debug preview images during testing.

---

## Version History

| Version | Date | Changes |
|---|---|---|
| v0.1 | 2026-03-27 | Initial draft for HSV masking and noise filtering. |
| v0.2 | 2026-05-16 | Updated for AI preprocessing and optional color consistency checks. |
