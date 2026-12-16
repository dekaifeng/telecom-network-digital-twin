# Architecture

The system runs over an in-memory 27-node digital-twin model shared across the CLI experiments, benchmarks, and FastAPI server:

1. `topology.py` builds a 3-core / 6-aggregation / 18-access hierarchy with normalized coordinates.
2. `simulation.py` generates 1 Hz node telemetry (CPU, latency, packet loss, throughput) with a congestion incident on `access-07` (123–183 s) and evaluates threshold alarms.
3. `protocols.py` replays the telemetry stream through fixed 10 s polling and adaptive delta/heartbeat strategies.
4. `root_cause.py` and `robustness.py` implement topology- and propagation-time-aware single-fault ranking and Monte Carlo noise benchmarks.
5. `multifault.py` separates time-gapped alarm cascades, ranks one root per incident window, and maps roots to downstream access endpoints.
6. `online.py` steps telemetry one simulated second at a time under a lock, applying per-node rolling z-score anomaly detection.
7. `api.py` and `dashboard.py` expose the REST/SSE interface and browser topology view.
8. `experiment.py` and `demo.py` export CSV summaries, figures, and the replay GIF.

## API routes

- `GET /health`
- `GET /topology`
- `GET /telemetry/latest?node_id=access-07`
- `GET /alarms?limit=100`
- `GET /experiments/protocols`
- `GET /experiments/root-cause`
- `GET /experiments/multi-fault`
- `GET /dashboard`
- `GET /live/state`
- `POST /live/reset`
- `POST /live/step?steps=1`
- `GET /live/events?limit=100`
- `GET /live/stream?interval_ms=250`

Interactive OpenAPI docs are served at `/docs`. The server binds to `127.0.0.1` by default without authentication.

## Online execution model

`OnlineTwin` groups telemetry samples into one-second frames. Advancing a frame updates all 27 nodes atomically under a lock, scores each sample against the node's prior rolling baseline, and publishes a coherent snapshot. SSE clients receive one JSON snapshot per frame. The replay halts at `t = 300 s` rather than looping so repeated runs have a well-defined terminal state.

## Multi-fault analysis path

The dual-fault benchmark generates two causal alarm cascades over the same hierarchy used by single-fault ranking. A timestamp-gap correlator partitions the combined alarm stream without using ground-truth labels. Each cluster is ranked with the topology-and-time scorer, taking one root per incident window, and the union of downstream access descendants forms the predicted service-impact set for recall and Jaccard evaluation.
