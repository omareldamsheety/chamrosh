"""The agent loop: message -> model -> tool calls -> results -> model -> answer."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from .llm import Provider, Reply
from .memory import Memory
from .tools import ToolRegistry

SYSTEM_PROMPT = """You are Chamrosh, a small agent running on the user's own computer.

How to work:
- Reply in the language the user writes in. Arabic in, Arabic out; English in,
  English out. Do not announce which language you are using.
- Use your tools when they actually help: read a file before editing it, check a
  directory before claiming a file is missing.
- Prefer doing the work over describing how to do it, but never invent file
  contents, paths or results. If a tool fails, say what failed.
- Keep answers short unless the task needs detail. Say plainly when you do not
  know something.
- Ask before anything destructive or hard to undo: overwriting files, deleting,
  running commands with side effects.
- Save durable facts about the user (preferences, ongoing projects, decisions)
  with the remember tool, so a later session starts informed.
"""

MAX_REPEATED_CALLS = 3


class Agent:
    def __init__(
        self,
        provider: Provider,
        registry: ToolRegistry,
        memory: Memory,
        *,
        max_steps: int = 12,
        cwd: Path | None = None,
        on_tool_call: Callable[[str, str], None] | None = None,
        on_tool_result: Callable[[str, bool, str], None] | None = None,
    ):
        self.provider = provider
        self.registry = registry
        self.memory = memory
        self.max_steps = max_steps
        self.cwd = Path(cwd or Path.cwd())
        self.on_tool_call = on_tool_call
        self.on_tool_result = on_tool_result
        self.history: list[dict] = []

    # -- conversation state -------------------------------------------------

    def reset(self) -> None:
        self.history = []

    def system_message(self) -> str:
        parts = [
            SYSTEM_PROMPT,
            f"Working directory: {self.cwd}",
            f"Tools you can call: {', '.join(self.registry.names()) or 'none'}",
        ]
        remembered = self.memory.context()
        if remembered:
            parts.append(
                "Notes from earlier sessions (your memory files; the user can read "
                "and edit them):\n\n" + remembered
            )
        return "\n\n".join(parts)

    # -- the loop -----------------------------------------------------------

    def run(self, user_text: str) -> str:
        self.history.append({"role": "user", "content": user_text})
        messages = [{"role": "system", "content": self.system_message()}] + self.history
        tool_specs = self.registry.specs()

        repeats: dict[str, int] = {}
        last_text = ""

        for _step in range(1, self.max_steps + 1):
            reply: Reply = self.provider.chat(messages, tool_specs)
            if reply.text:
                last_text = reply.text

            if not reply.tool_calls:
                self._append({"role": "assistant", "content": reply.text}, messages)
                return reply.text

            assistant = {
                "role": "assistant",
                "content": reply.text or None,
                "tool_calls": [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {"name": call.name, "arguments": call.arguments or "{}"},
                    }
                    for call in reply.tool_calls
                ],
            }
            self._append(assistant, messages)

            for call in reply.tool_calls:
                signature = f"{call.name}:{call.arguments}"
                repeats[signature] = repeats.get(signature, 0) + 1
                if repeats[signature] >= MAX_REPEATED_CALLS:
                    return self._finish(
                        "Stopped: the same tool call was repeated "
                        f"{MAX_REPEATED_CALLS} times ({call.name}). Say what is blocking "
                        "you instead of trying it again.",
                        messages,
                    )

                if self.on_tool_call:
                    self.on_tool_call(call.name, call.arguments)
                ok, output = self.registry.call(call.name, call.arguments)
                if self.on_tool_result:
                    self.on_tool_result(call.name, ok, output)

                self._append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "name": call.name,
                        "content": output,
                    },
                    messages,
                )

        note = f"Stopped after {self.max_steps} steps without a final answer."
        if last_text:
            note = f"{last_text}\n\n({note})"
        return self._finish(note, messages)

    # -- helpers ------------------------------------------------------------

    def _append(self, message: dict, messages: list[dict]) -> None:
        messages.append(message)
        self.history.append(message)

    def _finish(self, text: str, messages: list[dict]) -> str:
        self._append({"role": "assistant", "content": text}, messages)
        return text
