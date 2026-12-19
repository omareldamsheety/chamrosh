"""Long-term memory kept in plain Markdown files.

    ~/.chamrosh/memory/MEMORY.md   an index: one line per topic
    ~/.chamrosh/memory/<topic>.md  one note per topic

There is no database and no hidden format: open the folder in any editor and
you are looking at everything Chamrosh remembers. The agent reads the index and
the topic files at the start of every session, and writes new notes through the
``remember`` tool.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

INDEX_NAME = "MEMORY.md"

INDEX_HEADER = """# Chamrosh memory

Notes Chamrosh has saved. Each line points at one topic file in this folder.
Edit or delete anything here - it is read fresh at the start of every session.

"""


def _slug(title: str) -> str:
    cleaned = re.sub(r"[^\w\s-]", "", title, flags=re.UNICODE).strip().lower()
    cleaned = re.sub(r"[\s_]+", "-", cleaned)
    cleaned = cleaned.strip("-")
    return cleaned[:60] or "note"


class Memory:
    def __init__(self, directory: Path):
        self.directory = Path(directory)

    def ensure(self) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        index = self.directory / INDEX_NAME
        if not index.exists():
            index.write_text(INDEX_HEADER, encoding="utf-8")

    @property
    def index_path(self) -> Path:
        return self.directory / INDEX_NAME

    def topics(self) -> list[Path]:
        if not self.directory.exists():
            return []
        return sorted(
            path
            for path in self.directory.glob("*.md")
            if path.name != INDEX_NAME and not path.name.startswith(".")
        )

    def read_index(self) -> str:
        if not self.index_path.exists():
            return ""
        return self.index_path.read_text(encoding="utf-8", errors="replace")

    def context(self, max_chars: int = 6000) -> str:
        """Everything the agent should know before it answers, within a budget."""
        if not self.directory.exists():
            return ""

        chunks: list[str] = []
        used = 0
        index = self.read_index().strip()
        if index:
            chunks.append(index)
            used += len(index)

        for path in self.topics():
            if used >= max_chars:
                break
            body = path.read_text(encoding="utf-8", errors="replace").strip()
            if not body:
                continue
            room = max_chars - used
            if len(body) > room:
                body = body[:room] + "\n[... truncated]"
            chunks.append(f"--- {path.name} ---\n{body}")
            used += len(body)

        return "\n\n".join(chunks)

    def remember(self, title: str, content: str) -> Path:
        """Save a note under its own topic file and list it in the index."""
        self.ensure()
        title = (title or "").strip() or "note"
        content = (content or "").strip()
        if not content:
            raise ValueError("nothing to remember: the note was empty")

        path = self.directory / f"{_slug(title)}.md"
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        if path.exists():
            existing = path.read_text(encoding="utf-8", errors="replace").rstrip()
            path.write_text(f"{existing}\n\n## {stamp}\n\n{content}\n", encoding="utf-8")
        else:
            path.write_text(f"# {title}\n\n## {stamp}\n\n{content}\n", encoding="utf-8")

        self._index_add(title, path.name)
        return path

    def _index_add(self, title: str, filename: str) -> None:
        self.ensure()
        index = self.read_index()
        if filename in index:
            return
        line = f"- [{title}]({filename})"
        index = index.rstrip("\n") + "\n" + line + "\n"
        self.index_path.write_text(index, encoding="utf-8")
