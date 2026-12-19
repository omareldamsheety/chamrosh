"""The agent loop, driven by a scripted fake model. No network, no API key."""

from __future__ import annotations

import json

from chamrosh.agent import Agent
from chamrosh.llm import Reply, ToolCall
from chamrosh.memory import Memory
from chamrosh.tools import build_default_tools


class FakeProvider:
    """Returns the replies it was given, in order, and records what it was sent."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.seen = []

    def chat(self, messages, tools):
        self.seen.append({"messages": [dict(m) for m in messages], "tools": list(tools)})
        if not self.replies:
            raise AssertionError("the agent asked the model more times than expected")
        return self.replies.pop(0)


def make_agent(tmp_path, replies, max_steps=6):
    memory = Memory(tmp_path / "memory")
    memory.ensure()
    registry = build_default_tools(memory, allow_shell=False, cwd=tmp_path)
    provider = FakeProvider(replies)
    agent = Agent(provider, registry, memory, max_steps=max_steps, cwd=tmp_path)
    return agent, provider, memory, registry


def test_successful_tool_call_then_answer(tmp_path):
    replies = [
        Reply(tool_calls=[ToolCall("c1", "write_file", json.dumps(
            {"path": str(tmp_path / "note.txt"), "content": "hello"}
        ))]),
        Reply(text="Saved it."),
    ]
    agent, provider, _memory, _registry = make_agent(tmp_path, replies)

    answer = agent.run("save a note")

    assert answer == "Saved it."
    assert (tmp_path / "note.txt").read_text() == "hello"
    # the model saw the tool result before answering
    tool_messages = [m for m in provider.seen[1]["messages"] if m["role"] == "tool"]
    assert tool_messages and "wrote 5 bytes" in tool_messages[0]["content"]
    # and the tools were offered with their schemas
    assert any(tool["name"] == "write_file" for tool in provider.seen[0]["tools"])


def test_tool_error_goes_back_to_the_model(tmp_path):
    replies = [
        Reply(tool_calls=[ToolCall("c1", "read_file", json.dumps({"path": str(tmp_path / "missing.txt")}))]),
        Reply(text="That file does not exist."),
    ]
    agent, provider, _memory, _registry = make_agent(tmp_path, replies)

    answer = agent.run("read missing.txt")

    assert answer == "That file does not exist."
    tool_messages = [m for m in provider.seen[1]["messages"] if m["role"] == "tool"]
    assert tool_messages and tool_messages[0]["content"].startswith("ERROR:")
    assert "no such file" in tool_messages[0]["content"]


def test_unknown_tool_is_reported_not_raised(tmp_path):
    replies = [
        Reply(tool_calls=[ToolCall("c1", "make_coffee", "{}")]),
        Reply(text="I do not have that tool."),
    ]
    agent, provider, _memory, _registry = make_agent(tmp_path, replies)

    answer = agent.run("make coffee")

    assert answer == "I do not have that tool."
    tool_messages = [m for m in provider.seen[1]["messages"] if m["role"] == "tool"]
    assert "unknown tool" in tool_messages[0]["content"]


def test_bad_json_arguments_are_reported_not_raised(tmp_path):
    replies = [
        Reply(tool_calls=[ToolCall("c1", "read_file", "{not json")]),
        Reply(text="My call was malformed, sorry."),
    ]
    agent, _provider, _memory, _registry = make_agent(tmp_path, replies)

    assert agent.run("read something") == "My call was malformed, sorry."


def test_step_limit_stops_the_loop(tmp_path):
    # a genuinely different call each time, so the repeat guard is not what stops it
    files = []
    for i in range(5):
        target = tmp_path / f"file{i}.txt"
        target.write_text("x")
        files.append(target)
    replies = [
        Reply(tool_calls=[ToolCall(f"c{i}", "read_file", json.dumps({"path": str(files[i])}))])
        for i in range(5)
    ]
    agent, provider, _memory, _registry = make_agent(tmp_path, replies, max_steps=3)

    answer = agent.run("read all five files")

    assert "Stopped after 3 steps" in answer
    assert len(provider.seen) == 3


def test_repeated_identical_call_is_stopped(tmp_path):
    same = Reply(tool_calls=[ToolCall("c1", "list_dir", json.dumps({"path": str(tmp_path)}))])
    agent, provider, _memory, _registry = make_agent(tmp_path, [same, same, same, same], max_steps=10)

    answer = agent.run("loop")

    assert "same tool call was repeated" in answer
    assert len(provider.seen) == 3  # stopped on the third identical call, not the tenth


def test_memory_is_read_at_the_start_of_a_session(tmp_path):
    memory = Memory(tmp_path / "memory")
    memory.ensure()
    memory.remember("Editor", "The user writes in Arabic and prefers short answers.")
    registry = build_default_tools(memory, allow_shell=False, cwd=tmp_path)
    provider = FakeProvider([Reply(text="ok")])
    agent = Agent(provider, registry, memory, cwd=tmp_path)

    agent.run("hello")

    system = provider.seen[0]["messages"][0]
    assert system["role"] == "system"
    assert "prefers short answers" in system["content"]


def test_remember_tool_writes_to_memory(tmp_path):
    replies = [
        Reply(tool_calls=[ToolCall("c1", "remember", json.dumps(
            {"title": "Project", "content": "Chamrosh v0.1 is being written."}
        ))]),
        Reply(text="Noted."),
    ]
    agent, _provider, memory, _registry = make_agent(tmp_path, replies)

    assert agent.run("remember this") == "Noted."
    assert "Chamrosh v0.1" in (memory.directory / "project.md").read_text()
    assert "project.md" in (memory.directory / "MEMORY.md").read_text()


def test_history_is_kept_between_turns_and_can_be_reset(tmp_path):
    agent, provider, _memory, _registry = make_agent(
        tmp_path, [Reply(text="first answer"), Reply(text="second answer")]
    )

    agent.run("one")
    agent.run("two")

    second_request = provider.seen[1]["messages"]
    contents = [m.get("content") for m in second_request]
    assert "one" in contents and "first answer" in contents

    agent.reset()
    assert agent.history == []
