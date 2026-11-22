"""The test-only capture tools take an explicit lab folder and record lab provenance (P1.3f)."""

import sys
from pathlib import Path

import pytest

EVAL = Path(__file__).resolve().parents[1] / "warehouse_evaluation"
sys.path.insert(0, str(EVAL))
import capture_warehouse  # noqa: E402
import verify_response_contract  # noqa: E402


@pytest.fixture(autouse=True)
def no_selected_lab(monkeypatch):
    monkeypatch.setattr(capture_warehouse, "LAB_DIR", None)


def test_lab_folder_must_declare_the_lab_project(tmp_path):
    with pytest.raises(SystemExit, match="no compose.yaml"):
        capture_warehouse.use_lab(tmp_path)
    (tmp_path / "compose.yaml").write_text("name: other\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="warehouse-demo"):
        capture_warehouse.use_lab(tmp_path)
    assert capture_warehouse.LAB_DIR is None
    (tmp_path / "compose.yaml").write_text("name: warehouse-demo\nservices: {}\n", encoding="utf-8")
    assert capture_warehouse.use_lab(tmp_path) == tmp_path.resolve() == capture_warehouse.LAB_DIR


def test_nothing_runs_without_a_selected_lab():
    for operation in (capture_warehouse.lab_hashes, capture_warehouse.lab_provenance,
                      lambda: capture_warehouse.compose("ps")):
        with pytest.raises(SystemExit, match="no lab folder"):
            operation()


@pytest.mark.parametrize("remote,name", [
    ("https://github.com/andrewhe6/bounded-response-docker.git", "andrewhe6/bounded-response-docker"),
    ("https://github.com/andrewhe6/bounded-response-docker", "andrewhe6/bounded-response-docker"),
    ("git@github.com:andrewhe6/bounded-response-docker.git\n", "andrewhe6/bounded-response-docker"),
    ("https://token@github.com/owner/lab.git", "owner/lab"),
    ("C:/clones/bounded-response-docker", "unknown"),
    ("https://example.test/owner/lab.git", "unknown"),
    ("", "unknown"),
])
def test_repository_name_never_records_paths_or_credentials(remote, name):
    assert capture_warehouse.repo_name(remote) == name


@pytest.mark.parametrize("module", [capture_warehouse, verify_response_contract])
def test_lab_dir_is_required(monkeypatch, module):
    monkeypatch.setattr(sys, "argv", [module.__file__])
    with pytest.raises(SystemExit) as stopped:
        module.main()
    assert stopped.value.code == 2
