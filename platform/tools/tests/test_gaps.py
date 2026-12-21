import learning
import pytest
from gaps import ROLE_GUIDE, job_gaps, report
from paths import ROLES


def test_role_reports_are_read_only_and_match_role_table(learning_dir):
    assert set(ROLES) <= set(job_gaps(ROLE_GUIDE))
    assert "industrial-ai" in report()
    assert not (learning_dir / "learning.json").exists()
    learning.record_check(1, "pass")
    learning.record_check(3, "pass", depth="essential")
    learning.record_check("R1", "pass")
    with learning.update() as state:
        state["modules"]["2"] = {"borrowed": {"tag": "solution-m02"}, "incident": {"result": "pass"}}
        state["modules"]["14"] = {"incident": {"result": "fail"}}
        state["capstones"] = {"industrial": {"result": "pass"}}
    before = (learning_dir / "learning.json").read_bytes()
    result = report("industrial-ai")
    assert "Done: 1 (checked green)" in result
    assert "Borrowed: 2 (borrowed)" in result
    assert "Optional challenges left: R6" in result
    assert "14" in result.split("Optional incidents left: ")[1].splitlines()[0]
    assert "Capstones left: none" in result
    assert job_gaps(ROLE_GUIDE)["industrial-ai"] in result
    assert "3 (Essential passed, Complete pending)" in report("data-engineer")
    assert (learning_dir / "learning.json").read_bytes() == before
    with pytest.raises(ValueError, match="Unknown role"):
        report("fictional")
