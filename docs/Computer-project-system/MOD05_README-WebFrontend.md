# MOD-05 — Web Frontend Module

A React-based dashboard that provides real-time visualization of factory quality control metrics, including defect rates and system status.

---

## Author

| Name | Student ID |
|------|------------|
| Rabia Çerçi | 210104004005 |

---

## Dependencies

| Dependency | Version | Notes |
|---|---|---|
| React | 18+ | Frontend framework |
| Tailwind CSS | 3.x | Styling |
| MOD-04 (Web Backend) | — | Source of telemetry data |

---

## Quick-Start Integration

```bash
npm install
npm run dev
```

### Example Dashboard Component

```javascript
import { useEffect, useState } from 'react';

function Dashboard() {
  const [stats, setStats] = useState({ total: 0, defects: 0 });

  useEffect(() => {
    fetch('/api/stats')
      .then(res => res.json())
      .then(data => setStats(data));
  }, []);

  return (
    <div>
      <h1>Dashboard</h1>
      <p>Total Inspected: {stats.total}</p>
      <p>Defective: {stats.defects}</p>
    </div>
  );
}

export default Dashboard;
```

---

## API Summary

| Function | Parameters | Return Type | Description |
|---|---|---|---|
| `web_frontend_get_metrics` | `web_telemetry_t *out_data` | `int` | Fetches telemetry data from backend |
| `web_frontend_update_status` | `const char *status_msg` | `void` | Updates dashboard status label |

---

## Data Structures

### `web_telemetry_t`

| Field | Type | Description |
|---|---|---|
| `total_inspected` | `uint32_t` | Total inspected products |
| `total_defective` | `uint32_t` | Number of defective products |
| `success_rate` | `float` | Ratio of successful inspections |
| `last_updated` | `uint64_t` | Last update timestamp |

---

## Interface Contract with Other Modules

| Produces | Consumed by | Data | Notes |
|---|---|---|---|
| Dashboard UI | End User | Visual metrics | Real-time updates |
| API requests (`/api/stats`) | MOD-04 | Telemetry data | HTTP GET |
| Status updates | Operators | Current system state | UI display |

---

## Known Limitations and TODOs

### Limitations

- UI currently uses polling (not real-time)
- Limited error handling for failed API requests
- Basic UI without advanced visualization

### TODO

- Replace polling with WebSocket for real-time updates
- Add "Live Camera Feed" component
- Improve UI with charts (e.g., Chart.js, Recharts)
- Add loading and error states
- Implement authentication and user roles

---

## Version History

| Version | Date | Changes |
|---|---|---|
| v0.1 | 2026-03-27 | Initial draft for telemetry visualization |
| v0.2 | 2026-03-29 | Added structured README, data model, and improvements |
