# MOD-04 — Web Backend Module

Provides a Node.js/Express-based REST API to log AI inspection data, maintain persistent statistics, and serve telemetry to the dashboard.

---

## Author

| Name | Student ID |
|------|------------|
| Rabia Çerçi | 210104004005 |

---

## Dependencies

| Dependency | Version | Notes |
|---|---|---|
| Node.js | 18+ | Runtime environment |
| Express.js | 4.x | REST API framework |
| Built-in JSON parser | — | For handling request bodies |
| MOD-09 (System Logic) | — | Sends inspection data |

---

## Quick-Start Integration

```javascript
const express = require('express');
const app = express();

app.use(express.json());

let logs = [];

app.post('/api/inspection', (req, res) => {
    const entry = req.body;
    logs.push(entry);
    res.status(200).json({ status: "OK" });
});

app.listen(3000, () => console.log("Server running on port 3000"));
```

---

## API Summary

| Function | Parameters | Return Type | Description |
|---|---|---|---|
| `web_backend_init` | `void` | `web_status_t` | Initializes server and storage |
| `web_backend_log_event` | `web_log_entry_t *entry` | `web_status_t` | Logs inspection data |
| `web_backend_get_stats` | `void` | `web_stats_t` | Returns aggregated statistics |
| `web_backend_shutdown` | `void` | `void` | Stops server |

### Status Codes (`web_status_t`)

| Code | Value | Meaning |
|---|---|---|
| `WEB_OK` | 0 | Success |
| `WEB_ERR_INIT` | -1 | Server failed to start |
| `WEB_ERR_INVALID` | -2 | Invalid request payload |
| `WEB_ERR_STORAGE` | -3 | Storage error |
| `WEB_ERR_NOT_READY` | -4 | Backend not initialized |
| `WEB_ERR_CONN` | -5 | Backend not initialized |
| `WEB_ERR_AUTH` | -6 | Authentication error |
| `WEB_ERR_PAYLOAD` | -7 | Payload error |

### Data Structures

**`web_log_entry_t`**

| Field | Type | Description |
|---|---|---|
| `product_id` | `uint32_t` | Unique product identifier |
| `is_defective` | `bool` | AI inspection result for the cube (`true = bad`, `false = good`) |
| `timestamp_ms` | `uint32_t` | Timestamp in milliseconds |

---

## Interface Contract with Other Modules

| Produces | Consumed by | Data | Notes |
|---|---|---|---|
| REST API (`/api/inspection`) | MOD-09 | JSON log entries | Sent via HTTP POST |
| Aggregated statistics | Dashboard (Frontend) | JSON stats | Periodic fetch |

---

## Known Limitations and TODOs

- **Limitation:** Uses in-memory storage (data lost on restart)
- **Limitation:** No authentication or security layer
- **Limitation:** Not optimized for high-frequency requests

- **TODO:** Integrate database (SQLite / MongoDB)
- **TODO:** Add authentication (JWT / API key)
- **TODO:** Implement WebSocket for real-time updates
- **TODO:** Add new endpoints (`/api/stats`, `/api/history`)

---

## Version History

| Version | Date | Changes |
|---|---|---|
| v0.1 | 2026-03-27 | Initial draft — REST API for logging |
| v0.2 | 2026-03-29 | Added structured API and documentation |
