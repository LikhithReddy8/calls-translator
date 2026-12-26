"""M244: verify evals/axe_audit.json records call_states with 0 violations."""
from __future__ import annotations

import json
from pathlib import Path

AUDIT_PATH = Path(__file__).resolve().parent.parent / "evals" / "axe_audit.json"


def test_axe_audit_records_call_states_zero_violations() -> None:
    data = json.loads(AUDIT_PATH.read_text(encoding="utf-8"))
    assert data["total_violations"] == 0
    call_states = data.get("call_states")
    assert isinstance(call_states, dict)
    for vp in ("390x844 /call/axe-room?role=callee", "1280x800 /call/axe-room?role=callee"):
        assert vp in call_states
        entry = call_states[vp]
        assert entry["violations"] == []
        assert entry["passes"] > 0
