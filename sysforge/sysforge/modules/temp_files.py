"""
Temp & Cache File Cleaner — cleans Windows temp dirs, caches, dumps, and more.

Targets files that are always safe to delete — no user data, no app state.
"""

from __future__ import annotations

import ctypes
import os
from pathlib import Path

from sysforge.core.scanner import (
    BaseModule,
    ScanReport,
    ScanResult,
    scan_directory,
    safe_delete_file,
    is_file_locked,
    get_file_age_days,
)
from sysforge.utils.formatting import print_info, print_warning


def _env_path(var: str) -> Path | None:
    """Resolve an environment variable to a Path, or None."""
    val = os.environ.get(var)
    return Path(val) if val else None


def _expandvars_path(template: str) -> Path:
    """Expand environment variables in a path string."""
    return Path(os.path.expandvars(template))


class TempFilesCleaner(BaseModule):
    """Scans and cleans temporary files, caches, and system junk."""

    @property
    def name(self) -> str:
        return "temp"

    @property
    def display_name(self) -> str:
        return "Temporary Files"

    @property
    def requires_admin(self) -> bool:
        # Some targets (Prefetch, system temp) need admin
        return False  # We gracefully skip what we can't access

    def _get_targets(self, config) -> list[dict]:
        """Build the list of scan targets based on config."""
        local_appdata = _env_path("LOCALAPPDATA")
        windir = _env_path("WINDIR") or Path("C:\\Windows")
        userprofile = _env_path("USERPROFILE")

        targets = []

        # User temp
        if local_appdata:
            targets.append(
                {
                    "path": local_appdata / "Temp",
                    "description": "User Temp",
                    "patterns": None,  # All files
                    "risk": "safe",
                }
            )

        # System temp
        targets.append(
            {
                "path": windir / "Temp",
                "description": "System Temp",
                "patterns": None,
                "risk": "safe",
            }
        )

        # Prefetch
        targets.append(
            {
                "path": windir / "Prefetch",
                "description": "Prefetch Cache",
                "patterns": ["*.pf"],
                "risk": "safe",
            }
        )

        # Thumbnail cache
        if local_appdata:
            targets.append(
                {
                    "path": local_appdata / "Microsoft" / "Windows" / "Explorer",
                    "description": "Thumbnail Cache",
                    "patterns": ["thumbcache_*.db", "iconcache_*.db"],
                    "risk": "safe",
                }
            )

        # Windows Update cache
        targets.append(
            {
                "path": windir / "SoftwareDistribution" / "Download",
                "description": "Windows Update Cache",
                "patterns": None,
                "risk": "low",
            }
        )

        # Error reports
        if local_appdata:
            targets.append(
                {
                    "path": local_appdata / "Microsoft" / "Windows" / "WER",
                    "description": "Error Reports",
                    "patterns": None,
                    "risk": "safe",
                }
            )

        # Crash dumps
        if local_appdata:
            targets.append(
                {
                    "path": local_appdata / "CrashDumps",
                    "description": "Crash Dumps",
                    "patterns": ["*.dmp"],
                    "risk": "safe",
                }
            )

        # Memory dumps
        targets.append(
            {
                "path": windir / "Minidump",
                "description": "Minidumps",
                "patterns": ["*.dmp"],
                "risk": "safe",
            }
        )

        memory_dmp = windir / "MEMORY.DMP"
        if memory_dmp.exists():
            targets.append(
                {
                    "path": windir,
                    "description": "Full Memory Dump",
                    "patterns": ["MEMORY.DMP"],
                    "risk": "safe",
                }
            )

        # DirectX Shader Cache
        if local_appdata:
            targets.append(
                {
                    "path": local_appdata / "D3DSCache",
                    "description": "DirectX Shader Cache",
                    "patterns": None,
                    "risk": "safe",
                }
            )

        # Delivery Optimization
        if config.temp.include_delivery_opt:
            targets.append(
                {
                    "path": windir / "SoftwareDistribution" / "DeliveryOptimization",
                    "description": "Delivery Optimization Cache",
                    "patterns": None,
                    "risk": "low",
                }
            )

        # Windows Installer patch cache
        targets.append(
            {
                "path": windir / "Installer" / "$PatchCache$",
                "description": "Installer Patch Cache",
                "patterns": None,
                "risk": "low",
            }
        )

        # Windows.old (only if explicitly enabled)
        if config.temp.include_windows_old:
            win_old = Path("C:\\Windows.old")
            if win_old.exists():
                targets.append(
                    {
                        "path": win_old,
                        "description": "Windows.old",
                        "patterns": None,
                        "risk": "high",
                    }
                )

        return targets

    def scan(self, config) -> ScanReport:
        """Scan all temp file targets."""
        report = ScanReport()
        targets = self._get_targets(config)

        for target in targets:
            try:
                target_report = scan_directory(
                    directory=target["path"],
                    category=self.name,
                    description=target["description"],
                    patterns=target["patterns"],
                    risk_level=target["risk"],
                    max_age_days=config.temp.max_age_days,
                )
                report.merge(target_report)
            except (OSError, PermissionError) as e:
                report.errors.append(f"Cannot scan {target['description']}: {e}")

        # Add Recycle Bin as a special entry
        recycle_size = self._get_recycle_bin_size()
        if recycle_size > 0:
            report.results.append(
                ScanResult(
                    path="Recycle Bin",
                    size_bytes=recycle_size,
                    category=self.name,
                    age_days=0,
                    is_locked=False,
                    risk_level="safe",
                    description="Recycle Bin contents",
                    item_type="directory",
                )
            )

        return report

    def clean(
        self, results: list[ScanResult], config, dry_run: bool = True
    ) -> list[ScanResult]:
        """Clean the discovered temp files."""
        cleaned = []

        for result in results:
            if result.is_locked:
                continue

            if dry_run:
                cleaned.append(result)
                continue

            # Special handling for Recycle Bin
            if result.path == "Recycle Bin":
                if self._empty_recycle_bin():
                    cleaned.append(result)
                continue

            # Regular file deletion
            filepath = Path(result.path)
            if filepath.is_file() and safe_delete_file(filepath):
                cleaned.append(result)

        return cleaned

    @staticmethod
    def _get_recycle_bin_size() -> int:
        """Get the total size of the Recycle Bin using shell API."""
        try:
            from ctypes import Structure, c_ulonglong, c_long, byref, windll

            class SHQUERYRBINFO(Structure):
                _fields_ = [
                    ("cbSize", c_long),
                    ("i64Size", c_ulonglong),
                    ("i64NumItems", c_ulonglong),
                ]

            info = SHQUERYRBINFO()
            info.cbSize = ctypes.sizeof(SHQUERYRBINFO)

            result = windll.shell32.SHQueryRecycleBinW(None, byref(info))
            if result == 0:
                return int(info.i64Size)
        except (OSError, AttributeError):
            pass
        return 0

    @staticmethod
    def _empty_recycle_bin() -> bool:
        """Empty the Recycle Bin using shell API."""
        try:
            # Flags: SHERB_NOCONFIRMATION | SHERB_NOPROGRESSUI | SHERB_NOSOUND
            flags = 0x00000001 | 0x00000002 | 0x00000004
            result = ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, flags)
            return result == 0 or result == -2147418113  # S_OK or bin already empty
        except (OSError, AttributeError):
            return False
