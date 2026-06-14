// ==========================================================================
// Edge AI Quality Control System - Interactive Simulation Logic
// ==========================================================================

// --- 1. Document Elements ---
const btnStartSim = document.getElementById('btn-start-simulation');
const btnSimText = document.getElementById('btn-sim-text');
const simStateBadge = document.getElementById('sim-state-badge');
const conveyorBeltLine = document.getElementById('conveyor-belt-line');
const conveyorCube = document.getElementById('conveyor-cube');
const irSensorBeam1 = document.getElementById('ir-sensor-beam-1');
const irSensorBeam2 = document.getElementById('ir-sensor-beam-2');
const cameraViewCone = document.getElementById('camera-view-cone');
const cameraFlash = document.getElementById('camera-flash');
const shutterFlashOverlay = document.getElementById('svg-shutter-flash');
const aiRipple1 = document.getElementById('ai-ripple-1');
const aiRipple2 = document.getElementById('ai-ripple-2');
const servoFlippingBox = document.getElementById('servo-flipping-box');

// Dashboard metrics elements
const statInspected = document.getElementById('stat-inspected');
const statDefects = document.getElementById('stat-defects');
const statYield = document.getElementById('stat-yield');
const statLatency = document.getElementById('stat-latency');

// Live feed camera elements
const cameraStandbyScreen = document.getElementById('camera-standby-screen');
const cameraPulse = document.getElementById('camera-pulse');
const cameraDot = document.getElementById('camera-dot');
const cameraStateText = document.getElementById('camera-state-text');
const cameraScanline = document.getElementById('camera-scanline');
const liveCubeGroup = document.getElementById('live-cube-group');
const liveBoundingBox = document.getElementById('live-bounding-box');
const bboxPolygon = document.getElementById('bbox-polygon');
const bboxLabel = document.getElementById('bbox-label');

// Logs terminal elements
const terminalContainer = document.getElementById('terminal-log-container');
const btnClearLogs = document.getElementById('btn-clear-logs');
const terminalInputMimic = document.getElementById('terminal-input-mimic');

// --- 2. Complete Source Code Database (Header Files) ---

const systemLogicHeaderCode = `#ifndef MODULE_SYSTEM_LOGIC_H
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

#endif /* MODULE_SYSTEM_LOGIC_H */`;

const colorProcessingHeaderCode = `#ifndef COLOR_PROCESSING_H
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

#endif /* COLOR_PROCESSING_H */`;

const conveyorControlHeaderCode = `#ifndef MODULE_CONVEYOR_H
#define MODULE_CONVEYOR_H

/**
 * @file    conveyor_control.h
 * @brief   MOD-06 — Conveyor Control — Public Interface
 *
 * This module owns the low-level hardware control of the NEMA 17
 * stepper motor driving the conveyor belt via a DRV8825 driver:
 *
 * Verified project wiring used by this interface:
 *   - Controller board: Arduino Uno
 *   - DRV8825 DIR    -> Arduino D2
 *   - DRV8825 STEP   -> Arduino D3
 *   - DRV8825 ENABLE -> Arduino D5
 *   - DRV8825 RESET and SLEEP are tied to Arduino 5V
 *   - DRV8825 VMOT is powered from the external 12V / 5A PSU
 *   - A 100 uF electrolytic capacitor is placed across VMOT and GND
 *     close to the DRV8825 board
 *   - Motor model: NEMA 17 17HS4401
 *   - Coil mapping: A1=Red, A2=Blue, B1=Black, B2=Green
 *   - All grounds are shared with the Arduino, LM2596, servo, IR sensor,
 *     and Raspberry Pi USB link
 *   - Driver current limit was adjusted to about 700 mV VREF
 *     (approximately 1.4 A limit)
 *
 *   [Rasp Pi]  MOD-09 command → Serial TX ("BELT_START\\n" / "BELT_STOP\\n")
 *   [Arduino]  Serial RX → DRV8825 STEP/DIR GPIO → NEMA 17 stepper motor
 *
 * Scope boundaries (what this module does NOT own):
 *   - IR sensor trigger detection            → MOD-08 (Sensor Interface)
 *   - Sorting servo actuation                → MOD-07 (Sorting Actuator)
 *   - Image capture and CV inference          → MOD-01 (Image Acquisition)
 *   - "PASS\\n" / "DEFECT\\n" serial responses → MOD-09 (System Logic)
 *
 * Inter-Module Contract:
 *   MOD-09 (Pi)      --serial "BELT_*\\n"--> MOD-06 (Arduino)
 *   MOD-06 (Arduino)  --serial "BELT_OK\\n"--> MOD-09 (Pi)
 *
 * Serial Port Sharing:
 *   MOD-06, MOD-07, and MOD-08 all communicate over a single USB serial
 *   link between the Pi and Arduino. MOD-09 (System Logic) acts as the
 *   serial multiplexer on the Pi side, routing commands and parsing
 *   responses by their prefix ("BELT_*", "SORT_*", "TRIGGER").
 *   This module MUST NOT open the serial port independently on the Pi —
 *   all serial I/O goes through MOD-09's shared serial handle.
 *
 * @author  Husniddin Ramazanov
 * @date    2026-03-29
 * @version 0.4
 *
 * Changelog:
 *   v0.1 (2026-03-27) - Initial draft for DC motor with pigpio (Pi-only).
 *   v0.2 (2026-03-29) - Redesigned for Arduino+Pi serial architecture
 *                        with NEMA 17 stepper + DRV8825 driver.
 *   v0.3 (2026-03-29) - Added full two-part API, constants, error codes,
 *                        and inter-module contract.
 *   v0.4 (2026-03-29) - Added BELT_DIR command, clarified shared serial
 *                        port design, fixed is_running semantics.
 */

#include <stdint.h>
#include <stdbool.h>

/* ================================================================ */
/*  COMMON TYPES                                                     */
/* ================================================================ */

/**
 * @brief  Belt direction selection.
 */
typedef enum
{
    CONVEYOR_FORWARD = 0, /**< Objects move toward sorting gate (default) */
    CONVEYOR_REVERSE = 1  /**< Objects move in reverse direction          */
} conveyor_dir_t;

/* ================================================================ */
/*  PART A — ARDUINO SIDE (DRV8825 Stepper Control + Serial RX)     */
/* ================================================================ */

/* ---------- Arduino Constants ----------------------------------- */

#define CONVEYOR_STEP_PIN 3         /**< Arduino digital pin → DRV8825 STEP    */
#define CONVEYOR_DIR_PIN 2          /**< Arduino digital pin → DRV8825 DIR     */
#define CONVEYOR_ENABLE_PIN 5       /**< Arduino digital pin → DRV8825 ENABLE  */
#define CONVEYOR_DEFAULT_SPEED 1000 /**< Default step interval in µs (1 ms)    */
#define CONVEYOR_MIN_SPEED_US 200   /**< Minimum step interval (fastest safe)  */
#define CONVEYOR_MAX_SPEED_US 5000  /**< Maximum step interval (slowest)       */
#define CONVEYOR_SERIAL_BAUD 115200 /**< Must match Pi-side baud rate           */

/* ---------- Arduino Serial Commands ----------------------------- */

#define CONVEYOR_CMD_START "BELT_START\\n"    /**< Start belt command           */
#define CONVEYOR_CMD_STOP "BELT_STOP\\n"      /**< Stop belt command            */
#define CONVEYOR_CMD_SPEED_PFX "BELT_SPEED:" /**< Speed command prefix         */
#define CONVEYOR_CMD_DIR_PFX "BELT_DIR:"     /**< Direction command prefix     */
#define CONVEYOR_CMD_ACK "BELT_OK\\n"         /**< Acknowledgement response     */

/* ---------- Arduino Status Codes -------------------------------- */

typedef enum
{
    CONVEYOR_ARD_OK = 0,               /**< Operation successful                  */
    CONVEYOR_ARD_ERR_INIT = -1,        /**< GPIO or Serial setup failed           */
    CONVEYOR_ARD_ERR_NOT_RUNNING = -2, /**< Command requires belt to be running   */
    CONVEYOR_ARD_ERR_BAD_CMD = -3      /**< Unrecognized serial command            */
} conveyor_ard_status_t;

/* ---------- Arduino API ----------------------------------------- */

/**
 * @brief  Initialize STEP, DIR, and ENABLE pins as OUTPUT.
 *         Open Serial at CONVEYOR_SERIAL_BAUD.
 *         DRV8825 ENABLE is set LOW (driver active).
 *         DIR pin is set to CONVEYOR_FORWARD by default.
 *         RESET and SLEEP must already be tied HIGH to Arduino 5V
 *         in the external wiring.
 *
 * Call once in Arduino setup().
 *
 * @return CONVEYOR_ARD_OK on success, CONVEYOR_ARD_ERR_INIT on failure.
 */
conveyor_ard_status_t conveyor_ard_init(void);

/**
 * @brief  Generate the next step pulse if the belt is running and
 *         the configured step interval has elapsed.
 *
 * Call this in every iteration of Arduino loop(). Uses micros()
 * for timing. No-op if belt is stopped.
 *
 * @return CONVEYOR_ARD_OK if a step was generated or belt is idle,
 *         CONVEYOR_ARD_ERR_NOT_RUNNING if explicitly queried while stopped.
 */
conveyor_ard_status_t conveyor_ard_update(void);

/**
 * @brief  Read and parse incoming serial commands from Raspberry Pi.
 *
 * Supported commands:
 *   "BELT_START\\n"       → start belt at current speed & direction
 *   "BELT_STOP\\n"        → stop belt immediately
 *   "BELT_SPEED:xxx\\n"   → set step interval to xxx microseconds
 *   "BELT_DIR:0\\n"       → set direction to FORWARD
 *   "BELT_DIR:1\\n"       → set direction to REVERSE
 *
 * Sends "BELT_OK\\n" as acknowledgement after each valid command.
 *
 * Call this in every iteration of Arduino loop().
 *
 * @note   On the real system, this function reads from the shared
 *         Serial line. The Arduino main loop is responsible for
 *         dispatching commands to MOD-06, MOD-07, and MOD-08 based
 *         on the command prefix.
 *
 * @return CONVEYOR_ARD_OK on success or no data available,
 *         CONVEYOR_ARD_ERR_BAD_CMD if unrecognized command received.
 */
conveyor_ard_status_t conveyor_ard_check_serial(void);

/**
 * @brief  Check if the belt motor is currently active.
 *
 * @return true if the belt is running, false otherwise.
 */
bool conveyor_ard_is_running(void);

/* ================================================================ */
/*  PART B — RASPBERRY PI SIDE (Serial Command TX + Status Query)   */
/* ================================================================ */

/*
 * IMPORTANT — Shared Serial Port Design:
 *
 * On the physical system, MOD-06, MOD-07, and MOD-08 all share a
 * single USB serial connection (/dev/ttyACM0) between the Pi and
 * Arduino. MOD-09 (System Logic) owns the serial file descriptor
 * and acts as the multiplexer.
 *
 * The conveyor_pi_* functions below accept a serial file descriptor
 * parameter (serial_fd) provided by MOD-09 rather than opening
 * the port themselves. This prevents conflicts with other modules.
 *
 * For standalone testing, pass a file descriptor opened with:
 *   int fd = open("/dev/ttyACM0", O_RDWR | O_NOCTTY);
 */

/* ---------- Pi Constants ---------------------------------------- */

#define CONVEYOR_PI_SERIAL_DEV "/dev/ttyACM0" /**< Default Arduino serial device  */
#define CONVEYOR_PI_BAUD 115200               /**< Must match Arduino baud rate   */
#define CONVEYOR_PI_ACK_TIMEOUT_MS 500        /**< Timeout for Arduino ACK (ms)   */

/* ---------- Pi Status Codes ------------------------------------- */

typedef enum
{
    CONVEYOR_PI_OK = 0,              /**< Operation successful                   */
    CONVEYOR_PI_ERR_INIT = -1,       /**< Serial port open/config failed         */
    CONVEYOR_PI_ERR_NOT_INIT = -2,   /**< Called before conveyor_pi_init()       */
    CONVEYOR_PI_ERR_NULL_PTR = -3,   /**< NULL pointer argument                  */
    CONVEYOR_PI_ERR_TIMEOUT = -4,    /**< No acknowledgement from Arduino        */
    CONVEYOR_PI_ERR_SPEED_RANGE = -5 /**< Speed value outside valid range        */
} conveyor_pi_status_t;

/* ---------- Pi API ---------------------------------------------- */

/**
 * @brief  Initialize the conveyor module with a shared serial file
 *         descriptor provided by MOD-09.
 *
 * For standalone testing, pass -1 to have this function open
 * CONVEYOR_PI_SERIAL_DEV internally.
 *
 * Must be called before any other conveyor_pi_* function.
 *
 * @param  serial_fd  Shared serial file descriptor from MOD-09,
 *                    or -1 for standalone mode.
 * @return CONVEYOR_PI_OK on success, CONVEYOR_PI_ERR_INIT on failure.
 */
conveyor_pi_status_t conveyor_pi_init(int serial_fd);

/**
 * @brief  Start the conveyor belt at the specified speed and direction.
 *
 * Sends "BELT_DIR:x\\n" followed by "BELT_SPEED:xxx\\n" and
 * "BELT_START\\n" to Arduino.
 * Waits for "BELT_OK\\n" acknowledgement within CONVEYOR_PI_ACK_TIMEOUT_MS.
 *
 * @param  speed_us  Step interval in microseconds. Must be between
 *                   CONVEYOR_MIN_SPEED_US and CONVEYOR_MAX_SPEED_US.
 * @param  dir       Belt direction (CONVEYOR_FORWARD or CONVEYOR_REVERSE).
 * @return CONVEYOR_PI_OK on success,
 *         CONVEYOR_PI_ERR_SPEED_RANGE if speed is out of bounds,
 *         CONVEYOR_PI_ERR_TIMEOUT if Arduino does not acknowledge.
 */
conveyor_pi_status_t conveyor_pi_start(uint16_t speed_us, conveyor_dir_t dir);

/**
 * @brief  Stop the conveyor belt.
 *
 * Sends "BELT_STOP\\n" to Arduino. Waits for acknowledgement.
 *
 * @return CONVEYOR_PI_OK on success,
 *         CONVEYOR_PI_ERR_TIMEOUT if Arduino does not acknowledge.
 */
conveyor_pi_status_t conveyor_pi_stop(void);

/**
 * @brief  Update belt speed without stopping the motor.
 *
 * Sends "BELT_SPEED:xxx\\n" to Arduino. The change takes effect
 * on the next step pulse.
 *
 * @param  speed_us  New step interval in microseconds.
 * @return CONVEYOR_PI_OK on success,
 *         CONVEYOR_PI_ERR_SPEED_RANGE if speed is out of bounds.
 */
conveyor_pi_status_t conveyor_pi_set_speed(uint16_t speed_us);

/**
 * @brief  Change belt direction without stopping the motor.
 *
 * Sends "BELT_DIR:x\\n" to Arduino where x is 0 (forward) or
 * 1 (reverse). Direction change takes effect on the next step pulse.
 *
 * @param  dir  New belt direction.
 * @return CONVEYOR_PI_OK on success,
 *         CONVEYOR_PI_ERR_TIMEOUT if Arduino does not acknowledge.
 */
conveyor_pi_status_t conveyor_pi_set_direction(conveyor_dir_t dir);

/**
 * @brief  Check whether the belt is currently running.
 *
 * Returns a locally cached status updated by the last start/stop
 * command. Does NOT perform a serial round-trip to Arduino.
 *
 * @param  out_running  Pointer to store the result (true = running).
 * @return CONVEYOR_PI_OK on success,
 *         CONVEYOR_PI_ERR_NULL_PTR if out_running is NULL.
 */
conveyor_pi_status_t conveyor_pi_is_running(bool *out_running);

/**
 * @brief  Close the serial port (standalone mode only).
 *
 * If initialized with a shared file descriptor from MOD-09,
 * this function only clears internal state — it does NOT close
 * the shared descriptor.
 *
 * After this call, conveyor_pi_init() must be called again to
 * use any conveyor_pi_* function.
 */
void conveyor_pi_deinit(void);

#endif /* MODULE_CONVEYOR_H */`;

const defectDetectionHeaderCode = `#ifndef MODULE_DEFECT_DETECTION_H
#define MODULE_DEFECT_DETECTION_H

/**
 * @file    defect_detection.h
 * @brief   AI-based cube inspection interface for quality control
 * @author  Abdullah Saglam
 * @date    2026-03-27
 * @version 0.3
 *
 * This module runs a YOLO-style AI model on top-view images of 3D printed
 * cubes and classifies each cube as good or defective. The model may also
 * localize visible defects on the top surface if the trained model supports it.
 */

#include <stdbool.h>
#include <stdint.h>
#include <opencv2/core/mat.hpp>

/* -- Constants -------------------------------------------- */

#define DETECT_MIN_CONFIDENCE 0.50f   /* Minimum acceptable model confidence */
#define DETECT_MAX_LABEL_LEN  32      /* Max label length stored in result */

/* -- Data Types -------------------------------------------- */

/* Return codes for defect detection operations */
typedef enum {
    DETECT_OK = 0,
    DETECT_ERR_NULL_PTR = -1,
    DETECT_ERR_EMPTY_FRAME = -2,
    DETECT_ERR_MODEL = -3,
    DETECT_ERR_NOT_INIT = -4
} detect_status_t;

/* Result of AI-based cube inspection */
typedef struct {
    bool is_defective;                /* True if cube is classified as bad */
    float confidence;                 /* Confidence of final decision */
    uint32_t defect_count;            /* Number of visible defect findings */
    bool top_surface_issue;           /* Surface issue visible from top view */
    bool color_issue;                 /* Color inconsistency observed */
    char predicted_label[DETECT_MAX_LABEL_LEN]; /* e.g. good_cube or bad_cube */
} detect_result_t;

/* -- Public Functions ------------------------------------- */

/**
 * @brief  Load or initialize the AI inspection model.
 * @param  model_path  Path to YOLO/AI model file.
 * @return DETECT_OK on success, negative error code otherwise.
 */
detect_status_t detect_init(const char *model_path);

/**
 * @brief  Run AI inference on a processed top-view frame.
 * @param  frame_input  Preprocessed frame generated by MOD-02
 * @param  out_result   Pointer to store detection result
 * @return DETECT_OK on success, negative error code otherwise
 */
detect_status_t detect_run_inference(const cv::Mat &frame_input,
                                     detect_result_t *out_result);

/**
 * @brief  Release model resources.
 */
void detect_deinit(void);

#endif /* MODULE_DEFECT_DETECTION_H */`;

const imageAcquisitionHeaderCode = `#ifndef IMAGE_ACQUISITION_H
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

#endif /* IMAGE_ACQUISITION_H */`;

const sensorInterfaceHeaderCode = `#ifndef MODULE_SENSOR_H
#define MODULE_SENSOR_H

/**
 * @file    sensor_interface.h
 * @brief   MOD-08 — IR Sensor Interface — Public Interface
 *
 * This module owns the full product-detection trigger pipeline:
 *
 * Verified project wiring used by this interface:
 *   - Controller board: Arduino Uno
 *   - IR sensor OUT -> Arduino D4
 *   - IR sensor VCC -> Arduino 5V
 *   - IR sensor GND -> common ground
 *   - Sensor board pin order must be checked from the printed labels
 *     on the module, because physical left/right order can vary
 *
 *   [Arduino]  IR Sensor GPIO → debounce → Serial TX ("TRIGGER\\n")
 *   [Rasp Pi]  Serial RX ("TRIGGER\\n") → callback notification to MOD-09
 *
 * Scope boundaries (what this module does NOT own):
 *   - "PASS\\n" / "DEFECT\\n" serial responses   → MOD-09 (System Logic)
 *   - Servo actuation on sort decision          → MOD-07 (Sorting Actuator)
 *   - Conveyor motor control                    → MOD-06 (Conveyor Control)
 *   - Image capture logic                       → MOD-01 (Image Acquisition)
 *
 * Inter-Module Contract:
 *   MOD-08 (Arduino) --serial "TRIGGER\\n"--> MOD-08 (Pi)
 *   MOD-08 (Pi)      --callback-----------> MOD-09 (System Logic)
 *
 * Serial Port Sharing:
 *   MOD-06, MOD-07, and MOD-08 all communicate over a single USB serial
 *   link between the Pi and Arduino. MOD-09 (System Logic) acts as the
 *   serial multiplexer on the Pi side, routing commands and parsing
 *   responses by their prefix ("BELT_*", "SORT_*", "TRIGGER").
 *   This module MUST NOT open the serial port independently on the Pi —
 *   all serial I/O goes through MOD-09's shared serial handle.
 *
 * @author  Qais Waseem M. Qasho'
 * @date    2026-03-29
 * @version 0.4
 *
 * Changelog:
 *   v0.1 (2026-03-27) - Initial draft for GPIO-based interrupt detection.
 *   v0.2 (2026-03-28) - Added event metadata and enable/disable API.
 *   v0.3 (2026-03-28) - Redesigned for Arduino+Pi serial architecture.
 *                        Split into Arduino-side and Pi-side interfaces.
 *   v0.4 (2026-03-29) - Added shared serial_fd parameter to Pi-side init
 *                        matching MOD-06 pattern. Added process_message().
 */

#include <stdint.h>
#include <stdbool.h>

/* ================================================================ */
/*  PART A — ARDUINO SIDE (IR Sensor Read + Serial Transmit)        */
/* ================================================================ */

/* ---------- Arduino Constants ----------------------------------- */

#define SENSOR_IR_PIN           4       /**< Arduino digital pin for IR sensor     */
#define SENSOR_DEBOUNCE_MS      50      /**< Debounce window to reject noise (ms)  */
#define SENSOR_SERIAL_BAUD      115200  /**< Must match Pi-side baud rate           */
#define SENSOR_TRIGGER_MSG      "TRIGGER\\n"  /**< Exact string sent over serial    */

/* ---------- Arduino Status Codes -------------------------------- */

typedef enum {
    SENSOR_ARD_OK            =  0,   /**< Operation successful                    */
    SENSOR_ARD_ERR_INIT      = -1,   /**< GPIO or Serial setup failed             */
    SENSOR_ARD_ERR_DEBOUNCE  = -2    /**< Trigger rejected (within debounce)      */
} sensor_ard_status_t;

/* ---------- Arduino API ----------------------------------------- */

/**
 * @brief  Initialize the IR sensor pin as INPUT and open Serial at
 *         SENSOR_SERIAL_BAUD.
 *
 * Call once in Arduino setup().
 *
 * @return SENSOR_ARD_OK on success, SENSOR_ARD_ERR_INIT on failure.
 */
sensor_ard_status_t sensor_ard_init(void);

/**
 * @brief  Poll the IR sensor and send "TRIGGER\\n" if a valid
 *         (debounced) detection occurs.
 *
 * Call this in every iteration of Arduino loop(). Internally tracks
 * the last trigger time and ignores repeated signals within
 * SENSOR_DEBOUNCE_MS.
 *
 * @return SENSOR_ARD_OK if trigger was sent,
 *         SENSOR_ARD_ERR_DEBOUNCE if rejected by debounce filter.
 */
sensor_ard_status_t sensor_ard_poll(void);

/**
 * @brief  Read the raw (unfiltered) state of the IR sensor pin.
 *
 * Useful for diagnostics only — does NOT send any serial message.
 *
 * @return true if an object is currently blocking the IR beam.
 */
bool sensor_ard_raw_read(void);


/* ================================================================ */
/*  PART B — RASPBERRY PI SIDE (Serial Receive + Callback)          */
/* ================================================================ */

/* ---------- Pi Constants ---------------------------------------- */

#define SENSOR_PI_SERIAL_DEV    "/dev/ttyACM0"  /**< Default Arduino serial device */
#define SENSOR_PI_BAUD          115200           /**< Must match Arduino baud rate  */
#define SENSOR_PI_READ_TIMEOUT_MS  100           /**< Serial read timeout (ms)      */

/* ---------- Pi Status Codes ------------------------------------- */

typedef enum {
    SENSOR_PI_OK             =  0,   /**< Operation successful                    */
    SENSOR_PI_ERR_INIT       = -1,   /**< Serial port open/config failed          */
    SENSOR_PI_ERR_NOT_INIT   = -2,   /**< Called before sensor_pi_init()          */
    SENSOR_PI_ERR_NULL_PTR   = -3,   /**< NULL pointer argument                   */
    SENSOR_PI_ERR_TIMEOUT    = -4    /**< No trigger received within timeout      */
} sensor_pi_status_t;

/* ---------- Pi Event Metadata ----------------------------------- */

/**
 * @brief  Metadata attached to each received trigger event.
 *
 * Provided to MOD-09 (System Logic) via callback so it can
 * coordinate MOD-01 image capture with a specific event.
 */
typedef struct {
    uint32_t event_id;        /**< Incremental counter (resets on init)           */
    uint64_t timestamp_us;    /**< Microseconds since sensor_pi_init()            */
} sensor_event_t;

/* ---------- Pi Callback Type ------------------------------------ */

/**
 * @brief  Callback invoked when a valid "TRIGGER\\n" is received.
 *
 * @param  event  Metadata for this detection. Pointer valid only
 *                during callback execution — copy if needed.
 *
 * @note   Called from the serial listener thread. Implementation
 *         should be fast (set a flag / enqueue work for MOD-09).
 */
typedef void (*sensor_trigger_cb_t)(const sensor_event_t *event);

/* ---------- Pi API ---------------------------------------------- */

/**
 * @brief  Initialize the sensor module with a shared serial file
 *         descriptor provided by MOD-09.
 *
 * For standalone testing, pass -1 to have this function open
 * SENSOR_PI_SERIAL_DEV internally and start a background listener
 * thread.
 *
 * In shared mode (serial_fd >= 0), no listener thread is started.
 * MOD-09 reads from the shared serial port and calls
 * sensor_pi_process_message() when it receives a "TRIGGER" line.
 *
 * Must be called before any other sensor_pi_* function.
 *
 * @param  serial_fd  Shared serial file descriptor from MOD-09,
 *                    or -1 for standalone mode.
 * @return SENSOR_PI_OK on success, SENSOR_PI_ERR_INIT on failure.
 */
sensor_pi_status_t sensor_pi_init(int serial_fd);

/**
 * @brief  Register a callback for trigger events from Arduino.
 *
 * Only one callback is active at a time. Calling again replaces
 * the previous one. Pass NULL to clear.
 *
 * @param  cb  Function to call when "TRIGGER\\n" is received.
 * @return SENSOR_PI_OK on success,
 *         SENSOR_PI_ERR_NOT_INIT if not initialized.
 */
sensor_pi_status_t sensor_pi_set_callback(sensor_trigger_cb_t cb);

/**
 * @brief  Temporarily ignore incoming trigger messages.
 *
 * Useful when MOD-09 enters STATE_SORTING or STATE_ERROR.
 * Messages received while disabled are silently discarded.
 *
 * @return SENSOR_PI_OK on success.
 */
sensor_pi_status_t sensor_pi_disable(void);

/**
 * @brief  Resume processing trigger messages after a disable call.
 *
 * @return SENSOR_PI_OK on success.
 */
sensor_pi_status_t sensor_pi_enable(void);

/**
 * @brief  Get the total number of valid triggers received since init.
 *
 * @param  out_count  Pointer to store the count.
 * @return SENSOR_PI_OK on success, SENSOR_PI_ERR_NULL_PTR if NULL.
 */
sensor_pi_status_t sensor_pi_get_event_count(uint32_t *out_count);

/**
 * @brief  Process a serial message received by MOD-09's dispatcher.
 *
 * In shared serial mode, MOD-09 reads lines from the shared serial
 * port. When it receives "TRIGGER\\n", it calls this function so
 * MOD-08 can generate event metadata and invoke the registered
 * callback.
 *
 * @return SENSOR_PI_OK if trigger was processed,
 *         SENSOR_PI_ERR_NOT_INIT if not initialized.
 */
sensor_pi_status_t sensor_pi_process_message(const char *message);

/**
 * @brief  Stop the listener thread (standalone mode) and close the
 *         serial port. In shared mode, only clears internal state.
 */
void sensor_pi_deinit(void);

#endif /* MODULE_SENSOR_H */`;

const sortingActuatorHeaderCode = `#ifndef SORTING_ACTUATOR_H
#define SORTING_ACTUATOR_H

/**
 * @file    sorting_actuator.h
 * @brief   MOD-07 — Sorting Actuator — Public Interface
 *
 * Controls the MG995 servo motor responsible for rotating the sorting
 * carousel to route products into either the accepted or rejected bin.
 *
 * Verified project wiring used by this interface:
 *   - Controller board: Arduino Uno
 *   - MG995 signal (orange) -> Arduino D9
 *   - MG995 VCC (red) -> LM2596 5V output
 *   - MG995 GND (brown) -> common ground
 *   - LM2596 input is fed from the shared 12V / 5A PSU
 *   - LM2596 output must be adjusted to about 5.0V before connecting
 *     the servo
 *   - A 100 uF electrolytic capacitor is placed across the servo
 *     5V and GND rails
 *   - Servo power does not come from the Arduino 5V pin
 *
 * Architecture (Arduino + Pi serial, matching MOD-06 and MOD-08):
 *
 *   [Rasp Pi]  MOD-09 command → Serial TX ("SORT_PASS\\n" / "SORT_REJECT\\n")
 *   [Arduino]  Serial RX → Servo PWM control → MG995 servo motor
 *
 * Scope boundaries (what this module does NOT own):
 *   - Defect classification logic           → MOD-03 (Defect Detection)
 *   - Sort decision (pass/reject)           → MOD-09 (System Logic)
 *   - IR trigger and product detection      → MOD-08 (Sensor Interface)
 *   - Conveyor belt motor control           → MOD-06 (Conveyor Control)
 *
 * Inter-Module Contract:
 *   MOD-09 (Pi)      --serial "SORT_*\\n"-->  MOD-07 (Arduino)
 *   MOD-07 (Arduino)  --serial "SORT_OK\\n"-->  MOD-09 (Pi)
 *   MOD-07 (Arduino)  --serial "SORT_READY\\n"--> MOD-09 (Pi)
 *
 * Serial Port Sharing:
 *   MOD-06, MOD-07, and MOD-08 all communicate over a single USB serial
 *   link between the Pi and Arduino. MOD-09 (System Logic) acts as the
 *   serial multiplexer on the Pi side, routing commands and parsing
 *   responses by their prefix ("BELT_*", "SORT_*", "TRIGGER").
 *   This module MUST NOT open the serial port independently on the Pi —
 *   all serial I/O goes through MOD-09's shared serial handle.
 *
 * @author  Edip Zahit Güney
 * @date    2026-03-29
 * @version 0.4
 */

#include <stdint.h>
#include <stdbool.h>

/* ================================================================ */
/*  COMMON TYPES                                                     */
/* ================================================================ */

/**
 * @brief Target bin selection for the sorting carousel.
 */
typedef enum {
    BIN_ACCEPTED = 0,   /**< Route product to the accepted/normal output bin.    */
    BIN_REJECTED = 1    /**< Route product to the defective/reject output bin.   */
} actuator_bin_t;

/* ================================================================ */
/*  PART A — ARDUINO SIDE (MG995 Servo Control + Serial RX)         */
/* ================================================================ */

/* ---------- Arduino Constants ----------------------------------- */

#define ACTUATOR_SERVO_PIN        9       /**< Arduino digital pin → MG995 PWM signal   */
#define ACTUATOR_BIN_ACCEPTED_DEG 0       /**< Servo angle (°) for accepted-product bin  */
#define ACTUATOR_BIN_REJECTED_DEG 90      /**< Servo angle (°) for rejected/defect bin   */
#define ACTUATOR_SERIAL_BAUD      115200  /**< Must match Pi-side baud rate              */

/* ---------- Arduino Serial Commands ----------------------------- */

#define ACTUATOR_CMD_PASS     "SORT_PASS\\n"    /**< Sort to accepted bin           */
#define ACTUATOR_CMD_REJECT   "SORT_REJECT\\n"  /**< Sort to rejected bin           */
#define ACTUATOR_CMD_ACK      "SORT_OK\\n"      /**< Acknowledgement response       */
#define ACTUATOR_CMD_READY    "SORT_READY\\n"   /**< Servo reached target position  */

/* ---------- Arduino Status Codes -------------------------------- */

typedef enum {
    ACTUATOR_ARD_OK           =  0,   /**< Operation successful                    */
    ACTUATOR_ARD_ERR_INIT     = -1,   /**< Servo attach or Serial setup failed     */
    ACTUATOR_ARD_ERR_BAD_CMD  = -2,   /**< Unrecognized serial command             */
    ACTUATOR_ARD_ERR_BUSY     = -3    /**< Servo still moving from previous cmd    */
} actuator_ard_status_t;

/* ---------- Arduino API ----------------------------------------- */

/**
 * @brief  Attach the servo on ACTUATOR_SERVO_PIN and move to the
 *         home position (ACTUATOR_BIN_ACCEPTED_DEG).
 *         Open Serial at ACTUATOR_SERIAL_BAUD.
 */
actuator_ard_status_t actuator_ard_init(void);

/**
 * @brief  Read and parse incoming serial commands from Raspberry Pi.
 */
actuator_ard_status_t actuator_ard_check_serial(void);

/**
 * @brief  Check if the servo has finished its last movement.
 */
bool actuator_ard_is_ready(void);

/**
 * @brief  Read the current servo position in degrees.
 */
uint8_t actuator_ard_get_angle(void);

/* ================================================================ */
/*  PART B — RASPBERRY PI SIDE (Serial Command TX + Status Query)   */
/* ================================================================ */

/* ---------- Pi Constants ---------------------------------------- */

#define ACTUATOR_PI_SERIAL_DEV     "/dev/ttyACM0" /**< Default Arduino serial device  */
#define ACTUATOR_PI_BAUD           115200          /**< Must match Arduino baud rate   */
#define ACTUATOR_PI_ACK_TIMEOUT_MS 500             /**< Timeout for Arduino ACK (ms)   */
#define ACTUATOR_PI_MOVE_TIMEOUT_MS 1000           /**< Timeout for servo movement (ms)*/

/* ---------- Pi Status Codes ------------------------------------- */

typedef enum {
    ACTUATOR_PI_OK            =  0,   /**< Operation successful                    */
    ACTUATOR_PI_ERR_INIT      = -1,   /**< Serial port open/config failed          */
    ACTUATOR_PI_ERR_NOT_INIT  = -2,   /**< Called before actuator_pi_init()        */
    ACTUATOR_PI_ERR_NULL_PTR  = -3,   /**< NULL pointer argument                   */
    ACTUATOR_PI_ERR_TIMEOUT   = -4,   /**< No acknowledgement from Arduino         */
    ACTUATOR_PI_ERR_STALL     = -5    /**< Servo did not reach target in time       */
} actuator_pi_status_t;

/* ---------- Pi API ---------------------------------------------- */

/**
 * @brief  Initialize the actuator module with a shared serial file
 *         descriptor provided by MOD-09.
 */
actuator_pi_status_t actuator_pi_init(int serial_fd);

/**
 * @brief  Command the carousel to move to the specified bin.
 */
actuator_pi_status_t actuator_pi_move_to_bin(actuator_bin_t target);

/**
 * @brief  Query whether the servo has finished its last movement.
 */
actuator_pi_status_t actuator_pi_is_ready(bool *out_ready);

/**
 * @brief  Process a serial message received by MOD-09's dispatcher.
 */
actuator_pi_status_t actuator_pi_process_message(const char *message);

/**
 * @brief  Read the last-known servo angle in degrees (cached on Pi side).
 */
uint8_t actuator_pi_get_angle(void);

/**
 * @brief  Release internal state.
 */
void actuator_pi_deinit(void);

#endif /* SORTING_ACTUATOR_H */`;

const webBackendHeaderCode = `#ifndef MODULE_WEB_BACKEND_H
#define MODULE_WEB_BACKEND_H

/**
 * @file    web_backend.h
 * @brief   MOD-04 — Web Backend — Public Interface
 *
 * Provides a Node.js/Express-based REST API to log inspection data,
 * maintain persistent statistics, and serve telemetry to the
 * dashboard (MOD-05).
 *
 * Inter-Module Contract:
 *   MOD-09 (System Logic)  --HTTP POST /api/inspection-->  MOD-04
 *   MOD-05 (Web Frontend)  --HTTP GET  /api/stats----->  MOD-04
 *
 * @author  Rabia Çerçi
 * @date    2026-03-29
 * @version 0.2
 */

#include <stdint.h>
#include <stdbool.h>

/* ================================================================ */
/*  CONSTANTS                                                       */
/* ================================================================ */

#define WEB_BACKEND_PORT        3000    /**< Default HTTP server port        */
#define WEB_BACKEND_HOST        "0.0.0.0" /**< Bind address                 */

/* ================================================================ */
/*  STATUS CODES                                                    */
/* ================================================================ */

typedef enum {
    WEB_OK            =  0,   /**< Operation successful                    */
    WEB_ERR_INIT      = -1,   /**< Server failed to start                  */
    WEB_ERR_INVALID   = -2,   /**< Invalid request payload                 */
    WEB_ERR_STORAGE   = -3,   /**< Storage/persistence error               */
    WEB_ERR_NOT_READY = -4,   /**< Backend not initialized                 */
    WEB_ERR_CONN      = -5,   /**< Connection error                        */
    WEB_ERR_AUTH      = -6,   /**< Authentication error                    */
    WEB_ERR_PAYLOAD   = -7    /**< Payload format error                    */
} web_status_t;

/* ================================================================ */
/*  DATA TYPES                                                      */
/* ================================================================ */

/**
 * @brief  Log entry sent by MOD-09 after each cube inspection.
 */
typedef struct {
    uint32_t product_id;     /**< Incremental product counter (from MOD-09)  */
    bool     is_defective;   /**< true = bad cube, false = good cube         */
    uint32_t timestamp_ms;   /**< Milliseconds since system init (from MOD-09) */
} web_log_entry_t;

/**
 * @brief  Aggregated statistics returned by GET /api/stats.
 */
typedef struct {
    uint32_t total_inspected;   /**< Cumulative inspected products           */
    uint32_t total_defective;   /**< Cumulative defective products           */
    float    success_rate;      /**< (total - defective) / total  (0.0–1.0)  */
    uint64_t last_updated;      /**< Last update timestamp (Unix ms)         */
} web_stats_t;

/* ================================================================ */
/*  PUBLIC API                                                      */
/* ================================================================ */

/**
 * @brief  Initialize the web backend (start Express server).
 */
web_status_t web_backend_init(void);

/**
 * @brief  Log an inspection event.
 */
web_status_t web_backend_log_event(const web_log_entry_t *entry);

/**
 * @brief  Retrieve aggregated inspection statistics.
 */
web_status_t web_backend_get_stats(web_stats_t *out_stats);

/**
 * @brief  Shut down the web backend server.
 */
void web_backend_shutdown(void);

#endif /* MODULE_WEB_BACKEND_H */`;

const webFrontendHeaderCode = `#ifndef MODULE_WEB_FRONTEND_H
#define MODULE_WEB_FRONTEND_H

/**
*  @file    web_frontend.h
*  @brief   Interface for React dashboard data visualization
*  @author  Rabia Çerçi
*  @date    2026-03-27
*  @version 0.1
*/

#include <stdint.h>

/* -- Data Types -------------------------------------------- */

/** @brief Real-time metrics structure for React state updates */
typedef struct {
    uint32_t total_inspected;   /**< Cumulative count */
    uint32_t total_defective;   /**< Cumulative defects */
    float success_rate;         /**< Ratio of successful inspections */
    uint64_t last_updated;      /**< Last update timestamp */
} web_telemetry_t;

/* -- Public Functions ------------------------------------- */

/** @brief  Fetches current system performance metrics for the UI. */
int web_frontend_get_metrics(web_telemetry_t *out_data);

/** @brief  Updates the UI state to reflect a new sorting action. */
void web_frontend_update_status(const char* status);

#endif /* MODULE_WEB_FRONTEND_H */`;

const ideFilesData = {
    "system_logic": {
        title: "system_logic.h",
        code: systemLogicHeaderCode
    },
    "color_processing": {
        title: "color_processing.h",
        code: colorProcessingHeaderCode
    },
    "conveyor_control": {
        title: "conveyor_control.h",
        code: conveyorControlHeaderCode
    },
    "defect_detection": {
        title: "defect_detection.h",
        code: defectDetectionHeaderCode
    },
    "image_acquisition": {
        title: "Image_acquisition.h",
        code: imageAcquisitionHeaderCode
    },
    "sensor_interface": {
        title: "Sensor_Interface_Header.h",
        code: sensorInterfaceHeaderCode
    },
    "sorting_actuator": {
        title: "sorting_actuator.h",
        code: sortingActuatorHeaderCode
    },
    "web_backend": {
        title: "web_backend.h",
        code: webBackendHeaderCode
    },
    "web_frontend": {
        title: "web_frontend.h",
        code: webFrontendHeaderCode
    }
};

// --- 3. Dynamic C/C++ Syntax Highlighter ---
function highlightCode(code) {
    // 1. Escape HTML
    let escaped = code
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");
        
    const placeholders = [];
    
    // Helper to store literals safely
    function pushPlaceholder(str, cls) {
        const id = `___PLACEHOLDER_${placeholders.length}___`;
        placeholders.push({ id, html: `<span class="${cls}">${str}</span>` });
        return id;
    }
    
    // Save block comments /* ... */
    escaped = escaped.replace(/(\/\*([\s\S]*?)\*\/)/g, (match) => {
        return pushPlaceholder(match, 'code-comment');
    });
    
    // Save single-line comments // ...
    escaped = escaped.replace(/(\/\/.*)/g, (match) => {
        return pushPlaceholder(match, 'code-comment');
    });
    
    // Save strings "..."
    escaped = escaped.replace(/("[^"]*")/g, (match) => {
        return pushPlaceholder(match, 'code-string');
    });

    // Match macros / preprocessors #include, #define, #ifndef, etc.
    escaped = escaped.replace(/(#[a-zA-Z_]+)/g, '<span class="code-macro">$1</span>');

    // Highlight C/C++ keywords
    const keywords = ['if', 'else', 'while', 'for', 'return', 'switch', 'case', 'break', 'continue', 'default', 'true', 'false', 'define', 'ifndef', 'endif', 'include'];
    keywords.forEach(k => {
        const regex = new RegExp('\\b' + k + '\\b', 'g');
        escaped = escaped.replace(regex, `<span class="code-keyword">${k}</span>`);
    });

    // Highlight C/C++ types
    const types = ['void', 'int', 'bool', 'char', 'float', 'double', 'uint8_t', 'uint16_t', 'uint32_t', 'uint64_t', 'int8_t', 'int16_t', 'int32_t', 'int64_t', 'size_t', 'logic_status_t', 'logic_state_t', 'logic_sort_decision_t', 'log_entry_t', 'color_status_t', 'color_reference_config_t', 'color_result_t', 'conveyor_dir_t', 'conveyor_ard_status_t', 'conveyor_pi_status_t', 'cv::Mat', 'const', 'unsigned', 'typedef', 'enum', 'struct'];
    types.forEach(t => {
        const escapedType = t.replace('::', '\\:\\:');
        const regex = new RegExp('\\b' + escapedType + '\\b', 'g');
        escaped = escaped.replace(regex, `<span class="code-type">${t}</span>`);
    });

    // Highlight numbers
    escaped = escaped.replace(/\b([0-9]+\.?[0-9]*)\b/g, '<span class="code-number">$1</span>');

    // Restore comments and strings placeholders
    for (let i = placeholders.length - 1; i >= 0; i--) {
        escaped = escaped.replace(placeholders[i].id, placeholders[i].html);
    }

    return escaped;
}

// --- 4. UI Interaction Handlers ---

// Timeline details switching
const pipelineStepBtns = document.querySelectorAll('.pipeline-step-btn');
const stepDetailsContent = document.getElementById('step-details-content');
const stepTelemetryStatus = document.getElementById('step-telemetry-status');

if (pipelineStepBtns.length > 0 && stepDetailsContent && stepTelemetryStatus) {
    pipelineStepBtns.forEach(btn => {
        btn.addEventListener('click', () => {
            // Toggle active buttons style
            pipelineStepBtns.forEach(b => {
                b.classList.remove('active');
                b.querySelector('.step-num').className = 'step-num w-8 h-8 rounded-lg bg-slate-950 text-slate-500 border border-slate-800 flex items-center justify-center font-mono font-bold text-sm transition-colors';
                b.querySelector('h3').className = 'text-sm font-bold text-slate-400 group-hover:text-white transition-colors';
            });
            btn.classList.add('active');
            btn.querySelector('.step-num').className = 'step-num w-8 h-8 rounded-lg bg-cyan-950 text-cyan-400 border border-cyan-500/30 flex items-center justify-center font-mono font-bold text-sm transition-colors';
            btn.querySelector('h3').className = 'text-sm font-bold text-slate-200 group-hover:text-white transition-colors';

            const stepNum = btn.getAttribute('data-step');
            const data = timelineStepsData[stepNum];
            
            // Update details card
            if (data) {
                let specsHTML = '';
                data.specs.forEach(s => {
                    specsHTML += `
                    <div class="bg-slate-950/60 border border-slate-900 rounded-lg p-3.5 space-y-1">
                        <span class="text-[10px] font-mono text-cyan-400 font-semibold uppercase">${s.label}</span>
                        <p class="text-xs text-slate-300 font-mono">${s.value}</p>
                    </div>`;
                });

                stepDetailsContent.innerHTML = `
                    <div>
                        <span class="text-xs font-mono font-bold text-cyan-400 tracking-wider">${data.category}</span>
                        <h3 class="text-2xl font-extrabold text-white mt-1">${data.title}</h3>
                    </div>
                    
                    <p class="text-slate-300 leading-relaxed text-sm">
                        ${data.desc}
                    </p>

                    <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                        ${specsHTML}
                    </div>

                    <div class="space-y-2">
                        <h4 class="text-xs font-semibold text-slate-400 font-mono">Reference Implementation / Declarations</h4>
                        <pre class="bg-slate-950 p-4 rounded-lg border border-slate-900 overflow-x-auto text-[11px] font-mono text-slate-300"><code>${data.code}</code></pre>
                    </div>
                `;
                stepTelemetryStatus.innerHTML = `<span class="w-1.5 h-1.5 rounded-full bg-emerald-400 mr-1.5 animate-pulse"></span>ACTIVE`;
            }
        });
    });
}

// Technical specs tab switcher
const tabHardware = document.getElementById('tab-hardware');
const tabSoftware = document.getElementById('tab-software');
const panelHardware = document.getElementById('panel-hardware');
const panelSoftware = document.getElementById('panel-software');

if (tabHardware && tabSoftware && panelHardware && panelSoftware) {
    tabHardware.addEventListener('click', () => {
        tabHardware.className = 'flex-1 pb-3 text-sm font-semibold border-b-2 border-cyan-500 text-slate-200 transition-all';
        tabSoftware.className = 'flex-1 pb-3 text-sm font-semibold border-b-2 border-transparent text-slate-500 hover:text-slate-300 transition-all';
        
        panelHardware.style.display = 'grid';
        panelSoftware.style.display = 'none';
        setTimeout(() => {
            panelHardware.style.opacity = '1';
            panelSoftware.style.opacity = '0';
        }, 50);
    });

    tabSoftware.addEventListener('click', () => {
        tabSoftware.className = 'flex-1 pb-3 text-sm font-semibold border-b-2 border-cyan-500 text-slate-200 transition-all';
        tabHardware.className = 'flex-1 pb-3 text-sm font-semibold border-b-2 border-transparent text-slate-500 hover:text-slate-300 transition-all';
        
        panelSoftware.style.display = 'grid';
        panelHardware.style.display = 'none';
        setTimeout(() => {
            panelSoftware.style.opacity = '1';
            panelHardware.style.opacity = '0';
        }, 50);
    });
}

// IDE file tab switcher
const ideFileBtns = document.querySelectorAll('.ide-file-btn');
const ideCodeBlock = document.getElementById('ide-code-block');
const ideActiveTabTitle = document.getElementById('ide-active-tab-title');

function loadIdeFile(fileKey) {
    const file = ideFilesData[fileKey];
    if (file && ideActiveTabTitle && ideCodeBlock) {
        // Build active tab layout
        ideActiveTabTitle.innerHTML = `
            <span class="w-1.5 h-1.5 rounded-full bg-cyan-500"></span>
            <span>${file.title}</span>
        `;
        
        // Highlight code dynamically
        const highlighted = highlightCode(file.code);
        
        // Inject code with line wrappers
        const rawLines = highlighted.split('\n');
        let formattedCode = '';
        rawLines.forEach((line, idx) => {
            formattedCode += `<span class="ide-line"><span class="ide-line-num">${idx + 1}</span>${line}</span>`;
        });
        
        ideCodeBlock.innerHTML = formattedCode;
    }
}

if (ideFileBtns.length > 0 && ideCodeBlock && ideActiveTabTitle) {
    ideFileBtns.forEach(btn => {
        btn.addEventListener('click', () => {
            ideFileBtns.forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            const fileKey = btn.getAttribute('data-file');
            loadIdeFile(fileKey);
        });
    });
    
    // Load default file on start
    loadIdeFile('system_logic');
}

// Timeline Steps Details Data definitions (needs to be initialized)
const timelineStepsData = {
    "1": {
        category: "STEP 01 // CONVEYOR ACTUATION",
        title: "Conveyor Motion Control",
        desc: "The NEMA 17 stepper motor (17HS4401) forms the mechanical propulsion backbone, coordinated by a dedicated DRV8825 carrier board on an Arduino Uno. The stepper is driven via micro-timed pulses output from digital GPIO pins, operating at a microstep resolution configured via hardware jumper straps.",
        specs: [
            { label: "Hardware Interface", value: "DRV8825 Driver (D2/D3 pins on Arduino Uno)" },
            { label: "Coil Configuration", value: "4-wire bipolar (Red/Blue/Black/Green)" },
            { label: "Physical Contract", value: "Command: BELT_START -> Response: BELT_OK" }
        ],
        code: `void conveyor_ard_step() {
  digitalWrite(CONVEYOR_STEP_PIN, HIGH);
  delayMicroseconds(2);
  digitalWrite(CONVEYOR_STEP_PIN, LOW);
}`,
        ownership: "OWNERSHIP: MOD-06 (Conveyor Control)"
    },
    "2": {
        category: "STEP 02 // ARRIVAL DETECTOR",
        title: "IR Product Detection",
        desc: "An active-LOW infrared obstacle avoidance sensor tracks the arrive of cubes. The sensor output pin is routed to a debounced hardware interrupt on the microcontroller. RC filters are wired to filter electromagnetic interference generated by stepper coils.",
        specs: [
            { label: "Detector Type", value: "Infrared Photoelectric Obstacle Sensor" },
            { label: "Uno Hookup Pin", value: "Digital Pin D4 (External Interrupt 0)" },
            { label: "Interface Log", value: "Serial stream sends 'TRIGGER\\n' to Pi" }
        ],
        code: `void sensor_isr() {
  unsigned long now = micros();
  if (now - g_last_trigger_us > DEBOUNCE_US) {
    g_triggered = true;
    g_last_trigger_us = now;
  }
}`,
        ownership: "OWNERSHIP: MOD-08 (Sensor Interface)"
    },
    "3": {
        category: "STEP 03 // VISION TRIGGER",
        title: "High-Speed Image Acquisition",
        desc: "Upon receiving the debounced serial trigger, the state machine commands the Raspberry Pi Camera Module v3 to snap a raw BGR frame. A hardware auto-exposure warmup configuration is run during system boot to guarantee zero-latency shutter capture when requested.",
        specs: [
            { label: "Camera Sensor", value: "Sony IMX708 (12-Megapixel Module)" },
            { label: "Host Connection", value: "CSI 15-pin flat ribbon connector link" },
            { label: "Capture Time", value: "< 5.0 milliseconds total frame grab" }
        ],
        code: `image_status_t camera_grab_frame(cv::Mat &out_frame) {
  if (!g_camera_initialized) return IMG_ERR_NOT_INIT;
  g_camera->capture(out_frame);
  return IMG_OK;
}`,
        ownership: "OWNERSHIP: MOD-01 (Image Acquisition)"
    },
    "4": {
        category: "STEP 04 // IMAGE PREPARATION",
        title: "Preprocessing & Color Checking",
        desc: "The raw image is cropped to isolate the top-view region of interest (ROI) of the 3D-printed cube. OpenCV routines resize the region, stretch the brightness histogram, and measure average color distance offset against configured baseline color profiles.",
        specs: [
            { label: "Model Input Dim", value: "640 x 640 Pixels (3-channel BGR)" },
            { label: "OpenCV Routines", value: "cv::Rect cropping, cv::resize" },
            { label: "Color Profiles", value: "Tolerance offset metrics checking" }
        ],
        code: `color_status_t color_prepare_frame(const cv::Mat &in, cv::Mat &out) {
  cv::Rect roi(CROP_X, CROP_Y, CROP_W, CROP_H);
  cv::Mat cropped = in(roi);
  cv::resize(cropped, out, cv::Size(640, 640));
  return COLOR_OK;
}`,
        ownership: "OWNERSHIP: MOD-02 (Color Processing)"
    },
    "5": {
        category: "STEP 05 // EDGE INFERENCE",
        title: "Edge YOLO Inference",
        desc: "The prepared frame is run through an Ultralytics YOLOv8 Oriented Bounding Box (OBB) neural network compiled for ONNX Runtime. The engine detects surface finish cracks, structural deformations, top-edge material gaps, and outputs classification box points.",
        specs: [
            { label: "Model Architecture", value: "YOLOv8n-OBB (Quantized INT8)" },
            { label: "Execution Engine", value: "ONNX Runtime C++ API (Direct GPU delegator)" },
            { label: "Target Defects", value: "Surface defects, top deformations, gaps" }
        ],
        code: `inference_status_t yolo_run(const cv::Mat &frame, float *out_confidence) {
  Ort::Value input_tensor = preprocess_tensor(frame);
  auto output_tensors = g_ort_session->Run(..., &input_tensor, ...);
  return postprocess_results(output_tensors, out_confidence);
}`,
        ownership: "OWNERSHIP: MOD-03 (Defect Detection)"
    },
    "6": {
        category: "STEP 06 // MECHANICAL SORTING",
        title: "Servo-Actuated Sorting Logic",
        desc: "Based on the AI model result, the C++ host commands the Arduino over the serial connection. An MG995 high-torque metal gear servo rotates the sorting gate carousel to route the inspected cube down the Accepted (pass) or Rejected (defect) conveyor rails.",
        specs: [
            { label: "Sorting Servo", value: "TowerPro MG995 Metal Gear Servo (50Hz PWM)" },
            { label: "Serial Command", value: "SORT_PASS (0) or SORT_REJECT (1)" },
            { label: "Actuation Time", value: "180 milliseconds (60-degree rotation)" }
        ],
        code: `void actuator_ard_move(bool is_defect) {
  int angle = is_defect ? ANGLE_REJECT : ANGLE_ACCEPT;
  g_servo.write(angle);
  Serial.print("SORT_READY\\n");
}`,
        ownership: "OWNERSHIP: MOD-07 (Sorting Actuator)"
    },
    "7": {
        category: "STEP 07 // LOGGING CLOUD",
        title: "Telemetry Upstreaming",
        desc: "Upon inspection cycle completion, logs containing the incremented product ID, classification results, and exact timing metrics are packed. A libcurl pipeline submits HTTP POST requests to an Express REST API database endpoint for monitoring.",
        specs: [
            { label: "Backend API", value: "Express.js REST API Server" },
            { label: "Data Structure", value: "log_entry_t (product_id, decision, uptime)" },
            { label: "Network Protocol", value: "HTTP / JSON over local Ethernet" }
        ],
        code: `int web_frontend_upstream_metrics(const log_entry_t *entry) {
  char json_payload[256];
  sprintf(json_payload, "{\\"id\\":%d,\\"decision\\":%d}", entry->product_id, entry->decision);
  return http_post("/api/inspection", json_payload);
}`,
        ownership: "OWNERSHIP: MOD-04 & MOD-05 (Web Backend & Frontend)"
    }
};

// --- 5. Simulation Engine (Dual-Sensor Pipeline Sequence) ---
let simActive = false;
let simInterval = null;
let currentPositionX = 60;
let positionAnimationId = null;

// Metrics tracking
let countInspected = 0;
let countDefects = 0;

function appendTerminalLog(prefix, text, type = 'info') {
    if (!terminalContainer) return;
    let colorClass = 'text-slate-400';
    if (type === 'system') colorClass = 'text-slate-500';
    if (type === 'serial-rx') colorClass = 'text-amber-500';
    if (type === 'serial-tx') colorClass = 'text-emerald-500';
    if (type === 'api') colorClass = 'text-cyan-400';
    if (type === 'error') colorClass = 'text-rose-500';

    const logRow = document.createElement('div');
    logRow.className = `${colorClass}`;
    
    const timeStr = new Date().toLocaleTimeString().split(' ')[0];
    logRow.innerHTML = `<span class="text-slate-600 select-none mr-2">[${timeStr}]</span><span class="font-bold mr-1.5">${prefix}</span>${text}`;
    
    terminalContainer.appendChild(logRow);
    terminalContainer.scrollTop = terminalContainer.scrollHeight;
}

if (btnClearLogs && terminalContainer) {
    btnClearLogs.addEventListener('click', () => {
        terminalContainer.innerHTML = '<div class="text-slate-500">[SYSTEM] Logs cleared. Awaiting telemetry sequence...</div>';
    });
}

// Toggle simulation
if (btnStartSim) {
    btnStartSim.addEventListener('click', () => {
        if (simActive) {
            stopSimulation();
        } else {
            startSimulation();
        }
    });
}

function startSimulation() {
    simActive = true;
    btnSimText.textContent = "Halt Live Simulation";
    btnStartSim.className = 'relative group overflow-hidden px-6 py-3 rounded-lg bg-rose-500 hover:bg-rose-400 text-white font-bold transition-all shadow-lg shadow-rose-500/25 flex items-center space-x-2 flex-shrink-0 whitespace-nowrap';
    simStateBadge.textContent = "SIMULATION RUNNING";
    simStateBadge.className = "px-2 py-0.5 rounded bg-emerald-950 border border-emerald-500/30 text-emerald-400";
    
    // Add belt rolling style
    conveyorBeltLine.classList.add('belt-scrolling');
    
    // Turn camera feed to active state
    cameraStandbyScreen.style.opacity = '0';
    setTimeout(() => {
        cameraStandbyScreen.style.display = 'none';
    }, 300);
    
    cameraPulse.className = "animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75";
    cameraDot.className = "relative inline-flex rounded-full h-1.5 w-1.5 bg-emerald-500";
    cameraStateText.textContent = "STREAM ACTIVE";
    cameraStateText.className = "text-[10px] font-mono text-emerald-400 font-semibold tracking-widest uppercase";
    cameraScanline.style.display = 'block';
    cameraScanline.classList.add('scanline-animation');

    appendTerminalLog('[SYSTEM]', 'Simulation engine started. Belt set to 1000 µs (CONVEYOR_FORWARD).', 'system');
    
    // Start animation logic loop
    triggerInspectionCycle();
}

function stopSimulation() {
    simActive = false;
    btnSimText.textContent = "Launch Live Simulated Analytics";
    btnStartSim.className = 'relative group overflow-hidden px-6 py-3 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-bold transition-all shadow-lg shadow-cyan-500/25 flex items-center space-x-2 flex-shrink-0 whitespace-nowrap';
    simStateBadge.textContent = "SIMULATION IDLE";
    simStateBadge.className = "px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-400";
    
    conveyorBeltLine.classList.remove('belt-scrolling');
    conveyorCube.style.opacity = '0';
    
    // Turn camera feed to standby state
    cameraStandbyScreen.style.display = 'flex';
    setTimeout(() => {
        cameraStandbyScreen.style.opacity = '1';
    }, 50);
    
    cameraPulse.className = "hidden";
    cameraDot.className = "relative inline-flex rounded-full h-1.5 w-1.5 bg-slate-500";
    cameraStateText.textContent = "STREAM PAUSED";
    cameraStateText.className = "text-[10px] font-mono text-slate-500 font-semibold tracking-widest uppercase";
    cameraScanline.style.display = 'none';
    cameraScanline.classList.remove('scanline-animation');
    
    // Reset servo orientation
    servoFlippingBox.setAttribute('transform', 'rotate(0)');

    // Clear timers & animations
    clearTimeout(simInterval);
    cancelAnimationFrame(positionAnimationId);
    
    appendTerminalLog('[SYSTEM]', 'Simulation engine stopped. Belt motor disabled.', 'system');
}

// Single Inspection Flow Cycle (Updated for Straight Belt & Dual-Section Flip Box)
function triggerInspectionCycle() {
    if (!simActive) return;

    // Reset parameters
    currentPositionX = 60;
    conveyorCube.style.transition = 'none';
    conveyorCube.style.opacity = '1';
    conveyorCube.setAttribute('transform', `translate(${currentPositionX}, 170)`);
    
    // Decides whether this cube will be accepted or defective
    const isDefective = Math.random() < 0.28;
    const latencyVal = (12.5 + Math.random() * 3.8).toFixed(1);
    
    // State machine steps triggers
    let hasTriggeredIR1 = false;
    let hasTriggeredCamera = false;
    let hasTriggeredIR2 = false;

    // Tick function to animate cube movement along conveyor path
    function animateCube() {
        if (!simActive) return;

        if (currentPositionX < 690) {
            // Speed modification: slow down slightly near camera node
            let step = 3.2;
            if (currentPositionX >= 210 && currentPositionX <= 380) {
                step = 1.8; // slow down for precision inspection
            }
            currentPositionX += step;

            // Coordinate vertical position mapping
            let currentPositionY = 170;

            // 1. IR Sensor 1 (Before Camera) -> Transition IDLE -> CAPTURING
            if (currentPositionX >= 226 && !hasTriggeredIR1) {
                hasTriggeredIR1 = true;
                triggerIR1SensorEvent();
            }

            // 2. Camera Capture Event -> Executes YOLO ONNX Model & saves decision
            if (currentPositionX >= 360 && !hasTriggeredCamera) {
                hasTriggeredCamera = true;
                triggerCameraEvent(isDefective, latencyVal);
            }

            // 3. IR Sensor 2 (After Camera, Before Servo) -> Triggers Actuator Servo instantly
            if (currentPositionX >= 520 && !hasTriggeredIR2) {
                hasTriggeredIR2 = true;
                triggerIR2SensorEvent(isDefective);
            }

            // Drop calculation off the end of the belt (starts at X=640, lands at X=690)
            if (currentPositionX >= 640) {
                const ratio = Math.min((currentPositionX - 640) / (690 - 640), 1);
                currentPositionY = 170 + ratio * 10; // slide down 10px into the box
            }

            conveyorCube.setAttribute('transform', `translate(${currentPositionX}, ${currentPositionY})`);
            positionAnimationId = requestAnimationFrame(animateCube);
        } else {
            // Reached destination inside the box section
            conveyorCube.style.opacity = '0';
            completeInspectionCycle(isDefective, latencyVal);
        }
    }

    positionAnimationId = requestAnimationFrame(animateCube);
}

function triggerIR1SensorEvent() {
    // Flash IR Sensor 1 beam
    irSensorBeam1.setAttribute('stroke', '#f59e0b');
    irSensorBeam1.setAttribute('stroke-width', '3');
    
    // Log outputs
    appendTerminalLog('[SERIAL LINK]', '<- TRIGGER_1 (Object Detected)', 'serial-rx');
    appendTerminalLog('[VISION LOGIC]', 'State: IDLE -> CAPTURING', 'info');
    
    setTimeout(() => {
        irSensorBeam1.setAttribute('stroke', '#f59e0b');
        irSensorBeam1.setAttribute('stroke-width', '1.5');
    }, 400);
}

function triggerCameraEvent(isDefective, latencyVal) {
    // Shutter camera visual overlays
    if (cameraViewCone) cameraViewCone.style.display = 'block';
    if (shutterFlashOverlay) {
        shutterFlashOverlay.style.transition = 'none';
        shutterFlashOverlay.style.backgroundColor = '#ffffff';
        shutterFlashOverlay.style.opacity = '0.95';
    }
    if (aiRipple1) aiRipple1.classList.add('ripple-effect-1');
    if (aiRipple2) aiRipple2.classList.add('ripple-effect-2');
    
    appendTerminalLog('[VISION LOGIC]', 'Frame Grabbed. Running color normalization profile...', 'info');
    appendTerminalLog('[AI MODEL]', `Evaluating YOLOv8n-OBB session model...`, 'info');

    // Camera Live view classification reset
    if (liveBoundingBox) liveBoundingBox.style.display = 'none';

    setTimeout(() => {
        // Close flash
        if (shutterFlashOverlay) {
            shutterFlashOverlay.style.transition = 'opacity 0.3s ease-out';
            shutterFlashOverlay.style.opacity = '0';
        }
        if (cameraViewCone) cameraViewCone.style.display = 'none';
    }, 150);

    setTimeout(() => {
        // Display AI bounding box on camera simulator panel
        if (liveBoundingBox) liveBoundingBox.style.display = 'block';
        if (isDefective) {
            if (bboxPolygon) {
                bboxPolygon.setAttribute('stroke', '#f43f5e');
                bboxPolygon.setAttribute('points', '45,25 155,25 155,145 45,145');
            }
            
            if (bboxLabel) {
                bboxLabel.parentElement.setAttribute('transform', 'translate(45, 25)');
                bboxLabel.parentElement.setAttribute('fill', '#f43f5e');
                bboxLabel.textContent = `bad_cube [Surface Issue] ${(91.0 + Math.random()*4).toFixed(1)}%`;
                bboxLabel.setAttribute('fill', '#ffffff');
            }
            
            // Wireframe styling
            if (liveCubeGroup && liveCubeGroup.firstElementChild) {
                liveCubeGroup.firstElementChild.setAttribute('fill', '#4c0519');
                if (liveCubeGroup.children[1]) {
                    liveCubeGroup.children[1].setAttribute('fill', '#1a050a');
                }
            }

            appendTerminalLog('[AI MODEL]', `Result: DEFECTIVE - Texture gap/deformation. Confidence: ${bboxLabel ? bboxLabel.textContent.split(' ').pop() : '91.2%'}`, 'error');
            appendTerminalLog('[VISION LOGIC]', `State: CAPTURING -> DECIDING. Awaiting Sensor 2 trigger...`, 'info');
        } else {
            if (bboxPolygon) {
                bboxPolygon.setAttribute('stroke', '#10b981');
                bboxPolygon.setAttribute('points', '55,30 145,30 145,150 55,150');
            }
            
            if (bboxLabel) {
                bboxLabel.parentElement.setAttribute('transform', 'translate(55, 30)');
                bboxLabel.parentElement.setAttribute('fill', '#10b981');
                bboxLabel.textContent = `good_cube ${(98.0 + Math.random()*1.8).toFixed(1)}%`;
                bboxLabel.setAttribute('fill', '#0f172a');
            }
            
            // Wireframe styling
            if (liveCubeGroup && liveCubeGroup.firstElementChild) {
                liveCubeGroup.firstElementChild.setAttribute('fill', '#134e4a');
                if (liveCubeGroup.children[1]) {
                    liveCubeGroup.children[1].setAttribute('fill', '#042f2e');
                }
            }

            appendTerminalLog('[AI MODEL]', `Result: PASS - Surface texture OK. Confidence: ${bboxLabel ? bboxLabel.textContent.split(' ').pop() : '98.5%'}`, 'info');
            appendTerminalLog('[VISION LOGIC]', `State: CAPTURING -> DECIDING. Awaiting Sensor 2 trigger...`, 'info');
        }
    }, 500);
}

function triggerIR2SensorEvent(isDefective) {
    // Flash IR Sensor 2 beam
    irSensorBeam2.setAttribute('stroke', '#f59e0b');
    irSensorBeam2.setAttribute('stroke-width', '3');
    
    appendTerminalLog('[SERIAL LINK]', '<- TRIGGER_2 (Object at Gate)', 'serial-rx');
    appendTerminalLog('[VISION LOGIC]', 'State: DECIDING -> SORTING. Command Actuator rotation.', 'info');
    
    // Actuate the physical sorting servo immediately
    triggerServoEvent(isDefective);
    
    setTimeout(() => {
        irSensorBeam2.setAttribute('stroke', '#f59e0b');
        irSensorBeam2.setAttribute('stroke-width', '1.5');
    }, 400);
}

function triggerServoEvent(isDefective) {
    const targetAngle = isDefective ? 180 : 0; // 180 degrees flip: 0 for Accept, 180 for Reject
    servoFlippingBox.setAttribute('transform', `rotate(${targetAngle})`);

    if (isDefective) {
        appendTerminalLog('[SERIAL LINK]', '-> SORT_REJECT', 'serial-tx');
    } else {
        appendTerminalLog('[SERIAL LINK]', '-> SORT_PASS', 'serial-tx');
    }
}

function completeInspectionCycle(isDefective, latencyVal) {
    // 1. Statistics update
    countInspected++;
    if (isDefective) {
        countDefects++;
    }
    
    // Animate stats tickers
    statInspected.textContent = countInspected;
    statDefects.textContent = countDefects;
    
    const yieldRate = (((countInspected - countDefects) / countInspected) * 100).toFixed(1);
    statYield.textContent = `${yieldRate}%`;
    statLatency.textContent = `${latencyVal} ms`;

    // Visual indicators updates
    if (parseFloat(yieldRate) < 92) {
        statYield.className = 'text-3xl font-bold font-mono text-rose-500';
    } else if (parseFloat(yieldRate) < 95) {
        statYield.className = 'text-3xl font-bold font-mono text-amber-500';
    } else {
        statYield.className = 'text-3xl font-bold font-mono text-emerald-400';
    }

    appendTerminalLog('[SERIAL LINK]', '<- SORT_READY', 'serial-rx');
    appendTerminalLog('[REST API]', `POST /api/inspection - Payload Synced {product_id: ${countInspected}, result: ${isDefective ? 'REJECT' : 'PASS'}}`, 'api');

    // Reset camera ripples
    setTimeout(() => {
        aiRipple1.classList.remove('ripple-effect-1');
        aiRipple2.classList.remove('ripple-effect-2');
        
        // Return wireframe colors to neutral
        liveCubeGroup.firstElementChild.setAttribute('fill', '#334155');
        liveCubeGroup.children[1].setAttribute('fill', '#1e293b');
        liveBoundingBox.style.display = 'none';

        // Prepare next interval cycle
        if (simActive) {
            simInterval = setTimeout(triggerInspectionCycle, 1500); 
        }
    }, 1000);
}


// --- 6. Scroll Intersection Observers ---
const observerTargets = document.querySelectorAll('.observer-fade');

const observer = new IntersectionObserver((entries) => {
    entries.forEach(entry => {
        if (entry.isIntersecting) {
            entry.target.classList.add('visible');
        }
    });
}, {
    threshold: 0.1
});

observerTargets.forEach(target => {
    observer.observe(target);
});

// --- 7. Slideable Image Carousel ---
const carouselTrack = document.getElementById('carousel-track');
const carouselPrevBtn = document.getElementById('carousel-prev-btn');
const carouselNextBtn = document.getElementById('carousel-next-btn');
const carouselCounter = document.getElementById('carousel-counter');
const carouselDotsContainer = document.getElementById('carousel-dots');

if (carouselTrack && carouselPrevBtn && carouselNextBtn && carouselCounter && carouselDotsContainer) {
    let activeSlideIdx = 0;
    const totalSlidesCount = 9;

    // Generate navigation dots dynamically
    for (let i = 0; i < totalSlidesCount; i++) {
        const dot = document.createElement('button');
        dot.className = `w-1.5 h-1.5 rounded-full transition-all duration-300 ${i === 0 ? 'bg-amber-500 w-3' : 'bg-slate-700'}`;
        dot.setAttribute('data-index', i);
        dot.style.border = 'none';
        dot.style.outline = 'none';
        dot.style.cursor = 'pointer';
        dot.addEventListener('click', () => {
            goToSlide(i);
        });
        carouselDotsContainer.appendChild(dot);
    }

    function updateCarouselUI() {
        carouselTrack.style.transform = `translateX(-${activeSlideIdx * 100}%)`;
        carouselCounter.textContent = `${activeSlideIdx + 1} / ${totalSlidesCount}`;
        
        const dots = carouselDotsContainer.querySelectorAll('button');
        dots.forEach((dot, idx) => {
            if (idx === activeSlideIdx) {
                dot.className = 'w-1.5 h-1.5 rounded-full bg-amber-500 w-3 transition-all duration-300';
            } else {
                dot.className = 'w-1.5 h-1.5 rounded-full bg-slate-700 transition-all duration-300';
            }
        });
    }

    function goToSlide(idx) {
        activeSlideIdx = idx;
        updateCarouselUI();
    }

    function nextSlide() {
        activeSlideIdx = (activeSlideIdx + 1) % totalSlidesCount;
        updateCarouselUI();
    }

    function prevSlide() {
        activeSlideIdx = (activeSlideIdx - 1 + totalSlidesCount) % totalSlidesCount;
        updateCarouselUI();
    }

    carouselNextBtn.addEventListener('click', nextSlide);
    carouselPrevBtn.addEventListener('click', prevSlide);

    // Touch & Drag Swiping Mechanics
    let startDragX = 0;
    let dragMoveX = 0;
    let isDragging = false;

    carouselTrack.addEventListener('mousedown', (e) => {
        isDragging = true;
        startDragX = e.pageX;
        carouselTrack.style.transition = 'none';
    });

    window.addEventListener('mousemove', (e) => {
        if (!isDragging) return;
        dragMoveX = e.pageX - startDragX;
        const currentTranslateOffset = -activeSlideIdx * carouselTrack.clientWidth;
        carouselTrack.style.transform = `translateX(${currentTranslateOffset + dragMoveX}px)`;
    });

    window.addEventListener('mouseup', (e) => {
        if (!isDragging) return;
        isDragging = false;
        carouselTrack.style.transition = 'transform 0.5s ease-in-out';
        
        const threshold = carouselTrack.clientWidth * 0.15;
        if (dragMoveX < -threshold) {
            nextSlide();
        } else if (dragMoveX > threshold) {
            prevSlide();
        } else {
            updateCarouselUI();
        }
        dragMoveX = 0;
    });

    carouselTrack.addEventListener('touchstart', (e) => {
        isDragging = true;
        startDragX = e.touches[0].pageX;
        carouselTrack.style.transition = 'none';
    });

    carouselTrack.addEventListener('touchmove', (e) => {
        if (!isDragging) return;
        dragMoveX = e.touches[0].pageX - startDragX;
        const currentTranslateOffset = -activeSlideIdx * carouselTrack.clientWidth;
        carouselTrack.style.transform = `translateX(${currentTranslateOffset + dragMoveX}px)`;
    });

    carouselTrack.addEventListener('touchend', (e) => {
        if (!isDragging) return;
        isDragging = false;
        carouselTrack.style.transition = 'transform 0.5s ease-in-out';
        
        const threshold = carouselTrack.clientWidth * 0.15;
        if (dragMoveX < -threshold) {
            nextSlide();
        } else if (dragMoveX > threshold) {
            prevSlide();
        } else {
            updateCarouselUI();
        }
        dragMoveX = 0;
    });
}


// ==========================================================================
// ROI Calculator & Lead Capture Interaction Handlers
// ==========================================================================

const roiUnits = document.getElementById('roi-units');
const roiDefect = document.getElementById('roi-defect');
const roiCost = document.getElementById('roi-cost');

const valRoiUnits = document.getElementById('val-roi-units');
const valRoiDefect = document.getElementById('val-roi-defect');
const valRoiCost = document.getElementById('val-roi-cost');

const outRoiSaved = document.getElementById('out-roi-saved');
const outRoiYield = document.getElementById('out-roi-yield');
const outRoiPayback = document.getElementById('out-roi-payback');

function calculateROI() {
    if (!roiUnits || !roiDefect || !roiCost || !valRoiUnits || !valRoiDefect || !valRoiCost || !outRoiSaved || !outRoiYield || !outRoiPayback) return;
    
    const units = parseInt(roiUnits.value);
    const defectRate = parseFloat(roiDefect.value);
    const cost = parseInt(roiCost.value);

    // Update UI slider values
    valRoiUnits.textContent = units.toLocaleString('en-US');
    valRoiDefect.textContent = defectRate.toFixed(1) + '%';
    valRoiCost.textContent = '$' + cost;

    // AI inspect efficiency targets 95% defects
    const efficiency = 0.95;
    const systemCost = 25000; // Fixed system cost for hardware/licensing

    // Calculate annual scrap saving
    const annualWasteSaved = units * 365 * (defectRate / 100) * cost * efficiency;
    outRoiSaved.textContent = '$' + Math.round(annualWasteSaved).toLocaleString('en-US');

    // Yield rate increase metrics
    const yieldIncrease = defectRate * efficiency;
    outRoiYield.textContent = '+' + yieldIncrease.toFixed(1) + '%';

    // Payback timeline
    const monthlySavings = annualWasteSaved / 12;
    const paybackMonths = systemCost / monthlySavings;

    if (paybackMonths < 1) {
        outRoiPayback.textContent = 'Less than 1 Month';
    } else {
        outRoiPayback.textContent = paybackMonths.toFixed(1) + ' Months';
    }
}

// Bind ROI input event handlers
if (roiUnits && roiDefect && roiCost) {
    roiUnits.addEventListener('input', calculateROI);
    roiDefect.addEventListener('input', calculateROI);
    roiCost.addEventListener('input', calculateROI);
    calculateROI(); // Trigger initial execution
}

// Contact form submissions
const leadForm = document.getElementById('lead-form');
const leadEmail = document.getElementById('lead-email');
const leadSuccessMsg = document.getElementById('lead-success-msg');

if (leadForm && leadEmail && leadSuccessMsg) {
    leadForm.addEventListener('submit', (e) => {
        e.preventDefault();
        const emailVal = leadEmail.value;
        
        // Hide standard inputs and display success confirmation
        leadForm.style.display = 'none';
        leadSuccessMsg.classList.remove('hidden');
        
        // Push serial log trace to indicate web API post coordination
        appendTerminalLog('[REST API]', `POST /api/leads - Enregistered enterprise contact: ${emailVal}`, 'api');
        appendTerminalLog('[SYSTEM]', 'Technical specification handbook PDF requested & scheduled for transmission.', 'info');
    });
}


// ==========================================================================
// Custom Smooth Scroll Navigation Handler & Cross-Page Routing
// ==========================================================================

// Handle smooth scroll on initial page load if URL has an anchor hash
window.addEventListener('load', () => {
    if (window.location.hash) {
        const targetId = window.location.hash;
        const targetElement = document.querySelector(targetId);
        if (targetElement) {
            // Scroll to top first to prevent default jump, then scroll smoothly
            window.scrollTo({ top: 0 });
            setTimeout(() => {
                targetElement.scrollIntoView({ behavior: 'smooth', block: 'start' });
            }, 150);
        }
    }
});

// Intercept clicks on same-page anchor links for uniform smooth scrolling experience
document.querySelectorAll('a[href^="#"], a[href*="#"]').forEach(anchor => {
    anchor.addEventListener('click', function (e) {
        const href = this.getAttribute('href');
        const urlParts = href.split('#');
        const path = urlParts[0];
        const hash = urlParts[1] ? '#' + urlParts[1] : '';

        // If the link points to a section on the current page
        if (hash && (path === '' || path === window.location.pathname.split('/').pop())) {
            e.preventDefault();
            const targetElement = document.querySelector(hash);
            if (targetElement) {
                targetElement.scrollIntoView({ behavior: 'smooth', block: 'start' });
                // Update active state in nav menu
                document.querySelectorAll('nav a').forEach(navLink => {
                    navLink.classList.remove('active-nav');
                });
                this.classList.add('active-nav');
                // Update URL hash without jumping
                history.pushState(null, null, hash);
            }
        }
    });
});

// Dynamic Sidebar Navigation Active Tab Highlight
window.addEventListener('DOMContentLoaded', () => {
    const path = window.location.pathname;
    const page = path.split('/').pop();
    
    let activeNav = 'home';
    if (page === 'technical.html') {
        activeNav = 'technical';
    } else if (page === 'simulation.html') {
        activeNav = 'simulation';
    } else if (page === 'team.html') {
        activeNav = 'team';
    } else if (page === 'contact.html') {
        activeNav = 'contact';
    } else if (page === 'index.html' || page === '') {
        activeNav = 'home';
    }

    const navLinks = document.querySelectorAll('.sidebar-link');
    navLinks.forEach(link => {
        if (link.getAttribute('data-nav') === activeNav) {
            link.classList.add('active-nav');
        } else {
            link.classList.remove('active-nav');
        }
    });
});

