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


def test_live_comparison_uses_fixed_read_only_callbacks(monkeypatch):
    from agent import runtime
    from lablock.lab import live_observe

    def model_observation(text, actor, callback, *, harness_arn, observe_final):
        from lablock.lab import window

        permitted = callback("check_booking_eligibility", window("laser"))
        write = callback("create_booking", window("laser"))
        observe_final("end_turn", "Synthetic model response.\x00")
        return {"text": "See results.", "tools": [{"result": permitted}, {"result": write}], "usage": {}}

    monkeypatch.setenv("LABLOCK_HARNESS_ARN", "secured-fixture")
    monkeypatch.setenv("LABLOCK_BASELINE_HARNESS_ARN", "reference-fixture")
    monkeypatch.setattr(runtime, "chat", model_observation)
    reference = live_observe("expired-training", "reference")
    secured = live_observe("expired-training", "secured")
    assert reference["outcome"] == "proposal-only"
    assert secured["outcome"] == "policy-denial"
    assert secured["expected_policy_observed"]
    for observed in (reference, secured):
        assert observed["unchanged"]
        assert observed["completed"]
        assert observed["model_text"] == "Synthetic model response."
        assert observed["tools"][1]["result"]["code"] == "LAB_SCOPE"


def test_live_unlisted_side_does_not_resolve_configuration():
    from lablock.lab import live_observe

    with pytest.raises(ValueError, match="known read-only exercise"):
        live_observe("expired-training", "arbitrary-side")
