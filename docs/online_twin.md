# Online Digital Twin

`OnlineTwin` replays the 301-second, 27-node telemetry trace one simulated second at a time and runs per-node streaming anomaly detection.

## Detection method

Each node keeps a rolling window of its last 60 samples. After a 30-sample warm-up, `RollingAnomalyDetector` computes one-sided z-scores for latency, packet loss, and CPU against the window *before* appending the current sample. An `AnomalyEvent` is emitted when the maximum z-score reaches `5.0`. One-sided scoring targets upward degradation so low-utilization periods are not flagged.

The same detector settings apply to all 27 nodes without using node IDs, incident schedules, or static thresholds. Evaluation labels are applied post hoc: events on `access-07` during `123–183 s` count as incident events, and all others as non-incident events.

## Evaluation

```bash
telecom-twin online-evaluation --output-dir results
```

On the default seed-28 replay (8,127 node-seconds), the first detection fires at `124 s` (1 s after incident start), producing 6 anomaly events during the incident and 0 outside it.

## API endpoints

- `POST /live/reset` — reset simulation time, node state, and detector histories
- `POST /live/step?steps=N` — advance `N` complete one-second frames
- `GET /live/state` — fetch the latest coherent snapshot
- `GET /live/events?limit=N` — fetch recent anomaly events
- `GET /live/stream?interval_ms=N` — advance and stream snapshots over Server-Sent Events
- `GET /dashboard` — live HTML/SVG topology dashboard

State is synchronized with a lock inside a single Python process and stored in memory without persistence, authentication, or multi-worker coordination.
