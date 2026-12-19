"""The tools Chamrosh can call, and the registry that runs them.

A tool is a name, a description, a JSON Schema for its arguments, and a plain
Python function. Add your own in ~/.chamrosh/plugins/ (see plugins.py).

Every tool failure is turned into text the model can read ("ERROR: ...") rather
than an exception, so a wrong path or a bad argument becomes something the agent
can recover from instead of a crash.
"""

from __future__ import annotations

import json
import os
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .memory import Memory

MAX_FILE_BYTES = 200_000
MAX_HTTP_BYTES = 100_000
MAX_DIR_ENTRIES = 200


class ToolError(Exception):
    """An expected failure, reported to the model as tool output."""


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    func: Callable[..., str]

    def spec(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }


@dataclass
class ToolRegistry:
    tools: dict[str, Tool] = field(default_factory=dict)
    allowed_roots: list[Path] = field(default_factory=list)
    allow_any_path: bool = False

    def register(self, tool: Tool) -> None:
        self.tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self.tools.get(name)

    def names(self) -> list[str]:
        return sorted(self.tools)

    def specs(self) -> list[dict]:
        return [self.tools[name].spec() for name in self.names()]

    def call(self, name: str, arguments: str | dict | None) -> tuple[bool, str]:
        """Run one tool call. Returns (ok, output_text)."""
        tool = self.tools.get(name)
        if tool is None:
            available = ", ".join(self.names()) or "none"
            return False, f"ERROR: unknown tool {name!r}. Available tools: {available}"

        if isinstance(arguments, str):
            raw = arguments.strip() or "{}"
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError as exc:
                return False, f"ERROR: arguments for {name} were not valid JSON ({exc})."
        else:
            parsed = arguments or {}

        if not isinstance(parsed, dict):
            return False, f"ERROR: arguments for {name} must be a JSON object."

        try:
            output = tool.func(**parsed)
        except ToolError as exc:
            return False, f"ERROR: {exc}"
        except TypeError as exc:
            expected = ", ".join((tool.parameters.get("properties") or {}).keys())
            return False, f"ERROR: wrong arguments for {name} ({exc}). Expected: {expected}"
        except Exception as exc:  # a tool bug must not kill the session
            return False, f"ERROR: {name} failed: {type(exc).__name__}: {exc}"

        text = output if isinstance(output, str) else json.dumps(output, ensure_ascii=False)
        return True, text


def _resolve(registry: ToolRegistry, raw_path: str, *, must_exist: bool = False) -> Path:
    path = Path(raw_path).expanduser()
    try:
        path = path.resolve()
    except OSError as exc:  # pragma: no cover - exotic paths
        raise ToolError(f"cannot resolve {raw_path!r}: {exc}") from exc

    if must_exist and not path.exists():
        raise ToolError(f"no such file or directory: {path}")

    if registry.allow_any_path:
        return path

    roots = [root.resolve() for root in registry.allowed_roots]
    if roots and not any(path == root or root in path.parents for root in roots):
        allowed = ", ".join(str(root) for root in roots)
        raise ToolError(
            f"refusing to touch {path}: it is outside the working area ({allowed}). "
            "Set CHAMROSH_ALLOW_ANY_PATH=1 to lift this."
        )
    return path


def build_default_tools(memory: Memory, *, allow_shell: bool, cwd: Path) -> ToolRegistry:
    registry = ToolRegistry()
    registry.allowed_roots = [Path(cwd), memory.directory.parent]
    registry.allow_any_path = os.environ.get("CHAMROSH_ALLOW_ANY_PATH", "").lower() in (
        "1",
        "true",
        "yes",
    )

    def read_file(path: str, max_bytes: int = MAX_FILE_BYTES) -> str:
        target = _resolve(registry, path, must_exist=True)
        if target.is_dir():
            raise ToolError(f"{target} is a directory; use list_dir")
        data = target.read_bytes()
        if b"\x00" in data[:4096]:
            return f"{target} looks like a binary file ({len(data)} bytes); not showing it."
        text = data.decode("utf-8", errors="replace")
        limit = max(1, min(int(max_bytes), MAX_FILE_BYTES))
        if len(text) > limit:
            return text[:limit] + f"\n[... truncated at {limit} characters of {len(text)}]"
        return text

    def write_file(path: str, content: str) -> str:
        target = _resolve(registry, path)
        if target.is_dir():
            raise ToolError(f"{target} is a directory")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"wrote {len(content.encode('utf-8'))} bytes to {target}"

    def list_dir(path: str = ".") -> str:
        target = _resolve(registry, path, must_exist=True)
        if not target.is_dir():
            raise ToolError(f"{target} is not a directory")
        entries = sorted(target.iterdir(), key=lambda item: (item.is_file(), item.name.lower()))
        lines = []
        for entry in entries[:MAX_DIR_ENTRIES]:
            if entry.is_dir():
                lines.append(f"{entry.name}/")
            else:
                try:
                    size = entry.stat().st_size
                except OSError:  # pragma: no cover
                    size = 0
                lines.append(f"{entry.name}  ({size} bytes)")
        if len(entries) > MAX_DIR_ENTRIES:
            lines.append(f"[... {len(entries) - MAX_DIR_ENTRIES} more entries]")
        return "\n".join(lines) if lines else f"{target} is empty"

    def http_get(url: str, max_bytes: int = MAX_HTTP_BYTES) -> str:
        if not url.startswith(("http://", "https://")):
            raise ToolError("only http:// and https:// URLs are supported")
        request = urllib.request.Request(url, headers={"User-Agent": "chamrosh/0.1"})
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                raw = response.read(max(1, min(int(max_bytes), MAX_HTTP_BYTES)))
                charset = response.headers.get_content_charset() or "utf-8"
                body = raw.decode(charset, errors="replace")
                return f"HTTP {response.status} {url}\n\n{body}"
        except urllib.error.HTTPError as exc:
            raise ToolError(f"HTTP {exc.code} for {url}") from exc
        except urllib.error.URLError as exc:
            raise ToolError(f"could not reach {url}: {exc.reason}") from exc
        except TimeoutError as exc:
            raise ToolError(f"{url} timed out") from exc

    def remember(title: str, content: str) -> str:
        try:
            path = memory.remember(title, content)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        return f"saved to memory: {path}"

    def run_shell(command: str, timeout: int = 60) -> str:
        if not allow_shell:
            raise ToolError(
                "run_shell is disabled. Start chamrosh with --allow-shell "
                "(or CHAMROSH_ALLOW_SHELL=1) to enable it."
            )
        try:
            completed = subprocess.run(
                command,
                shell=True,
                cwd=str(cwd),
                capture_output=True,
                text=True,
                timeout=max(1, min(int(timeout), 600)),
            )
        except subprocess.TimeoutExpired as exc:
            raise ToolError(f"command timed out after {timeout}s: {command}") from exc
        parts = [f"exit code: {completed.returncode}"]
        if completed.stdout:
            parts.append(completed.stdout[-8000:].rstrip())
        if completed.stderr:
            parts.append("stderr:\n" + completed.stderr[-4000:].rstrip())
        return "\n".join(parts)

    registry.register(
        Tool(
            name="read_file",
            description="Read a text file and return its contents.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path to read."},
                    "max_bytes": {
                        "type": "integer",
                        "description": "Maximum characters to return (default 200000).",
                    },
                },
                "required": ["path"],
            },
            func=read_file,
        )
    )
    registry.register(
        Tool(
            name="write_file",
            description="Create or overwrite a text file with the given content.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path to write."},
                    "content": {"type": "string", "description": "Full text to write."},
                },
                "required": ["path", "content"],
            },
            func=write_file,
        )
    )
    registry.register(
        Tool(
            name="list_dir",
            description="List the files and folders in a directory.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Directory to list. Defaults to the current directory.",
                    }
                },
            },
            func=list_dir,
        )
    )
    registry.register(
        Tool(
            name="http_get",
            description="Fetch a URL and return the page body as text.",
            parameters={
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "http:// or https:// URL."},
                    "max_bytes": {
                        "type": "integer",
                        "description": "Maximum bytes to read (default 100000).",
                    },
                },
                "required": ["url"],
            },
            func=http_get,
        )
    )
    registry.register(
        Tool(
            name="remember",
            description=(
                "Save a note to long-term memory. Use it for facts about the user, "
                "decisions, and anything worth knowing in a later session."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "title": {
                        "type": "string",
                        "description": "Short topic name; notes with the same title share a file.",
                    },
                    "content": {"type": "string", "description": "What to remember."},
                },
                "required": ["title", "content"],
            },
            func=remember,
        )
    )
    registry.register(
        Tool(
            name="run_shell",
            description=(
                "Run a shell command in the working directory and return its output. "
                "Disabled unless chamrosh was started with --allow-shell."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Command line to run."},
                    "timeout": {
                        "type": "integer",
                        "description": "Seconds before the command is killed (default 60).",
                    },
                },
                "required": ["command"],
            },
            func=run_shell,
        )
    )

    return registry
