from pathlib import Path

import learning
from catalog import EXERCISES, dependencies
from paths import COMPLETE_ORDER, ROLES


def test_catalog_and_paths(learning_dir):
    assert set(COMPLETE_ORDER) == set(EXERCISES)
    assert all(
        set(role.build.split() + role.challenges.split()) <= EXERCISES.keys() for role in ROLES.values()
    )
    assert EXERCISES["7"].owns("services/api/app/main.py")
    assert not EXERCISES["7"].owns("services/api/Dockerfile")
    assert not EXERCISES["4"].owns("ml/notes_llm/train.py")
    assert not EXERCISES["6"].owns("genai/text2sql.py")
    assert EXERCISES["R1"].owns("pipelines/stream/consumer.py")
    assert EXERCISES["2"].owns("pipelines/stream/consumer.py")
    assert dependencies("13") == {"12", "7", "9", "1"}
    checks = Path(__file__).resolve().parents[3] / "checks"
    assert all((checks / entry.check).is_file() for entry in EXERCISES.values())
    assert "module 0" in learning.next()
    learning.start("16")
    assert "module 16" in learning.next()
    learning.path("all")
    for key in ("0", "1", "2"):
        learning.record_check(key, "pass")
        learning.done(key, "questions")
    assert "challenge R1" in learning.next()
    learning.path("post-training")
    assert "module 16" in learning.next()
    assert "post-training" in learning.path()
