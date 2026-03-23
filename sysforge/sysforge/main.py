"""SysForge — CLI entry point."""

from __future__ import annotations

import argparse
import sys

from sysforge import __version__
from sysforge.config import Config
from sysforge.core.scanner import Scanner
from sysforge.core.cleaner import Cleaner
from sysforge.core.reporter import Reporter
from sysforge.safety.backup import BackupManager
from sysforge.safety.rollback import RollbackManager
from sysforge.utils.platform_check import require_windows, get_system_summary
from sysforge.utils.formatting import (
    console,
    print_header,
    print_success,
    print_warning,
    print_error,
    print_info,
    print_dry_run_notice,
    format_bytes,
)


def get_all_modules(config: Config) -> list:
    """Import and instantiate all available scan/clean modules."""
    modules = []

    # Phase 2 modules
    try:
        from sysforge.modules.temp_files import TempFilesCleaner

        modules.append(TempFilesCleaner())
    except ImportError:
        pass

    try:
        from sysforge.modules.browser_cache import BrowserCacheCleaner

        modules.append(BrowserCacheCleaner())
    except ImportError:
        pass

    # Phase 3 modules
    try:
        from sysforge.modules.startup import StartupManager

        modules.append(StartupManager())
    except ImportError:
        pass

    try:
        from sysforge.modules.services import ServiceManager

        modules.append(ServiceManager())
    except ImportError:
        pass

    try:
        from sysforge.modules.network import NetworkModule

        modules.append(NetworkModule())
    except ImportError:
        pass

    # Phase 4 modules
    try:
        from sysforge.modules.registry import RegistryCleaner

        modules.append(RegistryCleaner())
    except ImportError:
        pass

    try:
        from sysforge.modules.duplicates import DuplicateFinder

        modules.append(DuplicateFinder())
    except ImportError:
        pass

    try:
        from sysforge.modules.disk_analyzer import DiskAnalyzer

        modules.append(DiskAnalyzer())
    except ImportError:
        pass

    return modules


# ---------------------------------------------------------------------------
# Subcommand handlers
# ---------------------------------------------------------------------------


def cmd_scan(args, config: Config) -> None:
    """Handle the 'scan' subcommand."""
    modules = get_all_modules(config)
    if not modules:
        print_error("No modules available. Ensure modules are installed.")
        sys.exit(1)

    scanner = Scanner(modules, config)
    reporter = Reporter()

    module_filter = args.modules.split(",") if args.modules else None
    show_detail = args.detail

    print_info(f"Scanning with {len(modules)} module(s)...")
    console.print()

    report = scanner.scan_all(module_names=module_filter)
    reporter.display_scan_report(
        report,
        dry_run=True,
        detail=show_detail,
        output_file=args.output,
    )


def cmd_clean(args, config: Config) -> None:
    """Handle the 'clean' subcommand."""
    modules = get_all_modules(config)
    if not modules:
        print_error("No modules available.")
        sys.exit(1)

    scanner = Scanner(modules, config)
    backup_mgr = BackupManager()
    cleaner = Cleaner(modules, backup_mgr, config)
    reporter = Reporter()

    module_filter = args.modules.split(",") if args.modules else None
    dry_run = not args.execute

    # Step 1: Scan
    show_detail = args.detail
    print_info("Scanning...")
    report = scanner.scan_all(module_names=module_filter)
    reporter.display_scan_report(
        report,
        dry_run=dry_run,
        detail=show_detail,
        output_file=args.output,
    )

    if report.total_items == 0:
        print_success("Nothing to clean!")
        return

    if dry_run:
        print_dry_run_notice()
        return

    # Step 2: Confirm
    console.print("[bold yellow]Are you sure you want to clean these items?[/]")
    answer = console.input("[bold](y/N): [/]").strip().lower()
    if answer not in ("y", "yes"):
        print_info("Cancelled.")
        return

    # Step 3: Snapshot → Clean → Snapshot
    before = reporter.take_snapshot()
    clean_report = cleaner.execute(report, dry_run=False)
    after = reporter.take_snapshot()

    # Step 4: Report
    reporter.display_clean_report(clean_report, before, after)


def cmd_startup(args, config: Config) -> None:
    """Handle the 'startup' subcommand."""
    try:
        from sysforge.modules.startup import StartupManager
    except ImportError:
        print_error("Startup module not yet available (Phase 3).")
        return

    mgr = StartupManager()

    match args.action:
        case "list":
            entries = mgr.get_startup_entries()
            if not entries:
                print_info("No startup entries found.")
                return
            from rich.table import Table
            from rich import box

            table = Table(box=box.ROUNDED, header_style="bold cyan")
            table.add_column("Name", style="white")
            table.add_column("Command", style="dim", max_width=60)
            table.add_column("Source", style="blue")
            table.add_column("Status", style="green")
            for entry in entries:
                table.add_row(entry.name, entry.command, entry.source, entry.status)
            console.print(table)

        case "disable":
            if not args.name:
                print_error(
                    "Specify a startup entry name: sysforge startup disable <name>"
                )
                return
            mgr.disable_entry(args.name)

        case "enable":
            if not args.name:
                print_error(
                    "Specify a startup entry name: sysforge startup enable <name>"
                )
                return
            mgr.enable_entry(args.name)

        case _:
            print_error(f"Unknown startup action: {args.action}")


def cmd_services(args, config: Config) -> None:
    """Handle the 'services' subcommand."""
    try:
        from sysforge.modules.services import ServiceManager
    except ImportError:
        print_error("Services module not yet available (Phase 3).")
        return

    mgr = ServiceManager()

    match args.action:
        case "list":
            mgr.list_services(config)
        case "disable":
            if not args.name:
                print_error("Specify a service name: sysforge services disable <name>")
                return
            mgr.disable_service(args.name, config)
        case "restore":
            if not args.name:
                print_error("Specify a service name: sysforge services restore <name>")
                return
            mgr.restore_service(args.name)
        case _:
            print_error(f"Unknown services action: {args.action}")


def cmd_duplicates(args, config: Config) -> None:
    """Handle the 'duplicates' subcommand."""
    try:
        from sysforge.modules.duplicates import DuplicateFinder
    except ImportError:
        print_error("Duplicates module not yet available (Phase 4).")
        return

    finder = DuplicateFinder()
    scan_path = args.path or None
    finder.find_and_report(scan_path, config, keep=args.keep)


def cmd_disk(args, config: Config) -> None:
    """Handle the 'disk' subcommand."""
    try:
        from sysforge.modules.disk_analyzer import DiskAnalyzer
    except ImportError:
        print_error("Disk analyzer not yet available (Phase 4).")
        return

    analyzer = DiskAnalyzer()
    analyzer.analyze(
        large_threshold=args.large,
        old_days=args.old,
    )


def cmd_network(args, config: Config) -> None:
    """Handle the 'network' subcommand."""
    try:
        from sysforge.modules.network import NetworkModule
    except ImportError:
        print_error("Network module not yet available (Phase 3).")
        return

    net = NetworkModule()

    match args.action:
        case "flush-dns":
            net.flush_dns()
        case "reset-winsock":
            net.reset_winsock()
        case "reset-tcpip":
            net.reset_tcpip()
        case "renew-ip":
            net.renew_ip()
        case _:
            print_error(f"Unknown network action: {args.action}")


def cmd_rollback(args, config: Config) -> None:
    """Handle the 'rollback' subcommand."""
    backup_mgr = BackupManager()
    rollback_mgr = RollbackManager(backup_mgr)

    if args.list_sessions:
        sessions = rollback_mgr.list_sessions()
        if not sessions:
            print_info("No backup sessions found.")
            return

        from rich.table import Table
        from rich import box

        table = Table(
            title="Backup Sessions", box=box.ROUNDED, header_style="bold cyan"
        )
        table.add_column("Session ID", style="white")
        table.add_column("Created", style="dim")
        table.add_column("Items", justify="right", style="green")
        for s in sessions:
            table.add_row(s.session_id, s.created_at, str(len(s.records)))
        console.print(table)
        return

    session_id = args.session
    if session_id == "last":
        results = rollback_mgr.rollback_latest(dry_run=not args.execute)
    elif session_id:
        results = rollback_mgr.rollback_session(session_id, dry_run=not args.execute)
    else:
        print_error("Specify --session <id> or --session last, or use --list.")
        return

    print_success(
        f"Rollback complete: {results['restored']} restored, "
        f"{results['failed']} failed, {results['skipped']} skipped."
    )


def cmd_config(args, config: Config) -> None:
    """Handle the 'config' subcommand."""
    from sysforge.config import DEFAULT_CONFIG_PATH

    match args.action:
        case "show":
            if DEFAULT_CONFIG_PATH.exists():
                console.print(DEFAULT_CONFIG_PATH.read_text(encoding="utf-8"))
            else:
                print_info(f"No config file at {DEFAULT_CONFIG_PATH}. Using defaults.")
        case "path":
            console.print(str(DEFAULT_CONFIG_PATH))
        case _:
            print_error(f"Unknown config action: {args.action}")


def cmd_process(args, config: Config) -> None:
    """Handle the 'process' subcommand."""
    try:
        from sysforge.modules.processes import ProcessScanner
    except ImportError:
        print_error("Processes module not yet available (Phase 5).")
        return

    scanner = ProcessScanner(config)

    match args.action:
        case "scan":
            print_info(
                "Scanning active processes (this may take a few seconds to check signatures)..."
            )
            procs = scanner.scan()

            if not procs:
                print_info("No inspectable processes found.")
                return

            from rich.table import Table
            from rich import box

            table = Table(box=box.ROUNDED, header_style="bold cyan")
            table.add_column("PID", style="dim", justify="right")
            table.add_column("Name", style="white")
            table.add_column("Memory (MB)", justify="right")
            table.add_column("Signer", style="blue", max_width=40)
            table.add_column("Status", justify="center")

            high_risk = []
            med_risk = []
            low_risk = []

            for p in procs:
                mem_str = f"{p.mem_mb:.1f}"
                signer = p.signer_name or "Unsigned"

                # Default style
                status_str = "[green]OK[/]"
                style = ""

                if p.is_suspicious:
                    style = "red"
                    status_str = (
                        f"[bold red]SUSPICIOUS[/]\n{', '.join(p.suspicious_reasons)}"
                    )
                    high_risk.append(p)
                elif not p.is_signed:
                    style = "yellow"
                    status_str = "[yellow]Unsigned[/]"
                    med_risk.append(p)
                else:
                    low_risk.append(p)

                table.add_row(
                    str(p.pid),
                    f"[{style}]{p.name}[/]" if style else p.name,
                    mem_str,
                    f"[{style}]{signer}[/]" if style else signer,
                    status_str,
                )

            console.print(table)
            print_info(f"Total processes: {len(procs)}")

            if args.output:
                try:
                    with open(args.output, "w", encoding="utf-8") as f:
                        f.write(
                            "================================================================================\n"
                        )
                        f.write(
                            "                        SYSFORGE PROCESS SECURITY SCAN\n"
                        )
                        f.write(
                            "================================================================================\n\n"
                        )
                        f.write(f"Total Processes Scanned: {len(procs)}\n\n")

                        f.write(f"--- HIGH RISK ({len(high_risk)}) ---\n")
                        if not high_risk:
                            f.write("None\n")
                        for p in high_risk:
                            rsn = ", ".join(p.suspicious_reasons)
                            sig = p.signer_name if p.is_signed else "Unsigned/Invalid"
                            f.write(
                                f"[{p.pid:5}] {p.name:<25} | {sig:<25} | WARNING: {rsn}\n"
                            )
                            f.write(f"        Path: {p.exe_path}\n")
                        f.write("\n")

                        f.write(f"--- MEDIUM RISK ({len(med_risk)}) ---\n")
                        if not med_risk:
                            f.write("None\n")
                        for p in med_risk:
                            sig = p.signature_status
                            f.write(f"[{p.pid:5}] {p.name:<25} | Status: {sig:<20}\n")
                            f.write(f"        Path: {p.exe_path}\n")
                        f.write("\n")

                        f.write(f"--- NO RISK ({len(low_risk)}) ---\n")
                        if not low_risk:
                            f.write("None\n")
                        for p in low_risk:
                            sig = p.signer_name or p.signature_status
                            f.write(f"[{p.pid:5}] {p.name:<25} | Signed by: {sig}\n")
                            f.write(f"        Path: {p.exe_path}\n")
                    print_success(f"Categorized security scan saved to {args.output}")
                except OSError as e:
                    print_error(f"Failed to write output file: {e}")

        case "kill":
            if not args.pid:
                print_error("Specify a PID: sysforge process kill <pid>")
                return
            import psutil

            try:
                proc = psutil.Process(args.pid)
                name = proc.name()
                proc.kill()
                print_success(f"Forcefully terminated '{name}' (PID {args.pid})")
            except psutil.NoSuchProcess:
                print_error(f"Process {args.pid} not found.")
            except psutil.AccessDenied:
                print_error(
                    f"Access denied trying to kill PID {args.pid}. Try running as Administrator."
                )

        case "open":
            if not args.pid:
                print_error("Specify a PID: sysforge process open <pid>")
                return
            import psutil

            try:
                proc = psutil.Process(args.pid)
                exe = proc.exe()
                if not exe:
                    print_error(f"Cannot determine executable path for PID {args.pid}")
                    return
                print_success(f"Opening folder for {exe}")
                # Open explorer with the file selected
                import subprocess

                subprocess.run(["explorer", "/select,", exe])
            except psutil.NoSuchProcess:
                print_error(f"Process {args.pid} not found.")
            except psutil.AccessDenied:
                print_error(
                    f"Access denied to PID {args.pid}. Try running as Administrator."
                )

        case _:
            print_error(f"Unknown process action: {args.action}")


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sysforge",
        description="SysForge — No-nonsense Windows system optimizer",
    )
    parser.add_argument(
        "--version", action="version", version=f"SysForge {__version__}"
    )
    parser.add_argument("--config", type=str, default=None, help="Path to config file")

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # scan
    p_scan = subparsers.add_parser("scan", help="Scan for items to clean (dry-run)")
    p_scan.add_argument(
        "--modules",
        type=str,
        default=None,
        help="Comma-separated module names (e.g., temp,browser)",
    )
    p_scan.add_argument(
        "--detail",
        action="store_true",
        help="Show every individual file that would be cleaned",
    )
    p_scan.add_argument(
        "--output",
        "-o",
        type=str,
        default=None,
        help="Save scan results to a file (e.g., scan_results.txt)",
    )

    # clean
    p_clean = subparsers.add_parser("clean", help="Scan and clean items")
    p_clean.add_argument(
        "--modules", type=str, default=None, help="Comma-separated module names"
    )
    p_clean.add_argument(
        "--execute",
        action="store_true",
        help="Actually perform cleaning (without this flag, it's a dry run)",
    )
    p_clean.add_argument(
        "--detail",
        action="store_true",
        help="Show every individual file before cleaning",
    )
    p_clean.add_argument(
        "--output",
        "-o",
        type=str,
        default=None,
        help="Save scan results to a file before cleaning",
    )

    # startup
    p_startup = subparsers.add_parser("startup", help="Manage startup programs")
    p_startup.add_argument(
        "action", choices=["list", "disable", "enable"], help="Action to perform"
    )
    p_startup.add_argument("name", nargs="?", default=None, help="Startup entry name")

    # services
    p_services = subparsers.add_parser("services", help="Manage Windows services")
    p_services.add_argument(
        "action", choices=["list", "disable", "restore"], help="Action to perform"
    )
    p_services.add_argument("name", nargs="?", default=None, help="Service name")

    # duplicates
    p_dup = subparsers.add_parser("duplicates", help="Find duplicate files")
    p_dup.add_argument(
        "--path", type=str, default=None, help="Directory to scan for duplicates"
    )
    p_dup.add_argument(
        "--keep",
        choices=["newest", "oldest", "ask"],
        default="ask",
        help="Which duplicate to keep",
    )

    # disk
    p_disk = subparsers.add_parser("disk", help="Analyze disk space")
    p_disk.add_argument(
        "--large",
        type=str,
        default="100MB",
        help="Large file threshold (e.g., 100MB, 1GB)",
    )
    p_disk.add_argument(
        "--old", type=int, default=180, help="Old file threshold in days"
    )

    # network
    p_net = subparsers.add_parser("network", help="Network utilities")
    p_net.add_argument(
        "action",
        choices=["flush-dns", "reset-winsock", "reset-tcpip", "renew-ip"],
        help="Network action to perform",
    )

    # rollback
    p_roll = subparsers.add_parser("rollback", help="Rollback previous changes")
    p_roll.add_argument(
        "--list",
        dest="list_sessions",
        action="store_true",
        help="List available backup sessions",
    )
    p_roll.add_argument(
        "--session", type=str, default=None, help="Session ID to rollback (or 'last')"
    )
    p_roll.add_argument(
        "--execute", action="store_true", help="Actually perform the rollback"
    )

    # process
    p_proc = subparsers.add_parser("process", help="Process security scanner")
    p_proc.add_argument(
        "action",
        choices=["scan", "kill", "open"],
        help="Action to perform (scan, kill, open)",
    )
    p_proc.add_argument(
        "pid", type=int, nargs="?", default=None, help="Process ID for kill/open"
    )
    p_proc.add_argument(
        "--output",
        "-o",
        type=str,
        default=None,
        help="Save process scan results to a categorised file",
    )

    # config
    p_cfg = subparsers.add_parser("config", help="View/manage configuration")
    p_cfg.add_argument("action", choices=["show", "path"], help="Config action")

    return parser


def main() -> None:
    """Main entry point."""
    require_windows()

    parser = build_parser()
    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(0)

    # Load config
    from pathlib import Path

    config_path = Path(args.config) if args.config else None
    config = Config.load(config_path)

    # Dispatch
    commands = {
        "scan": cmd_scan,
        "clean": cmd_clean,
        "startup": cmd_startup,
        "services": cmd_services,
        "duplicates": cmd_duplicates,
        "disk": cmd_disk,
        "network": cmd_network,
        "rollback": cmd_rollback,
        "process": cmd_process,
        "config": cmd_config,
    }

    handler = commands.get(args.command)
    if handler:
        handler(args, config)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
