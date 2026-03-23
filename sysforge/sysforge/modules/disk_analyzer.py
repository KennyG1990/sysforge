"""
Disk Analyzer — find large files, old files, and directory sizes.
"""

from __future__ import annotations

import time
from pathlib import Path

from sysforge.core.scanner import BaseModule, ScanReport, ScanResult
from sysforge.utils.formatting import (
    console,
    format_bytes,
    print_info,
    print_warning,
)


def _parse_size_threshold(size_str: str) -> int:
    """Parse a size string like '100MB' or '1GB' into bytes."""
    size_str = size_str.strip().upper()
    multipliers = {
        "B": 1,
        "KB": 1024,
        "MB": 1024**2,
        "GB": 1024**3,
        "TB": 1024**4,
    }
    for suffix, mult in sorted(multipliers.items(), key=lambda x: -len(x[0])):
        if size_str.endswith(suffix):
            try:
                num = float(size_str[: -len(suffix)])
                return int(num * mult)
            except ValueError:
                break
    # Default: try parse as bytes
    try:
        return int(size_str)
    except ValueError:
        return 100 * 1024 * 1024  # Default 100MB


def find_large_files(
    root: Path,
    min_size_bytes: int = 100 * 1024 * 1024,
    max_results: int = 50,
) -> list[tuple[Path, int]]:
    """Find files larger than the threshold."""
    large_files = []

    try:
        for filepath in root.rglob("*"):
            if not filepath.is_file():
                continue
            try:
                size = filepath.stat().st_size
                if size >= min_size_bytes:
                    large_files.append((filepath, size))
            except (OSError, PermissionError):
                continue
    except (OSError, PermissionError):
        pass

    large_files.sort(key=lambda x: x[1], reverse=True)
    return large_files[:max_results]


def find_old_files(
    root: Path,
    min_age_days: int = 180,
    min_size_bytes: int = 1024,
    max_results: int = 50,
) -> list[tuple[Path, int, float]]:
    """Find files not modified in the given number of days."""
    old_files = []
    cutoff = time.time() - (min_age_days * 86400)

    try:
        for filepath in root.rglob("*"):
            if not filepath.is_file():
                continue
            try:
                stat = filepath.stat()
                if stat.st_mtime < cutoff and stat.st_size >= min_size_bytes:
                    age_days = (time.time() - stat.st_mtime) / 86400
                    old_files.append((filepath, stat.st_size, age_days))
            except (OSError, PermissionError):
                continue
    except (OSError, PermissionError):
        pass

    old_files.sort(key=lambda x: x[1], reverse=True)
    return old_files[:max_results]


def get_directory_sizes(
    root: Path,
    top_n: int = 20,
) -> list[tuple[Path, int]]:
    """Get the top N largest immediate subdirectories."""
    dir_sizes = []

    try:
        for item in root.iterdir():
            if not item.is_dir():
                continue
            try:
                total = sum(f.stat().st_size for f in item.rglob("*") if f.is_file())
                dir_sizes.append((item, total))
            except (OSError, PermissionError):
                continue
    except (OSError, PermissionError):
        pass

    dir_sizes.sort(key=lambda x: x[1], reverse=True)
    return dir_sizes[:top_n]


class DiskAnalyzer(BaseModule):
    """Analyzes disk usage — large files, old files, directory sizes."""

    @property
    def name(self) -> str:
        return "disk"

    @property
    def display_name(self) -> str:
        return "Disk Analyzer"

    def scan(self, config) -> ScanReport:
        """Scan for large and old files in user directories."""
        report = ScanReport()
        home = Path.home()

        # Scan for large files (>100MB)
        large = find_large_files(home, min_size_bytes=100 * 1024 * 1024, max_results=20)
        for filepath, size in large:
            report.results.append(
                ScanResult(
                    path=str(filepath),
                    size_bytes=size,
                    category=self.name,
                    age_days=0,
                    is_locked=False,
                    risk_level="low",
                    description=f"Large file: {filepath.name} ({format_bytes(size)})",
                    item_type="file",
                )
            )

        return report

    def clean(
        self, results: list[ScanResult], config, dry_run: bool = True
    ) -> list[ScanResult]:
        """Disk analysis items require manual review — not auto-cleaned."""
        return []

    def analyze(self, large_threshold: str = "100MB", old_days: int = 180) -> None:
        """CLI-facing: full disk analysis with formatted output."""
        from rich.table import Table
        from rich import box

        home = Path.home()
        threshold_bytes = _parse_size_threshold(large_threshold)

        # Large files
        print_info(f"Finding files larger than {large_threshold}...")
        large = find_large_files(home, min_size_bytes=threshold_bytes)

        if large:
            table = Table(
                title="Large Files", box=box.ROUNDED, header_style="bold cyan"
            )
            table.add_column("#", style="dim", width=4)
            table.add_column("File", style="white", max_width=70)
            table.add_column("Size", justify="right", style="bold green")

            for i, (filepath, size) in enumerate(large, 1):
                table.add_row(str(i), str(filepath), format_bytes(size))

            console.print(table)
            total_large = sum(s for _, s in large)
            console.print(
                f"\n  {len(large)} large files, total: {format_bytes(total_large)}"
            )
        else:
            print_info(f"No files larger than {large_threshold} found.")

        console.print()

        # Old files
        print_info(f"Finding files not modified in {old_days} days...")
        old = find_old_files(home, min_age_days=old_days)

        if old:
            table = Table(title="Old Files", box=box.ROUNDED, header_style="bold cyan")
            table.add_column("#", style="dim", width=4)
            table.add_column("File", style="white", max_width=60)
            table.add_column("Size", justify="right", style="green")
            table.add_column("Age", justify="right", style="yellow")

            for i, (filepath, size, age) in enumerate(old, 1):
                table.add_row(
                    str(i),
                    str(filepath),
                    format_bytes(size),
                    f"{int(age)} days",
                )

            console.print(table)
        else:
            print_info(f"No files older than {old_days} days found.")

        console.print()

        # Directory sizes
        print_info("Calculating directory sizes...")
        dirs = get_directory_sizes(home)

        if dirs:
            table = Table(
                title="Directory Sizes", box=box.ROUNDED, header_style="bold cyan"
            )
            table.add_column("Directory", style="white", max_width=50)
            table.add_column("Size", justify="right", style="bold green")

            # Calculate max for bar
            max_size = dirs[0][1] if dirs else 1
            for dirpath, size in dirs:
                bar_len = int((size / max_size) * 20) if max_size > 0 else 0
                bar = "█" * bar_len + "░" * (20 - bar_len)
                table.add_row(
                    dirpath.name,
                    f"{format_bytes(size)}  [dim]{bar}[/]",
                )

            console.print(table)
