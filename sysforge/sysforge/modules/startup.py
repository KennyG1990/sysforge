"""
Startup Manager — enumerates and manages auto-start programs.

Sources: Registry Run keys, Startup folders, Scheduled Tasks.
"""

from __future__ import annotations

import os
import subprocess
import winreg
from dataclasses import dataclass
from pathlib import Path

from sysforge.core.scanner import BaseModule, ScanReport, ScanResult
from sysforge.utils.formatting import (
    print_success,
    print_error,
    print_warning,
    print_info,
)


@dataclass
class StartupEntry:
    """Represents a single startup item."""

    name: str
    command: str
    source: str  # "registry_hkcu", "registry_hklm", "folder_user", "folder_all", "task"
    status: str = "enabled"  # "enabled", "disabled"
    reg_key: str = ""  # Full registry key path if from registry
    file_path: str = ""  # File path if from startup folder


# Registry locations for startup entries
_STARTUP_REG_KEYS = [
    (
        winreg.HKEY_CURRENT_USER,
        r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run",
        "registry_hkcu",
    ),
    (
        winreg.HKEY_LOCAL_MACHINE,
        r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run",
        "registry_hklm",
    ),
]

_DISABLED_SUFFIX = "_SysForgeDisabled"


def _get_startup_folder(user: bool = True) -> Path:
    """Get the startup folder path."""
    if user:
        appdata = os.environ.get("APPDATA", "")
        return (
            Path(appdata)
            / "Microsoft"
            / "Windows"
            / "Start Menu"
            / "Programs"
            / "Startup"
        )
    else:
        programdata = os.environ.get("PROGRAMDATA", "")
        return (
            Path(programdata)
            / "Microsoft"
            / "Windows"
            / "Start Menu"
            / "Programs"
            / "Startup"
        )


def _read_registry_entries(hive, key_path: str, source: str) -> list[StartupEntry]:
    """Read startup entries from a registry key."""
    entries = []
    try:
        key = winreg.OpenKey(hive, key_path, 0, winreg.KEY_READ)
        i = 0
        while True:
            try:
                name, value, _ = winreg.EnumValue(key, i)
                entries.append(
                    StartupEntry(
                        name=name,
                        command=str(value),
                        source=source,
                        status="enabled",
                        reg_key=key_path,
                    )
                )
                i += 1
            except OSError:
                break
        winreg.CloseKey(key)
    except (OSError, PermissionError):
        pass

    # Check disabled subkey
    disabled_key_path = key_path + _DISABLED_SUFFIX
    try:
        key = winreg.OpenKey(hive, disabled_key_path, 0, winreg.KEY_READ)
        i = 0
        while True:
            try:
                name, value, _ = winreg.EnumValue(key, i)
                entries.append(
                    StartupEntry(
                        name=name,
                        command=str(value),
                        source=source,
                        status="disabled",
                        reg_key=disabled_key_path,
                    )
                )
                i += 1
            except OSError:
                break
        winreg.CloseKey(key)
    except (OSError, PermissionError):
        pass

    return entries


def _read_folder_entries(folder: Path, source: str) -> list[StartupEntry]:
    """Read startup entries from a startup folder."""
    entries = []
    if not folder.exists():
        return entries

    for item in folder.iterdir():
        if item.is_file() and item.suffix.lower() in (
            ".lnk",
            ".bat",
            ".cmd",
            ".exe",
            ".vbs",
        ):
            entries.append(
                StartupEntry(
                    name=item.stem,
                    command=str(item),
                    source=source,
                    status="enabled",
                    file_path=str(item),
                )
            )
    return entries


def _read_scheduled_tasks() -> list[StartupEntry]:
    """Read startup-related scheduled tasks."""
    entries = []
    try:
        result = subprocess.run(
            ["schtasks", "/query", "/fo", "CSV", "/nh"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode == 0:
            for line in result.stdout.strip().split("\n"):
                parts = line.strip().strip('"').split('","')
                if len(parts) >= 3:
                    task_name = parts[0].strip('"')
                    status = parts[2].strip('"') if len(parts) > 2 else "Unknown"
                    # Filter to logon trigger tasks (rough heuristic)
                    if "\\Microsoft\\" not in task_name:
                        entries.append(
                            StartupEntry(
                                name=task_name.split("\\")[-1],
                                command=task_name,
                                source="task",
                                status="enabled" if status == "Ready" else "disabled",
                            )
                        )
    except (subprocess.TimeoutExpired, OSError):
        pass
    return entries


class StartupManager(BaseModule):
    """Manages auto-start programs."""

    @property
    def name(self) -> str:
        return "startup"

    @property
    def display_name(self) -> str:
        return "Startup Manager"

    def get_startup_entries(self) -> list[StartupEntry]:
        """Get all startup entries from all sources."""
        entries = []

        # Registry entries
        for hive, key_path, source in _STARTUP_REG_KEYS:
            entries.extend(_read_registry_entries(hive, key_path, source))

        # Startup folders
        entries.extend(
            _read_folder_entries(_get_startup_folder(user=True), "folder_user")
        )
        entries.extend(
            _read_folder_entries(_get_startup_folder(user=False), "folder_all")
        )

        # Scheduled tasks
        entries.extend(_read_scheduled_tasks())

        return entries

    def disable_entry(self, name: str) -> bool:
        """Disable a startup entry by moving it to a disabled subkey."""
        for hive, key_path, source in _STARTUP_REG_KEYS:
            try:
                key = winreg.OpenKey(hive, key_path, 0, winreg.KEY_READ)
                i = 0
                while True:
                    try:
                        entry_name, value, reg_type = winreg.EnumValue(key, i)
                        if entry_name.lower() == name.lower():
                            winreg.CloseKey(key)
                            # Move to disabled subkey
                            disabled_path = key_path + _DISABLED_SUFFIX
                            try:
                                disabled_key = winreg.CreateKey(hive, disabled_path)
                                winreg.SetValueEx(
                                    disabled_key, entry_name, 0, reg_type, value
                                )
                                winreg.CloseKey(disabled_key)

                                # Delete from original
                                orig_key = winreg.OpenKey(
                                    hive, key_path, 0, winreg.KEY_WRITE
                                )
                                winreg.DeleteValue(orig_key, entry_name)
                                winreg.CloseKey(orig_key)

                                print_success(f"Disabled startup entry: {name}")
                                return True
                            except (OSError, PermissionError) as e:
                                print_error(f"Failed to disable {name}: {e}")
                                return False
                        i += 1
                    except OSError:
                        break
                winreg.CloseKey(key)
            except (OSError, PermissionError):
                continue

        print_error(f"Startup entry '{name}' not found in registry.")
        return False

    def enable_entry(self, name: str) -> bool:
        """Re-enable a startup entry by moving it back from the disabled subkey."""
        for hive, key_path, source in _STARTUP_REG_KEYS:
            disabled_path = key_path + _DISABLED_SUFFIX
            try:
                key = winreg.OpenKey(hive, disabled_path, 0, winreg.KEY_READ)
                i = 0
                while True:
                    try:
                        entry_name, value, reg_type = winreg.EnumValue(key, i)
                        if entry_name.lower() == name.lower():
                            winreg.CloseKey(key)
                            # Move back to original
                            try:
                                orig_key = winreg.OpenKey(
                                    hive, key_path, 0, winreg.KEY_WRITE
                                )
                                winreg.SetValueEx(
                                    orig_key, entry_name, 0, reg_type, value
                                )
                                winreg.CloseKey(orig_key)

                                # Delete from disabled
                                dis_key = winreg.OpenKey(
                                    hive, disabled_path, 0, winreg.KEY_WRITE
                                )
                                winreg.DeleteValue(dis_key, entry_name)
                                winreg.CloseKey(dis_key)

                                print_success(f"Enabled startup entry: {name}")
                                return True
                            except (OSError, PermissionError) as e:
                                print_error(f"Failed to enable {name}: {e}")
                                return False
                        i += 1
                    except OSError:
                        break
                winreg.CloseKey(key)
            except (OSError, PermissionError):
                continue

        print_error(f"Disabled entry '{name}' not found.")
        return False

    def scan(self, config) -> ScanReport:
        """Scan for startup entries (informational, not for cleaning)."""
        report = ScanReport()
        entries = self.get_startup_entries()

        for entry in entries:
            report.results.append(
                ScanResult(
                    path=entry.command,
                    size_bytes=0,
                    category=self.name,
                    age_days=0,
                    is_locked=False,
                    risk_level="low",
                    description=f"Startup: {entry.name} ({entry.source})",
                    item_type="startup",
                )
            )
        return report

    def clean(
        self, results: list[ScanResult], config, dry_run: bool = True
    ) -> list[ScanResult]:
        """Startup entries are managed via enable/disable, not cleaned via scan/clean flow."""
        return []
