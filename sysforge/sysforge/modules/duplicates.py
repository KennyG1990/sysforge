"""
Duplicate File Finder — finds identical files using a 3-pass hash algorithm.

Pass 1: Group by file size
Pass 2: Compare first 4KB hash (fast reject)
Pass 3: Full SHA-256 for confirmed matches
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from pathlib import Path

from sysforge.core.scanner import BaseModule, ScanReport, ScanResult, safe_delete_file
from sysforge.utils.formatting import (
    console,
    print_info,
    print_success,
    format_bytes,
    create_progress,
)


PARTIAL_HASH_SIZE = 4096  # 4KB for quick comparison


def _hash_file_partial(filepath: Path) -> str | None:
    """Hash the first 4KB of a file for fast comparison."""
    try:
        with open(filepath, "rb") as f:
            data = f.read(PARTIAL_HASH_SIZE)
            return hashlib.sha256(data).hexdigest()
    except (OSError, PermissionError):
        return None


def _hash_file_full(filepath: Path) -> str | None:
    """Compute full SHA-256 hash of a file."""
    try:
        sha256 = hashlib.sha256()
        with open(filepath, "rb") as f:
            while True:
                chunk = f.read(65536)
                if not chunk:
                    break
                sha256.update(chunk)
        return sha256.hexdigest()
    except (OSError, PermissionError):
        return None


def _should_exclude(filepath: Path, exclude_patterns: list[str]) -> bool:
    """Check if a file path matches any exclusion pattern."""
    path_str = str(filepath).lower()
    for pattern in exclude_patterns:
        if pattern.lower() in path_str:
            return True
    return False


def find_duplicates(
    scan_paths: list[Path],
    min_size: int = 1024,
    exclude_patterns: list[str] | None = None,
) -> dict[str, list[Path]]:
    """
    Find duplicate files using a 3-pass algorithm.

    Returns:
        Dict mapping SHA-256 hash → list of duplicate file paths.
        Only groups with 2+ files are included.
    """
    excludes = exclude_patterns or []

    # Pass 1: Group files by size
    size_groups: dict[int, list[Path]] = defaultdict(list)

    for scan_path in scan_paths:
        if not scan_path.exists():
            continue

        for filepath in scan_path.rglob("*"):
            if not filepath.is_file():
                continue
            if _should_exclude(filepath, excludes):
                continue

            try:
                size = filepath.stat().st_size
                if size >= min_size:
                    size_groups[size].append(filepath)
            except (OSError, PermissionError):
                continue

    # Filter to groups with 2+ files
    candidates: dict[int, list[Path]] = {
        size: files for size, files in size_groups.items() if len(files) >= 2
    }

    # Pass 2: Partial hash comparison
    partial_groups: dict[str, list[Path]] = defaultdict(list)

    for size, files in candidates.items():
        for filepath in files:
            phash = _hash_file_partial(filepath)
            if phash:
                partial_groups[f"{size}_{phash}"].append(filepath)

    # Filter to groups with 2+ matching partial hashes
    partial_candidates = {
        key: files for key, files in partial_groups.items() if len(files) >= 2
    }

    # Pass 3: Full hash for confirmed matches
    full_groups: dict[str, list[Path]] = defaultdict(list)

    for key, files in partial_candidates.items():
        for filepath in files:
            fhash = _hash_file_full(filepath)
            if fhash:
                full_groups[fhash].append(filepath)

    # Return only true duplicates (2+ files with same full hash)
    return {
        hash_val: files for hash_val, files in full_groups.items() if len(files) >= 2
    }


class DuplicateFinder(BaseModule):
    """Finds and optionally removes duplicate files."""

    @property
    def name(self) -> str:
        return "duplicates"

    @property
    def display_name(self) -> str:
        return "Duplicate Finder"

    def scan(self, config) -> ScanReport:
        """Scan for duplicate files in configured directories."""
        report = ScanReport()

        scan_paths = config.get_duplicate_paths()
        scan_paths = [p for p in scan_paths if p.exists()]

        if not scan_paths:
            return report

        duplicates = find_duplicates(
            scan_paths,
            min_size=config.duplicates.min_file_size,
            exclude_patterns=config.duplicates.exclude_patterns,
        )

        for hash_val, files in duplicates.items():
            # First file is the "original", rest are duplicates
            for filepath in files[1:]:  # Skip the first (keep it)
                try:
                    stat = filepath.stat()
                    report.results.append(
                        ScanResult(
                            path=str(filepath),
                            size_bytes=stat.st_size,
                            category=self.name,
                            age_days=0,
                            is_locked=False,
                            risk_level="low",
                            description=f"Duplicate of: {files[0].name} "
                            f"({len(files)} copies, hash: {hash_val[:8]}...)",
                            item_type="file",
                        )
                    )
                except OSError:
                    continue

        return report

    def clean(
        self, results: list[ScanResult], config, dry_run: bool = True
    ) -> list[ScanResult]:
        """Delete duplicate files (keeping originals)."""
        cleaned = []
        for result in results:
            if result.is_locked:
                continue
            if dry_run:
                cleaned.append(result)
                continue
            if safe_delete_file(Path(result.path)):
                cleaned.append(result)
        return cleaned

    def find_and_report(self, path: str | None, config, keep: str = "ask") -> None:
        """CLI-facing: find duplicates and display results."""
        from rich.table import Table
        from rich import box

        if path:
            scan_paths = [Path(path)]
        else:
            scan_paths = config.get_duplicate_paths()

        scan_paths = [p for p in scan_paths if p.exists()]
        if not scan_paths:
            print_info("No valid directories to scan.")
            return

        print_info(f"Scanning {len(scan_paths)} directory(ies) for duplicates...")

        duplicates = find_duplicates(
            scan_paths,
            min_size=config.duplicates.min_file_size,
            exclude_patterns=config.duplicates.exclude_patterns,
        )

        if not duplicates:
            print_success("No duplicate files found!")
            return

        total_waste = 0
        table = Table(
            title="Duplicate Files", box=box.ROUNDED, header_style="bold cyan"
        )
        table.add_column("Group", style="dim")
        table.add_column("File", style="white", max_width=60)
        table.add_column("Size", justify="right", style="green")
        table.add_column("Status", justify="center")

        for i, (hash_val, files) in enumerate(duplicates.items(), 1):
            for j, filepath in enumerate(files):
                size = filepath.stat().st_size if filepath.exists() else 0
                status = "[green]keep[/]" if j == 0 else "[red]duplicate[/]"
                if j > 0:
                    total_waste += size
                table.add_row(
                    f"#{i}" if j == 0 else "",
                    str(filepath),
                    format_bytes(size),
                    status,
                )
            table.add_section()

        console.print(table)
        console.print(f"\n  Found {len(duplicates)} groups of duplicates")
        console.print(f"  Potential space savings: {format_bytes(total_waste)}")
