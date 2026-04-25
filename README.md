# lobster-boat

`lobster-boat` is a tiny runtime for Markdown-declared claws.

The claw declares its role, schemas, memory shape, and allowed tools in Markdown
frontmatter. The Python runtime parses and validates that contract, imports one
explicit external tool module, binds only declared tool names, validates model
output, and writes bounded memory.

Example real run from this repository after the Calgary claw submodule is added:

```bash
uv run python -m lobster_boat run \
  --claw ../claws/calgary_civic_pulse/claw.md \
  --tool-path ../claws/calgary_civic_pulse/src \
  --tool-module calgary_civic_pulse.tools \
  --memory ../claws/calgary_civic_pulse/memory.json \
  --out ../claws/calgary_civic_pulse/out
```

Real model execution requires `OPENAI_API_KEY` in the environment or in `.env`.
