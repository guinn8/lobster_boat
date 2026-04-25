from __future__ import annotations

import importlib
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import frontmatter
from dotenv import load_dotenv
from jsonschema import Draft202012Validator, ValidationError
from openai import OpenAI
from pydantic import BaseModel, ConfigDict, Field, ValidationError as PydanticValidationError


class ClawRuntimeError(RuntimeError):
    """Raised when the runtime rejects a claw, tool, memory, or model result."""


class ClawSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    role: str = Field(min_length=1)
    model: str = Field(min_length=1)
    tools: list[str] = Field(min_length=1)
    input_schema: dict[str, Any]
    memory_schema: dict[str, Any]
    output_schema: dict[str, Any]
    memory_limit_bytes: int = Field(gt=0)


@dataclass(frozen=True)
class LoadedClaw:
    spec: ClawSpec
    prompt: str


@dataclass(frozen=True)
class RunResult:
    result_path: Path
    trace_path: Path
    result: dict[str, Any]
    trace: dict[str, Any]


class ModelClient(Protocol):
    def generate(
        self,
        *,
        spec: ClawSpec,
        prompt: str,
        input_payload: dict[str, Any],
        memory: dict[str, Any],
    ) -> dict[str, Any]:
        """Generate and return a JSON-compatible object."""


class OpenAIModelClient:
    def generate(
        self,
        *,
        spec: ClawSpec,
        prompt: str,
        input_payload: dict[str, Any],
        memory: dict[str, Any],
    ) -> dict[str, Any]:
        load_dotenv()
        if not os.getenv("OPENAI_API_KEY"):
            raise ClawRuntimeError(
                "OPENAI_API_KEY is required for real model execution. "
                "Set it in the environment or in a .env file."
            )

        client = OpenAI()
        response = client.responses.create(
            model=spec.model,
            input=[
                {
                    "role": "system",
                    "content": (
                        f"You are running claw '{spec.id}'. Role: {spec.role}. "
                        "Follow the claw instructions and return only the requested structured output."
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "claw_instructions": prompt,
                            "input": input_payload,
                            "memory": memory,
                        },
                        sort_keys=True,
                    ),
                },
            ],
            text={
                "format": {
                    "type": "json_schema",
                    "name": _schema_name(spec.id),
                    "schema": spec.output_schema,
                    "strict": True,
                }
            },
        )
        try:
            return json.loads(response.output_text)
        except json.JSONDecodeError as exc:
            raise ClawRuntimeError("model returned non-JSON output") from exc


class ClawRuntime:
    def __init__(self, *, model_client: ModelClient):
        self._model_client = model_client

    def run(
        self,
        *,
        claw_path: Path,
        tool_path: Path,
        tool_module: str,
        memory_path: Path,
        out_dir: Path,
    ) -> RunResult:
        loaded = load_claw(claw_path)
        memory = load_memory(memory_path)
        validate_json("memory", memory, loaded.spec.memory_schema)
        enforce_memory_limit(memory, loaded.spec.memory_limit_bytes)

        tools = load_declared_tools(
            tool_path=tool_path,
            tool_module=tool_module,
            declared_tools=loaded.spec.tools,
        )
        actual_tool_calls: list[str] = []
        tool_results: dict[str, Any] = {}
        for name, tool in tools.items():
            actual_tool_calls.append(name)
            tool_results[name] = tool()

        input_payload = {"tool_results": tool_results}
        validate_json("input", input_payload, loaded.spec.input_schema)

        result = self._model_client.generate(
            spec=loaded.spec,
            prompt=loaded.prompt,
            input_payload=input_payload,
            memory=memory,
        )
        validate_json("output", result, loaded.spec.output_schema)

        next_memory = result.get("memory_update", memory)
        validate_json("memory_update", next_memory, loaded.spec.memory_schema)
        enforce_memory_limit(next_memory, loaded.spec.memory_limit_bytes)

        out_dir.mkdir(parents=True, exist_ok=True)
        result_path = out_dir / "result.json"
        trace_path = out_dir / "trace.json"
        write_json(result_path, result)
        write_json(memory_path, next_memory)

        trace = {
            "claw_id": loaded.spec.id,
            "claw_path": str(claw_path),
            "model": loaded.spec.model,
            "declared_tools": loaded.spec.tools,
            "actual_tool_calls": actual_tool_calls,
            "validation_result": "passed",
            "memory_bytes": memory_size_bytes(next_memory),
            "result_path": str(result_path),
        }
        write_json(trace_path, trace)

        return RunResult(
            result_path=result_path,
            trace_path=trace_path,
            result=result,
            trace=trace,
        )


def load_claw(claw_path: Path) -> LoadedClaw:
    try:
        post = frontmatter.load(claw_path)
    except FileNotFoundError as exc:
        raise ClawRuntimeError(f"claw file not found: {claw_path}") from exc

    try:
        spec = ClawSpec.model_validate(dict(post.metadata))
    except PydanticValidationError as exc:
        raise ClawRuntimeError(f"invalid claw frontmatter: {exc}") from exc

    prompt = post.content.strip()
    if not prompt:
        raise ClawRuntimeError("claw prompt body must not be empty")
    return LoadedClaw(spec=spec, prompt=prompt)


def load_memory(memory_path: Path) -> dict[str, Any]:
    try:
        raw = memory_path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ClawRuntimeError(f"memory file not found: {memory_path}") from exc
    try:
        memory = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ClawRuntimeError(f"memory file is not valid JSON: {memory_path}") from exc
    if not isinstance(memory, dict):
        raise ClawRuntimeError("memory must be a JSON object")
    return memory


def load_declared_tools(
    *,
    tool_path: Path,
    tool_module: str,
    declared_tools: list[str],
) -> dict[str, Any]:
    if not tool_path.exists():
        raise ClawRuntimeError(f"tool path does not exist: {tool_path}")

    importlib.invalidate_caches()
    root_module = tool_module.split(".", 1)[0]
    for module_name in list(sys.modules):
        if module_name == root_module or module_name.startswith(f"{root_module}."):
            del sys.modules[module_name]

    sys.path.insert(0, str(tool_path))
    try:
        module = importlib.import_module(tool_module)
    finally:
        try:
            sys.path.remove(str(tool_path))
        except ValueError:
            pass

    registry = getattr(module, "TOOL_REGISTRY", None)
    if not isinstance(registry, dict):
        raise ClawRuntimeError(f"{tool_module} must expose a TOOL_REGISTRY dict")

    bound_tools: dict[str, Any] = {}
    for name in declared_tools:
        tool = registry.get(name)
        if tool is None:
            raise ClawRuntimeError(f"declared tool is not available: {name}")
        if not callable(tool):
            raise ClawRuntimeError(f"declared tool is not callable: {name}")
        bound_tools[name] = tool
    return bound_tools


def validate_json(label: str, value: Any, schema: dict[str, Any]) -> None:
    try:
        Draft202012Validator(schema).validate(value)
    except ValidationError as exc:
        path = ".".join(str(part) for part in exc.absolute_path)
        location = f" at {path}" if path else ""
        raise ClawRuntimeError(f"{label} failed schema validation{location}: {exc.message}") from exc


def enforce_memory_limit(memory: dict[str, Any], limit: int) -> None:
    size = memory_size_bytes(memory)
    if size > limit:
        raise ClawRuntimeError(f"memory is {size} bytes, exceeding limit of {limit} bytes")


def memory_size_bytes(memory: dict[str, Any]) -> int:
    return len(json.dumps(memory, sort_keys=True, separators=(",", ":")).encode("utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _schema_name(claw_id: str) -> str:
    return "".join(char if char.isalnum() else "_" for char in claw_id)
