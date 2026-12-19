# Chamrosh

A small agent that runs on your own machine, with your own model key.

Chamrosh is named after the bird of Persian myth that sits on the peak of the
Alborz and gathers the seeds that fall from the tree of life, then spreads them
over the earth. The project follows the same idea: a small thing that carries
what it learns and grows by what people add to it.

- **No dependencies.** Python 3.10+ and the standard library. Nothing to install
  but the package itself.
- **Your key, your bill.** You point it at OpenAI, Google Gemini, or any local
  server that speaks the OpenAI API. Chamrosh has no backend and sends nothing
  anywhere except the model endpoint you configure.
- **Plain files.** Memory is Markdown in `~/.chamrosh/memory/`. Open the folder
  and you are looking at everything it remembers.
- **Extensible by a single file.** Drop a `.py` file in `~/.chamrosh/plugins/`
  and it becomes a tool.

Arabic and English both work: Chamrosh answers in whichever language you write in.

## Install

```bash
git clone https://github.com/omareldamsheety/chamrosh.git
cd chamrosh
pip install -e .
```

Or run it without installing:

```bash
python -m chamrosh "hello"
```

## Configure

Pick one provider. Chamrosh uses whichever one is configured.

```bash
# OpenAI, or any OpenAI-compatible endpoint
export OPENAI_API_KEY=sk-...
export OPENAI_BASE_URL=https://api.openai.com/v1   # optional
export CHAMROSH_MODEL=gpt-4o-mini                  # optional, this is the default

# Google Gemini
export GEMINI_API_KEY=...
export CHAMROSH_MODEL=gemini-2.5-flash             # optional, this is the default
```

Model names change. If the default is retired, set `CHAMROSH_MODEL` to a model
your key can use. A local server needs no key:

```bash
export OPENAI_BASE_URL=http://localhost:11434/v1
export CHAMROSH_MODEL=llama3.1
```

| Variable | Meaning |
| --- | --- |
| `OPENAI_API_KEY` / `OPENAI_BASE_URL` | OpenAI-compatible provider |
| `GEMINI_API_KEY` | Google Gemini provider |
| `CHAMROSH_PROVIDER` | `openai` or `gemini`, when both are configured |
| `CHAMROSH_MODEL` | Model name |
| `CHAMROSH_MAX_STEPS` | Model turns per question (default 12) |
| `CHAMROSH_ALLOW_SHELL` | `1` enables `run_shell` |
| `CHAMROSH_HOME` | Where memory and plugins live (default `~/.chamrosh`) |

## Use

```bash
chamrosh "read pyproject.toml and tell me what this project needs to run"
chamrosh "what is in my downloads folder?"
chamrosh chat
```

`chamrosh chat` keeps one conversation going. Inside it:

```
/exit     leave
/reset    forget this conversation (memory files are untouched)
/memory   print what Chamrosh remembers
/tools    list the loaded tools
```

`chamrosh tools` lists the tools without starting a session. `-v` prints each
tool call and its result while a question runs.

## Tools

| Tool | What it does |
| --- | --- |
| `read_file` | Read a text file |
| `write_file` | Create or overwrite a text file |
| `list_dir` | List a directory |
| `http_get` | Fetch a URL as text |
| `remember` | Save a note to long-term memory |
| `run_shell` | Run a shell command — **disabled unless you start with `--allow-shell`** |

`write_file` and `read_file` refuse paths outside the directory you started
Chamrosh in and its own `~/.chamrosh` folder. `CHAMROSH_ALLOW_ANY_PATH=1` lifts
that.

## Memory

```
~/.chamrosh/memory/
├── MEMORY.md          index: one line per topic
└── <topic>.md         the notes themselves
```

Chamrosh reads the index and the notes at the start of every session and writes
to them through the `remember` tool. They are ordinary Markdown: edit or delete
anything, and the next session sees the change. Nothing is uploaded.

## Plugins

Copy [`examples/plugins/word_count.py`](examples/plugins/word_count.py) into
`~/.chamrosh/plugins/`. A plugin is a dict and a function:

```python
TOOL = {
    "name": "word_count",
    "description": "Count the words in a piece of text.",
    "parameters": {
        "type": "object",
        "properties": {"text": {"type": "string"}},
        "required": ["text"],
    },
}

def run(text):
    return f"{len(text.split())} words"
```

The tool is picked up on the next start. A plugin that fails to import is
reported once and skipped; it cannot stop Chamrosh from running, and it cannot
replace a built-in tool.

## How the loop works

```
your message -> model -> tool calls -> tool results -> model -> ... -> answer
```

`chamrosh/agent.py` holds the loop. It stops on the first answer with no tool
calls, after `max_steps` model turns, or when the same tool call repeats three
times. Tool failures come back to the model as text (`ERROR: ...`), so a wrong
path is something the agent can correct rather than a crash.

## Development

```bash
pip install -e ".[dev]"
pytest
```

The tests use a scripted fake model and a fake HTTP layer, so they run offline
and need no key. They cover the loop (successful tool call, tool error, step
limit, repeated-call guard), every built-in tool, plugin loading, environment
handling, and the request/response shapes of both provider APIs.

## Status

Version 0.1.0: one loop, six tools, memory, plugins, two providers, a CLI.
Deliberately small, so it stays readable. What is not here yet: streaming,
sub-agents, scheduled runs, a web UI.

## License

MIT. See [LICENSE](LICENSE).

اقرأ النسخة العربية: [README.ar.md](README.ar.md)
