"""DocumentParser Protocol for pluggable PDF parsing backends (specs/03 §2)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from app.domain.document import ParsedDocument, ParseOptions

ProgressCallback = Callable[[int, int], None]


class DocumentParser(Protocol):
    name: str
    version: str

    def parse(
        self,
        paper_id: str,
        pdf_path: Path,
        workdir: Path,
        options: ParseOptions,
        progress: ProgressCallback | None = None,
    ) -> ParsedDocument: ...
