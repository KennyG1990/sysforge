"""
Network utilities — DNS flush, Winsock reset, TCP/IP reset.

Wraps native Windows networking tools with proper error handling.
"""

from __future__ import annotations

import subprocess

from sysforge.core.scanner import BaseModule, ScanReport, ScanResult
from sysforge.utils.privileges import is_admin
from sysforge.utils.formatting import (
    print_success,
    print_error,
    print_warning,
    print_info,
    console,
)


def _run_network_command(
    args: list[str], description: str, needs_admin: bool = False
) -> bool:
    """Run a network command and report the result."""
    if needs_admin and not is_admin():
        print_error(f"{description} requires administrator privileges.")
        print_info("Re-run SysForge as administrator or use: sysforge --elevate")
        return False

    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if result.returncode == 0:
            print_success(f"{description}: Success")
            if result.stdout.strip():
                console.print(f"  [dim]{result.stdout.strip()}[/]")
            return True
        else:
            print_error(
                f"{description} failed: {result.stderr.strip() or result.stdout.strip()}"
            )
            return False
    except subprocess.TimeoutExpired:
        print_error(f"{description} timed out.")
        return False
    except OSError as e:
        print_error(f"{description} failed: {e}")
        return False


class NetworkModule(BaseModule):
    """Network stack utilities."""

    @property
    def name(self) -> str:
        return "network"

    @property
    def display_name(self) -> str:
        return "Network Utilities"

    def flush_dns(self) -> bool:
        """Flush the DNS resolver cache."""
        return _run_network_command(
            ["ipconfig", "/flushdns"],
            "Flush DNS Cache",
        )

    def reset_winsock(self) -> bool:
        """Reset the Winsock catalog (requires admin)."""
        success = _run_network_command(
            ["netsh", "winsock", "reset"],
            "Reset Winsock",
            needs_admin=True,
        )
        if success:
            print_warning(
                "A system reboot is required for the Winsock reset to take effect."
            )
        return success

    def reset_tcpip(self) -> bool:
        """Reset the TCP/IP stack (requires admin)."""
        success = _run_network_command(
            ["netsh", "int", "ip", "reset"],
            "Reset TCP/IP Stack",
            needs_admin=True,
        )
        if success:
            print_warning(
                "A system reboot is required for the TCP/IP reset to take effect."
            )
        return success

    def renew_ip(self) -> bool:
        """Release and renew IP address."""
        release_ok = _run_network_command(
            ["ipconfig", "/release"],
            "Release IP Address",
        )
        renew_ok = _run_network_command(
            ["ipconfig", "/renew"],
            "Renew IP Address",
        )
        return release_ok and renew_ok

    def show_dns_stats(self) -> None:
        """Display DNS cache statistics."""
        try:
            result = subprocess.run(
                ["ipconfig", "/displaydns"],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if result.returncode == 0:
                lines = result.stdout.strip().split("\n")
                entry_count = sum(1 for line in lines if "Record Name" in line)
                console.print(f"\n  DNS Cache: {entry_count} entries")
                if entry_count > 0 and entry_count <= 20:
                    for line in lines:
                        if "Record Name" in line or "Record Type" in line:
                            console.print(f"  [dim]{line.strip()}[/]")
            else:
                print_error("Could not read DNS cache.")
        except (subprocess.TimeoutExpired, OSError) as e:
            print_error(f"DNS stats failed: {e}")

    def scan(self, config) -> ScanReport:
        """Network module doesn't produce scan results — it's action-based."""
        return ScanReport()

    def clean(
        self, results: list[ScanResult], config, dry_run: bool = True
    ) -> list[ScanResult]:
        """Network module doesn't clean — it performs discrete actions."""
        return []
