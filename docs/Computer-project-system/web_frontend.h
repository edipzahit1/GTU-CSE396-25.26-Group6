#ifndef MODULE_WEB_FRONTEND_H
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

/** @brief  Fetches current system performance metrics for the UI.
*  @param  out_data Pointer to store the latest stats
*  @return 0 on success, negative error code otherwise */
int web_frontend_get_metrics(web_telemetry_t *out_data);

/** @brief  Updates the UI state to reflect a new sorting action.
*  @param  status  Message to display on the dashboard overlay */
void web_frontend_update_status(const char* status);

#endif /* MODULE_WEB_FRONTEND_H */