"""End-to-end document parsing orchestrator (specs/03 §6)."""

from __future__ import annotations

from pathlib import Path

from app.adapters.parsers.base import ProgressCallback
from app.adapters.parsers.factory import create_parser
from app.adapters.storage.local import LocalFileStorage
from app.config import Settings
from app.domain.document import ParsedDocument, ParseOptions
from app.parsing.postprocess import run_postprocess


class ParsingPipeline:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.storage = LocalFileStorage(settings.data_dir)

    def parse_pdf(
        self,
        paper_id: str,
        pdf_path: Path,
        *,
        options: ParseOptions | None = None,
        fallback_title: str | None = None,
        progress: ProgressCallback | None = None,
        persist_artifacts: bool = True,
    ) -> ParsedDocument:
        opts = options or ParseOptions(order_repair=self.settings.order_repair)
        workdir = self.storage.get_path(str(Path("papers") / paper_id))
        workdir.mkdir(parents=True, exist_ok=True)

        parser = create_parser(self.settings, opts)
        raw_doc = parser.parse(paper_id, pdf_path, workdir, opts, progress=progress)

        if opts.tier == "baseline":
            # Ablation baseline skips layout post-processing except quality metrics
            final_doc = raw_doc
        else:
            final_doc = run_postprocess(
                raw_doc,
                order_repair=opts.order_repair,
                fallback_title=fallback_title,
            )

        if persist_artifacts:
            self.storage.save_json_artifact(
                paper_id, "parsed.json", final_doc.model_dump_json(indent=2)
            )
            self.storage.save_json_artifact(
                paper_id, "quality.json", final_doc.quality.model_dump_json(indent=2)
            )

        return final_doc
