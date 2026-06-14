#ifndef MODULE_WEB_BACKEND_H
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
 *
 * Changelog:
 *   v0.1 (2026-03-27) - Initial draft for REST API logging.
 *   v0.2 (2026-03-29) - Created header file, aligned log_entry struct
 *                        with MOD-09's log_entry_t.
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
 *
 * This struct mirrors MOD-09's log_entry_t so both sides agree on
 * the JSON payload format used in POST /api/inspection.
 *
 * JSON format:
 *   {
 *     "product_id":   <uint32>,
 *     "is_defective": <bool>,
 *     "timestamp_ms": <uint32>
 *   }
 */
typedef struct {
    uint32_t product_id;     /**< Incremental product counter (from MOD-09)  */
    bool     is_defective;   /**< true = bad cube, false = good cube         */
    uint32_t timestamp_ms;   /**< Milliseconds since system init (from MOD-09) */
} web_log_entry_t;

/**
 * @brief  Aggregated statistics returned by GET /api/stats.
 *
 * Used by MOD-05 (Web Frontend) to display dashboard metrics.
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
 * @return WEB_OK on success, WEB_ERR_INIT on failure.
 */
web_status_t web_backend_init(void);

/**
 * @brief  Log an inspection event.
 *
 * Called by MOD-09 after each product cycle. On the C side, this
 * function serializes the entry to JSON and sends an HTTP POST to
 * the Node.js server.
 *
 * @param  entry  Pointer to the log entry.
 * @return WEB_OK on success,
 *         WEB_ERR_INVALID if entry is NULL,
 *         WEB_ERR_CONN if server is unreachable.
 */
web_status_t web_backend_log_event(const web_log_entry_t *entry);

/**
 * @brief  Retrieve aggregated inspection statistics.
 *
 * @param  out_stats  Pointer to store the result.
 * @return WEB_OK on success,
 *         WEB_ERR_INVALID if out_stats is NULL,
 *         WEB_ERR_NOT_READY if no data has been logged yet.
 */
web_status_t web_backend_get_stats(web_stats_t *out_stats);

/**
 * @brief  Shut down the web backend server.
 */
void web_backend_shutdown(void);

#endif /* MODULE_WEB_BACKEND_H */
