#ifndef COLOR_PROCESSING_H
#define COLOR_PROCESSING_H

/**
 * @file  color_processing.h
 * @brief MOD-02 - Image Preparation and Color Check Module - Public Interface
 * @author  Halit Batuhan Aslan  [220104004003]
 * @date    2026-03-27
 * @version 0.2
 *
 * This module prepares top-view cube images for AI inference. It crops
 * the region of interest, normalizes lighting, resizes the frame to the
 * model input size, and optionally computes a simple color-consistency
 * summary that can support quality checks.
 *
 * Changelog:
 *   v0.1 (2026-03-27) - Initial draft for HSV masking and noise filtering.
 *   v0.2 (2026-05-16) - Updated for AI-based top-view cube inspection.
 */

#include <opencv2/core/mat.hpp>
#include <stdbool.h>
#include <stdint.h>

/* Dependencies: OpenCV 4.x, MOD-01 (image_acquisition.h) */

/* -- Constants --------------------------------------------------------------*/

#define COLOR_MODEL_INPUT_WIDTH   640  /* Width passed to AI model */
#define COLOR_MODEL_INPUT_HEIGHT  640  /* Height passed to AI model */
#define COLOR_TOP_MARGIN_PX       24   /* Margin used while cropping cube ROI */
#define COLOR_BRIGHTNESS_MIN      40   /* Minimum acceptable mean brightness */
#define COLOR_BRIGHTNESS_MAX      220  /* Maximum acceptable mean brightness */

/* -- Data Types -------------------------------------------------------------*/

/* Return codes for all color_* functions. */
typedef enum {
  COLOR_OK = 0,
  COLOR_ERR_NULL_PTR = -1, /* Required pointer was NULL */
  COLOR_ERR_EMPTY = -2,    /* Input cv::Mat was empty */
  COLOR_ERR_INTERNAL = -3  /* Unexpected OpenCV error */
} color_status_t;

/* Runtime color reference override for optional color consistency checks. */
typedef struct {
  uint8_t ref_r;
  uint8_t ref_g;
  uint8_t ref_b;
  uint8_t tolerance;
} color_reference_config_t;

/* Preprocessing and color-check result forwarded to MOD-03. */
typedef struct {
  bool color_warning;      /* true if color differs noticeably from reference */
  float mean_brightness;   /* Average brightness of processed frame */
  float color_distance;    /* Distance from configured reference color */
} color_result_t;

/* -- Public Functions -------------------------------------------------------*/

/**
 * @brief Prepare a top-view BGR frame for AI inference.
 *
 * The function crops the cube region, normalizes the frame, resizes it to
 * the configured model input size, and optionally fills a color summary.
 *
 * @return COLOR_OK on success, error code otherwise.
 */
color_status_t color_prepare_frame(const cv::Mat &input, cv::Mat *output,
                                   color_result_t *result);

/**
 * @brief Apply in-place normalization to improve consistency between captures.
 * @return COLOR_OK on success, error code otherwise.
 */
color_status_t color_normalize_frame(cv::Mat *frame);

/**
 * @brief Override the default cube color reference at runtime.
 * @return COLOR_OK on success, COLOR_ERR_NULL_PTR if cfg is NULL.
 */
color_status_t color_set_reference_profile(
    const color_reference_config_t *cfg);

#endif /* COLOR_PROCESSING_H */
