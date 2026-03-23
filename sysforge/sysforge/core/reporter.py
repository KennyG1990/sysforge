"""
Reporter — captures before/after system metrics and generates rich reports.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import psutil

from sysforge.core.scanner import ScanReport
from sysforge.core.cleaner import CleanReport
from sysforge.utils.formatting import (
    console,
    format_bytes,
    print_header,
    create_scan_table,
    create_report_table,
    print_info,
    print_dry_run_notice,
    print_success,
    print_warning,
)


@dataclass
class SystemSnapshot:
    """Point-in-time system metrics."""

    disk_free_bytes: int
    disk_total_bytes: int
    memory_available_bytes: int
    memory_total_bytes: int
    process_count: int

    @property
    def disk_used_percent(self) -> float:
        if self.disk_total_bytes == 0:
            return 0.0
        used = self.disk_total_bytes - self.disk_free_bytes
        return (used / self.disk_total_bytes) * 100


class Reporter:
    """Captures system snapshots and generates formatted reports."""

    def __init__(self, drive: str = "C:\\"):
        self._drive = drive

    def take_snapshot(self) -> SystemSnapshot:
        """Capture current system metrics."""
        disk = psutil.disk_usage(self._drive)
        mem = psutil.virtual_memory()

        return SystemSnapshot(
            disk_free_bytes=disk.free,
            disk_total_bytes=disk.total,
            memory_available_bytes=mem.available,
            memory_total_bytes=mem.total,
            process_count=len(psutil.pids()),
        )

    def display_scan_report(
        self,
        report: ScanReport,
        dry_run: bool = True,
        detail: bool = False,
        output_file: str | None = None,
    ) -> None:
        """Display scan results as a rich table, optionally with per-file detail."""
        if dry_run:
            print_dry_run_notice()

        console.print()
        print_header("SysForge Scan Results")
        console.print()

        if not report.results:
            print_info("No items found to clean.")
            return

        table = create_scan_table()
        by_category = report.by_category()

        for category, items in sorted(by_category.items()):
            total_size = sum(r.size_bytes for r in items)
            locked = sum(1 for r in items if r.is_locked)
            risk = max(
                (r.risk_level for r in items),
                key=lambda r: ["safe", "low", "medium", "high"].index(r),
            )

            count_str = str(len(items))
            if locked > 0:
                count_str += f" ({locked} locked)"

            risk_style = {
                "safe": "[green]safe[/]",
                "low": "[green]low[/]",
                "medium": "[yellow]medium[/]",
                "high": "[red]high[/]",
            }.get(risk, risk)

            table.add_row(
                category.replace("_", " ").title(),
                count_str,
                format_bytes(total_size),
                risk_style,
            )

        # Summary row
        table.add_section()
        table.add_row(
            "[bold]TOTAL[/]",
            f"[bold]{report.total_items}[/]",
            f"[bold]{format_bytes(report.total_size)}[/]",
            "",
        )

        console.print(table)

        if report.errors:
            console.print()
            for error in report.errors:
                print_warning(error)

        console.print()
        console.print(f"  Scan completed in {report.scan_duration_seconds:.1f}s")
        console.print()

        # Show per-file detail if requested
        if detail:
            self.display_scan_detail(report)

        # Export to file if requested
        if output_file:
            self.export_scan_to_file(report, output_file)

    def export_scan_to_file(self, report: ScanReport, output_path: str) -> None:
        """Export scan results to a readable text file."""
        from datetime import datetime

        by_category = report.by_category()
        lines = []

        lines.append("=" * 80)
        lines.append("  SYSFORGE SCAN RESULTS")
        lines.append(f"  Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append("=" * 80)
        lines.append("")

        # Summary
        lines.append("SUMMARY")
        lines.append("-" * 40)
        lines.append(f"  Total items:     {report.total_items}")
        lines.append(f"  Total size:      {format_bytes(report.total_size)}")
        lines.append(f"  Cleanable size:  {format_bytes(report.cleanable_size)}")
        lines.append(f"  Locked items:    {report.locked_items}")
        lines.append(f"  Scan duration:   {report.scan_duration_seconds:.1f}s")
        lines.append("")

        if report.errors:
            lines.append("ERRORS")
            lines.append("-" * 40)
            for error in report.errors:
                lines.append(f"  ! {error}")
            lines.append("")

        # Per-category detail
        for category, items in sorted(by_category.items()):
            items_sorted = sorted(items, key=lambda r: r.size_bytes, reverse=True)
            cat_title = category.replace("_", " ").title()
            cat_size = sum(r.size_bytes for r in items)
            locked = sum(1 for r in items if r.is_locked)

            lines.append("=" * 80)
            lines.append(
                f"  {cat_title}  —  {len(items)} items  —  {format_bytes(cat_size)}"
            )
            if locked:
                lines.append(f"  ({locked} locked / in use)")
            lines.append("=" * 80)
            lines.append("")

            # Column header
            lines.append(f"  {'#':>5}  {'Size':>10}  {'Status':<8}  {'Path'}")
            lines.append(f"  {'─' * 5}  {'─' * 10}  {'─' * 8}  {'─' * 50}")

            for i, result in enumerate(items_sorted, 1):
                status = "LOCKED" if result.is_locked else "ok"
                size_str = format_bytes(result.size_bytes)
                lines.append(f"  {i:>5}  {size_str:>10}  {status:<8}  {result.path}")

            lines.append("")

        lines.append("=" * 80)
        lines.append("  END OF SCAN RESULTS")
        lines.append("=" * 80)

        # Write to file
        from pathlib import Path as FilePath

        out = FilePath(output_path)
        out.write_text("\n".join(lines), encoding="utf-8")

        print_success(f"Scan results saved to: {out.resolve()}")
        print_info(
            f"  {report.total_items} items, {format_bytes(report.total_size)} total"
        )

    def display_scan_detail(self, report: ScanReport) -> None:
        """Display every individual file/item found, grouped by category."""
        from rich.table import Table
        from rich import box

        by_category = report.by_category()

        for category, items in sorted(by_category.items()):
            # Sort by size descending
            items_sorted = sorted(items, key=lambda r: r.size_bytes, reverse=True)

            console.print()
            cat_title = category.replace("_", " ").title()
            console.print(f"  [bold cyan]{cat_title}[/] ({len(items_sorted)} items)")
            console.print()

            detail_table = Table(
                box=box.SIMPLE,
                show_header=True,
                header_style="bold",
                padding=(0, 1),
            )
            detail_table.add_column("#", style="dim", width=5)
            detail_table.add_column("Path", style="white", max_width=80, no_wrap=False)
            detail_table.add_column("Size", justify="right", style="green")
            detail_table.add_column("Description", style="dim", max_width=35)
            detail_table.add_column("Status", justify="center", width=8)

            for i, result in enumerate(items_sorted, 1):
                status = "[red]locked[/]" if result.is_locked else "[green]ok[/]"

                detail_table.add_row(
                    str(i),
                    result.path,
                    format_bytes(result.size_bytes),
                    result.description,
                    status,
                )

            console.print(detail_table)

        console.print()

    def display_clean_report(
        self,
        clean_report: CleanReport,
        before: SystemSnapshot,
        after: SystemSnapshot,
    ) -> None:
        """Display clean results with before/after comparison."""
        console.print()
        print_header("SysForge Clean Report")
        console.print()

        table = create_report_table()
        by_category = clean_report.by_category()

        for category, items in sorted(by_category.items()):
            found_size = sum(r.scan_result.size_bytes for r in items)
            cleaned_size = sum(r.scan_result.size_bytes for r in items if r.success)
            skipped_size = found_size - cleaned_size

            table.add_row(
                category.replace("_", " ").title(),
                format_bytes(found_size),
                format_bytes(cleaned_size),
                format_bytes(skipped_size) if skipped_size > 0 else "-",
            )

        # Summary row
        table.add_section()
        table.add_row(
            "[bold]TOTAL[/]",
            f"[bold]{format_bytes(sum(r.scan_result.size_bytes for r in clean_report.results))}[/]",
            f"[bold green]{format_bytes(clean_report.cleaned_size)}[/]",
            f"[bold yellow]{format_bytes(clean_report.skipped_size)}[/]"
            if clean_report.skipped_size > 0
            else "-",
        )

        console.print(table)
        console.print()

        # Before/after comparison
        disk_delta = after.disk_free_bytes - before.disk_free_bytes
        disk_sign = "+" if disk_delta >= 0 else ""

        console.print(
            f"  Disk free: {format_bytes(before.disk_free_bytes)} → "
            f"{format_bytes(after.disk_free_bytes)} "
            f"([bold green]{disk_sign}{format_bytes(disk_delta)}[/])"
        )

        if clean_report.session_id:
            console.print(f"  Session ID: [dim]{clean_report.session_id}[/]")
            console.print(
                f"  Rollback with: [dim]sysforge rollback --session {clean_report.session_id}[/]"
            )

        console.print(f"  Completed in {clean_report.clean_duration_seconds:.1f}s")
        console.print()

    def display_comparison(self, before: SystemSnapshot, after: SystemSnapshot) -> None:
        """Display a simple before/after system comparison."""
        console.print()
        console.print("[bold]System Metrics:[/]")
        console.print(
            f"  Disk Free:   {format_bytes(before.disk_free_bytes)} → {format_bytes(after.disk_free_bytes)}"
        )
        console.print(
            f"  Disk Used:   {before.disk_used_percent:.1f}% → {after.disk_used_percent:.1f}%"
        )
        console.print(f"  Processes:   {before.process_count} → {after.process_count}")
        console.print()
