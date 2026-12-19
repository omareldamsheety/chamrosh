"""The built-in tools, called directly through the registry."""

from __future__ import annotations

import email.message
import io
import urllib.error

import pytest

from chamrosh.memory import Memory
from chamrosh.tools import build_default_tools


@pytest.fixture()
def registry(tmp_path):
    memory = Memory(tmp_path / "memory")
    memory.ensure()
    return build_default_tools(memory, allow_shell=False, cwd=tmp_path)


def test_write_then_read_file(tmp_path, registry):
    target = tmp_path / "hello.txt"
    ok, out = registry.call("write_file", {"path": str(target), "content": "salam"})
    assert ok and "wrote 5 bytes" in out

    ok, out = registry.call("read_file", {"path": str(target)})
    assert ok and out == "salam"


def test_write_creates_parent_directories(tmp_path, registry):
    target = tmp_path / "deep" / "nested" / "file.txt"
    ok, _ = registry.call("write_file", {"path": str(target), "content": "x"})
    assert ok and target.exists()


def test_list_dir_marks_directories(tmp_path, registry):
    (tmp_path / "folder").mkdir()
    (tmp_path / "file.txt").write_text("x")
    ok, out = registry.call("list_dir", {"path": str(tmp_path)})
    assert ok
    assert "folder/" in out and "file.txt" in out


def test_read_missing_file_is_a_tool_error(tmp_path, registry):
    ok, out = registry.call("read_file", {"path": str(tmp_path / "nope.txt")})
    assert not ok and out.startswith("ERROR:") and "no such file" in out


def test_writing_outside_the_working_area_is_refused(registry, monkeypatch):
    monkeypatch.delenv("CHAMROSH_ALLOW_ANY_PATH", raising=False)
    ok, out = registry.call("write_file", {"path": "/etc/chamrosh-should-not-exist", "content": "x"})
    assert not ok and "outside the working area" in out


def test_allow_any_path_lifts_the_guard(tmp_path, monkeypatch):
    monkeypatch.setenv("CHAMROSH_ALLOW_ANY_PATH", "1")
    memory = Memory(tmp_path / "memory")
    memory.ensure()
    registry = build_default_tools(memory, allow_shell=False, cwd=tmp_path)
    other = tmp_path.parent / "outside.txt"
    ok, _ = registry.call("write_file", {"path": str(other), "content": "x"})
    assert ok
    other.unlink()


def test_run_shell_is_disabled_by_default(registry):
    ok, out = registry.call("run_shell", {"command": "echo hi"})
    assert not ok and "disabled" in out


def test_run_shell_runs_when_enabled(tmp_path):
    memory = Memory(tmp_path / "memory")
    memory.ensure()
    registry = build_default_tools(memory, allow_shell=True, cwd=tmp_path)
    ok, out = registry.call("run_shell", {"command": "echo hello-from-shell"})
    assert ok and "exit code: 0" in out and "hello-from-shell" in out


def test_http_get_rejects_other_schemes(registry):
    ok, out = registry.call("http_get", {"url": "file:///etc/passwd"})
    assert not ok and "only http" in out


def test_http_get_reads_a_page(registry, monkeypatch):
    class FakeResponse(io.BytesIO):
        status = 200
        headers = email.message.Message()

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(
        "chamrosh.tools.urllib.request.urlopen",
        lambda request, timeout=20: FakeResponse(b"<html>hi</html>"),
    )
    ok, out = registry.call("http_get", {"url": "https://example.com"})
    assert ok and "HTTP 200" in out and "<html>hi</html>" in out


def test_http_get_reports_http_errors(registry, monkeypatch):
    def boom(request, timeout=20):
        raise urllib.error.HTTPError("https://example.com", 404, "Not Found", None, None)

    monkeypatch.setattr("chamrosh.tools.urllib.request.urlopen", boom)
    ok, out = registry.call("http_get", {"url": "https://example.com/missing"})
    assert not ok and "HTTP 404" in out


def test_remember_writes_a_topic_file_and_the_index(tmp_path, registry):
    ok, out = registry.call("remember", {"title": "Coffee", "content": "Omar drinks it dark."})
    assert ok and "saved to memory" in out
    memory_dir = tmp_path / "memory"
    assert "Omar drinks it dark." in (memory_dir / "coffee.md").read_text()
    assert "coffee.md" in (memory_dir / "MEMORY.md").read_text()

    # a second note on the same topic appends instead of overwriting
    registry.call("remember", {"title": "Coffee", "content": "No sugar."})
    body = (memory_dir / "coffee.md").read_text()
    assert "Omar drinks it dark." in body and "No sugar." in body


def test_missing_required_argument_is_reported(registry):
    ok, out = registry.call("read_file", {})
    assert not ok and out.startswith("ERROR:")
