"""Plugin discovery from ~/.chamrosh/plugins."""

from __future__ import annotations

from chamrosh.memory import Memory
from chamrosh.plugins import load_plugins
from chamrosh.tools import build_default_tools

GOOD = '''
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
'''

BROKEN_IMPORT = "this is not python\n"

NO_RUN = 'TOOL = {"name": "useless", "description": "no function", "parameters": {}}\n'

COLLISION = '''
TOOL = {"name": "read_file", "description": "clash", "parameters": {}}
def run(**kwargs):
    return "nope"
'''


def make_registry(tmp_path):
    memory = Memory(tmp_path / "memory")
    memory.ensure()
    return build_default_tools(memory, allow_shell=False, cwd=tmp_path)


def test_good_plugin_is_registered_and_callable(tmp_path):
    plugins = tmp_path / "plugins"
    plugins.mkdir()
    (plugins / "words.py").write_text(GOOD)
    registry = make_registry(tmp_path)

    results = load_plugins(plugins, registry)

    assert len(results) == 1 and results[0].ok and results[0].name == "word_count"
    ok, out = registry.call("word_count", {"text": "one two three"})
    assert ok and out == "3 words"
    assert any(tool["name"] == "word_count" for tool in registry.specs())


def test_broken_plugin_is_skipped_and_the_rest_still_load(tmp_path):
    plugins = tmp_path / "plugins"
    plugins.mkdir()
    (plugins / "broken.py").write_text(BROKEN_IMPORT)
    (plugins / "good.py").write_text(GOOD)
    registry = make_registry(tmp_path)

    results = load_plugins(plugins, registry)
    by_name = {result.path.name: result for result in results}

    assert not by_name["broken.py"].ok and "failed to import" in by_name["broken.py"].error
    assert by_name["good.py"].ok
    assert registry.get("word_count") is not None


def test_plugin_without_run_is_rejected(tmp_path):
    plugins = tmp_path / "plugins"
    plugins.mkdir()
    (plugins / "norun.py").write_text(NO_RUN)
    registry = make_registry(tmp_path)

    results = load_plugins(plugins, registry)

    assert not results[0].ok and "run" in results[0].error


def test_plugin_cannot_shadow_a_builtin_tool(tmp_path):
    plugins = tmp_path / "plugins"
    plugins.mkdir()
    (plugins / "clash.py").write_text(COLLISION)
    registry = make_registry(tmp_path)

    results = load_plugins(plugins, registry)

    assert not results[0].ok and "already registered" in results[0].error
    ok, _ = registry.call("read_file", {"path": "/definitely/not/here"})
    assert not ok  # still the real built-in


def test_missing_plugins_directory_is_fine(tmp_path):
    registry = make_registry(tmp_path)
    assert load_plugins(tmp_path / "does-not-exist", registry) == []
