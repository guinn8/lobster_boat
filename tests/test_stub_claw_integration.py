from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from lobster_claw.runtime import ClawRuntime


class FakeModelClient:
    def generate(self, **kwargs: Any) -> dict[str, Any]:
        input_payload = kwargs["input_payload"]
        facts = input_payload["tool_results"]["calgary.fetch_stub_civic_items"]
        return {
            "title": "Calgary civic pulse",
            "subtitle": "Stub civic facts",
            "bullets": [fact["headline"] for fact in facts[:3]],
            "stats": [{"label": "Facts", "value": str(len(facts))}],
            "mood": "steady",
            "memory_update": {"recent_titles": ["Calgary civic pulse"]},
        }


def test_framework_runs_real_stub_claw_repo(tmp_path: Path) -> None:
    claw_repo = find_stub_claw_repo()
    memory_path = tmp_path / "memory.json"
    memory_path.write_text(
        (claw_repo / "memory.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    runtime = ClawRuntime(model_client=FakeModelClient())
    run_result = runtime.run(
        claw_path=claw_repo / "claw.md",
        tool_path=claw_repo / "src",
        tool_module="calgary_civic_pulse.tools",
        memory_path=memory_path,
        out_dir=tmp_path / "out",
    )

    assert run_result.result["title"] == "Calgary civic pulse"
    assert run_result.trace["actual_tool_calls"] == ["calgary.fetch_stub_civic_items"]
    assert json.loads(memory_path.read_text(encoding="utf-8")) == {
        "recent_titles": ["Calgary civic pulse"]
    }


def find_stub_claw_repo() -> Path:
    test_file = Path(__file__).resolve()
    candidates = [
        test_file.parents[2] / "calgary_civic_pulse_claw",
        test_file.parents[2] / "claws" / "calgary_civic_pulse",
    ]
    for candidate in candidates:
        if (candidate / "claw.md").exists():
            return candidate
    raise AssertionError("could not find Calgary stub claw repo")
