"""Exercise the fixture's remote state transitions independently of a learner worker."""

from temporal.fixtures import Plant


def test_distinct_proposals_are_bound_to_their_keys():
    plant = Plant({}, {})
    writer = {"x-cmms-role": "writer", "idempotency-key": "demo-1"}
    proposal = {
        "alert_id": "AL-1", "asset_id": "P1", "priority": "high",
        "action": "inspect_alignment", "evidence_id": "WO1", "proposal_id": "proposal-1",
    }
    status, first, _ = plant.respond("POST", "/drafts", writer, proposal)
    assert status == 201
    assert plant.respond("POST", "/drafts", writer, proposal) == (200, first, False)
    assert plant.respond("POST", "/drafts", writer, {**proposal, "priority": "normal"})[0] == 409
    assert plant.respond("POST", "/drafts", {**writer, "x-cmms-role": "reader"}, proposal)[0] == 403
    assert plant.respond("POST", "/drafts/void", writer, {}) == (200, {"status": "void"}, False)
    assert plant.respond("POST", "/drafts", writer, proposal)[0] == 409
    assert plant.snapshot()[1]["demo-1"]["status"] == "void"


def test_void_before_commit_leaves_a_tombstone():
    plant = Plant({}, {})
    writer = {"x-cmms-role": "writer", "idempotency-key": "delayed"}
    proposal = {
        "alert_id": "AL-2", "asset_id": "P2", "priority": "high",
        "action": "inspect_bearing", "evidence_id": "WO2", "proposal_id": "proposal-2",
    }
    for _ in range(2):
        assert plant.respond("POST", "/drafts/void", writer, {})[0] == 200
    assert plant.respond("POST", "/drafts", writer, proposal)[0] == 409
    assert plant.snapshot()[1]["delayed"] == {"draft_id": None, "proposal": None, "status": "void"}
