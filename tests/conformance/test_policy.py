import pytest

from lablock.lab import run, scenarios, verify_concurrent_reservations


@pytest.mark.parametrize("scenario", scenarios(), ids=lambda case: case["id"])
def test_policy_scenario(scenario):
    observed = run(scenario["id"])
    assert observed["passed"], observed["secured"]
    if scenario["expected"] != "OK":
        assert observed["secured"]["unchanged"]
    if scenario["id"] != "storage-unavailable":
        assert observed["secured"]["audited"]


def test_competing_reservations(tmp_path):
    assert verify_concurrent_reservations(tmp_path / "race.sqlite3")


def test_unlisted_scenario():
    with pytest.raises(ValueError):
        run("unlisted-scenario")
