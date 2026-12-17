# Protocol-Strategy Experiment

The protocol comparison replays a common 301-second, 27-node telemetry trace (8,127 samples) under two management-plane reporting strategies:

- **Fixed polling (10 s):** sends a full 160-byte sample for every node every 10 seconds.
- **Adaptive delta (30 s heartbeat):** sends an 80-byte update whenever CPU changes by `>= 8%`, latency by `>= 10 ms`, or packet loss by `>= 0.5%`, with a heartbeat at least every 30 seconds.

## Metrics

- **Messages** and **transferred bytes:** modeled management-plane overhead.
- **First detection delay:** elapsed seconds from the first ground-truth threshold crossing to the first transmitted threshold-crossing sample.
- **Alarm episode recall:** whether the injected incident episode was observed at least once.
- **Staleness:** time since the most recently transmitted sample for each node at every simulation second.

## Summary

Adaptive delta reporting cuts messages by 63.0% (837 -> 310) and transferred bytes by 81.5% (133.9 kB -> 24.8 kB), while detecting the incident 4 seconds earlier than fixed polling (0 s vs. 4 s). The tradeoff is higher staleness during quiet periods: mean staleness rises from 4.49 s to 13.38 s, and P95 staleness rises from 9 s to 27 s.
