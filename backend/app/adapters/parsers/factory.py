"""Factory for selecting a DocumentParser implementation from Settings / ParseOptions."""

from __future__ import annotations

from app.adapters.parsers.base import DocumentParser
from app.adapters.parsers.mineru_local import MinerUCloudParser, MinerULocalParser
from app.adapters.parsers.pymupdf_baseline import PyMuPDFParser
from app.config import Settings
from app.domain.document import ParseOptions


def create_parser(settings: Settings, options: ParseOptions) -> DocumentParser:
    if options.tier == "baseline" or settings.parser_default == "pymupdf_baseline":
        return PyMuPDFParser(baseline_mode=True)
    if options.tier in ("accurate", "high") and settings.mineru_cloud_token:
        return MinerUCloudParser(token=settings.mineru_cloud_token)
    if settings.parser_default == "mineru_cloud" and settings.mineru_cloud_token:
        return MinerUCloudParser(token=settings.mineru_cloud_token)
    return MinerULocalParser(
        backend=settings.mineru_backend,
        model_source=settings.mineru_model_source,
    )
