from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from lobster_boat.runtime import ClawRuntime, ClawRuntimeError, load_claw


class FakeModelClient:
    def __init__(self, result: dict[str, Any]):
        self.result = result

    def generate(self, **_: Any) -> dict[str, Any]:
        return self.result


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def valid_claw_text(*, memory_limit: int = 2048, declared_tool: str = "calgary.fetch_stub_civic_items") -> str:
    return f"""---
id: calgary_civic_pulse
role: daily civic slide editor
model: gpt-5.4-mini
tools:
  - {declared_tool}
memory_limit_bytes: {memory_limit}
input_schema:
  type: object
  required: [tool_results]
  additionalProperties: false
  properties:
    tool_results:
      type: object
      required: ["calgary.fetch_stub_civic_items"]
      additionalProperties: false
      properties:
        calgary.fetch_stub_civic_items:
          type: array
memory_schema:
  type: object
  required: [recent_titles]
  additionalProperties: false
  properties:
    recent_titles:
      type: array
      items:
        type: string
      maxItems: 5
output_schema:
  type: object
  required: [title, subtitle, bullets, stats, mood, memory_update]
  additionalProperties: false
  properties:
    title:
      type: string
    subtitle:
      type: string
    bullets:
      type: array
      maxItems: 3
      items:
        type: string
    stats:
      type: array
      maxItems: 3
      items:
        type: object
        required: [label, value]
        additionalProperties: false
        properties:
          label:
            type: string
          value:
            type: string
    mood:
      type: string
    memory_update:
      type: object
      required: [recent_titles]
      additionalProperties: false
      properties:
        recent_titles:
          type: array
          items:
            type: string
          maxItems: 5
---
Summarize the supplied civic facts into one slide.
"""


def valid_model_result() -> dict[str, Any]:
    return {
        "title": "Calgary civic pulse",
        "subtitle": "Stub facts for today",
        "bullets": ["Traffic is quiet", "One service notice is active"],
        "stats": [{"label": "Facts", "value": "2"}],
        "mood": "steady",
        "memory_update": {"recent_titles": ["Calgary civic pulse"]},
    }


def make_tool_module(tmp_path: Path) -> Path:
    return write(
        tmp_path / "tools_src" / "calgary_civic_pulse" / "tools.py",
        """
def fetch_stub_civic_items():
    return [{"source": "stub", "headline": "No traffic incidents"}]

def undeclared_tool():
    return [{"source": "stub", "headline": "Should not be called"}]

TOOL_REGISTRY = {
    "calgary.fetch_stub_civic_items": fetch_stub_civic_items,
    "calgary.undeclared_tool": undeclared_tool,
}
""",
    ).parents[1]


def make_runtime_files(tmp_path: Path, claw_text: str | None = None) -> tuple[Path, Path, Path, Path]:
    claw_path = write(tmp_path / "claw.md", claw_text or valid_claw_text())
    memory_path = write(tmp_path / "memory.json", json.dumps({"recent_titles": []}))
    tool_path = make_tool_module(tmp_path)
    out_dir = tmp_path / "out"
    return claw_path, memory_path, tool_path, out_dir


def test_load_claw_rejects_missing_required_frontmatter(tmp_path: Path) -> None:
    claw = write(
        tmp_path / "bad.md",
        """---
id: missing_contract
---
Body.
""",
    )

    with pytest.raises(ClawRuntimeError, match="invalid claw frontmatter"):
        load_claw(claw)


def test_runtime_rejects_undeclared_unavailable_tool(tmp_path: Path) -> None:
    claw_path, memory_path, tool_path, out_dir = make_runtime_files(
        tmp_path,
        valid_claw_text(declared_tool="calgary.not_registered"),
    )
    runtime = ClawRuntime(model_client=FakeModelClient(valid_model_result()))

    with pytest.raises(ClawRuntimeError, match="declared tool is not available"):
        runtime.run(
            claw_path=claw_path,
            tool_path=tool_path,
            tool_module="calgary_civic_pulse.tools",
            memory_path=memory_path,
            out_dir=out_dir,
        )


def test_runtime_rejects_memory_over_limit(tmp_path: Path) -> None:
    claw_path, memory_path, tool_path, out_dir = make_runtime_files(
        tmp_path,
        valid_claw_text(memory_limit=10),
    )
    runtime = ClawRuntime(model_client=FakeModelClient(valid_model_result()))

    with pytest.raises(ClawRuntimeError, match="exceeding limit"):
        runtime.run(
            claw_path=claw_path,
            tool_path=tool_path,
            tool_module="calgary_civic_pulse.tools",
            memory_path=memory_path,
            out_dir=out_dir,
        )


def test_runtime_rejects_malformed_model_output(tmp_path: Path) -> None:
    claw_path, memory_path, tool_path, out_dir = make_runtime_files(tmp_path)
    runtime = ClawRuntime(model_client=FakeModelClient({"title": "missing fields"}))

    with pytest.raises(ClawRuntimeError, match="output failed schema validation"):
        runtime.run(
            claw_path=claw_path,
            tool_path=tool_path,
            tool_module="calgary_civic_pulse.tools",
            memory_path=memory_path,
            out_dir=out_dir,
        )


def test_runtime_writes_result_trace_and_memory(tmp_path: Path) -> None:
    claw_path, memory_path, tool_path, out_dir = make_runtime_files(tmp_path)
    runtime = ClawRuntime(model_client=FakeModelClient(valid_model_result()))

    run_result = runtime.run(
        claw_path=claw_path,
        tool_path=tool_path,
        tool_module="calgary_civic_pulse.tools",
        memory_path=memory_path,
        out_dir=out_dir,
    )

    assert run_result.result_path.exists()
    assert run_result.trace_path.exists()
    assert run_result.trace["declared_tools"] == ["calgary.fetch_stub_civic_items"]
    assert run_result.trace["actual_tool_calls"] == ["calgary.fetch_stub_civic_items"]
    assert run_result.trace["validation_result"] == "passed"
    assert json.loads(memory_path.read_text(encoding="utf-8")) == {
        "recent_titles": ["Calgary civic pulse"]
    }
