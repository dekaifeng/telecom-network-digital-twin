# Topology-Aware Root-Cause Localization

## Single-fault scenarios

Three baseline scenarios exercise each hierarchy tier (`access-07`, `aggregation-03`, `core-02`). A fault affects the root node and all downstream descendants across cross-tier links (same-tier core ring links are treated as redundant rather than causal). Seeded noise drops ~18% of non-root downstream alarms and injects 0–2 false alarms.

Each candidate node is scored by combining observed-alarm recall, predicted impact precision, and a small bonus when the candidate itself alarms:

```text
score = 0.72 * recall + 0.28 * precision + (0.08 if candidate in observed else 0.0)
```

All three baseline scenarios rank the true root first (Top-1 and Top-3 accuracy both 100%).

## Monte Carlo robustness benchmark

To evaluate noise sensitivity across the full topology, the robustness benchmark tests all 27 nodes as candidate roots across 3 missing-alarm rates (`0%`, `20%`, `40%`), 3 false-alarm counts (`0`, `2`, `4`), and 20 seeded trials per cell (`4,860` trials total). Missing alarms are sampled independently—an access root's single causal alarm can be dropped completely.

The temporal extension models downstream propagation at `3.0 s` per hierarchy hop with uniform jitter in `[-0.45, 0.45] s`. For each candidate, inferred root timestamps (`t_i - 3 * hop_i`) are checked for consistency, converting their standard deviation into a coherence term (`exp(-std / 2.5)`) blended with the topology score (`0.82 * topology + 0.18 * coherence`).

Metrics are macro-averaged across access, aggregation, and core tiers so the 18 access nodes do not dominate the 6 aggregation and 3 core nodes:

- **Macro Top-1:** 69.56% (topology only) -> **74.75%** (topology + time)
- **Macro Top-3:** 84.66% (topology only) -> **87.85%** (topology + time)
- **Worst-noise (40% missing, 4 false) macro Top-1:** 41.39% -> **53.70%**

In the hardest noise condition, temporal Top-1 is 90.00% for core roots and 58.33% for aggregation roots, but drops to 12.78% for access roots. Because a leaf fault produces only one causal alarm, dropping that alarm leaves no true evidence to separate it from false alarms.
