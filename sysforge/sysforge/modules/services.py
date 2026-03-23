"""
Service Bloat Detector — identifies and manages Windows services.

Categories services as essential, optional, or bloat based on a curated list.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass

import psutil

from sysforge.core.scanner import BaseModule, ScanReport, ScanResult
from sysforge.utils.formatting import (
    console,
    print_success,
    print_error,
    print_warning,
    print_info,
    format_bytes,
)


@dataclass
class ServiceInfo:
    """Information about a Windows service."""

    name: str
    display_name: str
    status: str  # "running", "stopped", "paused"
    start_type: str  # "auto", "manual", "disabled"
    pid: int
    memory_bytes: int
    category: str  # "essential", "optional", "bloat"
    description: str


# Curated categorization of common Windows services
ESSENTIAL_SERVICES = {
    "wuauserv",
    "WinDefend",
    "EventLog",
    "RpcSs",
    "Dhcp",
    "DcomLaunch",
    "Dnscache",
    "LanmanServer",
    "LanmanWorkstation",
    "nsi",
    "Winmgmt",
    "Schedule",
    "SENS",
    "Themes",
    "AudioSrv",
    "AudioEndpointBuilder",
    "Power",
    "ProfSvc",
    "PlugPlay",
    "SystemEventsBroker",
    "BrokerInfrastructure",
    "CoreMessagingRegistrar",
    "DeviceAssociationService",
    "LSM",
}

BLOAT_SERVICES = {
    "DiagTrack": "Connected User Experiences and Telemetry — sends data to Microsoft",
    "dmwappushservice": "WAP Push Message Routing — telemetry relay",
    "RetailDemo": "Retail Demo Service — only for store display PCs",
    "MapsBroker": "Downloaded Maps Manager — only needed for offline maps",
    "lfsvc": "Geolocation Service — tracks device location",
    "WalletService": "Wallet Service — stores NFC wallet info",
    "SharedAccess": "Internet Connection Sharing — unneeded on most PCs",
    "RemoteRegistry": "Remote Registry — allows remote registry editing (security risk)",
    "Fax": "Fax Service — legacy fax machine support",
    "WMPNetworkSvc": "Windows Media Player Network Sharing — media streaming",
    "XblAuthManager": "Xbox Live Auth Manager — only for Xbox integration",
    "XblGameSave": "Xbox Live Game Save — only for Xbox games",
    "XboxNetApiSvc": "Xbox Live Networking — only for Xbox networking",
    "wisvc": "Windows Insider Service — only for Insider Preview builds",
    "PhoneSvc": "Phone Service — only for phone link features",
}

OPTIONAL_SERVICES = {
    "SysMain": "Superfetch — preloads apps (helps HDDs, less useful on SSDs)",
    "WSearch": "Windows Search — heavy indexing (disable if you don't use Start search)",
    "TabletInputService": "Touch Keyboard — only needed for touchscreen/tablet",
    "WbioSrvc": "Biometric Service — only if using fingerprint/facial login",
    "Spooler": "Print Spooler — only if you print documents",
    "BDESVC": "BitLocker Drive Encryption — only if using BitLocker",
    "CertPropSvc": "Certificate Propagation — only for smart cards",
    "WerSvc": "Windows Error Reporting — sends crash reports to Microsoft",
    "diagnosticshub.standardcollector.service": "Diagnostics Hub — dev diagnostic data",
    "DusmSvc": "Data Usage — tracks cellular data usage",
}


def _get_service_category(name: str) -> str:
    """Categorize a service."""
    if name in ESSENTIAL_SERVICES:
        return "essential"
    if name in BLOAT_SERVICES:
        return "bloat"
    if name in OPTIONAL_SERVICES:
        return "optional"
    return "unknown"


def _get_service_description(name: str) -> str:
    """Get a human-readable description/recommendation."""
    if name in BLOAT_SERVICES:
        return BLOAT_SERVICES[name]
    if name in OPTIONAL_SERVICES:
        return OPTIONAL_SERVICES[name]
    return ""


def _get_running_services() -> list[ServiceInfo]:
    """Get all running Windows services with their details."""
    services = []

    for svc in psutil.win_service_iter():
        try:
            info = svc.as_dict()
            name = info.get("name", "")
            pid = info.get("pid", 0)

            # Get memory usage if process is running
            memory = 0
            if pid and pid > 0:
                try:
                    proc = psutil.Process(pid)
                    memory = proc.memory_info().rss
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass

            services.append(
                ServiceInfo(
                    name=name,
                    display_name=info.get("display_name", name),
                    status=info.get("status", "unknown"),
                    start_type=info.get("start_type", "unknown"),
                    pid=pid or 0,
                    memory_bytes=memory,
                    category=_get_service_category(name),
                    description=_get_service_description(name),
                )
            )
        except Exception:
            continue

    return services


class ServiceManager(BaseModule):
    """Identifies and manages Windows service bloat."""

    @property
    def name(self) -> str:
        return "services"

    @property
    def display_name(self) -> str:
        return "Service Manager"

    @property
    def requires_admin(self) -> bool:
        return True

    def list_services(self, config) -> list[ServiceInfo]:
        """List all services with categorization."""
        from rich.table import Table
        from rich import box

        services = _get_running_services()
        # Sort: bloat first, then optional, then essential
        order = {"bloat": 0, "optional": 1, "unknown": 2, "essential": 3}
        services.sort(key=lambda s: (order.get(s.category, 2), s.name))

        table = Table(
            title="Windows Services", box=box.ROUNDED, header_style="bold cyan"
        )
        table.add_column("Service", style="white")
        table.add_column("Display Name", style="dim", max_width=40)
        table.add_column("Status", style="green")
        table.add_column("Memory", justify="right", style="blue")
        table.add_column("Category", justify="center")
        table.add_column("Note", style="dim", max_width=45)

        for svc in services:
            cat_style = {
                "essential": "[green]essential[/]",
                "optional": "[yellow]optional[/]",
                "bloat": "[red]bloat[/]",
                "unknown": "[dim]—[/]",
            }.get(svc.category, svc.category)

            mem_str = format_bytes(svc.memory_bytes) if svc.memory_bytes > 0 else "—"

            table.add_row(
                svc.name,
                svc.display_name,
                svc.status,
                mem_str,
                cat_style,
                svc.description or "",
            )

        console.print(table)
        console.print(f"\n  Total: {len(services)} services")

        bloat_count = sum(
            1 for s in services if s.category == "bloat" and s.status == "running"
        )
        if bloat_count > 0:
            bloat_mem = sum(
                s.memory_bytes
                for s in services
                if s.category == "bloat" and s.status == "running"
            )
            print_info(
                f"{bloat_count} bloat services running, using {format_bytes(bloat_mem)}"
            )

        return services

    def disable_service(self, service_name: str, config) -> bool:
        """Disable a service via sc.exe."""
        if service_name in config.services.never_disable:
            print_error(
                f"Cannot disable '{service_name}' — it's in the protected list."
            )
            return False

        if service_name in ESSENTIAL_SERVICES:
            print_error(f"Cannot disable '{service_name}' — it's an essential service.")
            return False

        try:
            # Stop the service first
            subprocess.run(
                ["sc", "stop", service_name],
                capture_output=True,
                text=True,
                timeout=30,
            )
            # Set to disabled
            result = subprocess.run(
                ["sc", "config", service_name, "start=disabled"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode == 0:
                print_success(f"Disabled service: {service_name}")
                return True
            else:
                print_error(f"Failed to disable {service_name}: {result.stderr}")
                return False
        except (subprocess.TimeoutExpired, OSError) as e:
            print_error(f"Failed to disable {service_name}: {e}")
            return False

    def restore_service(self, service_name: str) -> bool:
        """Restore a service to automatic start."""
        try:
            result = subprocess.run(
                ["sc", "config", service_name, "start=auto"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode == 0:
                print_success(f"Restored service: {service_name}")
                return True
            else:
                print_error(f"Failed to restore {service_name}: {result.stderr}")
                return False
        except (subprocess.TimeoutExpired, OSError) as e:
            print_error(f"Failed to restore {service_name}: {e}")
            return False

    def scan(self, config) -> ScanReport:
        """Scan for bloat/optional services (informational)."""
        report = ScanReport()
        services = _get_running_services()

        for svc in services:
            if svc.category in ("bloat", "optional") and svc.status == "running":
                report.results.append(
                    ScanResult(
                        path=svc.name,
                        size_bytes=svc.memory_bytes,
                        category=self.name,
                        age_days=0,
                        is_locked=False,
                        risk_level="medium" if svc.category == "bloat" else "low",
                        description=f"Service: {svc.display_name} ({svc.category})",
                        item_type="service",
                    )
                )
        return report

    def clean(
        self, results: list[ScanResult], config, dry_run: bool = True
    ) -> list[ScanResult]:
        """Services are managed via disable/restore, not cleaned directly."""
        return []
