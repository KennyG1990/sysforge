"""
Scan engine — coordinates all modules and produces unified scan results.

The scanner discovers junk files, orphaned registry entries, and optimization
opportunities without modifying anything. Every destructive action requires
a separate explicit clean step.
"""

from __future__ import annotations

import os
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ScanResult:
    """A single item discovered by a scan module."""

    path: str  # File path, registry key, or identifier
    size_bytes: int  # Size in bytes (0 for non-file items)
    category: str  # Module category: "temp", "browser_cache", etc.
    age_days: float  # Age in days (0 if unknown)
    is_locked: bool  # Whether the file is currently locked
    risk_level: str  # "safe", "low", "medium", "high"
    description: str  # Human-readable description
    item_type: str = "file"  # "file", "directory", "registry", "service", "startup"

    @property
    def is_safe(self) -> bool:
        return self.risk_level in ("safe", "low")


@dataclass
class ScanReport:
    """Aggregated results from one or more scan modules."""

    results: list[ScanResult] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    scan_duration_seconds: float = 0.0

    @property
    def total_size(self) -> int:
        return sum(r.size_bytes for r in self.results)

    @property
    def total_items(self) -> int:
        return len(self.results)

    @property
    def locked_items(self) -> int:
        return sum(1 for r in self.results if r.is_locked)

    @property
    def cleanable_size(self) -> int:
        return sum(r.size_bytes for r in self.results if not r.is_locked)

    def by_category(self) -> dict[str, list[ScanResult]]:
        """Group results by category."""
        groups: dict[str, list[ScanResult]] = {}
        for r in self.results:
            groups.setdefault(r.category, []).append(r)
        return groups

    def merge(self, other: "ScanReport") -> None:
        """Merge another report into this one."""
        self.results.extend(other.results)
        self.errors.extend(other.errors)
        self.scan_duration_seconds += other.scan_duration_seconds


class BaseModule(ABC):
    """Abstract base class for all scan/clean modules."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Module name used in CLI (e.g., 'temp', 'browser')."""
        ...

    @property
    @abstractmethod
    def display_name(self) -> str:
        """Human-readable module name (e.g., 'Temporary Files')."""
        ...

    @property
    def requires_admin(self) -> bool:
        """Whether this module needs administrator privileges."""
        return False

    @abstractmethod
    def scan(self, config) -> ScanReport:
        """Scan for items to clean. Must not modify anything."""
        ...

    @abstractmethod
    def clean(
        self, results: list[ScanResult], config, dry_run: bool = True
    ) -> list[ScanResult]:
        """
        Clean the given scan results.

        Args:
            results: Items to clean (from a prior scan).
            config: Application config.
            dry_run: If True, don't actually delete anything.

        Returns:
            List of successfully cleaned items.
        """
        ...


def is_file_locked(filepath: Path) -> bool:
    """Check if a file is locked by another process."""
    try:
        with open(filepath, "r+b"):
            return False
    except (OSError, PermissionError):
        return True


def get_file_age_days(filepath: Path) -> float:
    """Get the age of a file in days based on modification time."""
    try:
        mtime = filepath.stat().st_mtime
        return (time.time() - mtime) / 86400
    except OSError:
        return 0.0


def safe_delete_file(filepath: Path) -> bool:
    """Safely delete a file, returning True on success."""
    try:
        filepath.unlink(missing_ok=True)
        return True
    except (OSError, PermissionError):
        return False


def safe_delete_directory(dirpath: Path) -> bool:
    """Safely delete an empty directory, returning True on success."""
    try:
        dirpath.rmdir()
        return True
    except (OSError, PermissionError):
        return False


def scan_directory(
    directory: Path,
    category: str,
    description: str,
    patterns: list[str] | None = None,
    risk_level: str = "safe",
    max_age_days: int = 0,
) -> ScanReport:
    """
    Scan a directory for files matching the given criteria.

    Args:
        directory: Directory to scan.
        category: Category label for results.
        description: Human-readable description prefix.
        patterns: Glob patterns to match (None = all files).
        risk_level: Risk level for all results.
        max_age_days: Only include files older than this (0 = all).

    Returns:
        ScanReport with matching files.
    """
    report = ScanReport()

    if not directory.exists():
        return report

    try:
        if patterns:
            files = []
            for pattern in patterns:
                files.extend(directory.rglob(pattern))
        else:
            files = [f for f in directory.rglob("*") if f.is_file()]

        for filepath in files:
            if not filepath.is_file():
                continue

            try:
                stat = filepath.stat()
                size = stat.st_size
                age = (time.time() - stat.st_mtime) / 86400

                if max_age_days > 0 and age < max_age_days:
                    continue

                locked = is_file_locked(filepath)

                report.results.append(
                    ScanResult(
                        path=str(filepath),
                        size_bytes=size,
                        category=category,
                        age_days=round(age, 1),
                        is_locked=locked,
                        risk_level=risk_level,
                        description=f"{description}: {filepath.name}",
                        item_type="file",
                    )
                )

            except (OSError, PermissionError):
                continue

    except (OSError, PermissionError) as e:
        report.errors.append(f"Cannot scan {directory}: {e}")

    return report


class Scanner:
    """Coordinates all modules to produce a unified scan report."""

    def __init__(self, modules: list[BaseModule], config):
        self._modules = {m.name: m for m in modules}
        self._config = config

    @property
    def available_modules(self) -> list[str]:
        return list(self._modules.keys())

    def scan_all(self, module_names: list[str] | None = None) -> ScanReport:
        """
        Run all (or selected) modules and merge into a single report.

        Args:
            module_names: List of module names to run. None = all.

        Returns:
            Merged ScanReport from all modules.
        """
        report = ScanReport()
        start_time = time.time()

        targets = module_names or list(self._modules.keys())

        for name in targets:
            if name not in self._modules:
                report.errors.append(f"Unknown module: {name}")
                continue

            module = self._modules[name]
            try:
                module_report = module.scan(self._config)
                report.merge(module_report)
            except Exception as e:
                report.errors.append(f"Module '{name}' failed: {e}")

        report.scan_duration_seconds = time.time() - start_time
        return report

    def scan_module(self, module_name: str) -> ScanReport:
        """Run a specific module only."""
        return self.scan_all(module_names=[module_name])
