"""Model providers, written against the standard library only.

Two providers ship with Chamrosh:

  * ``openai``  - any endpoint that speaks the OpenAI chat-completions API
                  (OpenAI itself, OpenRouter, Groq, Together, Ollama, LM Studio,
                  vLLM, llama.cpp's server, ...)
  * ``gemini``  - Google's Generative Language API

Both are wrapped in one neutral shape, so the agent loop never cares which one
is in use:

    messages  - a list of OpenAI-style dicts (system / user / assistant / tool)
    Reply     - {text, tool_calls}

Tool calls are always carried as ``ToolCall(id, name, arguments)`` where
``arguments`` is the raw JSON string the model produced. Parsing that string is
the agent's job, so a malformed call becomes a tool error the model can see and
fix instead of an exception that kills the run.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from .config import Config


class LLMError(Exception):
    """A model request failed in a way the user can understand."""


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str = "{}"


@dataclass
class Reply:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)


class Provider:
    """Interface every provider implements."""

    name = "provider"

    def __init__(self, config: Config, *, timeout: float = 120.0):
        self.config = config
        self.timeout = timeout

    def chat(self, messages: list[dict], tools: list[dict]) -> Reply:  # pragma: no cover
        raise NotImplementedError


def _post_json(url: str, payload: dict, headers: dict, timeout: float) -> dict:
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=body, method="POST")
    request.add_header("Content-Type", "application/json")
    request.add_header("Accept", "application/json")
    request.add_header("User-Agent", "chamrosh/0.1")
    for key, value in headers.items():
        request.add_header(key, value)

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:800]
        except Exception:  # pragma: no cover - body already consumed
            pass
        hint = ""
        if exc.code in (401, 403):
            hint = " (check the API key and that this model is enabled for it)"
        elif exc.code == 404:
            hint = " (check the base URL and the model name)"
        elif exc.code == 429:
            hint = " (rate limit or quota reached)"
        raise LLMError(f"model endpoint returned HTTP {exc.code}{hint}: {detail}".strip()) from exc
    except urllib.error.URLError as exc:
        raise LLMError(
            f"could not reach {url}: {exc.reason}. Check your network connection and the base URL."
        ) from exc
    except TimeoutError as exc:
        raise LLMError(f"{url} timed out after {timeout:.0f}s.") from exc

    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except json.JSONDecodeError as exc:
        raise LLMError(f"model endpoint returned something that is not JSON: {raw[:300]!r}") from exc


class OpenAICompatProvider(Provider):
    """Any /chat/completions endpoint."""

    name = "openai"

    def chat(self, messages: list[dict], tools: list[dict]) -> Reply:
        payload: dict = {
            "model": self.config.model,
            "messages": messages,
        }
        if tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool["name"],
                        "description": tool.get("description", ""),
                        "parameters": tool.get("parameters") or {"type": "object", "properties": {}},
                    },
                }
                for tool in tools
            ]
            payload["tool_choice"] = "auto"

        headers = {}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"

        data = _post_json(
            f"{self.config.base_url}/chat/completions", payload, headers, self.timeout
        )

        choices = data.get("choices") or []
        if not choices:
            error = data.get("error") or data
            raise LLMError(f"the endpoint returned no choices: {str(error)[:400]}")
        message = choices[0].get("message") or {}

        text = message.get("content") or ""
        if isinstance(text, list):  # some gateways return content as parts
            text = "".join(
                part.get("text", "") for part in text if isinstance(part, dict)
            )

        calls: list[ToolCall] = []
        for index, call in enumerate(message.get("tool_calls") or []):
            function = call.get("function") or {}
            calls.append(
                ToolCall(
                    id=call.get("id") or f"call_{index}",
                    name=function.get("name", ""),
                    arguments=function.get("arguments") or "{}",
                )
            )

        return Reply(text=text.strip(), tool_calls=calls)


class GeminiProvider(Provider):
    """Google Generative Language API (v1beta)."""

    name = "gemini"

    def chat(self, messages: list[dict], tools: list[dict]) -> Reply:
        system_parts: list[str] = []
        contents: list[dict] = []

        for message in messages:
            role = message.get("role")
            if role == "system":
                system_parts.append(message.get("content") or "")
            elif role == "user":
                contents.append({"role": "user", "parts": [{"text": message.get("content") or ""}]})
            elif role == "assistant":
                parts: list[dict] = []
                if message.get("content"):
                    parts.append({"text": message["content"]})
                for call in message.get("tool_calls") or []:
                    function = call.get("function") or {}
                    parts.append(
                        {
                            "functionCall": {
                                "name": function.get("name", ""),
                                "args": _loads_or_empty(function.get("arguments")),
                            }
                        }
                    )
                if parts:
                    contents.append({"role": "model", "parts": parts})
            elif role == "tool":
                contents.append(
                    {
                        "role": "user",
                        "parts": [
                            {
                                "functionResponse": {
                                    "name": message.get("name") or "tool",
                                    "response": {"result": message.get("content") or ""},
                                }
                            }
                        ],
                    }
                )

        payload: dict = {"contents": contents}
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
        if tools:
            payload["tools"] = [
                {
                    "functionDeclarations": [
                        {
                            "name": tool["name"],
                            "description": tool.get("description", ""),
                            "parameters": tool.get("parameters")
                            or {"type": "object", "properties": {}},
                        }
                        for tool in tools
                    ]
                }
            ]

        url = f"{self.config.base_url}/models/{self.config.model}:generateContent"
        data = _post_json(url, payload, {"x-goog-api-key": self.config.api_key}, self.timeout)

        candidates = data.get("candidates") or []
        if not candidates:
            feedback = data.get("promptFeedback") or data.get("error") or data
            raise LLMError(f"Gemini returned no candidates: {str(feedback)[:400]}")

        parts = ((candidates[0].get("content") or {}).get("parts")) or []
        texts: list[str] = []
        calls: list[ToolCall] = []
        for part in parts:
            if "text" in part:
                texts.append(part["text"])
            function_call = part.get("functionCall")
            if function_call:
                calls.append(
                    ToolCall(
                        id=f"call_{len(calls)}",
                        name=function_call.get("name", ""),
                        arguments=json.dumps(function_call.get("args") or {}),
                    )
                )

        return Reply(text="".join(texts).strip(), tool_calls=calls)


def _loads_or_empty(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return {}
    return value if isinstance(value, dict) else {}


def build_provider(config: Config, *, timeout: float = 120.0) -> Provider:
    if config.provider == "openai":
        return OpenAICompatProvider(config, timeout=timeout)
    if config.provider == "gemini":
        return GeminiProvider(config, timeout=timeout)
    raise LLMError(f"unknown provider {config.provider!r}")
