# Multi-Fault Correlation and Service Impact

The multi-fault benchmark evaluates how well the twin separates two concurrent alarm cascades and estimates their combined downstream service impact.

## Scenario matrix

Twelve dual-fault scenarios cover 6 independent branch pairs and 6 nested ancestor/descendant pairs. The first cascade starts at `100 s` and the second at `130 s`, with `3.0 s` per causal hop plus uniform jitter in `[-0.45, 0.45] s`. Crossing 3 missing-alarm rates (`0%`, `20%`, `40%`), 3 false-alarm counts (`0`, `2`, `4`), and 20 seeded trials per cell yields `2,160` trials:

```text
12 scenarios × 3 missing rates × 3 false-alarm counts × 20 trials = 2,160
```

## Correlation and localization

Alarms are sorted by timestamp and split into incident windows wherever consecutive alarms are separated by more than `12 s`. Each cluster is ranked with `rank_with_time` and weighted by cluster size (`min(1.0, len(cluster) / 3.0)`), selecting one root per cluster. If missing alarms leave fewer than two distinct roots, the global ranking fills the remaining slot.

The baseline takes the top two candidates from a single global ranking over all alarms. Exact match requires identifying both roots without substitutions; root recall awards partial credit when one of the two roots is right.

## Service-impact model

Access nodes act as downstream service endpoints: a fault affects all access descendants of its root (or just itself for an access root). Predicted impact is the union of descendants across both predicted roots, evaluated with both recall (coverage of truly impacted services) and Jaccard index (which also penalizes overprediction).

Across all 2,160 trials:

- **Exact two-root match:** 23.84% (global Top-2) -> **63.19%** (temporal correlation)
- **Root-cause recall:** 59.72% -> **79.84%**
- **Service recall:** 94.32%
- **Service Jaccard:** 84.19%

## Limitations

The benchmark assumes exactly two faults starting 30 s apart and a fixed 12 s clustering gap. False alarms that fall between cascades can merge windows, while heavy alarm loss can split a single cascade. Because nested fault pairs have overlapping downstream sets, service recall alone is optimistic—both recall and Jaccard are reported.
