import math

from telecom_twin.bayesian_rca import (
    compute_benchmark_report,
    rank_bayesian_noisy_or,
    run_bayesian_comparison_trials,
    summarize_comparison,
)
from telecom_twin.robustness import TimedAlarm, generate_timed_alarms
from telecom_twin.topology import generate_topology


def test_posteriors_sum_to_one_and_lie_in_unit_interval() -> None:
    nodes, links = generate_topology()
    alarms = generate_timed_alarms(
        "aggregation-03", nodes, links, missing_rate=0.2, false_alarm_count=2, seed=42
    )
    for use_time in (False, True):
        ranking = rank_bayesian_noisy_or(alarms, nodes, links, use_time=use_time)
        assert len(ranking) == len(nodes)
        posteriors = [float(row["posterior"]) for row in ranking]
        assert all(0.0 <= p <= 1.0 for p in posteriors)
        assert math.isclose(sum(posteriors), 1.0, rel_tol=1e-9, abs_tol=1e-9)
        assert posteriors == sorted(posteriors, reverse=True)


def test_bayesian_localizer_recovers_clean_and_noisy_roots() -> None:
    nodes, links = generate_topology()
    for root in ("access-07", "aggregation-03", "core-02"):
        clean = generate_timed_alarms(
            root, nodes, links, missing_rate=0.0, false_alarm_count=0, seed=11
        )
        ranking = rank_bayesian_noisy_or(clean, nodes, links, use_time=True)
        assert ranking[0]["candidate"] == root
        assert float(ranking[0]["posterior"]) > 0.5

    noisy_agg = generate_timed_alarms(
        "aggregation-03", nodes, links, missing_rate=0.2, false_alarm_count=2, seed=7
    )
    noisy_core = generate_timed_alarms(
        "core-02", nodes, links, missing_rate=0.2, false_alarm_count=2, seed=7
    )
    assert rank_bayesian_noisy_or(noisy_agg, nodes, links, use_time=True)[0]["candidate"] == (
        "aggregation-03"
    )
    assert rank_bayesian_noisy_or(noisy_core, nodes, links, use_time=True)[0]["candidate"] == (
        "core-02"
    )


def test_empty_alarms_returns_valid_normalized_posterior() -> None:
    nodes, links = generate_topology()
    for use_time in (False, True):
        ranking = rank_bayesian_noisy_or([], nodes, links, use_time=use_time)
        assert len(ranking) == len(nodes)
        posteriors = [float(row["posterior"]) for row in ranking]
        assert all(0.0 <= p <= 1.0 for p in posteriors)
        assert math.isclose(sum(posteriors), 1.0, rel_tol=1e-9, abs_tol=1e-9)
        assert all(row["estimated_start_s"] is None for row in ranking)
        assert all(row["temporal_log_likelihood"] == 0.0 for row in ranking)


def test_temporal_profiling_is_shift_invariant() -> None:
    nodes, links = generate_topology()
    alarms = generate_timed_alarms(
        "core-02", nodes, links, missing_rate=0.2, false_alarm_count=3, seed=99
    )
    offset = 42.5
    shifted = [TimedAlarm(alarm.node_id, alarm.timestamp_s + offset) for alarm in alarms]

    base_ranking = rank_bayesian_noisy_or(alarms, nodes, links, use_time=True)
    shifted_ranking = rank_bayesian_noisy_or(shifted, nodes, links, use_time=True)

    assert [row["candidate"] for row in base_ranking] == [
        row["candidate"] for row in shifted_ranking
    ]
    for base_row, shifted_row in zip(base_ranking, shifted_ranking, strict=True):
        assert math.isclose(
            float(base_row["posterior"]), float(shifted_row["posterior"]), rel_tol=1e-12, abs_tol=1e-12
        )
        assert math.isclose(
            float(base_row["temporal_log_likelihood"]),
            float(shifted_row["temporal_log_likelihood"]),
            rel_tol=1e-12,
            abs_tol=1e-12,
        )
        if base_row["estimated_start_s"] is not None:
            assert math.isclose(
                float(base_row["estimated_start_s"]) + offset,
                float(shifted_row["estimated_start_s"]),
                rel_tol=1e-12,
                abs_tol=1e-12,
            )


def test_small_bayesian_benchmark_and_calibration_report() -> None:
    nodes, links = generate_topology()
    trials = run_bayesian_comparison_trials(
        nodes,
        links,
        trials_per_root=2,
        missing_rates=(0.0, 0.4),
        false_alarm_counts=(0, 4),
    )
    assert len(trials) == 27 * 2 * 2 * 2
    summary = summarize_comparison(trials)
    report = compute_benchmark_report(trials, summary)
    assert report["trial_count"] == len(trials)
    for key in ("bayesian_topo", "bayesian_time"):
        cal = report["methods"][key]["calibration"]
        assert 0.0 <= cal["brier_score"] <= 1.0
        assert cal["top1_log_loss"] >= 0.0
        assert cal["true_root_nll"] >= 0.0
        assert 0.0 <= cal["ece"] <= 1.0
