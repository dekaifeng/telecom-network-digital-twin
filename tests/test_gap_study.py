import pytest

from telecom_twin.gap_study import run_gap_study
from telecom_twin.multifault import run_multi_fault_trials
from telecom_twin.topology import generate_topology


def test_default_gap_preserves_existing_protocol():
    nodes, links = generate_topology()
    settings = {"trials_per_scenario": 1, "missing_rates": (0.0,), "false_alarm_counts": (0,)}
    assert run_multi_fault_trials(nodes, links, **settings) == run_multi_fault_trials(
        nodes, links, fault_gap_s=30, **settings
    )
    with pytest.raises(ValueError, match="nonnegative"):
        run_multi_fault_trials(nodes, links, fault_gap_s=-1, **settings)


def test_gap_study_includes_simultaneous_faults_and_is_reproducible(tmp_path):
    first = run_gap_study(tmp_path / "first", trials=1, gaps=(0.0, 30.0))
    second = run_gap_study(tmp_path / "second", trials=1, gaps=(0.0, 30.0))
    assert first == second
    assert [row["fault_gap_s"] for row in first["summary"]] == [0, 30]
    assert all(row["trials"] == 108 for row in first["summary"])
    assert first["clustering_gap_s"] == 12
    with pytest.raises(FileExistsError):
        run_gap_study(tmp_path / "first", trials=1)
