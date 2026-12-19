"""Provider wire formats, checked against the documented request/response shapes.

These tests never touch the network: the HTTP layer is replaced with a fake.
They prove Chamrosh builds and reads the two APIs correctly; they do not prove
your key and model work, which only a real call can do.
"""

from __future__ import annotations

import email.message
import io
import json
import urllib.error

import pytest

from chamrosh.config import Config
from chamrosh.llm import GeminiProvider, LLMError, OpenAICompatProvider


def config(provider="openai", model="test-model", api_key="k", base_url="https://api.test/v1"):
    return Config(provider=provider, model=model, api_key=api_key, base_url=base_url)


class FakeResponse(io.BytesIO):
    status = 200
    headers = email.message.Message()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def capture(monkeypatch, payload, sink):
    def fake_urlopen(request, timeout=None):
        sink.append(
            {
                "url": request.full_url,
                "body": json.loads(request.data.decode()),
                "headers": dict(request.header_items()),
            }
        )
        return FakeResponse(json.dumps(payload).encode())

    monkeypatch.setattr("chamrosh.llm.urllib.request.urlopen", fake_urlopen)


TOOLS = [
    {
        "name": "read_file",
        "description": "Read a file.",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}}},
    }
]


def test_openai_request_shape(monkeypatch):
    sent = []
    capture(monkeypatch, {"choices": [{"message": {"content": "hi"}}]}, sent)
    provider = OpenAICompatProvider(config())

    reply = provider.chat([{"role": "user", "content": "hello"}], TOOLS)

    assert reply.text == "hi" and reply.tool_calls == []
    assert sent[0]["url"] == "https://api.test/v1/chat/completions"
    assert sent[0]["body"]["model"] == "test-model"
    assert sent[0]["body"]["tools"][0]["function"]["name"] == "read_file"
    assert sent[0]["headers"]["Authorization"] == "Bearer k"


def test_openai_tool_call_is_parsed(monkeypatch):
    sent = []
    capture(
        monkeypatch,
        {
            "choices": [
                {
                    "message": {
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call_9",
                                "type": "function",
                                "function": {"name": "read_file", "arguments": '{"path": "a.txt"}'},
                            }
                        ],
                    }
                }
            ]
        },
        sent,
    )
    provider = OpenAICompatProvider(config())

    reply = provider.chat([{"role": "user", "content": "read a.txt"}], TOOLS)

    assert reply.text == ""
    assert len(reply.tool_calls) == 1
    call = reply.tool_calls[0]
    assert (call.id, call.name, call.arguments) == ("call_9", "read_file", '{"path": "a.txt"}')


def test_openai_error_is_readable(monkeypatch):
    def boom(request, timeout=None):
        raise urllib.error.HTTPError("https://api.test/v1/chat/completions", 401, "Unauthorized", None,
                                     io.BytesIO(b'{"error": "bad key"}'))

    monkeypatch.setattr("chamrosh.llm.urllib.request.urlopen", boom)
    provider = OpenAICompatProvider(config())

    with pytest.raises(LLMError) as info:
        provider.chat([{"role": "user", "content": "hi"}], [])
    assert "HTTP 401" in str(info.value) and "API key" in str(info.value)


def test_network_failure_is_readable(monkeypatch):
    def boom(request, timeout=None):
        raise urllib.error.URLError("name resolution failed")

    monkeypatch.setattr("chamrosh.llm.urllib.request.urlopen", boom)
    provider = OpenAICompatProvider(config())

    with pytest.raises(LLMError) as info:
        provider.chat([{"role": "user", "content": "hi"}], [])
    assert "could not reach" in str(info.value)


def test_gemini_request_and_reply(monkeypatch):
    sent = []
    capture(
        monkeypatch,
        {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"text": "Looking."},
                            {"functionCall": {"name": "read_file", "args": {"path": "b.txt"}}},
                        ]
                    }
                }
            ]
        },
        sent,
    )
    provider = GeminiProvider(config(provider="gemini", base_url="https://gemini.test/v1beta"))

    reply = provider.chat(
        [{"role": "system", "content": "be brief"}, {"role": "user", "content": "read b.txt"}], TOOLS
    )

    assert reply.text == "Looking."
    assert reply.tool_calls[0].name == "read_file"
    assert json.loads(reply.tool_calls[0].arguments) == {"path": "b.txt"}

    body = sent[0]["body"]
    assert sent[0]["url"].endswith("/models/test-model:generateContent")
    assert body["systemInstruction"]["parts"][0]["text"] == "be brief"
    assert body["tools"][0]["functionDeclarations"][0]["name"] == "read_file"


def test_gemini_converts_tool_history(monkeypatch):
    sent = []
    capture(monkeypatch, {"candidates": [{"content": {"parts": [{"text": "done"}]}}]}, sent)
    provider = GeminiProvider(config(provider="gemini", base_url="https://gemini.test/v1beta"))

    provider.chat(
        [
            {"role": "user", "content": "read a.txt"},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {"id": "c1", "type": "function",
                     "function": {"name": "read_file", "arguments": '{"path": "a.txt"}'}}
                ],
            },
            {"role": "tool", "tool_call_id": "c1", "name": "read_file", "content": "file body"},
        ],
        TOOLS,
    )

    contents = sent[0]["body"]["contents"]
    assert contents[1]["role"] == "model"
    assert contents[1]["parts"][0]["functionCall"]["args"] == {"path": "a.txt"}
    assert contents[2]["parts"][0]["functionResponse"]["response"]["result"] == "file body"


def test_gemini_empty_candidates_is_an_error(monkeypatch):
    sent = []
    capture(monkeypatch, {"promptFeedback": {"blockReason": "SAFETY"}}, sent)
    provider = GeminiProvider(config(provider="gemini", base_url="https://gemini.test/v1beta"))

    with pytest.raises(LLMError) as info:
        provider.chat([{"role": "user", "content": "hi"}], [])
    assert "SAFETY" in str(info.value)
