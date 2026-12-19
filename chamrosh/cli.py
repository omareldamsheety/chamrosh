"""Command line interface.

    chamrosh "summarise notes.md"     one question, one answer
    chamrosh chat                     interactive session
    chamrosh tools                    list the tools that are loaded
    chamrosh version                  print the version
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import __version__
from .agent import Agent
from .config import Config, ConfigError, default_home, from_env
from .llm import LLMError, build_provider
from .memory import Memory
from .plugins import load_plugins
from .tools import ToolRegistry, build_default_tools

BANNER = "Chamrosh {version} - a small agent that runs on your machine."


class Style:
    """ANSI colour only when writing to a terminal."""

    def __init__(self, stream=None):
        self.enabled = (stream or sys.stdout).isatty()

    def dim(self, text: str) -> str:
        return f"\033[2m{text}\033[0m" if self.enabled else text

    def bold(self, text: str) -> str:
        return f"\033[1m{text}\033[0m" if self.enabled else text

    def red(self, text: str) -> str:
        return f"\033[31m{text}\033[0m" if self.enabled else text


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chamrosh",
        description="A small agent that runs on your machine, with your own model key.",
        add_help=True,
    )
    parser.add_argument("prompt", nargs="*", help='Your question, or "chat" / "tools" / "version".')
    parser.add_argument("--provider", help="openai or gemini (default: detected from the environment)")
    parser.add_argument("--model", help="Model name (default: CHAMROSH_MODEL)")
    parser.add_argument("--max-steps", type=int, help="Maximum model turns per question (default 12)")
    parser.add_argument("--allow-shell", action="store_true", help="Enable the run_shell tool")
    parser.add_argument("--memory-dir", help="Where memory files live (default ~/.chamrosh/memory)")
    parser.add_argument("--plugins-dir", help="Where plugin files live (default ~/.chamrosh/plugins)")
    parser.add_argument("-v", "--verbose", action="store_true", help="Show tool calls in one-shot mode")
    parser.add_argument("--version", action="store_true", help="Print the version and exit")
    return parser


def _setup(args) -> tuple[Config, Memory, ToolRegistry, Agent]:
    config = from_env(provider=args.provider, model=args.model, max_steps=args.max_steps,
                      allow_shell=args.allow_shell)
    memory = Memory(Path(args.memory_dir) if args.memory_dir else config.memory_dir)
    memory.ensure()
    plugins_dir = Path(args.plugins_dir) if args.plugins_dir else config.plugins_dir
    registry = build_default_tools(memory, allow_shell=config.allow_shell, cwd=Path.cwd())
    _load_plugins(plugins_dir, registry)

    provider = build_provider(config)
    agent = Agent(provider, registry, memory, max_steps=config.max_steps)
    return config, memory, registry, agent


def _load_plugins(plugins_dir: Path, registry: ToolRegistry) -> None:
    for result in load_plugins(plugins_dir, registry):
        if result.ok:
            print(f"chamrosh: loaded plugin {result.name} ({result.path.name})", file=sys.stderr)
        else:
            print(f"chamrosh: skipped plugin {result.path.name}: {result.error}", file=sys.stderr)


def _tool_logger(style: Style, verbose: bool):
    if not verbose:
        return None, None

    def on_call(name: str, arguments: str) -> None:
        shown = arguments if len(arguments) <= 120 else arguments[:120] + "..."
        print(style.dim(f"  -> {name} {shown}"), file=sys.stderr)

    def on_result(name: str, ok: bool, output: str) -> None:
        first = (output or "").splitlines()[0] if output else ""
        marker = "ok" if ok else "error"
        print(style.dim(f"  <- {name} [{marker}] {first[:160]}"), file=sys.stderr)

    return on_call, on_result


def _chat(config: Config, memory: Memory, registry: ToolRegistry, agent: Agent) -> int:
    style = Style()
    print(BANNER.format(version=__version__))
    print(style.dim(f"provider {config.provider} / model {config.model}"))
    print(style.dim(f"memory {memory.directory}"))
    print(style.dim('type /exit to leave, /reset to forget the conversation, /help for more'))
    print()

    agent.on_tool_call, agent.on_tool_result = _tool_logger(style, True)

    while True:
        try:
            line = input(style.bold("you> ")).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not line:
            continue

        if line.startswith("/"):
            command = line.lower()
            if command in ("/exit", "/quit"):
                return 0
            if command == "/reset":
                agent.reset()
                print(style.dim("conversation cleared; memory files are untouched"))
                continue
            if command == "/memory":
                text = memory.context()
                print(text or style.dim("memory is empty"))
                continue
            if command == "/tools":
                for spec in registry.specs():
                    print(f"{spec['name']}: {spec['description']}")
                continue
            if command == "/help":
                print("/exit  /reset  /memory  /tools")
                continue
            print(style.dim(f"unknown command {line}; try /help"))
            continue

        try:
            answer = agent.run(line)
        except LLMError as exc:
            print(style.red(f"chamrosh: {exc}"), file=sys.stderr)
            continue
        if answer:
            print(answer)
        print()


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    style = Style(sys.stderr)

    if argv and argv[0] in ("version", "--version", "-V"):
        print(__version__)
        return 0

    if argv and argv[0] in ("help", "--help", "-h"):
        build_parser().print_help()
        return 0

    if argv and argv[0] == "tools":
        home = Path(os.environ.get("CHAMROSH_HOME") or default_home()).expanduser()
        memory = Memory(home / "memory")
        registry = build_default_tools(memory, allow_shell=False, cwd=Path.cwd())
        _load_plugins(home / "plugins", registry)
        for spec in registry.specs():
            print(f"{spec['name']}\n    {spec['description']}")
        return 0

    args = build_parser().parse_args(argv)

    try:
        config, memory, registry, agent = _setup(args)
    except ConfigError as exc:
        print(style.red(f"chamrosh: {exc}"), file=sys.stderr)
        return 2

    if args.prompt and args.prompt[0] == "chat":
        return _chat(config, memory, registry, agent)

    if not args.prompt:
        build_parser().print_help()
        return 2

    question = " ".join(args.prompt)
    on_call, on_result = _tool_logger(style, args.verbose)
    agent.on_tool_call = on_call
    agent.on_tool_result = on_result
    try:
        answer = agent.run(question)
    except LLMError as exc:
        print(style.red(f"chamrosh: {exc}"), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print()
        return 130

    if answer:
        print(answer)
    return 0
