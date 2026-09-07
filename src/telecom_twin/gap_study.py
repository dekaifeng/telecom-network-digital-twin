"""Paired fault-separation stress test with a frozen 12-second clustering rule."""

import argparse
import csv
import json
from pathlib import Path

from telecom_twin.multifault import run_multi_fault_trials
from telecom_twin.topology import generate_topology


def run_gap_study(output: Path, trials: int = 20, gaps=(0.0, 3.0, 6.0, 12.0, 30.0)):
    output.mkdir(parents=True, exist_ok=False)
    nodes, links = generate_topology()
    summary = []
    with (output / "trials.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = None
        for gap in gaps:
            rows = run_multi_fault_trials(nodes, links, trials_per_scenario=trials, fault_gap_s=gap)
            annotated = [{"fault_gap_s": gap, **row} for row in rows]
            if writer is None:
                writer = csv.DictWriter(stream, fieldnames=list(annotated[0]))
                writer.writeheader()
            writer.writerows(annotated)
            summary.append({
                "fault_gap_s": gap, "trials": len(rows),
                **{key: sum(row[key] for row in rows) / len(rows) for key in (
                    "global_exact_match", "correlated_exact_match", "correlated_root_recall",
                    "service_recall", "service_jaccard",
                )},
            })
    report = {
        "clustering_gap_s": 12.0,
        "paired_design": "same scenario/noise/trial seeds across gaps; only fault separation changes",
        "boundary": "two known faults, fixed topology and propagation model; synthetic evaluation",
        "summary": summary,
    }
    (output / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("tmp/fault-gap-study"))
    parser.add_argument("--trials", type=int, default=20)
    args = parser.parse_args()
    print(json.dumps(run_gap_study(args.output, args.trials), indent=2))


if __name__ == "__main__":
    main()
