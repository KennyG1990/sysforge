"""Rich terminal output helpers for consistent formatting."""

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn
from rich.text import Text
from rich import box


import sys
import os

# Force UTF-8 output on Windows to avoid cp1252 encoding issues
if sys.platform == "win32":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")

console = Console(force_terminal=True, legacy_windows=False)
error_console = Console(stderr=True, force_terminal=True, legacy_windows=False)


def format_bytes(size_bytes: int) -> str:
    """Convert bytes to a human-readable string."""
    if size_bytes < 0:
        return "0 B"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(size_bytes) < 1024.0:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.1f} PB"


def print_header(title: str) -> None:
    """Print a styled header panel."""
    console.print(
        Panel(
            Text(title, justify="center", style="bold white"),
            style="bold cyan",
            box=box.DOUBLE,
        )
    )


def print_success(message: str) -> None:
    """Print a success message."""
    console.print(f"[bold green][OK][/] {message}")


def print_warning(message: str) -> None:
    """Print a warning message."""
    console.print(f"[bold yellow][!!][/] {message}")


def print_error(message: str) -> None:
    """Print an error message to stderr."""
    error_console.print(f"[bold red][ERR][/] {message}")


def print_info(message: str) -> None:
    """Print an info message."""
    console.print(f"[bold blue][>][/] {message}")


def print_dry_run_notice() -> None:
    """Print notice that this is a dry run."""
    console.print(
        Panel(
            "[bold yellow]DRY RUN MODE — No files will be modified or deleted.[/]\n"
            "Run with [bold]--execute[/] to apply changes.",
            style="yellow",
            box=box.ROUNDED,
        )
    )


def create_scan_table() -> Table:
    """Create a consistently-styled table for scan results."""
    table = Table(
        box=box.ROUNDED,
        show_header=True,
        header_style="bold cyan",
        border_style="dim",
    )
    table.add_column("Category", style="white", min_width=18)
    table.add_column("Items", justify="right", style="dim")
    table.add_column("Size", justify="right", style="bold green")
    table.add_column("Risk", justify="center", style="dim")
    return table


def create_report_table() -> Table:
    """Create a consistently-styled table for clean reports."""
    table = Table(
        title="SysForge Clean Report",
        box=box.ROUNDED,
        show_header=True,
        header_style="bold cyan",
        border_style="dim",
    )
    table.add_column("Category", style="white", min_width=18)
    table.add_column("Found", justify="right", style="dim")
    table.add_column("Cleaned", justify="right", style="bold green")
    table.add_column("Skipped", justify="right", style="yellow")
    return table


def create_progress() -> Progress:
    """Create a styled progress bar for scanning/cleaning."""
    return Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        console=console,
    )
