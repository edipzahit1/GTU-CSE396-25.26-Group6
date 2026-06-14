# MOD-03 - AI Inspection Module

Runs a YOLO-style AI model on prepared top-view images of 3D printed cubes and classifies each cube as good or defective. The module focuses on visible issues on the top surface and top edges only.

---

## Author

| Name | Student ID |
|------|------------|
| Abdullah Saglam | 210104004068 |

---

## Dependencies

| Dependency | Version | Notes |
|---|---|---|
| OpenCV | 4.x | Used for image handling and optional DNN integration |
| YOLO-compatible model | - | Trained for top-view cube inspection |
| MOD-02 | - | Provides prepared frame input |

---

## Quick-Start Integration

```cpp
#include "defect_detection.h"

detect_result_t result;

if (detect_init("models/cube_yolo.onnx") != DETECT_OK) {
    return -1;
}

detect_status_t status = detect_run_inference(prepared_frame, &result);

if (status == DETECT_OK) {
    if (result.is_defective) {
        // Cube is bad -> forward to MOD-09
    } else {
        // Cube is good -> forward to MOD-09
    }
}

detect_deinit();
```

---

## API Summary

| Function | Parameters | Return Type | Description |
|---|---|---|---|
| `detect_init` | `const char *model_path` | `detect_status_t` | Loads or initializes the YOLO/AI model. |
| `detect_run_inference` | `const cv::Mat &frame_input`, `detect_result_t *out_result` | `detect_status_t` | Runs AI inference on the prepared frame and returns the inspection result. |
| `detect_deinit` | `void` | `void` | Releases model resources. |

### `detect_result_t`

| Field | Type | Description |
|---|---|---|
| `is_defective` | `bool` | `true` if the AI model classifies the cube as bad |
| `confidence` | `float` | Confidence of the final classification |
| `defect_count` | `uint32_t` | Number of visible defect findings |
| `top_surface_issue` | `bool` | Top-surface issue detected |
| `color_issue` | `bool` | Color inconsistency detected |
| `predicted_label` | `char[]` | Predicted class label, such as `good_cube` or `bad_cube` |

### `detect_status_t`

| Code | Value | Description |
|---|---|---|
| `DETECT_OK` | `0` | Operation completed successfully |
| `DETECT_ERR_NULL_PTR` | `-1` | Output pointer was NULL |
| `DETECT_ERR_EMPTY_FRAME` | `-2` | Input frame was empty |
| `DETECT_ERR_MODEL` | `-3` | Model load or inference error |
| `DETECT_ERR_NOT_INIT` | `-4` | Inference called before `detect_init()` |

---

## Interface Contract

| Role | Data | Module | Notes |
|---|---|---|---|
| Consumes | Prepared Frame (`cv::Mat`) | From MOD-02 | Top-view cube image prepared for inference |
| Produces | `detect_result_t` | To MOD-09 | Final AI inspection result used for sorting |
| Produces | Good/Bad classification | To Sorting Pipeline | Determines accepted or rejected path |

---

## Detection Scope

From the top-view camera, this module is expected to judge visible cube quality based on AI training data. Typical visible issues may include:

- poor top-surface finish
- rough or uneven texture
- missing material on the top face
- visible blobs, bumps, or pits
- color inconsistency
- top-edge deformation visible from above

The module does not directly inspect side faces, the bottom face, or internal print defects because they are outside the camera view.

---

## Known Limitations and TODOs

- Limitation: Detection quality depends strongly on the training dataset quality and how well it matches the real cubes.
- Limitation: Top-view inspection cannot guarantee detection of defects hidden on side or bottom faces.
- TODO: Define the exact defect classes after collecting sample cube images.
- TODO: Add bounding-box or region output if defect localization is needed in the final demo.
- TODO: Add a confidence-threshold tuning step during calibration.

---

## Version History

| Version | Date | Changes |
|---|---|---|
| v0.1 | 2026-03-27 | Initial draft for contour-based defect classification. |
| v0.2 | 2026-03-29 | Updated README structure, data model, and module contract. |
| v0.3 | 2026-05-16 | Reworked as YOLO-style AI inspection for top-view cube classification. |
