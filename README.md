# Telecom Network Digital Twin

A Python and FastAPI digital-twin simulator for a three-tier telecom network (3 core, 6 aggregation, 18 access nodes). It combines 1 Hz node telemetry and congestion injection, management-plane protocol benchmarking (fixed polling vs. adaptive delta/heartbeat), topology- and propagation-time-aware root-cause localization, dual-fault correlation, rolling online anomaly detection, and a live Server-Sent Events (SSE) browser dashboard.

![Topology and protocol comparison](results/figures/mvp_summary.png)

![Live digital-twin replay](results/figures/live_twin_demo.gif)

## Capabilities & Key Results

### Management-plane protocol comparison

Replaying 301 seconds of 1 Hz telemetry across all 27 nodes (8,127 samples, 115 threshold alarms, with a congestion incident on `access-07` from 123–183 s) compares fixed 10-second full polling (160 B/update) against adaptive delta reporting (80 B/update on metric deltas with a 30-second heartbeat):

| Metric | Fixed polling (10 s) | Adaptive delta (30 s heartbeat) | Change |
|---|---:|---:|---:|
| Messages | 837 | 310 | -63.0% |
| Transferred data | 133.9 kB | 24.8 kB | -81.5% |
| First detection delay | 4 s | 0 s | -4 s |
| Mean telemetry staleness | 4.49 s | 13.38 s | +8.89 s |
| P95 telemetry staleness | 9 s | 27 s | +18 s |

Adaptive delta reporting cuts management-plane traffic substantially and surfaces the congestion episode immediately, at the cost of higher staleness for quiet nodes between heartbeats. See [docs/experiment.md](docs/experiment.md).

### Root-cause localization & Monte Carlo robustness

A topology-aware ranker scores every candidate node by observed-alarm recall, predicted downstream impact precision, and self-alarm presence, and ranks the true root first in all three baseline tier scenarios (`access-07`, `aggregation-03`, `core-02`).

To measure sensitivity to alarm loss and false positives, the robustness benchmark runs **4,860 trials** across all 27 nodes, 0/20/40% missing-alarm rates, 0/2/4 false alarms, and 20 seeded repeats per cell, comparing topology-only ranking with a temporal extension that models 3 s/hop downstream propagation:

| Metric (role-macro average) | Topology only | Topology + time |
|---|---:|---:|
| Top-1 accuracy | 69.56% | **74.75%** |
| Top-3 accuracy | 84.66% | **87.85%** |
| Worst-noise Top-1 (40% missing, 4 false) | 41.39% | **53.70%** |

![Root-cause robustness](results/figures/root_cause_robustness.png)

Role-macro averaging weights access, aggregation, and core tiers equally. Under the hardest noise setting (40% missing alarms + 4 false alarms), temporal Top-1 is 90.00% for core roots and 58.33% for aggregation roots, but 12.78% for access roots because a leaf fault has only a single causal alarm—once dropped, there is no causal evidence left. See [docs/root_cause.md](docs/root_cause.md).

### Probabilistic Noisy-OR Bayesian root-cause localization

`telecom_twin.bayesian_rca` replaces the heuristic score with a generative Noisy-OR likelihood over missed causal alarms ($p_m = 0.20$) and spurious background alarms ($p_f = 0.08$), combined with an exact shift-invariant Gaussian temporal log-likelihood that analytically profiles out the unknown fault start time $t_0(r)$ against the 3 s/hop propagation model. Log-sum-exp normalization yields calibrated posterior probabilities $P(r \mid O, \mathbf{t})$ over all 27 candidates.

Evaluated head-to-head on the exact same **4,860-trial** Monte Carlo protocol:

| Method | Role-macro Top-1 | Role-macro Top-3 | Worst-noise Top-1 (40% miss, 4 FA) | Worst-noise (Access / Agg / Core) | Top-1 Brier / Log-loss |
|---|---:|---:|---:|---:|---:|
| Heuristic: topology only | 69.56% | 84.66% | 41.39% | 5.83% / 33.33% / 85.00% | — |
| Heuristic: topology + time | 74.75% | 87.85% | 53.70% | 12.78% / 58.33% / **90.00%** | — |
| Noisy-OR Bayesian (topology) | 69.81% | 84.77% | 46.30% | **17.22%** / 41.67% / 80.00% | 0.142 / 0.436 |
| **Noisy-OR Bayesian (+ time)** | **77.77%** | **89.33%** | **63.06%** | 14.17% / **88.33%** / 86.67% | **0.126 / 0.390** |

![Noisy-OR Bayesian vs. heuristic root-cause localization](results/figures/bayesian_rca_comparison.png)

Adding temporal propagation to the Noisy-OR model raises overall role-macro Top-1 by +3.01 pp over the temporal heuristic and +9.35 pp under worst noise (driven by a +30.00 pp gain on aggregation roots, with a slight -3.33 pp tradeoff on core roots under 40% alarm loss), while producing calibrated Top-1 confidences (Brier score 0.126, ECE 0.057).

### Live digital twin & online anomaly detection

`OnlineTwin` steps the 27-node trace one simulated second at a time under a lock. Each node maintains a 60-sample rolling window; after a 30-sample warm-up, a one-sided z-score detector (`threshold = 5.0`) scores latency, packet loss, and CPU before updating the baseline.

| Online evaluation metric | Result |
|---|---:|
| Samples processed | 8,127 node-seconds |
| Detection delay (`access-07` at 123 s) | **1 s** (detected at 124 s) |
| Incident anomaly events | 6 |
| Non-incident events | 0 |
| False events / 1,000 node-seconds | 0.0 |

![Online anomaly detection](results/figures/online_detection.png)

The FastAPI server exposes `/dashboard` (a dependency-free HTML/SVG view fed by `/live/stream` over SSE) alongside REST controls (`/live/reset`, `/live/step`, `/live/state`, `/live/events`) for reproducible stepping and testing. See [docs/online_twin.md](docs/online_twin.md).

### Multi-fault correlation & service impact

Twelve dual-fault scenarios (6 independent branch pairs, 6 nested ancestor/descendant pairs) inject two alarm cascades 30 seconds apart across 0/20/40% missing alarms and 0/2/4 false alarms (**2,160 trials**). Splitting alarms on 12-second timestamp gaps and running topology-and-time ranking per window outperforms taking the global Top-2 candidates:

| Dual-fault metric | Global Top-2 | Temporal correlation |
|---|---:|---:|
| Exact two-root match | 23.84% | **63.19%** |
| Root-cause recall | 59.72% | **79.84%** |

Mapping correlated roots to downstream access endpoints yields **94.32%** service recall and **84.19%** service-set Jaccard across all trials. Under 40% missing alarms and 4 false alarms, exact pair match drops to 30.42%, service recall stays at 87.04%, and worst-case service Jaccard is 60.06% (independent) / 77.33% (nested). See [docs/multi_fault.md](docs/multi_fault.md).

![Dual-fault localization and service impact](results/figures/multi_fault_analysis.png)

## Quick Start

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'

# Lint and test
ruff check .
pytest -q

# Regenerate experiment artifacts and figures
telecom-twin experiment --output-dir results
telecom-twin benchmark --output-dir results --trials-per-root 20
python -m telecom_twin.bayesian_rca --output-dir results --trials-per-root 20
telecom-twin online-evaluation --output-dir results
telecom-twin multi-fault-benchmark --output-dir results --trials-per-scenario 20
telecom-twin demo-gif --output results/figures/live_twin_demo.gif

# Run the FastAPI server and live dashboard
telecom-twin serve --host 127.0.0.1 --port 8000
```

Once running, interactive OpenAPI docs are at `http://127.0.0.1:8000/docs` and the live dashboard is at `http://127.0.0.1:8000/dashboard`.

## Project Layout

```text
src/telecom_twin/   Topology, telemetry simulator, protocol study, RCA, online twin, FastAPI/SSE API, CLI
tests/              Unit and FastAPI integration tests
docs/               Design notes (architecture, experiment, root_cause, online_twin, multi_fault)
results/            Generated CSV metrics, figures, and live replay GIF
scripts/            Local verification and API smoke test scripts
```

Further documentation:
- [docs/architecture.md](docs/architecture.md) — module breakdown, API routes, and execution model
- [docs/experiment.md](docs/experiment.md) — fixed polling vs. adaptive delta methodology
- [docs/root_cause.md](docs/root_cause.md) — single-fault scoring and Monte Carlo noise benchmark
- [docs/online_twin.md](docs/online_twin.md) — rolling z-score detector and SSE replay behavior
- [docs/multi_fault.md](docs/multi_fault.md) — dual-fault temporal clustering and service-impact metrics

## Limitations

- All topology identifiers, traffic patterns, message sizes, and fault cascades are synthetic; this is a management-plane simulation rather than an SNMP/NETCONF stack or carrier network emulator.
- The temporal propagation model uses a fixed 3 s/hop delay plus uniform jitter, and the dual-fault benchmark assumes two faults separated by 30 s with a 12 s clustering gap (unknown fault counts, overlapping start times, and flapping alarms are not modeled).
- Online anomaly metrics reflect the single seeded 301-second replay; zero false events on this workload do not imply zero false positives on noisy production telemetry.
- `OnlineTwin` keeps state in memory within a single Python process without persistence, authentication, or multi-worker coordination.

## License

MIT — see [LICENSE](LICENSE).
