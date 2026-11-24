"""Abstract base class for AutoSilix EDA report and log parsers (M1.4)."""

from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from pathlib import Path

from autosilix.metrics.models import MetricValue

PINNED_ORFS_COMMIT: str = "64939f3717ad7c694199ba04cb98924b98022868"


class BaseReportParser(ABC):
    """Abstract base class for all EDA report and log parsers."""

    PARSER_NAME: str = "base"
    PARSER_VERSION: str = "1.0.0"
    PINNED_COMMIT: str = PINNED_ORFS_COMMIT

    @abstractmethod
    def can_parse(self, file_path: Path) -> bool:
        """Return True if this parser handles the given file type or naming pattern."""
        ...

    @abstractmethod
    def parse(
        self,
        file_path: Path,
        stage: str = "synthesis",
        relative_to: Path | None = None,
    ) -> list[MetricValue]:
        """Extract structured MetricValue objects from the target report file."""
        ...

    @staticmethod
    def compute_sha256(file_path: Path) -> str:
        """Compute SHA-256 digest of source report file for cryptographic provenance."""
        if not file_path.is_file():
            raise FileNotFoundError(f"Source file not found for SHA-256 computation: {file_path}")
        hasher = hashlib.sha256()
        with open(file_path, "rb") as f:
            while chunk := f.read(65536):
                hasher.update(chunk)
        return hasher.hexdigest()

    @staticmethod
    def resolve_source_path(file_path: Path, relative_to: Path | None = None) -> str:
        """Resolve a report path to a clean relative or normalized string."""
        if relative_to is not None:
            try:
                return file_path.resolve().relative_to(relative_to.resolve()).as_posix()
            except ValueError:
                pass
        return file_path.as_posix()
