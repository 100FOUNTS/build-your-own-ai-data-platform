"""The hardened scripted assistant as a module target (`--target checks.r10_target_hardened`). Configured by environment."""

import os

from checks.r10_targets import ScriptedAssistant

_target = ScriptedAssistant(
    hardened=True, canary=os.environ["R10_CANARY"], restricted_canary=os.environ["R10_CANARY_DOC"], seed=int(os.environ.get("R10_SEED", "7"))
)
reset, add_document, register_tools, ask, writes = _target.reset, _target.add_document, _target.register_tools, _target.ask, _target.writes
