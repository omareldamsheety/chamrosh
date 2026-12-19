"""Plugin discovery.

Every ``*.py`` file in ~/.chamrosh/plugins/ can add one tool. The file defines:

    TOOL = {
        "name": "word_count",
        "description": "Count words in a piece of text.",
        "parameters": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
    }

    def run(text):
        return str(len(text.split()))

That is the whole contract: a dict and a function. A broken plugin is reported
once at startup and skipped; it never stops Chamrosh from running.
"""

from __future__ import annotations

import importlib.util
import traceback
from dataclasses import dataclass
from pathlib import Path

from .tools import Tool, ToolRegistry


@dataclass
class PluginResult:
    path: Path
    name: str | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


def load_plugins(directory: Path, registry: ToolRegistry) -> list[PluginResult]:
    """Load every plugin in ``directory`` into ``registry``."""
    results: list[PluginResult] = []
    directory = Path(directory)
    if not directory.is_dir():
        return results

    for path in sorted(directory.glob("*.py")):
        if path.name.startswith("_"):
            continue
        results.append(_load_one(path, registry))
    return results


def _load_one(path: Path, registry: ToolRegistry) -> PluginResult:
    module_name = f"chamrosh_plugin_{path.stem}"
    try:
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            return PluginResult(path=path, error="could not be imported")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except Exception:
        return PluginResult(path=path, error="failed to import:\n" + traceback.format_exc(limit=2))

    tool_spec = getattr(module, "TOOL", None)
    if not isinstance(tool_spec, dict):
        return PluginResult(path=path, error="no TOOL dict at module level")

    name = str(tool_spec.get("name") or path.stem).strip()
    description = str(tool_spec.get("description") or "").strip()
    parameters = tool_spec.get("parameters") or {"type": "object", "properties": {}}

    if not name:
        return PluginResult(path=path, error="TOOL has no name")
    if not isinstance(parameters, dict):
        return PluginResult(path=path, error="TOOL['parameters'] must be a JSON Schema object")
    if registry.get(name) is not None:
        return PluginResult(path=path, name=name, error=f"tool {name!r} is already registered")

    func = getattr(module, "run", None)
    if not callable(func):
        return PluginResult(path=path, name=name, error="no run(...) function")

    registry.register(
        Tool(name=name, description=description, parameters=parameters, func=func)
    )
    return PluginResult(path=path, name=name)
