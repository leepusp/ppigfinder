import pytest


@pytest.fixture(autouse=True)
def _isolated_af3_history(tmp_path, monkeypatch):
    """Never write the real ~/.ppigfinder history from tests."""
    monkeypatch.setenv(
        "PPIGFINDER_AF3_HISTORY", str(tmp_path / "af3-submissions.json")
    )
