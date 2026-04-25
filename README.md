# lobster_boat

`lobster_boat` is a tiny Python framework for Markdown-declared claws.

The claw declares its role, schemas, memory shape, and allowed tools in Markdown
frontmatter. The Python runtime parses and validates that contract, imports one
explicit external tool module, binds only declared tool names, validates model
output, and writes bounded memory.

## Setup

```bash
git clone git@github.com:guinn8/lobster_boat.git
cd lobster_boat
uv run pytest
```

## Run a claw

Create a separate claw project with:

- `claw.md`
- `memory.json`
- a Python tool module that exposes `TOOL_REGISTRY`

Then run the framework against it:

```bash
uv run python -m lobster_boat run \
  --claw /path/to/claw.md \
  --tool-path /path/to/claw/src \
  --tool-module your_claw.tools \
  --memory /path/to/memory.json \
  --out /path/to/out
```

Real model execution requires `OPENAI_API_KEY` in the environment or in `.env`.

## Contract

`claw.md` frontmatter must declare:

- `id`
- `role`
- `model`
- `tools`
- `input_schema`
- `memory_schema`
- `output_schema`
- `memory_limit_bytes`

The framework writes `result.json` and `trace.json` to the output directory.
