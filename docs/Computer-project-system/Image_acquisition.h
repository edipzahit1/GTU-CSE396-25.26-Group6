#ifndef IMAGE_ACQUISITION_H
#define IMAGE_ACQUISITION_H

/**
 * @file  image_acquisition.h
 * @brief MOD-01 - Image Acquisition Module - Public Interface
 *
 * Captures top-view images of 3D printed cubes using a top-mounted
 * Raspberry Pi Camera Module v3. The camera sees the upper face of the
 * cube only and provides stabilized BGR frames for the AI inspection
 * pipeline.
 *
 * @author  Enes Ersoy  [220104004083]
 * @date    2026-03-27
 * @version 0.2
 *
 * Changelog:
 *   v0.1 (2026-03-27) - Initial draft for Raspberry Pi Camera Module v3 integration.
 *   v0.2 (2026-05-16) - Updated for top-mounted cube inspection workflow.
 */

#include <stdint.h>
#include <opencv2/core/mat.hpp>

/* ===================== CONFIG ===================== */

/* Number of initial frames to discard for auto-exposure stabilization */
#define ACQ_WARMUP_FRAMES       10

/* Default capture resolution */
#define ACQ_DEFAULT_WIDTH       1280
#define ACQ_DEFAULT_HEIGHT      720

/* Maximum time (ms) to wait for a frame before timeout */
#define ACQ_CAPTURE_TIMEOUT_MS  2000


/* ===================== STATUS ===================== */

/* Return codes used by all module functions */
typedef enum {
    ACQ_OK            =  0,   /* Operation successful */
    ACQ_ERR_INIT      = -1,   /* Camera initialization failed */
    ACQ_ERR_TIMEOUT   = -2,   /* Frame was not received in time */
    ACQ_ERR_NULL_PTR  = -3,   /* Null pointer passed as argument */
    ACQ_ERR_NOT_INIT  = -4    /* Capture called before initialization */
} acq_status_t;


/* ===================== METADATA ===================== */

/* Metadata associated with each captured frame */
typedef struct {
    uint32_t frame_id;      /* Incremental frame counter (resets on init) */
    uint64_t timestamp_us;  /* Time since initialization (in microseconds) */
    uint16_t width_px;      /* Frame width in pixels */
    uint16_t height_px;     /* Frame height in pixels */
} acq_frame_meta_t;


/* ===================== API ===================== */

/* Initializes the top-view camera and performs warm-up frame discard */
acq_status_t acq_init(void);

/* Captures a single top-view frame in BGR format.
 * out_meta can be NULL if metadata is not required.
 */
acq_status_t acq_capture(cv::Mat *out_frame, acq_frame_meta_t *out_meta);

/* Releases camera resources and shuts down the device */
void acq_deinit(void);

#endif /* IMAGE_ACQUISITION_H */
