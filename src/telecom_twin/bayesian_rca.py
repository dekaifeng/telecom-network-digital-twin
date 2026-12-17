"""Probabilistic Noisy-OR Bayesian root-cause localizer with temporal propagation."""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from telecom_twin.experiment import write_rows
from telecom_twin.models import NetworkLink, NetworkNode
from telecom_twin.robustness import (
    TimedAlarm,
    descendant_distances,
    generate_timed_alarms,
    rank_with_time,
)
from telecom_twin.root_cause import hierarchy_children, rank_root_causes
from telecom_twin.topology import generate_topology

ROLES = ("access", "aggregation", "core")


@dataclass(frozen=True)
class NoisyORConfig:
    miss_prob: float = 0.20
    false_alarm_prob: float = 0.08
    hop_delay_s: float = 3.0
    time_sigma_s: float = 0.75
    background_window_s: float = 16.0


def _log_sum_exp(values: list[float]) -> float:
    peak = max(values)
    return peak + math.log(sum(math.exp(value - peak) for value in values))


def noisy_or_log_likelihood(
    observed: set[str],
    descendants_set: set[str],
    total_nodes: int,
    *,
    miss_prob: float = 0.20,
    false_alarm_prob: float = 0.08,
) -> float:
    """Exact log P(O | r) under independent miss and false-alarm probabilities."""
    explained = len(descendants_set & observed)
    missed = len(descendants_set) - explained
    false_alarms = len(observed) - explained
    true_negatives = total_nodes - len(descendants_set) - false_alarms
    return (
        explained * math.log(1.0 - miss_prob)
        + missed * math.log(miss_prob)
        + false_alarms * math.log(false_alarm_prob)
        + true_negatives * math.log(1.0 - false_alarm_prob)
    )


def temporal_profile_log_likelihood(
    timestamps: dict[str, float],
    distances: dict[str, int],
    *,
    hop_delay_s: float = 3.0,
    time_sigma_s: float = 0.75,
    background_window_s: float = 16.0,
) -> tuple[float, float | None]:
    """Marginal Gaussian temporal log-likelihood with unknown fault start time t0 profiled out.

    For explained alarms v in D(r) ∩ O, implied origin times are s_v = t_v - hop_delay_s * d(r, v).
    Analytically integrating t0 over a uniform window of width W yields a shift-invariant score
    that is zero for m <= 1 explained alarms and rewards tight multi-hop propagation agreement.
    """
    origins = [
        timestamps[node_id] - hop_delay_s * distances[node_id]
        for node_id in timestamps
        if node_id in distances
    ]
    count = len(origins)
    if count == 0:
        return 0.0, None
    mean_origin = sum(origins) / count
    if count == 1:
        return 0.0, mean_origin
    sse = sum((origin - mean_origin) ** 2 for origin in origins)
    log_gain = math.log(background_window_s / (math.sqrt(2.0 * math.pi) * time_sigma_s))
    log_likelihood = (
        (count - 1) * log_gain
        - 0.5 * math.log(count)
        - sse / (2.0 * time_sigma_s * time_sigma_s)
    )
    return log_likelihood, mean_origin


def rank_bayesian_noisy_or(
    alarms: list[TimedAlarm],
    nodes: list[NetworkNode],
    links: list[NetworkLink],
    *,
    config: NoisyORConfig = NoisyORConfig(),
    use_time: bool = True,
) -> list[dict[str, float | str | None]]:
    """Compute calibrated Bayesian posteriors P(r | O, t) over all candidate root nodes."""
    observed = {alarm.node_id for alarm in alarms}
    timestamps = {alarm.node_id: alarm.timestamp_s for alarm in alarms}
    children = hierarchy_children(links)
    total_nodes = len(nodes)

    scored: list[dict[str, float | str | None]] = []
    log_scores: list[float] = []
    for node in nodes:
        distances = descendant_distances(node.node_id, children)
        desc_set = set(distances)
        topo_ll = noisy_or_log_likelihood(
            observed,
            desc_set,
            total_nodes,
            miss_prob=config.miss_prob,
            false_alarm_prob=config.false_alarm_prob,
        )
        if use_time:
            time_ll, start_est = temporal_profile_log_likelihood(
                timestamps,
                distances,
                hop_delay_s=config.hop_delay_s,
                time_sigma_s=config.time_sigma_s,
                background_window_s=config.background_window_s,
            )
        else:
            time_ll, start_est = 0.0, None
        total_ll = topo_ll + time_ll
        log_scores.append(total_ll)
        scored.append(
            {
                "candidate": node.node_id,
                "log_likelihood": total_ll,
                "topology_log_likelihood": topo_ll,
                "temporal_log_likelihood": time_ll,
                "estimated_start_s": start_est,
            }
        )

    log_norm = _log_sum_exp(log_scores)
    for row in scored:
        row["posterior"] = math.exp(float(row["log_likelihood"]) - log_norm)
    return sorted(scored, key=lambda row: (-float(row["posterior"]), str(row["candidate"])))


def _clip_prob(value: float, eps: float = 1e-6) -> float:
    return min(max(value, eps), 1.0 - eps)


def run_bayesian_comparison_trials(
    nodes: list[NetworkNode],
    links: list[NetworkLink],
    *,
    trials_per_root: int = 20,
    missing_rates: tuple[float, ...] = (0.0, 0.2, 0.4),
    false_alarm_counts: tuple[int, ...] = (0, 2, 4),
    config: NoisyORConfig = NoisyORConfig(),
) -> list[dict[str, float | int | str]]:
    """Run all four localizers on the exact 4,860-trial Monte Carlo protocol."""
    rows: list[dict[str, float | int | str]] = []
    for node_index, node in enumerate(nodes):
        for missing_rate in missing_rates:
            for false_alarm_count in false_alarm_counts:
                for trial in range(trials_per_root):
                    seed = (
                        100000 * node_index
                        + 10000 * int(missing_rate * 10)
                        + 100 * false_alarm_count
                        + trial
                    )
                    alarms = generate_timed_alarms(
                        node.node_id,
                        nodes,
                        links,
                        missing_rate=missing_rate,
                        false_alarm_count=false_alarm_count,
                        seed=seed,
                    )
                    observed_ids = tuple(sorted({alarm.node_id for alarm in alarms}))

                    heur_topo = rank_root_causes(observed_ids, nodes, links)
                    heur_time = rank_with_time(alarms, nodes, links)
                    bayes_topo = rank_bayesian_noisy_or(
                        alarms, nodes, links, config=config, use_time=False
                    )
                    bayes_time = rank_bayesian_noisy_or(
                        alarms, nodes, links, config=config, use_time=True
                    )

                    heur_topo_rank = [r["candidate"] for r in heur_topo].index(node.node_id) + 1
                    heur_time_rank = [r["candidate"] for r in heur_time].index(node.node_id) + 1
                    bayes_topo_ids = [r["candidate"] for r in bayes_topo]
                    bayes_time_ids = [r["candidate"] for r in bayes_time]
                    bayes_topo_rank = bayes_topo_ids.index(node.node_id) + 1
                    bayes_time_rank = bayes_time_ids.index(node.node_id) + 1

                    bayes_topo_true_p = float(bayes_topo[bayes_topo_rank - 1]["posterior"])
                    bayes_time_true_p = float(bayes_time[bayes_time_rank - 1]["posterior"])

                    rows.append(
                        {
                            "root_role": node.role,
                            "root_cause": node.node_id,
                            "missing_rate": missing_rate,
                            "false_alarm_count": false_alarm_count,
                            "trial": trial,
                            "observed_alarm_count": len(alarms),
                            "heuristic_topo_rank": heur_topo_rank,
                            "heuristic_time_rank": heur_time_rank,
                            "bayesian_topo_rank": bayes_topo_rank,
                            "bayesian_time_rank": bayes_time_rank,
                            "bayesian_topo_top_posterior": float(bayes_topo[0]["posterior"]),
                            "bayesian_time_top_posterior": float(bayes_time[0]["posterior"]),
                            "bayesian_topo_true_posterior": bayes_topo_true_p,
                            "bayesian_time_true_posterior": bayes_time_true_p,
                        }
                    )
    return rows


def summarize_comparison(rows: list[dict]) -> list[dict[str, float | int | str]]:
    """Aggregate accuracy per (root_role, missing_rate, false_alarm_count) cell."""
    groups: dict[tuple[str, float, int], list[dict]] = {}
    for row in rows:
        key = (str(row["root_role"]), float(row["missing_rate"]), int(row["false_alarm_count"]))
        groups.setdefault(key, []).append(row)

    summaries: list[dict[str, float | int | str]] = []
    for (role, missing_rate, false_alarm_count), group in sorted(groups.items()):
        count = len(group)
        summaries.append(
            {
                "root_role": role,
                "missing_rate": missing_rate,
                "false_alarm_count": false_alarm_count,
                "trial_count": count,
                "heuristic_topo_top1": sum(r["heuristic_topo_rank"] == 1 for r in group) / count,
                "heuristic_time_top1": sum(r["heuristic_time_rank"] == 1 for r in group) / count,
                "bayesian_topo_top1": sum(r["bayesian_topo_rank"] == 1 for r in group) / count,
                "bayesian_time_top1": sum(r["bayesian_time_rank"] == 1 for r in group) / count,
                "heuristic_topo_top3": sum(r["heuristic_topo_rank"] <= 3 for r in group) / count,
                "heuristic_time_top3": sum(r["heuristic_time_rank"] <= 3 for r in group) / count,
                "bayesian_topo_top3": sum(r["bayesian_topo_rank"] <= 3 for r in group) / count,
                "bayesian_time_top3": sum(r["bayesian_time_rank"] <= 3 for r in group) / count,
            }
        )
    return summaries


def calibration_metrics(
    rows: list[dict], *, rank_key: str, top_prob_key: str, true_prob_key: str, bins: int = 10
) -> dict[str, object]:
    """Compute Top-1 Brier score, Top-1 binary log-loss, true-root NLL, ECE, and reliability bins."""
    n = len(rows)
    brier = 0.0
    top_logloss = 0.0
    true_nll = 0.0
    bucket_probs: list[list[float]] = [[] for _ in range(bins)]
    bucket_hits: list[list[float]] = [[] for _ in range(bins)]

    for row in rows:
        hit = 1.0 if row[rank_key] == 1 else 0.0
        p_top = float(row[top_prob_key])
        p_true = float(row[true_prob_key])
        brier += (p_top - hit) ** 2
        p_clip = _clip_prob(p_top)
        top_logloss += -(hit * math.log(p_clip) + (1.0 - hit) * math.log(1.0 - p_clip))
        true_nll += -math.log(_clip_prob(p_true))
        bin_idx = min(int(p_top * bins), bins - 1)
        bucket_probs[bin_idx].append(p_top)
        bucket_hits[bin_idx].append(hit)

    ece = 0.0
    reliability: list[dict[str, float | int]] = []
    for idx in range(bins):
        count = len(bucket_probs[idx])
        if count == 0:
            continue
        mean_conf = sum(bucket_probs[idx]) / count
        mean_acc = sum(bucket_hits[idx]) / count
        ece += (count / n) * abs(mean_acc - mean_conf)
        reliability.append(
            {
                "bin": idx,
                "count": count,
                "mean_confidence": mean_conf,
                "empirical_accuracy": mean_acc,
            }
        )

    return {
        "brier_score": brier / n,
        "top1_log_loss": top_logloss / n,
        "true_root_nll": true_nll / n,
        "ece": ece,
        "reliability_bins": reliability,
    }


def compute_benchmark_report(rows: list[dict], summary: list[dict]) -> dict[str, object]:
    """Compute role-macro accuracies, worst-noise tier breakdown, and posterior calibration."""
    by_role: dict[str, list[dict]] = {}
    for row in summary:
        by_role.setdefault(str(row["root_role"]), []).append(row)

    def macro(metric: str) -> float:
        role_means = [
            sum(float(row[metric]) for row in role_rows) / len(role_rows)
            for role_rows in by_role.values()
        ]
        return sum(role_means) / len(role_means)

    max_miss = max(float(row["missing_rate"]) for row in summary)
    max_false = max(int(row["false_alarm_count"]) for row in summary)
    worst_rows = {
        str(row["root_role"]): row
        for row in summary
        if float(row["missing_rate"]) == max_miss and int(row["false_alarm_count"]) == max_false
    }

    methods = {
        "heuristic_topo": "Topology only (heuristic)",
        "heuristic_time": "Topology + time (heuristic)",
        "bayesian_topo": "Noisy-OR Bayesian (topology)",
        "bayesian_time": "Noisy-OR Bayesian (+ time)",
    }

    method_metrics: dict[str, dict[str, object]] = {}
    for key, label in methods.items():
        worst_by_tier = {
            role: float(worst_rows[role][f"{key}_top1"]) for role in ROLES if role in worst_rows
        }
        method_metrics[key] = {
            "label": label,
            "macro_top1": macro(f"{key}_top1"),
            "macro_top3": macro(f"{key}_top3"),
            "worst_noise_macro_top1": sum(worst_by_tier.values()) / len(worst_by_tier),
            "worst_noise_by_tier": worst_by_tier,
        }

    method_metrics["bayesian_topo"]["calibration"] = calibration_metrics(
        rows,
        rank_key="bayesian_topo_rank",
        top_prob_key="bayesian_topo_top_posterior",
        true_prob_key="bayesian_topo_true_posterior",
    )
    method_metrics["bayesian_time"]["calibration"] = calibration_metrics(
        rows,
        rank_key="bayesian_time_rank",
        top_prob_key="bayesian_time_top_posterior",
        true_prob_key="bayesian_time_true_posterior",
    )

    return {
        "trial_count": len(rows),
        "worst_noise_regime": {"missing_rate": max_miss, "false_alarm_count": max_false},
        "methods": method_metrics,
    }


def plot_bayesian_comparison(
    summary: list[dict], report: dict[str, object], destination: str | Path
) -> Path:
    """Create a 2-panel comparison figure: noise regimes (left), worst-noise tiers + calibration (right)."""
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)

    # Aggregate role-macro Top-1 per (missing_rate, false_alarm_count) regime
    regimes: dict[tuple[float, int], list[dict]] = {}
    for row in summary:
        key = (float(row["missing_rate"]), int(row["false_alarm_count"]))
        regimes.setdefault(key, []).append(row)

    ordered_keys = sorted(regimes.keys())
    regime_labels = [f"{round(miss * 100)}% / {fa} FA" for miss, fa in ordered_keys]
    x_pos = list(range(len(ordered_keys)))

    series_spec = [
        ("heuristic_topo", "Heuristic: topology only", "#7f7f7f", "--", "s", 1.8),
        ("heuristic_time", "Heuristic: topology + time", "#ff7f0e", "--", "^", 2.0),
        ("bayesian_topo", "Bayesian Noisy-OR: topology", "#1f77b4", "-", "o", 2.0),
        ("bayesian_time", "Bayesian Noisy-OR: + time", "#2ca02c", "-", "D", 2.4),
    ]

    fig = plt.figure(figsize=(13.5, 5.8), constrained_layout=True)
    grid = fig.add_gridspec(2, 2, width_ratios=[1.35, 1.0], height_ratios=[1.0, 1.0])
    ax_left = fig.add_subplot(grid[:, 0])
    ax_tier = fig.add_subplot(grid[0, 1])
    ax_cal = fig.add_subplot(grid[1, 1])

    # Left panel: role-macro Top-1 across all 9 noise regimes
    for key, label, color, linestyle, marker, linewidth in series_spec:
        y_vals = [
            sum(float(row[f"{key}_top1"]) for row in regimes[k]) / len(regimes[k])
            for k in ordered_keys
        ]
        ax_left.plot(
            x_pos,
            [100.0 * y for y in y_vals],
            linestyle=linestyle,
            marker=marker,
            color=color,
            linewidth=linewidth,
            markersize=6,
            label=label,
        )

    ax_left.set_xticks(x_pos, regime_labels, rotation=30, ha="right", fontsize=9)
    ax_left.set_ylabel("Role-macro Top-1 accuracy (%)")
    ax_left.set_xlabel("Noise regime (missing alarms / false alarms)")
    ax_left.set_ylim(30, 104)
    ax_left.set_title("Role-macro Top-1 across 9 noise regimes (4,860 trials)")
    ax_left.grid(alpha=0.25)
    ax_left.legend(loc="lower left", fontsize=8.5, frameon=True)

    # Right-top panel: tier breakdown under worst noise (40% missing, 4 false alarms)
    methods_data = report["methods"]
    categories = ["Access", "Aggregation", "Core", "Macro"]
    bar_x = list(range(len(categories)))
    width = 0.20
    offsets = [-1.5 * width, -0.5 * width, 0.5 * width, 1.5 * width]
    short_labels = ["Heur. topo", "Heur. + time", "Bayes topo", "Bayes + time"]
    bar_colors = ["#7f7f7f", "#ff7f0e", "#1f77b4", "#2ca02c"]
    bar_keys = ["heuristic_topo", "heuristic_time", "bayesian_topo", "bayesian_time"]

    for offset, key, short_label, color in zip(
        offsets, bar_keys, short_labels, bar_colors, strict=True
    ):
        m = methods_data[key]
        tiers = m["worst_noise_by_tier"]
        heights = [
            100.0 * tiers["access"],
            100.0 * tiers["aggregation"],
            100.0 * tiers["core"],
            100.0 * m["worst_noise_macro_top1"],
        ]
        ax_tier.bar(
            [x + offset for x in bar_x],
            heights,
            width=width,
            color=color,
            label=short_label,
        )

    ax_tier.set_xticks(bar_x, categories, fontsize=9)
    ax_tier.set_ylabel("Top-1 accuracy (%)")
    ax_tier.set_ylim(0, 124)
    ax_tier.set_yticks([0, 20, 40, 60, 80, 100])
    ax_tier.set_title("Worst noise (40% missing, 4 FA) by tier")
    ax_tier.grid(axis="y", alpha=0.25)
    ax_tier.legend(ncol=2, fontsize=7.8, loc="upper left", frameon=True)

    # Right-bottom panel: posterior confidence reliability diagram
    ax_cal.plot([0, 1], [0, 1], ":", color="0.4", linewidth=1.2, label="Perfect calibration")
    for key, label, color, marker in (
        ("bayesian_topo", "Bayesian topology", "#1f77b4", "o"),
        ("bayesian_time", "Bayesian + time", "#2ca02c", "D"),
    ):
        cal = methods_data[key]["calibration"]
        rel_bins = cal["reliability_bins"]
        confs = [b["mean_confidence"] for b in rel_bins]
        accs = [b["empirical_accuracy"] for b in rel_bins]
        ax_cal.plot(
            confs,
            accs,
            marker=marker,
            color=color,
            linewidth=1.8,
            markersize=5.5,
            label=f"{label} (Brier={cal['brier_score']:.3f})",
        )

    ax_cal.set_xlim(0.0, 1.02)
    ax_cal.set_ylim(0.0, 1.02)
    ax_cal.set_xlabel("Top-1 posterior confidence")
    ax_cal.set_ylabel("Empirical Top-1 accuracy")
    ax_cal.set_title("Posterior confidence reliability (4,860 trials)")
    ax_cal.grid(alpha=0.25)
    ax_cal.legend(loc="lower right", fontsize=8, frameon=True)

    fig.suptitle(
        "Noisy-OR Bayesian vs. Heuristic Root-Cause Localization (4,860 Monte Carlo trials)",
        fontsize=12,
    )
    fig.savefig(path, dpi=180)
    plt.close(fig)
    return path


def run_bayesian_benchmark(
    output_dir: str | Path,
    *,
    trials_per_root: int = 20,
    config: NoisyORConfig = NoisyORConfig(),
) -> dict[str, Path]:
    """Run the full 4,860-trial comparison and save CSV, JSON, and figure artifacts."""
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    nodes, links = generate_topology()
    trials = run_bayesian_comparison_trials(
        nodes, links, trials_per_root=trials_per_root, config=config
    )
    summary = summarize_comparison(trials)
    report = compute_benchmark_report(trials, summary)

    summary_csv = write_rows(summary, output / "bayesian_rca_comparison.csv")
    report_json = output / "bayesian_rca_summary.json"
    report_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    figure_path = plot_bayesian_comparison(
        summary, report, output / "figures" / "bayesian_rca_comparison.png"
    )
    return {
        "summary_csv": summary_csv,
        "report_json": report_json,
        "figure": figure_path,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Benchmark Noisy-OR Bayesian RCA against heuristic rankers"
    )
    parser.add_argument("--output-dir", type=Path, default=Path("results"))
    parser.add_argument("--trials-per-root", type=int, default=20)
    args = parser.parse_args()
    artifacts = run_bayesian_benchmark(args.output_dir, trials_per_root=args.trials_per_root)
    for name, path in artifacts.items():
        print(f"{name}: {path}")


if __name__ == "__main__":
    main()
