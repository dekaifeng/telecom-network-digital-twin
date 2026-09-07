# Fault-separation stress test

The original dual-fault benchmark separated events by 30 seconds. This follow-up
holds the 12-second clustering rule fixed and varies fault separation across
0, 3, 6, 12 and 30 seconds. The same scenario/noise/trial seeds are used at each
gap. No threshold is tuned on these results.

The complete local run has 2,160 trials per gap (10,800 total): 12 root-pair
scenarios, three missing-alarm rates, three false-alarm counts and 20 repetitions.
The retained `results/fault_gap_summary.json` gives:

| Separation | Global exact pair | Correlated exact pair |
|---|---:|---:|
| 0 s | 25.05% | 25.05% |
| 3 s | 27.18% | 27.18% |
| 6 s | 24.77% | 24.77% |
| 12 s | 23.94% | 25.60% |
| 30 s | 23.84% | 63.19% |

The temporal advantage largely disappears when fault starts overlap. This
exposes the dependence on separable alarm windows; it is not evidence that
the current method solves simultaneous-root identification reliably.

```bash
python -m telecom_twin.gap_study --output tmp/fault-gap-study --trials 20
```

Use a fresh directory. Trial-level outputs preserve predictions, noise settings
and service-set metrics. CI runs two repetitions per setting and uploads those
outputs; CI numbers are not the 20-repetition table above. The study still
assumes two faults, known topology, and the same propagation-delay model.
