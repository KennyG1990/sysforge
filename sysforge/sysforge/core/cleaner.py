"""
Execution engine — cleans scan results with rollback support.

The cleaner never acts without a prior scan. It processes ScanResults,
skips locked files, and records everything through the backup system.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from sysforge.core.scanner import ScanResult, ScanReport, BaseModule, safe_delete_file
from sysforge.safety.backup import BackupManager


@dataclass
class CleanResult:
    """Result of a single clean operation."""

    scan_result: ScanResult
    success: bool
    error: str = ""


@dataclass
class CleanReport:
    """Aggregated results from a clean operation."""

    results: list[CleanResult] = field(default_factory=list)
    session_id: str = ""
    clean_duration_seconds: float = 0.0

    @property
    def total_cleaned(self) -> int:
        return sum(1 for r in self.results if r.success)

    @property
    def total_failed(self) -> int:
        return sum(1 for r in self.results if not r.success)

    @property
    def total_skipped(self) -> int:
        return sum(1 for r in self.results if r.scan_result.is_locked)

    @property
    def cleaned_size(self) -> int:
        return sum(r.scan_result.size_bytes for r in self.results if r.success)

    @property
    def skipped_size(self) -> int:
        return sum(
            r.scan_result.size_bytes for r in self.results if r.scan_result.is_locked
        )

    def by_category(self) -> dict[str, list[CleanResult]]:
        """Group results by category."""
        groups: dict[str, list[CleanResult]] = {}
        for r in self.results:
            groups.setdefault(r.scan_result.category, []).append(r)
        return groups


class Cleaner:
    """Cleans scan results with backup and rollback support."""

    def __init__(
        self, modules: list[BaseModule], backup_manager: BackupManager, config
    ):
        self._modules = {m.name: m for m in modules}
        self._backup_manager = backup_manager
        self._config = config

    def execute(
        self,
        scan_report: ScanReport,
        dry_run: bool = True,
        confirm_callback=None,
    ) -> CleanReport:
        """
        Execute cleaning based on scan results.

        Args:
            scan_report: Results from a prior scan.
            dry_run: If True, simulate without deleting.
            confirm_callback: Optional callable(ScanReport) -> bool for user confirmation.

        Returns:
            CleanReport with outcome of each item.
        """
        start_time = time.time()
        clean_report = CleanReport()

        # User confirmation gate
        if confirm_callback and not dry_run:
            if not confirm_callback(scan_report):
                return clean_report

        # Create backup session for actual cleans
        session = None
        if not dry_run:
            session = self._backup_manager.create_session()
            clean_report.session_id = session.session_id

        # Group by category and clean through each module
        by_category = scan_report.by_category()

        for category, items in by_category.items():
            # Find the matching module
            module = self._modules.get(category)

            if module:
                # Delegate to the module's clean method
                cleaned = module.clean(items, self._config, dry_run=dry_run)
                cleaned_paths = {str(r.path) for r in cleaned}

                for item in items:
                    success = str(item.path) in cleaned_paths
                    clean_report.results.append(
                        CleanResult(
                            scan_result=item,
                            success=success and not dry_run,
                            error=""
                            if success
                            else "skipped"
                            if item.is_locked
                            else "",
                        )
                    )
            else:
                # No module found — use generic file deletion
                for item in items:
                    if item.is_locked:
                        clean_report.results.append(
                            CleanResult(
                                scan_result=item,
                                success=False,
                                error="File is locked by another process",
                            )
                        )
                        continue

                    if dry_run:
                        clean_report.results.append(
                            CleanResult(
                                scan_result=item,
                                success=False,  # Not actually cleaned in dry run
                                error="dry_run",
                            )
                        )
                    else:
                        filepath = Path(item.path)
                        success = safe_delete_file(filepath)
                        clean_report.results.append(
                            CleanResult(
                                scan_result=item,
                                success=success,
                                error="" if success else f"Failed to delete {filepath}",
                            )
                        )

        # Save session manifest
        if session:
            session.save_manifest()

        clean_report.clean_duration_seconds = time.time() - start_time
        return clean_report
